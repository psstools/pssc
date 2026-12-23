"""Listeners on the C engine hear what the Python engine's do
(c-engine-catchup-plan A7, be-bc host-abi.md "Listeners"): a call that
ends in ERROR is heard once, synchronously, with its id, entry, instance
and message, and the engine goes on."""
import json

import ctypes

import pytest

from .test_c_engine_catalog import _build, _engines

pytest.importorskip("zuspec.rt.eng.host")

MODEL = """\
package p_pkg {
    import target function void wr(bit[32] a);
}
import std_pkg::*;
component pss_top {
    bit[32] x;
    action xfer {
        rand bit[8] v;
        exec body { p_pkg::wr(v); }
    }
    action bad {
        exec body { error("bad thing"); }
    }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    d = tmp_path_factory.mktemp("listeners")
    (d / "m.pss").write_text(MODEL)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer",
                      "--export-action", "pss_top::bad"], d / "m.zbc")


class _Rec:
    def __init__(self):
        self.errors, self.fatals = [], []

    def on_error(self, ev):
        self.errors.append(ev)

    def on_fatal(self, ev):
        self.fatals.append(ev)


def _ev(ev, call_id):
    return (ev.sev, ev.call_id == call_id, ev.entry, ev.comp_path, ev.msg)


def _py(py, action, fail):
    """Each run of ``action``: ERROR's message and the events heard."""
    from zuspec.be.bc.interp.vm import VMError
    rec = _Rec()
    py._table().add_listener(rec)
    root = py.new_obj("pss_top", 0)
    out = []
    for _ in range(2):
        k = py.call_obj(py.new_obj(action, root), "")
        while (st := py.run(k)) == 1:
            while (rid := py.take(k)) >= 0:
                if fail:
                    py.calls[k].fail(rid, VMError("bus error"))
                else:
                    py.complete(k, rid, 0)
        msg = json.loads(py.error(k))["message"] if st != 0 else None
        out.append((st != 0, msg, [_ev(e, py.calls[k].id) for e in rec.errors]))
        rec.errors.clear()
    return out, rec.fatals


def _c(c, action, fail):
    from zuspec.rt.eng.host import DONE, REQS
    rec = _Rec()
    c.add_listener(rec)
    root = c.new_obj("pss_top")
    out = []
    for _ in range(2):
        k = c.call_obj(c.new_obj(action, root), "")
        while (r := k.run()).status == REQS:
            while (q := k.take()) is not None:
                if fail:
                    k.fail(q.req_id, RuntimeError("bus error"))
                else:
                    k.complete(q.req_id, 0)
        msg = (r.error or {}).get("message") if r.status != DONE else None
        out.append((r.status != DONE, msg, [_ev(e, k.id) for e in rec.errors]))
        rec.errors.clear()
    return out, rec.fatals


@pytest.mark.parametrize("action,fail", [("pss_top::xfer", True),
                                         ("pss_top::bad", False),
                                         ("pss_top::xfer", False)])
def test_a_listener_hears_a_calls_error_as_pyvm(model, action, fail):
    py, c = _engines(model)
    want = _py(py, action, fail)
    assert _c(c, action, fail) == want
    out, fatals = want
    assert not fatals
    if action == "pss_top::xfer" and not fail:
        assert out == [(False, None, [])] * 2          # no error, no event
    else:
        # heard once per failing call, and the next call runs again
        assert [len(evs) for _, _, evs in out] == [1, 1]
        assert all(evs[0][1] and evs[0][0] == 1 for _, _, evs in out)


# -- the fatal (A7a2) --------------------------------------------------------- #

FATAL_MODEL = """\
package p_pkg {
    import function void cfg(bit[32] a);
}
import std_pkg::*;
component pss_top {
    bit[32] x;
    exec init_down { p_pkg::cfg(1); }
    action xfer {
        exec body { x = 1; }
    }
}
"""


@pytest.fixture(scope="module")
def fatal_model(tmp_path_factory):
    d = tmp_path_factory.mktemp("fatal")
    (d / "m.pss").write_text(FATAL_MODEL)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer"], d / "m.zbc")


def _fev(ev):
    return (ev.sev, ev.call_id, ev.entry, ev.comp_path, ev.msg)


def test_a_construction_that_needs_the_host_is_a_fatal_as_pyvm(fatal_model):
    """A construction calling an import with no linked handler: the
    listener hears a fatal (no error), the root is not built, and the
    engine says why; after a handler is linked a new tree is built and
    the fatal is cleared."""
    from zuspec.rt.eng.host import NativeError
    py, c = _engines(fatal_model)
    pr, cr = _Rec(), _Rec()
    t = py._table()
    t.add_listener(pr)
    c.add_listener(cr)
    assert py.new_obj("pss_top", 0) == 0
    with pytest.raises(NativeError) as ei:
        c.new_obj("pss_top")
    want = [_fev(e) for e in pr.fatals]
    assert [_fev(e) for e in cr.fatals] == want
    assert not pr.errors and not cr.errors
    (sev, _, entry, _, msg), = want
    assert sev == 2 and entry == "$comp_init"
    assert msg.startswith("construct-yield: import cfg with no linked handler")
    assert str(ei.value) == msg == str(t.fatal_exc) == c.fatal()
    # A7b: the SV C variant's fatal() (zbrt_dpi_fatal) gives it located, as
    # pyvm's shim (HostEvent.located)
    f = c.lib.zbrt_dpi_fatal
    f.restype, f.argtypes = ctypes.c_char_p, [ctypes.c_void_p]
    assert f(c._h).decode() == pr.fatals[0].located
    assert pr.fatals[0].located.startswith("m.pss:")

    seen = []
    t.link("p_pkg", lambda q: 0)
    c.link("p_pkg", lambda q: seen.append(list(q.args)) or 0)
    assert py.new_obj("pss_top", 0) > 0 and c.new_obj("pss_top") > 0
    assert t.fatal_exc is None and c.fatal() is None and seen == [[1]]
    assert len(pr.fatals) == len(cr.fatals) == 1


# -- the deadlock (A8a4) ------------------------------------------------------ #

def _parked(e, root, run, *args):
    """Two traversals, each parked on its own request, and a third the host
    never ran (made after a ``step``, which would run it)."""
    a = e.call_obj(e.new_obj("pss_top::xfer", root), "")
    run(a)
    b = e.call_obj(e.new_obj("pss_top::xfer", root), "")
    run(b)
    assert e.step(*args) == 0
    return a, b, e.call_obj(e.new_obj("pss_top::xfer", root), "")


def test_a_deadlock_the_host_loop_finds_is_a_fatal_as_pyvm(model):
    """A host loop that has nothing left for its calls says so (pyvm
    run_calls' loop; C zbrt_deadlock): a fatal naming what each waits on, heard
    by the listeners; every live call, one never run too, ends in ERROR
    with it; a new call is refused until a new tree. step never decides it
    (host-abi.md "A deadlock is across calls")."""
    from zuspec.be.bc.interp.host import _Loop
    from zuspec.rt.eng.host import NativeError, ERROR
    py, c = _engines(model)
    pr, cr = _Rec(), _Rec()
    t = py._table()
    t.add_listener(pr)
    c.add_listener(cr)

    proot = py.new_obj("pss_top", 0)
    pcalls = _parked(py, proot, py.run, 0)
    # run_calls would run the third call first: its loop's end alone
    _Loop([py.calls[k] for k in pcalls], None, None, None, None).dead()
    pmsg = [py.calls[k].request.error["message"] for k in pcalls]
    k = py.call_obj(py.new_obj("pss_top::xfer", proot), "")
    py.run(k)
    prefused = json.loads(py.error(k))["message"]

    croot = c.new_obj("pss_top")
    ccalls = _parked(c, croot, lambda k: k.run())
    c.deadlock(list(ccalls))
    cmsg = [(k.request.error or {}).get("message") for k in ccalls]
    assert all(k.over and k.request.status == ERROR for k in ccalls)
    k = c.call_obj(c.new_obj("pss_top::xfer", croot), "")
    crefused = k.run().error["message"]

    assert cmsg == pmsg
    msg = pmsg[0]
    assert set(pmsg) == {msg} and msg == c.fatal() == str(t.fatal_exc)
    assert msg.startswith("deadlock: every running thread waits on a channel")
    assert msg.endswith("no other call can run or put to it: "
                        "xfer, xfer, xfer (not started)"), msg
    assert crefused == prefused == f"refused: the engine stopped on a fatal error: {msg}"
    assert [_fev(e) for e in cr.fatals] == [_fev(e) for e in pr.fatals]
    assert len(cr.fatals) == 1 and cr.fatals[0].call_id == 0
    assert not pr.errors and not cr.errors
    # a new tree clears it
    py.release_obj(proot)
    c.release_obj(croot)
    assert py.new_obj("pss_top", 0) > 0 and c.new_obj("pss_top") > 0
    assert t.fatal_exc is None and c.fatal() is None

    # C with no listener raises it (pyvm CallTable.fatal; the shim always
    # listens, so pyvm is not compared here)
    c2 = _engines(model)[1]
    root2 = c2.new_obj("pss_top")
    _parked(c2, root2, lambda k: k.run())
    with pytest.raises(NativeError, match=r"xfer \(not started\)"):
        c2.deadlock()
