"""Compilation driver: orchestrate sources -> AST -> IR -> selected target.

This is the single entry point shared by the CLI and the public
:func:`pssc.compile` API.
"""
from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Mapping, Optional, Sequence, Union

from pssparser import ParseException

from .frontend import Parser
from .ast2ir import AstToIrTranslator, AstToIrContext
from .ir import to_core_context
from . import diag as _diag
from . import reg_rmw as _reg_rmw
from . import targets as _targets
from . import preludes as _preludes

PathLike = Union[str, os.PathLike]


@dataclass
class CompileResult:
    """Outcome of a :func:`compile` run."""

    target: str
    outputs: List[Path] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    #: The canonical ``zuspec.ir.core.Context`` produced by the front end.
    context: Any = None
    #: Target-specific in-memory artifact (e.g. the Python ``ClassRegistry``).
    value: Any = None
    #: Front-end warnings to show the user, rendered (:func:`extension_warnings`).
    warnings: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class CompileError(Exception):
    """Raised by :func:`compile` for user-facing errors (bad target, parse/translate
    failures) when ``raise_on_error=True``."""

    def __init__(self, message: str, errors: Optional[Sequence[str]] = None,
                 refused: bool = False) -> None:
        self.errors = list(errors or [])
        #: The target declines the model (an `--export-action` it cannot
        #: run), as against the model being wrong.
        self.refused = refused
        #: Front-end warnings of a translation that succeeded before this
        #: error (:attr:`CompileResult.warnings`).
        self.warnings: List[str] = []
        super().__init__(message)

    @property
    def markers(self) -> List[dict]:
        """The located errors (`pssc.diag.Located`), as pssparser's
        markers are shaped -- what a consumer of locations reads. Empty when
        none is located, so a ``ParseException`` this re-raises is found on
        the context chain instead."""
        return [e.marker() for e in self.errors if hasattr(e, "marker")]


def _normalize_opts(opts: Optional[argparse.Namespace],
                    output_dir: Optional[PathLike],
                    overrides: dict) -> argparse.Namespace:
    if opts is None:
        opts = argparse.Namespace()
    for k, v in overrides.items():
        setattr(opts, k, v)
    if output_dir is not None:
        opts.output_dir = str(output_dir)
    if getattr(opts, "output_dir", None) is None:
        opts.output_dir = "."
    return opts


def _expand_export_patterns(ctx, opts: argparse.Namespace
                            ) -> argparse.Namespace:
    """``opts`` with each ``--export-action`` pattern replaced by the actions
    it matches (``pssc.qnames``; docs/design/pssvm-in-practice.md §3.0.7).

    The names matched are the actions with a context component
    (``parent_comp_names``), qualified as the linker resolved them. An
    abstract action a pattern matches is skipped (it cannot be traversed); a
    pattern that matches nothing is a ``ValueError``. Plain names pass
    through unchanged, so each target keeps its own resolution (and its own
    refusals) for them. Returns ``opts`` itself when there is no pattern,
    else a copy."""
    import copy
    from . import qnames

    specs = list(getattr(opts, "export_actions", None) or [])
    if not any(qnames.is_pattern(s) for s in specs):
        return opts
    names = list((getattr(ctx, "parent_comp_names", None) or {}).keys())
    tm = getattr(ctx, "type_map", None) or {}
    out = []
    for name, spec in qnames.expand(specs, names):
        if (qnames.is_pattern(spec)
                and getattr(tm.get(name), "is_abstract", False)):
            continue
        out.append(name)
    if not out:
        raise ValueError(
            "--export-action: every action the patterns match is abstract: "
            + ", ".join(s for s in specs if qnames.is_pattern(s)))
    opts = copy.copy(opts)
    opts.export_actions = out
    return opts


def _parse_error(e: ParseException,
                 prelude: Sequence[tuple] = ()) -> "CompileError":
    """Convert a front-end ``ParseException`` into a :class:`CompileError`.

    The markers carry the location; ``prelude`` carries the text of the
    in-memory units (a target's ``target_cfg_pkg``), which have a name but no
    file, so a diagnostic pointing into one can still show its source line.

    A ParseException with no markers -- one raised with a message alone --
    keeps that message, so nothing is lost when the structured form is absent.
    """
    sources = {name: text for name, text in (prelude or ())}
    rendered = _diag.format_markers(getattr(e, "markers", None) or [], sources)
    if not rendered:
        rendered = [str(e)]
    return CompileError(
        "PSS parse failed with %d error(s)" % len(rendered), rendered)


def _warned(e: "CompileError", ctx) -> "CompileError":
    e.warnings = list(getattr(ctx, "warnings", None) or [])
    return e


def add_allow_option(p: argparse.ArgumentParser) -> None:
    """``--allow NAME`` on a subcommand that reads PSS sources: the
    ``allow`` of :func:`translate` (``opts.allow`` for :func:`compile`)."""
    p.add_argument(
        "--allow", action="append", default=[], metavar="EXT",
        help="accept the pssparser language extension EXT in every source "
        "(repeatable, and added to [tool.pssc.language] allow in "
        "pyproject.toml; `pssparser --list-language-extensions` lists them)")


def project_allow(pyproject: str = "pyproject.toml") -> List[str]:
    """The extensions a project enables for every source:
    ``[tool.pssc.language] allow = ["NAME", ...]`` in ``pyproject``
    (default: the one in the current directory, as for ``[tool.pssunit]``).
    No file, no table or no key is no extension; a value that is not a
    string or a list of strings is a :class:`CompileError`."""
    if not os.path.isfile(pyproject):
        return []
    import tomllib
    try:
        with open(pyproject, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise CompileError(f"{pyproject}: {e}") from None
    lang = doc.get("tool", {}).get("pssc", {}).get("language", {})
    val = lang.get("allow", []) if isinstance(lang, Mapping) else None
    if isinstance(val, str):
        val = [val]
    if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
        raise CompileError(
            f"{pyproject}: [tool.pssc.language] allow must be a list of "
            f"extension names, got {val!r}")
    return list(val)


def merge_allow(cli: Optional[Sequence[str]],
                pyproject: str = "pyproject.toml") -> List[str]:
    """The project's ``allow`` (:func:`project_allow`) then ``--allow``'s,
    each name once: the CLI adds to the project, it does not replace it."""
    out: List[str] = []
    for name in list(project_allow(pyproject)) + list(cli or ()):
        if name not in out:
            out.append(name)
    return out


def print_warnings(lines: Sequence[str]) -> None:
    """Write front-end warnings (:attr:`CompileResult.warnings`) to stderr."""
    import sys
    for line in lines or ():
        print(line, file=sys.stderr)


def extension_warnings(markers: Sequence[Any],
                       prelude: Sequence[tuple] = ()) -> List[str]:
    """The front end's markers about language extensions, rendered: each
    use of one (its accepted code, now a warning or info), and PSSP208 (an
    ``allow`` that accepted nothing).

    pssc shows no other front-end warning, but these it must: an extension
    is a dialect the user opted into, and each use stays visible
    (``packages/pssparser/docs/extensions.rst``).
    """
    from pssparser.parser import extensions
    codes = {"PSSP207", "PSSP208"}
    for ext in extensions():
        codes.update(ext["codes"])
    picked = [m for m in markers or ()
              if isinstance(m, Mapping) and m.get("code") in codes
              and (m.get("severity") or "error") != "error"]
    return _diag.format_markers(picked, dict(prelude or ()),
                                severities=())


def source_list(sources: Union[PathLike, Sequence[PathLike]]) -> List[str]:
    """``sources`` as the list of path strings a compile reads: one path or a
    sequence of them, each as given (never resolved)."""
    if isinstance(sources, (str, os.PathLike)):
        sources = [sources]
    return [os.fspath(s) for s in sources]


def _source_bytes(paths: Sequence[str]) -> List[bytes]:
    out = []
    for p in paths:
        try:
            out.append(Path(p).read_bytes())
        except OSError:
            # The parser reports a missing source, with its own words; a
            # prelude unit cannot be a copy of a file nobody can read.
            pass
    return out


def prelude_units(tgt: Any, opts: argparse.Namespace,
                  own: Optional[Sequence[tuple]] = None) -> List[tuple]:
    """The ``(name, text)`` units a compile processes ahead of its sources.

    The target's own prelude (``tgt.prelude(opts)``, or ``own`` in its place
    -- `pssc.Check` names no target and builds its own), then every
    ``pssc.preludes`` contribution (`pssc.preludes`), then the duplicates
    dropped: a unit whose text is byte-identical to a source file's
    (``opts.sources``) or to an earlier unit's. By CONTENT, never by name: a
    package passed explicitly as well as contributed is one package, and a
    modified copy is a different one, which the parser then reports.

    The one place this is decided, so `compile`, `pssc.testing` and
    `pssc.Check` cannot disagree. A ``ValueError`` from the target's prelude
    propagates; a failing contributor is skipped and reported by
    `pssc.preludes.prelude_errors`.
    """
    if own is None:
        own = tgt.prelude(opts) if tgt is not None else []
    _preludes.discover()
    units = list(own or []) + _preludes.contributions(
        getattr(tgt, "name", None), opts)

    seen = set(_source_bytes(getattr(opts, "sources", None) or ()))
    out = []
    for name, text in units:
        key = text.encode("utf-8")
        if key in seen:
            continue
        seen.add(key)
        out.append((name, text))
    return out


def translate(sources: Union[PathLike, Sequence[PathLike]],
              reg_rmw: str = "native",
              prelude: Sequence[tuple] = (),
              comments: bool = True,
              keep_detached_comments: bool = False,
              floats: bool = False,
              pre_body: bool = False,
              allow: Sequence[str] = ()) -> AstToIrContext:
    """Parse + link + translate ``sources`` (file paths) to an ``AstToIrContext``.

    The returned context is enriched with ``ctx.ir_context`` — the canonical
    ``zuspec.ir.core.Context``.

    ``reg_rmw`` selects how far the §21.14.1 masked register writes are lowered.
    The reduction to ``write_val_masked`` happens unconditionally inside
    translation (it is what keeps field names out of the IR); ``"expand"``
    additionally rewrites that into ``read_val`` + ``write_val``.

    ``prelude`` is a sequence of ``(name, text)`` in-memory source units
    processed BEFORE ``sources`` — a target's ``target_cfg_pkg``, or anything
    else a backend needs in scope first. :func:`compile` fills this from the
    selected target; callers that translate without a target (``pssc.Check``)
    pass nothing and the model takes its own defaults.

    ``keep_detached_comments`` keeps the comments a blank line detached from
    a statement, in procedural bodies only (`AstToIrTranslator`).

    ``floats`` accepts float32/float64 into the IR; off (the default), each
    use is a located error (`AstToIrTranslator` ``floats``). ``pre_body``
    accepts an action's ``exec pre_body`` the same way (bc runs it).

    ``allow`` names pssparser language extensions to enable in every source
    (``--allow``; ``packages/pssparser/docs/extensions.rst``); a model may also enable
    one where it needs it, with ``@pssp_ext_pkg::allow``. Each use, and each
    ``allow`` that accepted nothing, comes back rendered in ``ctx.warnings``.
    """
    paths = source_list(sources)

    parser = Parser(collect_comments=comments)
    for name in allow or ():
        try:
            parser.enable_extension(name)
        except ValueError as e:
            raise CompileError(f"--allow: {e}") from None
    # A syntax or resolution error in the user's PSS is a USER error, not a
    # compiler crash. Left to propagate, ParseException reaches the CLI's
    # catch-all and is reported as an internal error -- a traceback and exit
    # status 2, contradicting the documented contract (docs/cli.md: 1 = user
    # error, parse/translate failure). Re-raising it as CompileError puts it on
    # the same path as every other user error, and renders the markers the
    # front end already collected (file:line:col + caret) instead of discarding
    # them. The parser's own API is unchanged: Parser/load_pss callers still see
    # ParseException.
    try:
        parser.parse(paths, prelude=prelude)
        root = parser.link()
    except ParseException as e:
        raise _parse_error(e, prelude) from None
    ctx = AstToIrTranslator(
        keep_detached_comments=keep_detached_comments,
        floats=floats, pre_body=pre_body).translate(
            root, files=parser.file_map)
    ctx.warnings = extension_warnings(parser.markers, prelude)
    if reg_rmw == "expand":
        _reg_rmw.expand_all(ctx)
    ctx.ir_context = to_core_context(ctx)
    return ctx


def compile(
    sources: Union[PathLike, Sequence[PathLike]],
    target: str = "python",
    output_dir: Optional[PathLike] = None,
    opts: Optional[argparse.Namespace] = None,
    raise_on_error: bool = True,
    keep_detached_comments: Optional[bool] = None,
    **overrides: Any,
) -> CompileResult:
    """Compile PSS ``sources`` (file paths) with ``target``.

    Flow: ``Parser.parse`` -> ``link`` -> ``AstToIrTranslator.translate`` ->
    ``to_core_context`` -> ``targets.get(target).run(ctx, opts)``.

    ``opts`` may be a pre-built argparse ``Namespace`` (from the CLI); extra
    keyword ``overrides`` are applied on top (e.g. ``emit="repr"``). With
    ``raise_on_error`` (default), unknown targets and translation errors raise
    :class:`CompileError`; otherwise they are returned in ``CompileResult.errors``.

    ``keep_detached_comments`` keeps the comments a blank line detached from
    a statement in a procedural body (``--keep-detached-comments``). None, the
    default, takes the option's value from ``opts`` and else the target's
    class attribute of the same name, so a target can turn it on for itself.
    """
    if keep_detached_comments is not None:
        overrides = dict(overrides,
                         keep_detached_comments=keep_detached_comments)
    opts = _normalize_opts(opts, output_dir, overrides)
    # Normalized ONCE: the prelude sees exactly the list that is translated
    # (`opts.sources` is the documented input to `Target.prelude`).
    paths = source_list(sources)
    opts.sources = paths

    # Resolve the target first so a bad name fails fast and clearly.
    _targets.discover()
    try:
        tgt = _targets.get(target)
    except KeyError as e:
        # `e.args[0]`, not `str(e)`: KeyError renders through repr(), which
        # wraps the whole sentence in quotes and escapes anything in it. The
        # message already names any plugin that failed to load, which is the
        # usual reason a target the user expects is not registered.
        msg = e.args[0] if e.args else str(e)
        if raise_on_error:
            raise CompileError(msg) from None
        return CompileResult(target=target, errors=[msg])

    # Before any source is read: an option the target refuses is the user's
    # mistake, and saying so should not wait for a parse.
    resolve = getattr(tgt, "resolve_options", None)
    if callable(resolve):
        try:
            opts = resolve(opts)
        except ValueError as e:
            if raise_on_error:
                raise CompileError(str(e)) from None
            return CompileResult(target=target, errors=[str(e)])

    # The target speaks first. Its prelude (typically `target_cfg_pkg`) must be
    # processed ahead of the user's sources -- see `translate` -- and the
    # installed contributions follow it (`prelude_units`).
    try:
        prelude = prelude_units(tgt, opts)
    except ValueError as e:
        if raise_on_error:
            raise CompileError(str(e)) from None
        return CompileResult(target=target, errors=[str(e)])

    # `raise_on_error=False` promises errors come back in the result rather
    # than as an exception. A parse failure is an error like any other, so it
    # honours that promise too -- before, it was the one error that escaped.
    try:
        keep = getattr(opts, "keep_detached_comments", None)
        if keep is None:
            keep = getattr(tgt, "keep_detached_comments", False)
        ctx = translate(paths, reg_rmw=getattr(opts, "reg_rmw", "native"),
                        comments=not getattr(opts, "no_comments", False),
                        keep_detached_comments=bool(keep),
                        floats=bool(getattr(tgt, "floats", False)),
                        prelude=prelude,
                        allow=getattr(opts, "allow", None) or ())
    except CompileError as e:
        if raise_on_error:
            raise
        return CompileResult(target=target, errors=list(e.errors) or [str(e)])

    if ctx.errors:
        if raise_on_error:
            raise _warned(CompileError(
                f"PSS translation failed with {len(ctx.errors)} error(s)",
                ctx.errors,
            ), ctx)
        return CompileResult(
            target=target, errors=list(ctx.errors), context=ctx.ir_context,
            warnings=ctx.warnings)

    # `--export-action` patterns (`dma_c::*`, `**`; pssc.qnames) become the
    # actions they match, here, once for every target; plain names are left
    # to the target's own resolution, as before.
    try:
        opts = _expand_export_patterns(ctx, opts)
    except ValueError as e:
        if raise_on_error:
            raise _warned(CompileError(str(e)), ctx) from None
        return CompileResult(target=target, errors=[str(e)],
                             context=ctx.ir_context, warnings=ctx.warnings)

    # A refused `--export-action` names the user's action, not a compiler bug.
    from .targets.export_action import ExportActionError
    try:
        outputs = tgt.run(ctx, opts)
    except ExportActionError as e:
        if raise_on_error:
            raise _warned(CompileError(str(e), refused=True), ctx) from None
        return CompileResult(target=target, errors=[str(e)],
                             context=ctx.ir_context, warnings=ctx.warnings)
    except CompileError as e:
        # The target's own refusal: the warnings still belong with it.
        _warned(e, ctx)
        raise
    return CompileResult(
        target=target,
        outputs=list(outputs),
        context=ctx.ir_context,
        value=getattr(tgt, "_last_value", None),
        warnings=ctx.warnings,
    )
