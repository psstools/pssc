"""Concurrent calls on the C engine answer as the Python engine's do
(be-bc host-abi.md "Scenario lifecycle", "Concurrent calls"): actions started
together are all live at once, each on its own copy of the initial tree and
each with its own requests, answered in any order; ending one leaves the
others alone. The progress count moves at the same steps on both engines (its
values differ)."""
import pytest

from .test_c_engine_catalog import _build, _engines
from .test_c_engine_handles import _C, _Py

pytest.importorskip("zuspec.rt.eng.host")

MODEL = """\
import sync_pkg::*;
import function bit[32] rd(bit[32] a);
component count_c {                  // a count that target code may change
    channel_c<int> ch;
    function int get() {
        int v = 0;
        if (ch.try_get(v)) { (void)ch.try_put(v); }
        return v;
    }
    function void set(int k) {
        int v = 0;
        (void)ch.try_get(v);
        (void)ch.try_put(k);
    }
    function void add(int k) { set(get() + k); }
}
component pss_top {
    count_c n;
    function bit[8] count() { return n.get(); }
    function bit[8] twice(bit[8] x) { return x + x; }
    action xfer {
        rand bit[8] v;
        exec body { comp.n.add(1); v = rd(comp.n.get()); }
    }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    d = tmp_path_factory.mktemp("conc")
    (d / "m.pss").write_text(MODEL)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer"], d / "m.zbc")


class _PyQ(_Py):
    def on(self, c):
        return ["TIME", "EVENT", "REQS"][self.e.req_int(c, -1, "on")]

    def take(self, c):
        return self.e.take(c)

    def complete(self, c, rid, v):
        return self.e.complete(c, rid, v)

    def arg(self, c, rid):
        return self.e.req_arg(c, rid, 0)


class _CQ(_C):
    def on(self, c):
        return c._last.on

    def take(self, c):
        self.q = c.take()
        return -1 if self.q is None else self.q.req_id

    def complete(self, c, rid, v):
        c.complete(rid, v)

    def arg(self, c, rid):
        assert self.q.req_id == rid
        return self.q.args[0]


def _script(x):
    out = []
    o = out.append
    r = x.new("pss_top")
    acts = [x.new("pss_top::xfer", r) for _ in range(4)]
    calls, rids = [], []
    for a in acts[:3]:                        # all live, none waits
        c = x.start(a)
        o(("run", x.run(c)))
        rid = x.take(c)
        o(("rd", x.arg(c, rid)))              # its own copy: n is 1 in each
        calls.append(c)
        rids.append(rid)
    c1, c2, c3 = calls
    o(x.start(r, "twice", (21,)))             # refused: which one is it for?
    x.complete(c3, rids[2], 9)                # the last one started ends first
    o(("c3", x.run(c3), x.field(acts[2], "v")))
    o(("c1 waits", x.run(c1), x.on(c1)))
    x.end(c3)
    x.end(c2)                                 # ended with its request out
    f = x.start(r, "count")                   # one is live: on its copy
    o(("count", x.run(f), x.result(f)))
    x.end(f)
    c4 = x.start(acts[3])                     # started with another one live
    o(("run", x.run(c4)))
    rid = x.take(c4)
    o(("rd", x.arg(c4, rid)))                 # from the initial tree again
    x.complete(c1, rids[0], 7)
    o(("c1", x.run(c1), x.field(acts[0], "v")))
    x.complete(c4, rid, 8)
    o(("c4", x.run(c4), x.field(acts[3], "v")))
    x.end(c4)
    x.end(c1)
    f = x.start(r, "count")                   # no action wrote the initial tree
    o(("count", x.run(f), x.result(f)))
    x.end(f)
    return out


def test_concurrency_matches_pyvm(model):
    py, c = _engines(model)
    want = _script(_PyQ(py))
    got = _script(_CQ(c, py.session.seed))
    assert got == want
    assert want == [("run", 1), ("rd", 1)] * 3 + [
        want[6], ("c3", 0, 9), ("c1 waits", 3, "REQS"), ("count", 0, 1), ("run", 1), ("rd", 1),
        ("c1", 0, 7), ("c4", 0, 8), ("count", 0, 0)]
    assert "several scenarios are live" in want[6]


def _progress_script(x):
    """Whether the progress count moved at each step: hosts compare it for
    change only, so the numbers may differ between engines."""
    out = []
    last = [x.e.progress()]

    def step(what):
        p = x.e.progress()
        out.append((what, p != last[0]))
        last[0] = p

    r = x.new("pss_top")
    a1, a2 = x.new("pss_top::xfer", r), x.new("pss_top::xfer", r)
    step("new")
    c1 = x.start(a1)
    step("start")
    x.run(c1)                                 # runs up to rd(1): progress
    step("run to request")
    rid = x.take(c1)
    step("take")
    f = x.start(r, "twice", (21,))
    x.run(f)
    step("function call")
    x.end(f)
    c2 = x.start(a2)
    x.run(c2)                                 # runs beside the first
    step("second to request")
    x.run(c1)                                 # still waits: no thread runs
    step("run while waiting")
    x.complete(c1, rid, 7)
    step("complete")
    x.run(c1)                                 # runs on to DONE
    step("run to done")
    x.end(c2)
    x.end(c1)
    return out


def test_progress_moves_as_pyvm(model):
    py, c = _engines(model)
    want = _progress_script(_PyQ(py))
    got = _progress_script(_CQ(c, py.session.seed))
    assert got == want
    assert dict(want)["run to request"] and dict(want)["second to request"]
    assert not dict(want)["run while waiting"]
