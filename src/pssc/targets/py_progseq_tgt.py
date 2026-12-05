"""``op-model-py``: a PSS operation model as a plain Python module.

The third language in the operation-model family, and the first one written
after the shared layer existed. That is its second job: the walk
(`body_walker.py`), the call dispatch (`call_legality.py`), the elaborated model
(`op_model.py`), the folded register layout (`reg_layout.py`) and the API-type
collection (`sv/lower_api_types.py`) are all consumed here rather than
reimplemented, so what is left -- `targets/py/` -- is the part that is actually
about Python.

Its first job is to be useful: a generated module drives a duck-typed bus, which
is what a cocotb bring-up, a socket-attached debugger or a pure-Python device
model already has.

Plan: P8.T1.
"""
from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path
from typing import Dict, List

from .call_legality import BOTH, SOLVE_ONLY, TARGET_ONLY, Disposition, Entry
from .call_legality import _FLOAT_BITS, _MATH
from .op_model import OpModelTarget


def remove_stale(pkg: Path, written) -> List[Path]:
    """Delete regular files under `pkg` this run did not write; then the
    directories that left empty. Returns the files removed.

    The package is the generator's: a module an earlier run wrote for a
    component since renamed would otherwise still import, and still be
    found by `rglob`. `__pycache__/` is left alone (stale bytecode is
    ignored by Python). Nothing outside `pkg` is touched. A read-only
    leftover is removed all the same: unlinking needs the directory's
    permission, not the file's.
    """
    import os
    import stat
    ours = {Path(p).resolve() for p in written}
    removed: List[Path] = []
    for p in sorted(pkg.rglob("*")):
        rel = p.relative_to(pkg).parts
        if "__pycache__" in rel:
            continue
        if p.is_symlink() or not p.is_file() or p.resolve() in ours:
            continue
        try:
            os.chmod(p, stat.S_IMODE(p.stat().st_mode) | stat.S_IWUSR)
        except OSError:
            pass
        p.unlink()
        removed.append(p)
    for d in sorted((d for d in pkg.rglob("*") if d.is_dir()
                     and not d.is_symlink()), key=lambda d: -len(d.parts)):
        if "__pycache__" not in d.relative_to(pkg).parts and \
                not any(d.iterdir()):
            d.rmdir()
    return removed


def _e(name, disp, contexts, lrm="", unsupported=""):
    return Entry(name, disp, contexts, lrm, unsupported)


#: Why the two string built-ins are not renderable here. Python HAS strings,
#: which is exactly why this needs stating: the obstacle is not the type, it is
#: that PSS format specifiers (19) are not Python's and this backend implements
#: no translation between them. Emitting the string with the specifiers intact
#: would produce output that looks formatted and is not.
_NO_PY_FORMAT = (
    "it takes a PSS format string (LRM 19), whose specifiers are not Python's, "
    "and this backend implements no translation of them")

#: Likewise the PRNG. `random` is in the standard library, so this is a choice:
#: a generated module that imports nothing is one that runs wherever it is
#: copied, and seeding/determinism is a policy this backend has no way to state.
_NO_PY_PRNG = (
    "it needs a seeded PRNG, and how a generated driver is seeded is a policy "
    "decision this backend cannot make for its caller. Pass the values in")

#: Only in the SYNC form, which is why the text names the form. A plain method
#: has no scheduler to suspend to, so lowering `get()` there would have to
#: invent a spin -- and a `get()` that returned whatever was in the slot reports
#: a completion nobody signalled. The async form has an answer and gets one.
_NO_PY_BLOCKING_CHANNEL = (
    "get()/put() suspend, and a model generated with --py-await sync is plain "
    "methods with no scheduler to suspend to (HAVE_EVENT_WAIT=false). Generate "
    "with --py-await async, where blocking has a meaning, or use "
    "try_get/try_put -- which this form does render (share/py/pssc_rt.py)")


class PyProgSeqTarget(OpModelTarget):
    name = "op-model-py"
    description = "Python operation-model API generated from a component tree"
    language = "Python"

    #: float32/float64 are Python floats, a float32 rounded on store (F6.6).
    floats = True
    supports_entries = True
    native_inheritance = True
    supports_package_functions = True
    supports_init_blocks = True
    supports_array_params = True     # a list is passed by handle already
    supports_string_methods = True
    supports_executor_delegation = True

    #: The DEFAULT form's capabilities -- what a bare command line gets. The
    #: form is a per-run choice (`--py-await`), so the answer that actually
    #: reaches the model comes from `resolved_target_cfg_for` below; this is
    #: what `pssc targets` reports and it is truthful because sync is the
    #: default.
    #:
    #: Sync's `HAVE_EVENT_WAIT=false` is the C target's position and holds for
    #: the same reason: plain methods, no scheduler, no solver, so a caller
    #: cannot suspend until another party posts an event. A POLLING wait needs
    #: no runtime support and is available either way -- `yield` lowers to
    #: nothing here and the surrounding loop becomes a poll.
    target_cfg = {
        "HAVE_EVENT_WAIT": False,
        "HAVE_RUNTIME_SOLVER": False,
    }

    #: The sync form's Tier-2 set. `--py-await async` amends it; see
    #: `legality_entries_for`.
    legality_entries = (
        _e("print", Disposition.UTILITY, BOTH, "21.1.2"),
        # A solve function (21.1.2), formatted by the module's `_pss_fmt`.
        _e("format",        Disposition.UTILITY, SOLVE_ONLY, "21.1.2"),
        _e("format_string", Disposition.UTILITY, BOTH, "19", _NO_PY_FORMAT),
        _e("urandom",       Disposition.UTILITY, BOTH, "21.4", _NO_PY_PRNG),
        _e("urandom_range", Disposition.UTILITY, BOTH, "21.4", _NO_PY_PRNG),
        _e("get", Disposition.CHANNEL, TARGET_ONLY, "21.9.1",
           _NO_PY_BLOCKING_CHANNEL),
        _e("put", Disposition.CHANNEL, TARGET_ONLY, "21.9.1",
           _NO_PY_BLOCKING_CHANNEL),
        # Renderable: Chan1.try_get / try_put (DEPTH > 1 is rejected).
        _e("try_get", Disposition.CHANNEL, TARGET_ONLY, "21.9.1"),
        _e("try_put", Disposition.CHANNEL, TARGET_ONLY, "21.9.1"),
        # Renderable for a TRANSPARENT region: its handle is its `addr`
        # (21.10.3.3), which the model states. Solve-only, as the LRM has it:
        # regions are part of the static component hierarchy (21.10.1.2.1).
        # Any other region is refused where it is lowered -- where the tool
        # would place it is exactly what an operation model cannot know.
        _e("add_region",                Disposition.ADDR, SOLVE_ONLY, "21.10"),
        _e("add_nonallocatable_region", Disposition.ADDR, SOLVE_ONLY, "21.10"),
        # Consumed by the lowering, like `set_handle`: it records the
        # component's executor, and the tree's assignment is resolved once it
        # is built. Rendered only in `exec init_down`/`init_up` (21.7.2.6).
        _e("set_executor", Disposition.STRUCTURAL, SOLVE_ONLY, "21.7.2.6"),
    # The float library, with C's results, and the bit functions on the
    # binary64 pattern (py/pss_int.py `_pss_fmath`, `_pss_fbits`).
    ) + tuple(_e(n, Disposition.UTILITY, BOTH, "21.5.2") for n in _MATH) + tuple(
        _e(n, Disposition.UTILITY, BOTH, "21.5.1") for n in _FLOAT_BITS)

    def __init__(self) -> None:
        super().__init__()
        # No `derives_from`, so `OpModelTarget.__init__` registers nothing and
        # this target's Tier-2 set has to be registered here. Stated rather than
        # inherited because this backend is NOT a restyled C target: it reaches
        # different conclusions about strings and randomness, and a `dict()`
        # copy of the C entry would silently hand it whatever that entry gains
        # next.
        #
        # The DEFAULT set, so that anything asking what this target renders
        # without a command line in hand gets the same answer `target_cfg`
        # gives. `run()` re-registers for the form actually chosen.
        self._register_legality("sync")

    # -- the two things `--py-await` changes outside `targets/py/` ------------

    def _await_style(self, opts: argparse.Namespace) -> str:
        return getattr(opts, "py_await", None) or "sync"

    def resolved_target_cfg_for(self, opts: argparse.Namespace):
        """`HAVE_EVENT_WAIT` is a property of the FORM, not of the target.

        The async form generates `async def` methods over a scheduler the
        caller supplies, and in that world a model CAN suspend until another
        party posts an event -- so the model's `compile if
        (target_cfg_pkg::HAVE_EVENT_WAIT)` branches must see the truth.

        `--target-cfg HAVE_EVENT_WAIT=false` still overrides this, as it
        overrides every other target's, and the result is an async model that
        polls. That is a legitimate thing to ask for and is why the override is
        applied on top rather than refused.
        """
        cfg = dict(super().resolved_target_cfg_for(opts) or {})
        cfg["HAVE_EVENT_WAIT"] = self._await_style(opts) == "async"
        return cfg

    def _register_legality(self, await_style: str) -> None:
        """Publish the Tier-2 set for *await_style*.

        PER RUN, not once at construction, because `get`/`put` are refused in
        one form and rendered in the other. Two generations in one interpreter
        therefore have to each re-register before their model is checked --
        which is what `run()` does, and what the both-orders test in
        `tests/progseq/test_op_model_py.py` fails on if this moves.
        """
        from .call_legality import register_extension
        entries = self.legality_entries
        if await_style == "async":
            # RENDERABLE, with no `unsupported` text: `await self.wake.get()`
            # is exactly what a blocking channel receive means, and
            # `pssc_rt_async.Chan1` implements it.
            entries = tuple(
                dataclasses.replace(e, unsupported="")
                if e.name in ("get", "put") else e
                for e in entries)
        register_extension(self.name, entries, replace=True)

    def run(self, ctx, opts: argparse.Namespace):
        # BEFORE `super().run()`, which elaborates and then CHECKS: the check
        # consults the registry, so a stale registration would refuse a call
        # this run renders (or render one it refuses).
        self._register_legality(self._await_style(opts))
        return super().run(ctx, opts)

    def add_args(self, parser: argparse.ArgumentParser) -> None:
        # `--root`, `--ctor-name` and `--no-core-copy` come from
        # `OpModelTarget`. This backend adds two: the generated module's name,
        # and the API form. Everything the C target spells as a flag -- the
        # memory seam, the lifecycle, the register layout -- is either not a
        # choice in Python or is the platform object's business.
        super().add_args(parser)
        parser.add_argument(
            "--py-module", dest="py_module", metavar="NAME",
            help="op-model-py: generated module name (default: the root "
                 "component's name with a trailing _c stripped)",
        )
        parser.add_argument(
            "--py-await", dest="py_await", choices=("sync", "async"),
            default="sync",
            help="op-model-py: API form. `sync` (default) generates plain "
                 "methods; `async` generates `async def` throughout and "
                 "requires an async import API to match. Not a style: it "
                 "changes what the generated model can do (HAVE_EVENT_WAIT)",
        )
        parser.add_argument(
            "--py-layout", dest="py_layout", choices=("package", "module"),
            default=None,
            help="op-model-py: output form. `package` writes a Python "
                 "package with its runtime inside (`<pkg>/_rt`), the "
                 "default; `module` writes the legacy single module beside "
                 "`pssc_rt.py`",
        )
        parser.add_argument(
            "--py-reg-api", dest="py_reg_api", choices=("objects", "methods"),
            default=None,
            help="op-model-py: register API. `objects` (with --py-layout "
                 "package) gives each register an object; `methods` (with "
                 "--py-layout module) gives flat accessor methods. Default: "
                 "the one that goes with the layout",
        )

    # -- layout and register API ---------------------------------------------

    #: `--py-layout` when the command line names none. The legacy single
    #: module stays available as `--py-layout module`.
    default_py_layout = "package"

    #: The layout each register API goes with. These two pairs are the only
    #: supported combinations.
    _REG_API_FOR = {"package": "objects", "module": "methods"}

    def layout_for(self, opts: argparse.Namespace):
        """`(layout, reg_api)` for this run, after the combination check.

        Exactly two combinations are supported: `package+objects` and the
        legacy `module+methods`. `module+objects` is refused: it would need the
        runtime beside the module under a top-level name, the collision the
        package layout removes. `package+methods` is refused: the package's
        bodies call register objects, and its flat accessors are gone.
        `--no-core-copy` under `package` is refused: the runtime is part of
        the package, and an import that cannot work should not be produced.
        """
        from ..driver import CompileError
        layout = getattr(opts, "py_layout", None) or self.default_py_layout
        reg_api = getattr(opts, "py_reg_api", None) or self._REG_API_FOR[layout]
        if layout == "module" and reg_api == "objects":
            raise CompileError(
                "op-model-py: --py-reg-api objects needs --py-layout package; "
                "the module layout has flat register methods only")
        if layout == "package":
            if reg_api == "methods":
                raise CompileError(
                    "op-model-py: --py-reg-api methods needs --py-layout "
                    "module; the package layout has register objects only")
            if not getattr(opts, "progseq_core_copy", True):
                raise CompileError(
                    "op-model-py: --no-core-copy cannot be used with "
                    "--py-layout package: the runtime (`_rt`) is part of the "
                    "generated package. Use --py-layout module to keep the "
                    "runtime outside")
        return layout, reg_api

    def abi_settings(self, opts: argparse.Namespace) -> Dict[str, str]:
        """The three options that change what a caller imports and calls."""
        layout, reg_api = self.layout_for(opts)
        return {"py_layout": layout, "py_reg_api": reg_api,
                "py_await": self._await_style(opts)}

    # -- runtime source ------------------------------------------------------

    core_lang = "py"

    def core_file_names(self, model, opts) -> List[str]:
        """`<pkg>/_rt/*` in the package layout (`RT_FILES`). In the module
        layout, `pssc_rt.py`, plus the async half when that is the form.

        Content-dependent, as the C++ backend's channel header is: the runtime
        is REQUIRED only by a model with channels, and copying it beside a model
        that imports nothing would leave a reader wondering what is missing. It
        is copied anyway for its `MemoryBus`, which is what a bring-up drives --
        so the honest rule is "always, and the import is what varies".

        `pssc_rt.py` in BOTH forms, not only the sync one: `check_import_api`
        and the sparse memory `AsyncMemoryBus` wraps live there, and the async
        runtime imports them.
        """
        if self.layout_for(opts)[0] == "package":
            pkg = self.backend_for(opts).module_name(model)
            return [f"{pkg}/_rt/{f}" for f in self.RT_FILES]
        if self._await_style(opts) == "async":
            return ["pssc_rt.py", "pssc_rt_async.py"]
        return ["pssc_rt.py"]

    #: The runtime package's files (`share/py/_rt/`), copied whole into every
    #: generated package as `<pkg>/_rt/`. `aio.py` in the sync form too: the
    #: runtime's `__init__` imports it, and one runtime for both forms means a
    #: package never differs from another by which half it carries.
    RT_FILES = ("__init__.py", "_bus.py", "_chan.py", "aio.py", "errors.py",
                "fmt.py", "ints.py", "regs.py", "strs.py", "values.py")

    def core_source(self, dest: str, opts) -> str:
        """`<pkg>/_rt/x.py` comes from `share/py/_rt/x.py`."""
        parts = dest.split("/")
        return "/".join(parts[1:]) if len(parts) > 1 else dest

    # -- entry point ---------------------------------------------------------

    #: The backend class that assembles the module. Resolved late so importing
    #: this module does not drag the whole lowering in.
    backend_cls = None

    @classmethod
    def backend_class(cls):
        from .py.backend import PyOpModelBackend
        return cls.backend_cls or PyOpModelBackend

    def body_emitter_class(self):
        return self.backend_class().body_emitter_cls

    def backend_for(self, opts: argparse.Namespace):
        """The backend instance this run generates through."""
        layout, reg_api = self.layout_for(opts)
        backend = self.backend_class()(getattr(opts, "py_module", None) or "",
                                       await_style=self._await_style(opts),
                                       layout=layout, reg_api=reg_api)
        backend.line_directives = getattr(opts, "line_directives", False)
        return backend

    def sections(self, model, opts: argparse.Namespace) -> Dict[str, str]:
        return self.backend_for(opts).sections(model)

    def emit(self, model, opts: argparse.Namespace) -> List[Path]:
        # The generated module FIRST, then the runtime. Python resolves imports
        # at run time, so unlike the SV package this is not a compilation order
        # -- it is a reading order, and the generated file is what a reader
        # opens.
        be = self.backend_for(opts)
        written = be.generate(model) + self.install_core(model, opts)
        if be.layout == "package":
            remove_stale(Path(be.output_dir(model)), written)
        return written

    def enum_item_symbol(self, enum_dtype, item, opts):
        """`E.ITEM`: an attribute of the enum's namespace class."""
        from .py.naming import enum_item
        return enum_item(enum_dtype, item)
