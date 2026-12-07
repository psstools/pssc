"""Tests on the native (C) engine, zuspec-rt-eng's ``pssvm`` (P4.3d2).

``Session(engine="c")`` (or ``PSSC_ENGINE=c``) runs a test function on the C
engine instead of be-bc's Python VM, served by the same Python memory and
import mocks (``zuspec.rt.eng.host.run_sync``). The engine library is built
once per engine source and cached; libdv_solve is linked only for an image
that solves.

What the C engine cannot do yet is refused, not run on the Python VM, so a
test that passes on ``c`` ran there: heap values (run-time lists, string
import results), activities with stream pools, resource pools over 64 or a
node in no known instance (:func:`_plain_activity`), and the operations
rt-eng lists as gaps (``ENGINE_C_GAPS``). A trace (``--trace``) is written
from the events the C engine raises (``ENGINE_C_EVENTS``).

The C engine does as pyvm does (c-engine parity, 2026-12): messages
(``print_message``), interrupts from Python doubles (``Ctx.raise_irq``),
``select`` skipping a branch that cannot run, parallel lock lookahead,
action inference of state writers and buffer producers (chains included,
none inside ``atomic``), address claims carried in buffers and state
objects, and unsat errors in pyvm's words (:func:`_act_unsat`).
"""

import hashlib
import os
from typing import Optional, Tuple

ENGINES = ("py", "c", "gen-py", "gen-sv")

def _c_events() -> int:
    from zuspec.be.bc.trace import events as ev
    return (ev.EV_STMT | ev.EV_CALL | ev.EV_ACCESS | ev.EV_IMPORT
            | ev.EV_MESSAGE | ev.EV_CHAN | ev.EV_BRANCH | ev.EV_NOTIFY
            | ev.EV_SOLVE | ev.EV_ACTION)


#: the debug events the C engine raises (rt-eng zbc_events.c); a session's
#: others (check, host events) are not in a C run's trace
ENGINE_C_EVENTS = _c_events()

#: ``zbrt_load``'s options for a test run: no per-frame step budget, as on
#: the Python VM, which counts none -- the engine's default (10M steps, ~20 ms)
#: stopped a test there that passes here. Runaway polls are the sanitizers'.
#: Verbosity MEDIUM (2), be-bc's VM default; the engine's is 0 (NONE).
ENGINE_OPTS = "step_limit=0,verbosity=2"

#: ops the C engine refuses (rt-eng tests/test_ops_match_model.py
#: ``NATIVE_OP_GAPS``; P4.10)
ENGINE_C_GAPS: Tuple[str, ...] = ()


class NativeUnsupported(RuntimeError):
    """The model or run needs something the C engine does not do yet."""


def engine_name(engine: Optional[str]) -> str:
    """``engine``, else ``PSSC_ENGINE``, else ``py``; checked."""
    name = engine or os.environ.get("PSSC_ENGINE") or "py"
    if name not in ENGINES:
        raise ValueError(f"unknown engine {name!r}: one of {', '.join(ENGINES)}")
    return name


def _ops(model):
    for coro in model.coros:
        for ins in coro.code:
            yield ins.op


def needs_solver(model) -> bool:
    """Whether ``model`` has a SOLVE or a cone solve (SOLVE_NODE), so the
    engine must link libdv_solve."""
    from zuspec.be.bc.model import Op
    return any(op in (Op.SOLVE, Op.SOLVE_NODE) for op in _ops(model))


def explain_unsat(model, exc) -> None:
    """When engine error ``exc`` is an unsat solve the engine names (its
    ``"solve"`` index and ``"pins"``, F3.8c), name the conflicting
    constraints' source lines as the Python VM does: the message gains
    "; conflicting constraints: f:l, ..." and ``exc.core`` their ``Loc``s."""
    err = getattr(exc, "error", None)
    if not isinstance(err, dict):
        return
    pins = {v: val for v, val in err.get("pins", [])}
    try:
        if err.get("solve") is not None:
            from zuspec.be.bc.interp.extern import _unsat

            u = _unsat(model.problems[err["solve"]], pins)
        elif err.get("act") is not None:
            msg, core = _act_unsat(model, err, pins)
            exc.args = (msg,) + exc.args[1:]
            err["message"] = msg
            exc.core = core
            if core:
                err["core"] = [f"{c.file}:{c.line}" for c in core]
            return
        else:
            return
    except Exception:       # noqa: BLE001 - the engine's error stands
        return
    exc.core = u.core
    if u.core:
        detail = str(u).split("; ", 1)[1]
        exc.args = (f"{exc.args[0] if exc.args else ''}; {detail}",) + exc.args[1:]
        err["message"] = exc.args[0]
        err["core"] = [f"{c.file}:{c.line}" for c in u.core]


def _act_unsat(model, err, pins):
    """be-bc ``Activation``'s text for the C engine's unsat activation
    (G3): a static refusal of the entry (``refuse_problems``), a parallel
    branch that cannot lock (``"par"``, as ``_footprints``) or an unsat
    cone (``_unsat``'s first part; the node is the cone's first, a guess at
    the one pyvm solves it at)."""
    from zuspec.be.bc.interp.activation import Activation, _domain_value

    t = model.activations[err["act"]]
    if err.get("par") is not None:
        n = t.nodes[err["node"]]
        pools = ", ".join(sorted("%s@%d" % (t.pools[p].name, t.pools[p].inst)
                                 for p in t.par[err["par"]].shared))
        return ("branch %d of a parallel cannot lock: %r (%s) has no "
                "instance of %s left that the other branches do not lock "
                "(LRM 11.3.4: concurrent claims are not serialized)"
                % (err["branch"], n.path or "<root>", n.type_qname, pools)), []
    if err.get("infer") is not None:
        return _infer_unsat(t, err["infer"]), []
    probs = getattr(t.tree, "flow_problems", None)
    if probs:
        from zuspec.ir.core.xf.validate import UnsupportedConstructError
        return str(UnsupportedConstructError(probs[0].message, loc=probs[0].loc)), []
    ci = err["cone"]
    cone = t.cones[ci]
    co = t.cone_of
    n = t.nodes[min(x for x, c in (co.items() if hasattr(co, "items") else enumerate(co))
                    if c == ci)]
    cons = "; ".join(t.con_text(cone, i) for i in err.get("enabled", [])) or "(none)"
    fixed = ", ".join(
        "%s=%s" % (cone.vars[i].name,
                   "list" if cone.vars[i].array else _domain_value(val, cone.vars[i]))
        for i, val in pins.items()) or "(none)"
    msg = ("no values for traversal %r (%s) satisfy the constraints in force: "
           "%s; with %s" % (n.path or "<root>", n.type_qname, cons, fixed))

    class _Act:     # what Activation._conflict reads of its activation
        _owner, _con_own, _conflict = Activation._owner, Activation._con_own, Activation._conflict

    a = _Act()
    a.t = t
    text, core = a._conflict(cone, err.get("enabled", []),
                             [(i, cone.vars[i], val) for i, val in pins.items()])
    return (msg + "; " + text if text else msg), core


def _infer_unsat(t, inf):
    """pyvm ``Activation.solve``'s text for a buffer input that no completed
    object fits and no inferred action can feed (3.1c-3): the engine's
    ``"infer"`` names the consumer ``node`` and the objects it ``tried``.
    The arrangement's own reason (pyvm ``ShapeInfer.why``, "none can, at
    any depth: ...") is not carried; its candidates are."""
    n = t.nodes[inf["node"]]
    picks = list(t.tree.nodes[inf["node"]].picks)
    pk = next((q for q in picks if q.infer_nodes), picks[0])
    pools = ", ".join(sorted({"%s@%d" % (t.pools[p].name, t.pools[p].inst)
                              for _, p in pk.pools}))
    if pk.infer_nodes:
        nids = pk.infer_nodes[0][1]
        names = ", ".join("%s (%s)" % (t.nodes[p].path, t.nodes[p].type_qname)
                          for p in nids) or "none"
        why = ("no arrangement of the actions that may be inferred for it "
               "makes one (candidates: %s)" % names)
    else:
        why = "no action can be inferred to produce one"
    return ("no object output to %s so far satisfies buffer input %r of "
            "traversal %r (%s) (%d tried), and %s" % (
                pools, pk.ref, n.path or "<root>", n.type_qname, inf["tried"], why))


def _cone_unsat(model, err, pins):
    """:func:`explain_unsat` for an activation cone: the engine's
    ``"act"`` (coroutine), ``"cone"`` and ``"enabled"`` constraints, as
    be-bc ``Activation._unsat`` diagnoses it."""
    from zuspec.be.bc.interp.activation import _domain_value
    from zuspec.be.bc.interp.solve_cache import SolveUnsatError
    from zuspec.be.bc.interp.unsat_core import describe, unsat_core

    t = model.activations[err["act"]]
    cone = t.cones[err["cone"]]
    core = unsat_core(t._problem(cone, tuple(err.get("enabled", []))),
                      {i: _domain_value(val, cone.vars[i]) for i, val in pins.items()})
    u = SolveUnsatError("no values satisfy the constraints in force"
                        + ("; " + describe(core) if core else ""))
    u.core = [c.loc for c in core]
    return u


def explain_solve(model, det: dict) -> None:
    """Complete the C engine's ``solve`` event ``det`` (F3.10b) as be-bc
    ``Activation.explain`` has it: the engine's ``act``, ``cone``,
    ``enabled`` and ``witness`` give way to ``softs`` and ``dropped`` (the
    softs in force the cone's values break, by source line)."""
    from zuspec.be.bc.interp.activation import _domain_value
    from zuspec.be.bc.interp.unsat_core import dropped_softs, soft_detail
    from zuspec.ir.core import constraint as C

    if "solve" in det:
        _explain_solve_op(model, det)
        return
    act, ci = det.pop("act", None), det.pop("cone", None)
    enabled, wit = det.pop("enabled", []), det.pop("witness", None)
    det["dropped"] = []
    try:
        t = model.activations[act]
        cone = t.cones[ci]
        softs = [i for i in enabled
                 if isinstance(cone.constraints[i].constraint, C.ConstraintSoft)]
        det["softs"] = len(softs)
        if softs and wit is not None:
            vals = {i: _domain_value(w, v) for i, (w, v) in enumerate(zip(wit, cone.vars))}
            src = t._problem(cone, tuple(softs))
            gone = {id(c) for c in dropped_softs(src, vals)}
            det["dropped"] = [soft_detail(c, t.con_text(cone, i))
                              for i, c in zip(softs, src.constraints) if id(c) in gone]
    except Exception:       # noqa: BLE001 - the engine's detail stands
        pass


def _explain_solve_op(model, det: dict) -> None:
    """:func:`explain_solve` for a SOLVE op (be-bc ops_orch
    ``_solve_event``): the engine's ``solve`` (problem) and ``solved``
    ([var id, value] pairs) give the values by name, ``softs`` and
    ``dropped``."""
    from zuspec.be.bc.interp.activation import describe
    from zuspec.be.bc.interp.extern import _domain_value
    from zuspec.be.bc.interp.unsat_core import dropped_softs, soft_detail
    from zuspec.ir.core import constraint as C

    pid, solved = det.pop("solve"), det.pop("solved", [])
    try:
        problem = model.problems[pid]
        src = problem.source
        names = problem.var_names
        if src is None:
            det["values"] = {names[i]: v for i, v in solved}
            return
        vals = {i: _domain_value(v, src.vars[i]) for i, v in solved}
        det["values"] = {names[i]: v for i, v in vals.items()}
        softs = [c for c in src.constraints if isinstance(c, C.ConstraintSoft)]
        det["softs"] = len(softs)
        if softs:
            by_slot = {v.slot: v.name for v in src.vars if v.slot is not None}
            vn = [by_slot.get(i, "$%d" % i) for i in range(max(by_slot, default=-1) + 1)]
            det["dropped"] = [soft_detail(c, describe(c, vn))
                              for c in dropped_softs(src, vals)]
    except Exception:       # noqa: BLE001 - the engine's detail stands
        pass


def check_model(model) -> None:
    """Raise :class:`NativeUnsupported` naming the first op C refuses."""
    from zuspec.be.bc.model import Op
    gaps = {Op[n] for n in ENGINE_C_GAPS}
    for coro in model.coros:
        for ins in coro.code:
            if ins.op in gaps:
                raise NativeUnsupported(
                    f"the C engine does not run {ins.op.name} yet (in "
                    f"{coro.name}): run this test on engine 'py'")
    for p in getattr(model, "problems", None) or ():
        if getattr(p, "rand_arrays", None):
            raise NativeUnsupported(
                "the C engine has no heap ops yet, so it cannot solve a random "
                "list's elements: run this test on engine 'py'")
        if getattr(p, "input_arrays", None):
            raise NativeUnsupported(
                "the C engine has no heap ops yet, so it cannot read a list in "
                "a constraint: run this test on engine 'py'")
    for name, sig in (getattr(model, "imports", None) or {}).items():
        if any(len(t) > 2 and t[2] == "string"
               for t in [sig.get("ret_type") or ()] + list(sig.get("ret_types") or ())):
            raise NativeUnsupported(
                f"the C engine has no heap for import {name!r}'s string result "
                f"yet: run this test on engine 'py'")
    # rt-eng refuses the whole image (zbc_engine.c act_solve_supported) if any
    # activation's cones need what its SOLVE_NODE does not do yet.
    for coro, table in (getattr(model, "activations", None) or {}).items():
        if table.cones and not _cone_solvable(table):
            raise NativeUnsupported(
                f"the C engine does not run SOLVE_NODE with stream pools or resource "
                f"pools over 64 yet (in "
                f"{model.coros[coro].name}): run this test on engine 'py'")


def _cone_solvable(table) -> bool:
    """Whether rt-eng's SOLVE_NODE takes activation ``table``'s cones: no
    pools but state, buffer and resource ones (state pools since P4.10d3,
    buffer picks since P4.10d4, resource claims since P4.10e1, of pools of at
    most 64 instances; parallel footprints, ``table.par``, since P4.10e2;
    loop indices since P4.10f3) (rt-eng ``act_solve_supported``)."""
    return not any(p.kind not in ("state", "buffer", "resource")
                   or (p.kind == "resource" and (p.size is None or p.size > 64))
                   for p in table.pools)


def _cache_dir() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(
        os.path.expanduser("~"), ".cache")
    return os.path.join(base, "pssc", "rt-eng")


def engine_lib(solver: bool = False) -> str:
    """The C engine's shared library, built on first use and cached by a hash
    of its sources (and, with ``solver``, the libdv_solve it links)."""
    from zuspec.rt import core as rtcore
    from zuspec.rt import eng
    from zuspec.rt.eng import build

    srcs = []
    for share in (rtcore.SHARE_DIR, eng.SHARE_DIR):
        for root, _, files in os.walk(share):
            srcs += [os.path.join(root, f) for f in files
                     if f.endswith((".c", ".h"))]
    h = hashlib.sha1()
    for p in sorted(srcs):
        with open(p, "rb") as f:
            h.update(p.encode() + b"\0" + f.read())
    link = None
    if solver:
        import dv_solve
        libdir = dv_solve.get_libdirs()[0]
        link = ["-L", libdir, "-ldv_solve", "-Wl,-rpath," + libdir]
        h.update(libdir.encode())
    out = os.path.join(_cache_dir(), h.hexdigest()[:16],
                       "libzbrt-solve.so" if solver else "libzbrt.so")
    if not os.path.exists(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = f"{out}.{os.getpid()}.tmp"
        build.build_shared_lib(tmp, extra_link_args=link)
        os.replace(tmp, out)      # another process may build it at once
    return out


def print_message(severity: int, level: int, text: str) -> None:
    """Print message() and print() text as be-bc's VM does (in order, as
    formatted); error() and fatal() stop the run, which raises."""
    from zuspec.rt.eng.host import MSG_INFO
    if severity == MSG_INFO:
        print(text, flush=True)


def run_test(model, symbol: str, seed: int, memory=None,
             imports=None, events=None, watch: int = 0,
             keep=None, setup=(), teardown=(),
             bindings=None, irq: Optional[str] = None,
             live=None, seed_mode: str = "keyed") -> Tuple[int, ...]:
    """Run test function or action ``symbol`` of the root on a fresh C
    engine (an action on a zeroed object of its fields), between
    root functions ``setup`` and ``teardown`` (symbols; tear-down runs also
    when the test fails) on one component tree; returns
    the ledger's ``(n_pass, n_fail, n_skip)``. A failing mock or engine
    error is raised (``zuspec.rt.eng.host.NativeError`` for the engine).
    With ``watch``, the engine writes the events it selects as a binary
    trace, passed on to the be-bc sink ``events`` when the run ends (also
    when it fails): the kinds the C engine raises (``ENGINE_C_EVENTS``).
    ``keep(obj)`` is given the component object as the run left it (also
    when it fails). ``bindings`` (``{"<comp type>::<fn>": callable}``) run
    host callables in place of those functions, on the raw argument values,
    as be-bc's ``VM.bind`` does (``Engine.bind``); a function never called
    through a CALL is a KeyError. ``irq``: the function entry an interrupt
    (``Engine.notify(N_IRQ, ...)``) starts (``Engine.set_irq``). ``live(eng)``
    is given the running ``Engine`` first and None when the run ends, so a
    host callback can notify it. ``seed_mode="keyed"`` (default): children's seeds by
    what they traverse, not their position (be-bc ``RunOpts.seed_mode``);
    ``"stream"``: by position."""
    from zuspec.be.bc.interp import Obj
    from zuspec.be.bc.interp.extern import Memory, RecordingImportProvider
    from zuspec.rt.eng.host import Engine, run_sync

    from .bc_session import ledger

    check_model(model)
    nobj = _action_obj(model, symbol)
    lib = engine_lib(needs_solver(model))
    data = bytearray()
    imports = imports or RecordingImportProvider()
    opts = ENGINE_OPTS + ",seed_mode=" + seed_mode
    with Engine(lib, model.to_bytes(), opts=opts) as eng:
        eng.on_message(print_message)
        if watch and events is not None:
            eng.trace(data.extend, watch & ENGINE_C_EVENTS)
        names = model.components.names
        memory = memory if memory is not None else Memory()
        bound = _bind(eng, model, bindings)
        if irq is not None:
            eng.set_irq(irq)
        if live is not None:
            live(eng)

        def call(sym, obj_slots=0):
            try:
                run_sync(eng.call(sym, (), seed=seed, obj_slots=obj_slots),
                         memory, imports, bound=bound)
            except Exception as e:
                explain_unsat(model, e)
                raise
        try:
            for sym in setup:
                call(sym)
            try:
                call(symbol, nobj)
                # exec run_end after the root action, before tear-down (the
                # traversal ran run_start; pyvm runs both around the action)
                call("$run_end")
            except BaseException:
                for sym in teardown:
                    try:
                        call(sym)
                    except Exception:
                        pass
                raise
            for sym in teardown:
                call(sym)
        finally:
            if live is not None:
                live(None)
            slots = eng.comp_slots()
            obj = Obj(field_names=names, values=slots[:len(names)])
            if keep is not None:
                keep(obj)
            if data:
                _emit(bytes(data), events, model, imports)
    return ledger(model, obj)


def _action_obj(model, symbol: str) -> int:
    """The number of slots of action entry ``symbol``'s object (0: a
    function, or an action with none); an activity the C engine cannot run
    yet (see :func:`_plain_activity`) is refused."""
    e = model.entries.get(symbol)
    if e is None or e.kind != "action":
        return 0
    table = (getattr(model, "activations", None) or {}).get(e.coro)
    if table is None:
        return len((getattr(model, "obj_layouts", None) or {}).get(e.coro) or ())
    if not _plain_activity(table):
        raise NativeUnsupported(
            f"the C engine does not run activities with stream pools, resource "
            f"pools over 64 or nodes in no known instance yet ({symbol}): "
            f"run this test on engine 'py'")
    # One object for the whole activation, as be-bc's VM.root_frame makes it.
    return len(table.names)


def _plain_activity(table) -> bool:
    """Whether the C engine runs activation ``table`` (P4.10c1, P4.10d1-4): no
    pools but state ones (their initial objects, inputs and outputs, P4.10d3)
    and buffer ones (outputs and the picks of inputs no bind connects,
    P4.10d4), resource claims without parallel footprints (P4.10e1), every node in one known
    instance (``comp_rel``, P4.10c4) or in the one its cone's solve chooses
    (``comp_slot``, P4.10d2), and solve
    cones rt-eng ``act_solve_supported`` takes. The Python VM's activation then does nothing the
    C engine does not."""
    if not _cone_solvable(table):
        return False
    return all(n.comp_rel is not None or n.comp_slot is not None
               for n in table.nodes)


def _bind(eng, model, bindings) -> dict:
    """Bind ``bindings``' functions on ``eng``; ``{coro: callable}``."""
    if not bindings:
        return {}
    from zuspec.be.bc.model import Op
    coros = model.coros
    called = {ins.args[0] for c in coros for ins in c.code if ins.op == Op.CALL}
    bound = {}
    for qname, fn in bindings.items():
        idx = [i for i in called if getattr(coros[i], "fn_qname", "") == qname]
        if not idx:
            raise KeyError(f"{qname} is never called through a CALL "
                           f"(bindings need a debug lowering)")
        for i in idx:
            eng.bind(i)
            bound[i] = fn
    return bound


class Debugged:
    """A debug stub on a run of root functions on a fresh C engine
    (:func:`debug_stub`); ``checks`` is the ledger once the run has ended."""

    def __init__(self, stub, engine):
        self.stub, self.engine = stub, engine
        self.checks: Optional[Tuple[int, ...]] = None


def debug_stub(model, symbols, seed: int, memory=None, imports=None,
               on_end=None) -> Debugged:
    """A ``zuspec.rt.eng.debug.NativeStub`` (pyvm ``Stub``'s interface,
    P4.5c1) on a fresh C engine of ``model``, not attached. Its run calls the
    root functions ``symbols`` in order on one component tree (set-up, the
    test, tear-down), answered from ``memory`` and ``imports``; it starts on
    ``attach``. ``on_end(checks, error)`` is called when the run ends: the
    ledger (None on an error) and the exception (None on success). The engine
    is freed when the run ends."""
    from zuspec.be.bc.interp import Obj
    from zuspec.be.bc.interp.extern import Memory, RecordingImportProvider
    from zuspec.rt.eng.debug import NativeStub
    from zuspec.rt.eng.host import Engine, run_sync

    from .bc_session import ledger

    check_model(model)
    memory = memory if memory is not None else Memory()
    imports = imports or RecordingImportProvider()
    eng = Engine(engine_lib(needs_solver(model)), model.to_bytes(),
                 opts=ENGINE_OPTS)
    eng.on_message(print_message)
    names = model.components.names

    def run(on_stop):
        checks = error = None
        try:
            for sym in symbols:
                try:
                    run_sync(eng.call(sym, (), seed=seed), memory, imports,
                             on_stop=on_stop)
                    # exec run_end, if sym was the traversal (else a no-op)
                    run_sync(eng.call("$run_end", (), seed=seed), memory,
                             imports, on_stop=on_stop)
                except Exception as e:
                    explain_unsat(model, e)
                    raise
            slots = eng.comp_slots()
            checks = ledger(model, Obj(field_names=names,
                                       values=slots[:len(names)]))
            out.checks = checks
        except BaseException as e:
            error = e
            raise
        finally:
            if on_end is not None:
                on_end(checks, error)

    out = Debugged(NativeStub(eng, model, run=run, memory=memory,
                              import_provider=imports), eng)
    return out


def _emit(data: bytes, events, model=None, imports=None) -> None:
    """Pass the records of the binary trace ``data`` to the be-bc sink
    ``events`` (its ``event``), numbered by the sink as the Python VM's
    are. An import event gets the host's part, as the Python VM gives it:
    its ``name`` (``model.imports``; the image has none) and whether
    ``imports`` mocked it (``is_mocked``)."""
    from zuspec.be.bc.trace import binary

    names = {sig.get("fn_id"): n for n, sig in
             (getattr(model, "imports", None) or {}).items()}
    is_mocked = getattr(imports, "is_mocked", None)
    _, _, recs = binary.read(data)
    for d in recs:
        det = d.get("detail") or {}
        if d["kind"] == "import" and det.get("name") is None:
            det["name"] = names.get(det.get("fn_id"))
            if is_mocked is not None:
                det["mocked"] = bool(is_mocked(det.get("fn_id")))
        elif d["kind"] == "solve" and model is not None:
            explain_solve(model, det)
        # ``event`` (not ``emit``): a vm.Session's sink is its ``_Tee``
        events.event(d["kind"], coro=d.get("coro", 0),
                     src_ref=d.get("src_ref", 0), detail=det)
