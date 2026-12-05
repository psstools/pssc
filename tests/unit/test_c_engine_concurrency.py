"""Concurrent calls on the C engine answer as the Python engine's do
(c-engine-catchup-plan A5a, be-bc host-abi.md "Concurrent calls"): one
traversal at a time, a second waits its TURN (FIFO by first run, an ended
one dropped), a function call never queues, and a traversal started inside
a request of the active one ends in ERROR (self-wait). The progress count
(A5b) moves at the same steps on both engines (its values differ)."""
import pytest

from .test_c_engine_catalog import _build, _engines
from .test_c_engine_handles import _C, _Py

pytest.importorskip("zuspec.rt.eng.host")

MODEL = """\
import function bit[32] rd(bit[32] a);
component pss_top {
    function bit[8] twice(bit[8] x) { return x + x; }
    action xfer {
        rand bit[8] v;
        exec body { v = rd(1); }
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
        return ["TIME", "EVENT", "REQS", "TURN"][self.e.req_int(c, -1, "on")]

    def take(self, c):
        return self.e.take(c)

    def complete(self, c, rid, v):
        return self.e.complete(c, rid, v)

    def inside(self, c, outer, rid):
        self.e.call_inside(c, outer, rid)

    def msg(self, c):
        return self._msg(c)


class _CQ(_C):
    def on(self, c):
        return c._last.on

    def take(self, c):
        q = c.take()
        return -1 if q is None else q.req_id

    def complete(self, c, rid, v):
        c.complete(rid, v)

    def inside(self, c, outer, rid):
        c.inside(outer, rid)

    def msg(self, c):
        return c._last.error.get("message", "?")


def _script(x):
    out = []
    o = out.append
    r = x.new("pss_top")
    a1, a2, a3, a4 = (x.new("pss_top::xfer", r) for _ in range(4))
    c1 = x.start(a1)
    o(x.run(c1))                              # REQS: rd(1)
    rid = x.take(c1)
    c2, c3 = x.start(a2), x.start(a3)
    o((x.run(c2), x.on(c2)))                  # queued: WAIT TURN
    o((x.run(c3), x.on(c3)))
    f = x.start(r, "twice", (21,))            # a function call never queues
    o((x.run(f), x.result(f)))
    x.end(f)
    c4 = x.start(a4)
    x.inside(c4, c1, rid)                     # started inside c1's request
    o(x.run(c4))                              # ERROR: self-wait
    o(x.msg(c4).replace(f"request {rid} ", "request RID "))  # pyvm counts
    #                                         requests from 0, C from 1
    x.end(c4)
    x.complete(c1, rid, 7)
    o(x.run(c1))                              # DONE frees the slot
    o((x.run(c3), x.on(c3)))                  # c2 queued first
    x.end(c2)                                 # dropped: c3 is next
    o(x.run(c3))                              # REQS
    x.end(c3)
    x.end(c1)
    return out


def test_concurrency_matches_pyvm(model):
    py, c = _engines(model)
    want = _script(_PyQ(py))
    got = _script(_CQ(c, py.session.seed))
    assert got == want
    assert want[1] == (3, "TURN") and "self-wait" in want[5]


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
    c2 = x.start(a2)
    x.run(c2)                                 # WAIT TURN: no thread runs
    step("queued")
    f = x.start(r, "twice", (21,))
    x.run(f)
    step("function call")
    x.end(f)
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
    assert dict(want)["run to request"] and not dict(want)["queued"]
