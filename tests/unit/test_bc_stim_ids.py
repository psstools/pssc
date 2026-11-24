"""F2.6: every action run has a stimulus id that is stable for a given
(image, seed): the root's ``name#k``, then a traversal's activation node path
plus ``#n``, its occurrence. The ids are in the trace (``INVOKE`` events'
``stim``), and equal across seeds when the activity takes the same shape."""
from __future__ import annotations

import pytest

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """
component pss_top {
    action leaf_a { rand bit[8] v; }
    action pair_a {
        leaf_a l1;
        activity { l1; do leaf_a; }
    }
    action top_a {
        pair_a p;
        activity {
            repeat (3) { p; }
            do leaf_a;
        }
    }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    p = tmp_path_factory.mktemp("stim") / "stim.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors
    return bc_session.lower(c, "pss_top")


def _stims(model, seed):
    entry = next(i for i, c in enumerate(model.coros) if c.name == "top_a")
    result, _ = bc_session.run(model, entry, seed, out=lambda line: None)
    return [e.detail["stim"] for e in result.events if e.kind == "INVOKE"]


def test_ids_name_the_node_and_its_occurrence(model):
    ids = _stims(model, 1)
    # three traversals of p, each with its two leaves, then the last leaf
    assert len(ids) == 10
    assert len(set(ids)) == len(ids)
    assert ids[0] == "top_a#0.p#0"
    assert [i for i in ids if i.startswith("top_a#0.p#")] == [
        "top_a#0.p#0", "top_a#0.p#1", "top_a#0.p#2"]
    assert all(i.startswith("top_a#0.") for i in ids)
    # a leaf under p: p's path, then its own handle and occurrence
    assert any(i.startswith("top_a#0.p.l1#") for i in ids)


@pytest.mark.parametrize("seed", [2, 7, 12345])
def test_ids_equal_across_seeds(model, seed):
    assert _stims(model, seed) == _stims(model, 1)


def _actions(model, seed):
    from zuspec.be.bc.trace import events as ev
    from zuspec.be.bc.trace.sink import MemorySink
    entry = next(i for i, c in enumerate(model.coros) if c.name == "top_a")
    sink = MemorySink()
    bc_session.run(model, entry, seed, out=lambda line: None, events=sink,
                   watch=ev.EV_ACTION)
    return [e.detail for e in sink.events if e.kind == ev.ACTION]


def test_action_events_pair_up_by_stim(model):
    acts = _actions(model, 1)
    starts = [d["stim"] for d in acts if d["phase"] == "start"]
    ends = [d["stim"] for d in acts if d["phase"] == "end"]
    # the root plus its ten traversals, each started once and ended once
    assert len(starts) == 11 and sorted(starts) == sorted(ends)
    assert starts[0] == "top_a#0" and ends[-1] == "top_a#0"
    assert set(starts) >= set(_stims(model, 1))
    # a traversal ends after it starts and inside its parent
    order = {(d["stim"], d["phase"]): i for i, d in enumerate(acts)}
    for s in starts:
        assert order[(s, "start")] < order[(s, "end")]
        parent = s.rsplit(".", 1)[0]
        if parent != s and (parent, "start") in order:
            assert order[(parent, "start")] < order[(s, "start")]
            assert order[(s, "end")] < order[(parent, "end")]


def test_in_flight_lists_live_actions():
    from zuspec.be.bc.interp.scheduler import Frame
    from zuspec.be.bc.interp.vm import VM
    vm = VM.__new__(VM)
    vm._live, vm.events = {}, None
    a, b = Frame(1, None, None), Frame(2, None, None)
    a.stim, b.stim = "top_a#0", "top_a#0.p#0"
    vm._action(a)
    vm._action(b)
    assert vm.in_flight() == ["top_a#0", "top_a#0.p#0"]
    vm._action_end(b)
    assert vm.in_flight() == ["top_a#0"]


# F2.7a: a bench report is attributed to the action in flight at that moment.
BENCH_MODEL = """
component pss_top {
    function void probe(bit[8] v) { }
    action leaf_a {
        rand bit[8] v;
        exec body { comp.probe(v); }
    }
    action top_a {
        leaf_a l1, l2;
        activity { l1; l2; }
    }
}
"""


@pytest.fixture(scope="module")
def bench_model(tmp_path_factory):
    p = tmp_path_factory.mktemp("bench") / "bench.pss"
    p.write_text(BENCH_MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors
    return bc_session.lower(c, "pss_top", debug=True)


def _bench_run(model, monkeypatch, report):
    """Run top_a; each probe() call runs ``report(vm, n)``, n = its count."""
    from zuspec.be.bc.interp.vm import VM
    from zuspec.be.bc.trace import events as ev
    from zuspec.be.bc.trace.sink import MemorySink
    vms, calls = [], []
    init = VM.__init__

    def capture(self, *a, **k):
        init(self, *a, **k)
        vms.append(self)
    monkeypatch.setattr(VM, "__init__", capture)

    def probe(*args):
        calls.append(args)
        report(vms[-1], len(calls))
    entry = next(i for i, c in enumerate(model.coros) if c.name == "top_a")
    sink = MemorySink()
    result, _ = bc_session.run(model, entry, 1, out=lambda line: None,
                               events=sink, watch=ev.EV_ALL,
                               bindings={"pss_top::probe": probe})
    assert len(calls) == 2
    return result, [e.detail for e in sink.events if e.kind == ev.BENCH]


def test_a_bench_error_names_the_action_in_flight(bench_model, monkeypatch):
    def report(vm, n):
        if n == 2:
            vm.bench_report("uvm", "error", "data mismatch", id="SB")
    result, evs = _bench_run(bench_model, monkeypatch, report)
    assert result.verdict == "bench_fail"
    assert len(result.bench) == 1 and evs == result.bench
    b = evs[0]
    assert b["stim"] == "top_a#0.l2#0"
    assert [f["stim"] for f in b["in_flight"]] == ["top_a#0", "top_a#0.l2#0"]
    assert b["verdict"] == "fail" and b["msg"] == "data mismatch"


def test_a_bench_warning_is_recorded_only(bench_model, monkeypatch):
    def report(vm, n):
        vm.bench_report("uvm", "warning", "slow", keys={"stim": "top_a#0.l1#0"})
    result, evs = _bench_run(bench_model, monkeypatch, report)
    assert result.verdict == "ok"
    assert [b["verdict"] for b in evs] == ["record", "record"]
    # a stim the bench names wins over the newest in flight
    assert evs[1]["stim"] == "top_a#0.l1#0"


# F2.8: the bench names the action behind a report with a `pss#<id>` token
# in its message; suspects rank a tag before the actions in flight.
def test_a_pss_token_in_the_message_names_the_action(bench_model, monkeypatch):
    def report(vm, n):
        if n == 2:
            vm.bench_report("uvm", "error", "dst mismatch (pss#top_a#0.l1#0).")
    result, evs = _bench_run(bench_model, monkeypatch, report)
    assert result.verdict == "bench_fail"
    b = evs[0]
    assert b["stim"] == "top_a#0.l1#0"
    assert b["suspects"] == [
        {"stim": "top_a#0.l1#0", "evidence": ["tag"]},
        {"stim": "top_a#0.l2#0", "evidence": ["temporal"]},
        {"stim": "top_a#0", "evidence": ["temporal"]}]


def test_a_tag_on_an_action_in_flight_has_both_kinds_of_evidence(bench_model, monkeypatch):
    def report(vm, n):
        if n == 2:
            vm.bench_report("uvm", "error", "x", keys={"stim": "top_a#0.l2#0"})
    _, evs = _bench_run(bench_model, monkeypatch, report)
    assert evs[0]["suspects"][0] == {"stim": "top_a#0.l2#0", "evidence": ["tag", "temporal"]}
    assert [s["stim"] for s in evs[0]["suspects"]] == ["top_a#0.l2#0", "top_a#0"]


@pytest.mark.parametrize("msg, tag", [
    ("pss#top_a#0.p.#0#1.", "top_a#0.p.#0#1"), ("a [pss#x#3] b", "x#3"),
    ("no token", None), ("xpss#y#1", None)])
def test_stim_tag(msg, tag):
    from zuspec.be.bc.interp.vm import stim_tag
    assert stim_tag(msg) == tag


@pytest.fixture(scope="module")
def import_model(tmp_path_factory):
    p = tmp_path_factory.mktemp("imp") / "imp.pss"
    p.write_text("import function void probe(bit[8] v);\n"
                 + BENCH_MODEL.replace("    function void probe(bit[8] v) { }\n", "")
                 .replace("comp.probe(v)", "probe(v)"))
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors
    return bc_session.lower(c, "pss_top", debug=True)


def test_host_requests_carry_the_stim_id(import_model):
    """Each import request names the action run that made it."""
    from zuspec.be.bc.interp import host as H
    from zuspec.be.bc.interp.vm import VM
    entry = next(i for i, c in enumerate(import_model.coros) if c.name == "top_a")
    vm = VM(import_model)
    call = H.HostCall(vm, vm.root_frame(entry, 1))
    stims = []
    while True:
        r = call.run()
        if r.status != H.REQS:
            break
        while (q := call.take()) is not None:
            if q.api != H.API_MEM:
                stims.append(q.stim_id)
            call.complete(q.req_id, None if q.kind == "w" else 0)
    assert r.status == H.DONE, r
    assert stims == ["top_a#0.l1#0", "top_a#0.l2#0"]
