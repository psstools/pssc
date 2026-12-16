"""`pssc build -o OUT`: write a root component's model image (P3.2).

The image is the debug-profile ``.zbc`` ``pssc test`` lowers in memory: every
test, set-up, tear-down, interrupt-handler and mock-hook entry keyed by stable
symbol, the line table and provenance, the API hash and ``--generation``, and
the PSS sources (``--no-sources`` leaves them out). What pssc needs beside
the bytecode to list and run the tests rides in the image's ``META`` section
(``ZbcModel.meta``), one JSON document each:

- ``pssc.catalog``: the root's tests (``pssunit.catalog/1``, as
  ``pssc test --collect-only --json`` prints it);
- ``pssc.image``: the root, its set-up / tear-down / interrupt-handler
  symbols and the ``@pssunit_pkg::allow`` table;
- ``pssc.registers``: the mock hooks and the check sites, which :func:`read`
  rebuilds (the register map itself is the image's REGMAP section);
- ``pssc.pyvm``: what pyvm needs to run the image that has no be-bc
  encoding yet (solve problems, activation and component tables, the
  per-coroutine debug tables, the register objects) and the test items,
  pickled. Interim, pyvm only, until the native engine (plan P4.3)
  specifies an encoding; :func:`read` refuses one from another be-bc ABI.
  An image file is a trusted build output: reading one unpickles it.

The exported actions (PSS ``export`` statements and ``--export-action``
patterns, :func:`mark_exports`) are flagged on their ENTRY rows
(``ZBC_ENTRY_F_EXPORTED``, with the fields they fix), and the root
candidates are the image's ROOT rows, each with its API hash and
constructor (zbc-format.md). ``--root`` may be given several times (or as a
pattern): the first candidate is the image's own root, and each other one's
image is built the same way and nested in the first's (ROOTIMG). With one
root in the sources, ``--root`` may be left out.
"""

from __future__ import annotations

import argparse
import base64
import dataclasses as dc
import json
import os
import pickle
import sys
from typing import Any, Dict, List, Optional

#: schema of ``pssc build --json`` and of the ``pssc.image`` document
SCHEMA = "pssc.image/1"
CATALOG = "pssc.catalog"
IMAGE = "pssc.image"
#: plain-text test list for the C engine over DPI (:func:`_native_doc`)
NATIVE = "pssc.native"
REGISTERS = "pssc.registers"
PYVM = "pssc.pyvm"
PYVM_SCHEMA = "pssc.pyvm/1"
#: ``ZbcModel`` side channels the image's sections already carry
#: (ENTRY, SRC, META, LAYOUT, REGMAP, IMPORT, IDENT, API, CLASS, ROOT)
_SERIALIZED = ("entries", "sources", "meta", "obj_layouts", "components",
               "registers", "import_names", "imports", "api_hash", "generation",
               "apis", "classes", "roots")
#: side channels the ``pssc.registers`` document carries
_IN_META = ("checks", "hooks")


class BuildError(Exception):
    """A build that cannot go ahead (no tests, an ambiguous root)."""


def _dump(doc: Any) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"),
                      default=_jsonable)


def _jsonable(v):
    if isinstance(v, (set, frozenset)):
        return sorted(v)
    if dc.is_dataclass(v) and not isinstance(v, type):
        return dc.asdict(v)
    raise TypeError(f"not JSON-serializable: {type(v).__name__}")


def build(coll, root=None, generation: int = 0,
          sources: bool = True, api: bool = False,
          export_actions: Optional[List[str]] = None,
          report: Optional[Dict[str, Any]] = None):
    """Lower the root candidates of ``coll`` (``testing.cmd.Collection``) to
    a debug model carrying its catalog, register map and identity; returns
    ``(model, root)``, ``root`` the image's own (first) candidate. Raises
    :class:`BuildError`, or what the lowering raised.

    ``root``: a component name, a pattern (``pssc.qnames``), or a list of
    them (``--root`` repeated); None takes the one root in the sources that
    holds tests. Each candidate's image is built alone; the first is the
    image, and the others are nested in it (its ROOT rows).

    ``api``: a root is any component (an op-model root, say) and every
    function in its tree gets an entry, for a facade that calls them by
    symbol (target ``op-model-sv-vm``); it need not hold tests.

    ``export_actions``: the ``--export-action`` names and patterns; with the
    PSS ``export`` statements they flag the exported ENTRY rows
    (:func:`mark_exports`). They select nothing out of the image: every
    action keeps its ENTRY row, which pssunit runs by. ``report``, when
    given, gets ``exports`` (the exported actions) and ``skipped``."""
    from zuspec.be.bc.model import api_hash_of

    names = _root_candidates(coll, root, api)
    models = {r: _build_root(coll, r, generation, sources, api) for r in names}
    tm = getattr(coll.ctx, "type_map", None) or {}
    exported, skipped = mark_exports(coll.ctx, models, export_actions or [])
    rows = []
    for r, m in models.items():
        m.api_hash = api_hash_of(m.entries, m.imports)
        rows.append({"type": r, "ctor": _ctor(tm.get(r)),
                     "api_hash": m.api_hash, "image": None})
        m.roots = [dict(rows[-1])]
    model = models[names[0]]
    for row, r in zip(rows[1:], names[1:]):
        row["image"] = models[r].to_bytes()
    model.roots = rows
    if report is not None:
        report.update({"exports": exported, "skipped": skipped,
                       "roots": names})
    return model, names[0]


#: library packages whose components are never root candidates
_LIBRARY_SCOPES = ("std_pkg", "pssunit_pkg", "addr_reg_pkg", "executor_pkg")


def _root_candidates(coll, root, api: bool) -> List[str]:
    """The root candidates ``root`` names (see :func:`build`), in order."""
    from pssc import qnames

    roots: List[str] = []
    for it in coll.items:
        if it.comp not in roots:
            roots.append(it.comp)
    specs = (list(root) if isinstance(root, (list, tuple))
             else [root] if root is not None else [])
    if not specs:
        if api:
            raise BuildError("--api needs --root")
        if len(roots) == 1:
            return roots
        if not roots:
            raise BuildError("no tests found")
        raise BuildError("several roots, pick one with --root: "
                         + ", ".join(roots))
    tm = getattr(coll.ctx, "type_map", None) or {}
    comps = sorted(q for q, dt in tm.items()
                   if type(dt).__name__ == "DataTypeComponent"
                   and q.split("::", 1)[0] not in _LIBRARY_SCOPES)
    out: List[str] = []
    for spec in specs:
        if qnames.is_pattern(spec):
            pool = comps if api else roots
            hits = qnames.glob(spec, pool)
            if not hits:
                raise BuildError(f"--root '{spec}' matches no "
                                 + ("component" if api else "root with tests")
                                 + "; " + ("components" if api else "roots")
                                 + ": " + (", ".join(pool) or "none"))
        elif api or spec in roots:
            hits = [spec]
        else:
            raise BuildError(f"--root {spec}: no tests under it; roots: "
                             + (", ".join(roots) or "none"))
        out += [h for h in hits if h not in out]
    return out


def _build_root(coll, root: str, generation: int, sources: bool, api: bool):
    """The debug model of root candidate ``root`` alone."""
    from pssc.testing import catalog, runner
    from pssc.testing import vm as _vm

    items = [it for it in coll.items if it.comp == root]
    functions = [it.decl for it in items if it.kind == "function"]
    if api:
        functions = ["*"] + functions
    # the exported global functions (LRM 20.4.2) are API: each an entry
    glob = exported_functions(coll.ctx)
    functions += [f for f in glob if f not in functions]
    image = runner._build_image(coll.ctx, root, functions, debug=True)
    if image.error is not None:
        raise image.error
    model = image.model
    for f in glob:
        if f in model.entries:
            model.entries[f].exported = True
    model.generation = generation
    if not sources:
        model.sources = {}
    setup, teardown = catalog.hooks(coll.ctx, root)
    # "setup" leaves the session functions out: a simulation runs them
    # once (pssvm_runner), pyvm before each test (``load``)
    session = catalog.session_hooks(coll.ctx, root)
    setup = setup[len(session):]
    model.meta = {
        CATALOG: _dump(catalog.to_json(items)),
        IMAGE: _dump({
            "schema": SCHEMA, "root": root, "session": session,
            "setup": setup, "teardown": teardown,
            "irq": catalog.function_of(coll.ctx, root, _vm.IRQ_HANDLER),
            "allows": getattr(model, "allows", {}) or {},
        }),
        REGISTERS: _dump({
            "hooks": list(getattr(model, "hooks", None) or []),
            "checks": {str(k): v for k, v in
                       (getattr(model, "checks", None) or {}).items()},
        }),
    }
    fields = {it.type_name: runner._action_fields(coll.ctx, it.type_name)
              for it in items if it.kind != "function"}
    model.meta[PYVM] = _pyvm_doc(model, items, fields)
    model.meta[NATIVE] = _native_doc(model, items, session, setup, teardown)
    return model


def exported_functions(ctx) -> List[str]:
    """The qualified names of the package-scope functions an `export target
    function f;` at package scope exports (LRM 20.4.2), in source order. A
    component function cannot be exported yet (owner ruling, 2026-11-26):
    an export written in a component body is not one of these."""
    out: List[str] = []
    for x in getattr(ctx, "exports", None) or ():
        if x.scope is None and x.function not in out:
            out.append(x.function)
    return out


def mark_exports(ctx, models: Dict[str, Any], specs: List[str]):
    """Flag the exported actions' ENTRY rows in each root candidate's model
    (``models``: root -> model; docs/design/pssvm-in-practice.md §3.0.7);
    return ``(exported, skipped)``: the exported actions' qualified names,
    in the order they were named, and the matches that cannot be exported.

    The exported actions are the PSS ``export`` statements' and those
    ``specs`` (``--export-action``) name. A spec is a pattern
    (``pssc.qnames``: ``*`` within a ``::`` segment, ``**`` across) or a
    name, resolved (exact, or a unique ``::``-aligned suffix) among the
    actions under the root candidates only, so an action of a component no
    candidate instantiates cannot make a name ambiguous. Only an action that
    can be traversed is exported: not abstract, and with an entry under at
    least one candidate; it is flagged in every candidate where it has one.
    A pattern's match that is not exportable is skipped and reported
    (``skipped``), and so is an ``export`` statement's (one source file may
    serve several roots). A pattern that matches nothing, or a name that
    resolves to no action or to an action that cannot be exported, is a
    :class:`BuildError`. An exported action fixes its ``export`` statement's
    parameters, else none."""
    from pssc import qnames

    parents = getattr(ctx, "parent_comp_names", None) or {}
    tm = getattr(ctx, "type_map", None) or {}
    names = list(parents)
    entries: Dict[str, List[Any]] = {}
    for m in models.values():
        for e in (m.entries or {}).values():
            if getattr(e, "kind", None) == "action" and e.qname:
                entries.setdefault(e.qname, []).append(e)
    under = [q for q in names if q in entries]
    fixed_of = dict(getattr(ctx, "export_params", None) or {})
    where = ", ".join(models)
    where = f"root{'s' if len(models) > 1 else ''} {where}"

    def why_not(q: str) -> Optional[str]:
        if getattr(tm.get(q), "is_abstract", False):
            return "abstract"
        if q not in entries:
            return f"not under {where}"
        return None

    exported: List[str] = []
    skipped: List[Dict[str, Any]] = []

    def add(q: str, fixed: List[str]) -> None:
        for e in entries[q]:
            e.exported = True
            if fixed and not e.fixed:
                e.fixed = list(fixed)
        if q not in exported:
            exported.append(q)

    for q in getattr(ctx, "export_actions", None) or []:
        reason = why_not(q)
        if reason:
            skipped.append({"name": q, "by": "export", "reason": reason})
        else:
            add(q, fixed_of.get(q, []))
    for spec in specs:
        if qnames.is_pattern(spec):
            hits = qnames.glob(spec, names)
            if not hits:
                raise BuildError(
                    f"--export-action '{spec}' matches no action; actions: "
                    + (", ".join(sorted(names)) or "none"))
            for q in hits:
                reason = why_not(q)
                if reason:
                    skipped.append({"name": q, "by": spec, "reason": reason})
                else:
                    add(q, [])
            continue
        try:
            q = qnames.lookup(spec, under, what="action")
        except qnames.NameLookupError as e:
            # a name only an action not under the roots has is that error
            # ("not under root"), not "not found"
            if e.kind != "not_found":
                raise BuildError(f"--export-action: {e}") from None
            try:
                q = qnames.lookup(spec, names, what="action")
            except qnames.NameLookupError:
                raise BuildError(f"--export-action: {e}") from None
        reason = why_not(q)
        if reason:
            raise BuildError(f"--export-action {spec}: {q} cannot be "
                             f"exported: {reason}")
        add(q, [])
    return exported, skipped


def _ctor(comp) -> Optional[Dict[str, Any]]:
    """The constructor of component type ``comp`` (the ``solve function``
    op-model targets take as one: ``initialize``, ``init`` or ``ctor``) as
    ``{"name", "params": [{"name", "type"}]}``, or None. Types are spelled as
    the op-model manifest spells them (``addr_handle_t`` is ``chandle``)."""
    from pssc.targets.manifest import _params

    fns = {f.name: f for f in (getattr(comp, "functions", None) or [])}
    for name in ("initialize", "init", "ctor"):
        if name in fns:
            return {"name": name, "params": _params(fns[name])}
    return None


def _native_doc(model, items, session, setup, teardown) -> str:
    """The test list for the C engine's DPI adapter, which reads no JSON:
    tab-separated lines ``test <comp::fn> <expected error>``, then
    ``session``/``setup``/``teardown <comp::fn>``, ``inst <path> <type>
    <base> <end> <sig>`` for each component instance in the image's order
    (the C engine's call-by-path lookup and its reload's migration by path),
    and ``fail <slot>``, the component-object slot of each pssunit
    ledger's ``n_fail`` (as :func:`pssc.testing.bc_session.ledger` finds
    them)."""
    from zuspec.be.bc.interp.generations import native_inst_lines

    lines = [f"test\t{it.qname}\t{it.expect_error or ''}" for it in items
             if it.kind == "function" and not it.meta.skip]
    for kind, fns in (("session", session), ("setup", setup), ("teardown", teardown)):
        lines += [f"{kind}\t{fn}" for fn in fns]
    comps = getattr(model, "components", None)
    if comps is not None:
        names = list(comps.names)
        lines += native_inst_lines(model)
        for path in comps.paths:
            pre = f"{path}." if path else ""
            if all(pre + f in names for f in ("n_pass", "n_fail", "n_skip")):
                lines.append(f"fail\t{names.index(pre + 'n_fail')}")
    return "\n".join(lines) + "\n"


def native_doubles(model, hosted) -> List[str]:
    """Why ``model`` cannot run on the C engine in a simulation, which has
    no Python (``pssc build --native``, plan O14): one line per Python
    double of ``hosted`` (``vm.Hosted``, the run's platform) that names a
    function or import of the image, with the double's ``file:line`` and
    the PSS function's. Empty: nothing in the image needs Python."""
    from pssc.testing import vm as _vm

    reg = _vm._MODULES.get(getattr(getattr(hosted, "module", None),
                                   "__name__", None))
    if reg is None:
        return []
    where = {}
    for c in model.coros:
        q = getattr(c, "fn_qname", "")
        if q and q not in where:
            # a function's coroutine has no src_ref of its own: its first
            # statement's
            refs = [c.src_ref] + [i.src_ref for i in c.code]
            where[q] = next((w for w in (_vm._where(model, r)
                                         for r in refs if r) if w), "?")
    imports = getattr(model, "imports", None) or {}

    def at(fn) -> str:
        code = getattr(fn, "__code__", None)
        return (f"{code.co_filename}:{code.co_firstlineno}" if code
                else repr(fn))

    out = []
    doubles = [("mock", q, [fn]) for q, fn in reg.mocks.items()]
    doubles += [("spy", q, fns) for q, fns in reg.spies.items()]
    for kind, q, fns in doubles:
        if q in where:
            for fn in fns:
                out.append(f"{at(fn)}: @pv.{kind}({q!r}) is Python; "
                           f"{q} ({where[q]}) cannot run without it")
    for name, fn in reg.implements_.items():
        hit = [k for k in imports
               if k == name or k.rpartition("::")[2] == name]
        if hit:
            out.append(f"{at(fn)}: @pv.implements({name!r}) is Python; "
                       f"import {hit[0]} has no other implementation")
    return out


def _side_channels(model) -> Dict[str, Any]:
    """The model's in-memory state: dataclass fields excluded from ``==``
    (bar :data:`_SERIALIZED`), attributes pssc set beside them, and each
    coroutine's in-memory fields."""
    names = {f.name for f in dc.fields(model)}
    out = {f.name: getattr(model, f.name) for f in dc.fields(model)
           if not f.compare and f.name not in _SERIALIZED}
    out.update({k: v for k, v in vars(model).items()
                if k not in names and k not in _IN_META})
    out["coros"] = [{f.name: getattr(c, f.name) for f in dc.fields(c)
                     if not f.compare} for c in model.coros]
    return out


def _pyvm_doc(model, items, fields) -> str:
    from zuspec.be.bc.model import ABI_ID

    state = {"model": _side_channels(model), "items": items,
             "fields": fields}
    return _dump({"schema": PYVM_SCHEMA, "abi_id": ABI_ID,
                  "pickle": base64.b64encode(
                      pickle.dumps(state, protocol=4)).decode("ascii")})


def _restore(model, doc: Dict[str, Any]) -> Dict[str, Any]:
    from zuspec.be.bc.model import ABI_ID

    if doc.get("schema") != PYVM_SCHEMA or doc.get("abi_id") != ABI_ID:
        raise BuildError(f"image built for {doc.get('schema')} / be-bc ABI "
                         f"{doc.get('abi_id')}; this pssc reads "
                         f"{PYVM_SCHEMA} / {ABI_ID}: rebuild it")
    state = pickle.loads(base64.b64decode(doc["pickle"]))
    side = dict(state["model"])
    coros = side.pop("coros")
    if len(coros) != len(model.coros):
        raise BuildError("image's pyvm tables do not match its coroutines")
    for k, v in side.items():
        setattr(model, k, v)
    for c, extra in zip(model.coros, coros):
        for k, v in extra.items():
            setattr(c, k, v)
    return state


def read(path: str):
    """``(model, meta)``: the ``ZbcModel`` of image file ``path`` and its
    ``META`` documents, parsed."""
    from zuspec.be.bc.model import ZbcModel

    with open(path, "rb") as f:
        model = ZbcModel.from_bytes(f.read())
    meta = {k: json.loads(v) for k, v in model.meta.items() if k != NATIVE}
    if PYVM in meta:
        meta[PYVM] = _restore(model, meta[PYVM])
    if REGISTERS in meta:
        model.checks, model.hooks = _checks_hooks(meta[REGISTERS])
    return model, meta


def _checks_hooks(doc: Dict[str, Any]):
    """``(checks, hooks)`` of a ``pssc.registers`` document, as
    ``bc_session.lower`` set them: a ``CheckTable`` and ``Hook`` list."""
    from pssc.testing.check_rewrite import CheckSite, CheckTable, Operand
    from pssc.testing.hooks import Hook

    checks = CheckTable()
    for k, c in (doc.get("checks") or {}).items():
        c = dict(c, operands=[Operand(**o) for o in c.get("operands") or []])
        checks[int(k)] = CheckSite(**c)
    hooks = [Hook(**dict(h, rids=frozenset(h.get("rids") or ())))
             for h in doc.get("hooks") or []]
    return checks, hooks


def load(path: str):
    """``(image, items, meta)`` of image file ``path``: a runnable
    ``runner._Image``, its test items (``TestItem``) and its ``META``
    documents. Raises :class:`BuildError` for an image pyvm cannot run."""
    from pssc.testing import bc_session, runner

    model, meta = read(path)
    if PYVM not in meta:
        raise BuildError(f"{path}: no {PYVM} document (not a pssc image?)")
    info = meta[IMAGE]
    entries = bc_session.entries(model)
    state = meta[PYVM]
    image = runner._Image(model=model, entries=entries,
                          setup=[entries[s] for s in
                                 (info.get("session") or []) + info["setup"]],
                          teardown=[entries[s] for s in info["teardown"]],
                          fields=state["fields"])
    return image, state["items"], meta


def summary(model, root: str, path: str,
            report: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    tests = json.loads(model.meta[CATALOG])["tests"]
    report = report or {}
    return {"schema": SCHEMA, "image": path, "root": root,
            "roots": list(report.get("roots") or [root]),
            "exports": list(report.get("exports") or []),
            "skipped": list(report.get("skipped") or []),
            "tests": [t["id"] for t in tests],
            "entries": sorted(model.entries),
            "api_hash": f"{model.api_hash:016x}",
            "generation": model.generation,
            "sources": sorted(model.sources)}


def cmd_build(args: argparse.Namespace) -> int:
    from pssc import diag, driver
    from pssc.testing import cmd as _cmd

    if args.image_old is not None:
        print("pssc: warning: build --image is deprecated; use -o",
              file=sys.stderr)
        args.output = args.output or args.image_old
    if args.output is None:
        print("pssc: error: build: -o OUT is required", file=sys.stderr)
        return 2
    try:
        coll = _cmd.collect(args.sources or ["."],
                            allow=getattr(args, "allow", None) or ())
        report: Dict[str, Any] = {}
        model, root = build(coll, root=args.root,
                            generation=args.generation,
                            sources=args.sources_in_image, api=args.api,
                            export_actions=args.export_actions,
                            report=report)
    except BuildError as e:
        print(f"pssc: error: {e}", file=sys.stderr)
        return 2
    except driver.CompileError as e:
        print(f"pssc: error: {e}", file=sys.stderr)
        for err in getattr(e, "errors", None) or []:
            print(diag.indent_block(str(err)), file=sys.stderr)
        return 2
    except _cmd._compile_errors() as e:
        print(f"pssc: error: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"pssc: error: cannot lower {', '.join(args.root or []) or 'the model'}: "
              f"{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if args.native:
        from pssc.testing import vm as _vm
        spec = _vm.declared_platform(args.platform)
        try:
            hosted = (_vm.load_platform(spec)
                      if spec and spec != "fake" else None)
        except _vm.PlatformLoadError as e:
            print(f"pssc: error: --native: {e}", file=sys.stderr)
            return 2
        why = native_doubles(model, hosted)
        if why:
            print(f"pssc: error: --native: {root} needs Python doubles of "
                  f"platform {spec!r}, and a simulation on the C engine has "
                  "no Python (use a PSS mock hook, or +pssvm.impl=vm):",
                  file=sys.stderr)
            for line in why:
                print(f"  {line}", file=sys.stderr)
            return 2
    out = args.output
    if os.path.dirname(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
    data = model.to_bytes()
    with open(out, "wb") as f:
        f.write(data)
    s = summary(model, root, out, report)
    if args.json:
        print(json.dumps(s, indent=2))
    else:
        more = (f" (+{len(s['roots']) - 1} more root candidate(s): "
                + ", ".join(s["roots"][1:]) + ")") if len(s["roots"]) > 1 else ""
        print(f"wrote {out}: {root}{more}, {len(s['tests'])} test(s), "
              f"{len(s['entries'])} entries, {len(s['exports'])} exported "
              f"action(s), api hash {s['api_hash']}, "
              f"generation {model.generation}, {len(data)} bytes")
        for sk in s["skipped"]:
            print(f"pssc: note: {sk['name']}: matched by {sk['by']}, not "
                  f"exportable: {sk['reason']}", file=sys.stderr)
    return 0


def add_parser(sub) -> None:
    """Register `pssc build` on the top-level subparsers *sub*."""
    b = sub.add_parser("build", help="write a model image (.zbc) a test "
                       "run or a simulation can load")
    b.add_argument("sources", nargs="*", metavar="SRC-SPEC",
                   help="PSS file, directory, glob or @filelist, as for "
                   "pssc test; default: the current directory")
    from pssc import driver
    driver.add_allow_option(b)
    b.add_argument("-o", "--output", dest="output", metavar="OUT",
                   help="the image file to write (e.g. out/model.zbc); "
                   "required")
    # The old spelling, before 0.6: hidden, and warned about.
    b.add_argument("--image", dest="image_old", metavar="OUT",
                   help=argparse.SUPPRESS)
    b.add_argument("--root", metavar="COMP", action="append", default=None,
                   help="a root candidate (suite or fixture) to build "
                   "(repeatable; a glob as for --export-action selects "
                   "several): the first is the image's root, and each other "
                   "one's image is nested in it, chosen at run time (see "
                   "pssc image ls); needed when the sources have several")
    b.add_argument("--api", action="store_true",
                   help="give every function under --root an entry, so a "
                   "generated facade (target op-model-sv-vm) can call it; "
                   "--root need not hold tests")
    b.add_argument("--export-action", dest="export_actions",
                   action="append", metavar="PATTERN", default=None,
                   help="export the actions PATTERN names, beside the PSS "
                   "export statements' (repeatable): a qualified name or a "
                   "unique ::-aligned suffix of one, or a glob (* within "
                   "one :: segment, ** across: dma_c::*, *::xfer_*, '*'). "
                   "A pattern must match something; an abstract match, or "
                   "one not under a --root, is skipped and reported; a name "
                   "is resolved among the actions under the roots. Every "
                   "action keeps its entry; the exported ones are flagged "
                   "(see pssc image ls)")
    b.add_argument("--generation", type=int, default=0, metavar="N",
                   help="the build number recorded in the image (default 0 "
                   "= unset, so the image is reproducible)")
    b.add_argument("--no-sources", dest="sources_in_image",
                   action="store_false",
                   help="leave the PSS sources out of the image")
    b.add_argument("--native", action="store_true",
                   help="the image is for the C engine in a simulation, "
                   "which has no Python: refuse it when the platform's "
                   "Python doubles (@pv.mock/spy/implements) name a "
                   "function or import in it, with their locations")
    b.add_argument("--platform", metavar="SPEC",
                   help="with --native: the Python platform whose doubles "
                   "to check (default: [tool.pssunit] platform)")
    b.add_argument("--json", action="store_true",
                   help=f"print one JSON document (schema {SCHEMA})")
    b.set_defaults(func=cmd_build)
