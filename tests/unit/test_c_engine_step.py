"""Driving every call on the C engine as on the Python engine
(c-engine-catchup-plan A8, be-bc host-abi.md "Completion"): a call is its
own completion object, whose callbacks run once, at its end, before the
run that ends it returns (at once if it is over)."""
import pytest

from .test_c_engine_catalog import _build, _engines
from .test_c_engine_listeners import MODEL

pytest.importorskip("zuspec.rt.eng.host")


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    d = tmp_path_factory.mktemp("step")
    (d / "m.pss").write_text(MODEL)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer",
                      "--export-action", "pss_top::bad"], d / "m.zbc")


def _completion(new, run, action):
    """What the completion object says along one call of ``action``:
    ``new(action)`` gives the call, ``run(call)`` drives it to its end."""
    k = new(action)
    seen = []
    before = (k.status if hasattr(k, "vm") else k.end_status())
    k.on_done(lambda c, r: seen.append(("cb", c is k, r.status,
                                        (r.error or {}).get("message"))))
    run(k, seen)
    after = (k.status if hasattr(k, "vm") else k.end_status())
    k.on_done(lambda c, r: seen.append(("late", r.status)))   # at once
    return before, after, seen


def _py(py, action):
    root = py.new_obj("pss_top", 0)
    hs = {}

    def new(a):
        h = py.call_obj(py.new_obj(a, root), "")
        hs[id(py.calls[h])] = h
        return py.calls[h]

    def run(k, seen):
        h = hs[id(k)]
        while (st := py.run(h)) == 1:
            seen.append(("ran", st))
            while (rid := py.take(h)) >= 0:
                py.complete(h, rid, 0)
        seen.append(("ran", st))
    return _completion(new, run, action)


def _c(c, action):
    from zuspec.rt.eng.host import REQS
    root = c.new_obj("pss_top")

    def run(k, seen):
        while (r := k.run()).status == REQS:
            seen.append(("ran", 1))
            while (q := k.take()) is not None:
                k.complete(q.req_id, 0)
        seen.append(("ran", -1 if r.status else 0))
    return _completion(lambda a: c.call_obj(c.new_obj(a, root), ""), run, action)


@pytest.mark.parametrize("action", ["pss_top::xfer", "pss_top::bad"])
def test_the_completion_object_is_as_pyvm(model, action):
    py, c = _engines(model)
    want = _py(py, action)
    assert _c(c, action) == want
    before, after, seen = want
    assert before is None and after in (0, -1)
    # the callback ran once, before the run that ended the call returned
    assert seen[-3][0] == "cb" and seen[-2][0] == "ran" and seen[-1][0] == "late"
    assert [s[0] for s in seen].count("cb") == 1


# A8a2: the host's clock and pending. PSS has no time statement, so T's two
# timers (10, then 5 ticks) are hand-built IR (ScWait), as test_sim_tb.py's.
TIMED = """\
package p_pkg {
    import target function void wr(bit[32] a);
}
component pss_top {
    action T { exec body { } }
    action U { exec body { p_pkg::wr(7); } }
}
"""


@pytest.fixture(scope="module")
def timed(tmp_path_factory):
    from pssc import driver
    from zuspec.be.bc.lower import lower_module
    from zuspec.ir.core import expr as E
    from zuspec.ir.core import scenario as SC
    from zuspec.ir.core.xf.pss_lower import PSSToScenarioPass
    d = tmp_path_factory.mktemp("timed")
    (d / "t.pss").write_text(TIMED)
    module = PSSToScenarioPass(root="pss_top").lower(driver.translate([str(d / "t.pss")]))
    for n in (10, 5):
        module.coroutines["T"].body.append(SC.ScWait(time=E.ExprConstant(value=n)))
    img = d / "t.zbc"
    img.write_bytes(lower_module(module, debug=True, profile="debug").to_bytes())
    return img


def _pend(p):
    return (p.ready, p.reqs, p.next_time, p.flags)


def _clock_script(pend, set_time, new, run, take, complete):
    """What pending says along two actions side by side: T waits on two
    timers, U issues one request meanwhile."""
    seen = [("p0", pend())]
    t, u = new("pss_top::T"), new("pss_top::U")
    seen.append(("new", pend()))
    seen.append(("run T", run(t), pend()))
    seen.append(("run U", run(u), pend()))
    for now in (5, 10):
        set_time(now)
        seen.append((now, pend()))
    try:
        set_time(3)
    except Exception as e:
        seen.append(("back", type(e).__name__, str(e)))
    seen.append(("run T", run(t), pend()))
    set_time(15)
    seen.append((15, pend()))
    seen.append(("run T", run(t), pend()))
    seen.append(("run U", run(u), pend()))
    rid = take(u)
    seen.append(("take", pend()))
    complete(u, rid)
    seen.append(("complete", pend()))
    seen.append(("run U", run(u), pend()))
    return seen


def test_the_clock_and_pending_are_as_pyvm(timed):
    py, c = _engines(timed)
    t = py._table()
    proot = py.new_obj("pss_top", 0)
    want = _clock_script(
        lambda: _pend(t.pending()), t.set_time,
        lambda a: py.call_obj(py.new_obj(a, proot), ""),
        py.run, py.take, lambda h, rid: py.complete(h, rid, 0))
    croot = c.new_obj("pss_top")
    got = _clock_script(
        lambda: _pend(c.pending()), c.set_time,
        lambda a: c.call_obj(c.new_obj(a, croot), ""),
        lambda k: (lambda r: -1 if r.status not in (0, 1, 3) else r.status)(k.run()),
        lambda k: k.take().req_id, lambda k, rid: k.complete(rid, 0))
    assert got == want, "\n".join(f"{g}\n{w}\n" for g, w in zip(got, want))
    assert ("run T", 3, (1, 0, 10, 5)) in want            # WAIT TIME, due at 10; U can run
    assert ("run U", 1, (1, 1, 10, 7)) in want            # beside T
    assert ("run T", 3, (0, 1, 15, 6)) in want            # the clock reached 10
    assert ("run T", 0, (0, 1, None, 2)) in want          # and 15; U's request is out
    assert ("back", "HostStateError", "set_time(3) is before 10") in want
    assert ("take", (0, 1, None, 2)) in want              # issued, not completed
    assert want[-1] == ("run U", 0, (0, 0, None, 0))


# A8a3: step runs every call that can run; a linked handler answers at once,
# or DEFERs and the host completes later. T: two timers; U, U2: one request.
def _step_script(step, pend, set_time, link, new, take, complete, ended, defer):
    later = []

    def handler(q):
        later.append(q)
        return defer if len(later) == 1 else 0
    link("*", handler)
    set_time(0)
    t, u, u2 = new("pss_top::T"), new("pss_top::U"), new("pss_top::U")
    # side by side: T waits on its timer, U is deferred, U2 served at once
    seen = [("step", step(), pend(), ended(t), ended(u), ended(u2), len(later),
             take(u))]
    seen.append(("idle", step(), pend()))
    set_time(10)
    seen.append((10, step(1), pend(), ended(t)))
    complete(u, later[0].req_id)
    seen.append(("U", step(1), pend(), ended(u)))
    set_time(15)
    seen.append((15, step(1), pend(), ended(t)))
    return seen


def test_step_runs_every_call_and_linked_handlers_answer_as_pyvm(timed):
    from zuspec.be.bc.interp.host import DEFER as PY_DEFER
    from zuspec.rt.eng.host import DEFER as C_DEFER
    py, c = _engines(timed)
    t = py._table()
    proot = py.new_obj("pss_top", 0)
    pnew = lambda a: py.calls[py.call_obj(py.new_obj(a, proot), "")]
    pend = lambda: _pend(t.pending())
    want = _step_script(
        t.step, pend, t.set_time, t.link, pnew,
        lambda k: k.take(), lambda k, rid: k.complete(rid, 0),
        lambda k: k.status if k.over else None, PY_DEFER)
    croot = c.new_obj("pss_top")
    cnew = lambda a: c.call_obj(c.new_obj(a, croot), "")
    cpend = lambda: _pend(c.pending())
    got = _step_script(
        c.step, cpend, c.set_time, c.link, cnew,
        lambda k: k.take(), lambda k, rid: k.complete(rid, 0),
        lambda k: k.end_status(), C_DEFER)
    assert got == want, "\n".join(f"{g}\n{w}\n" for g, w in zip(got, want))
    # T is over only once the clock reached 15, whatever U and U2 do
    # (U's deferred request is out until it is completed)
    assert want[0][2:] == ((0, 1, 10, 6), None, None, 0, 2, None)
    assert want[2] == (10, 1, (0, 1, 15, 6), None)
    assert want[3][-1] == 0 and want[4][-1] == 0
