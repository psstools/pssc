"""Inference mechanisms combined, on bc: the models in
``examples/inference/`` numbered 09 onward. Each test holds the trace
(which actions run, in what order, with what values) across seeds 1..3."""
from __future__ import annotations

import os
import time

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, sources
from zuspec.be.bc.interp.activation import ScopeUnsatError

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "..", "examples", "inference")


def _trace(name, seed):
    path = os.path.join(EXAMPLES, name)
    c = driver.translate([str(x) for x in sources.all_sources([path])])
    assert not c.errors, c.errors
    model = bc_session.lower(c, "pss_top", debug=True)
    entry = next(i for i, c in enumerate(model.coros) if c.name == "main")
    lines = []
    result, _ = bc_session.run(model, entry, seed, out=lines.append)
    assert result.verdict == "ok", result.error
    return [" ".join(x.split()) for x in lines if x.strip()]


ROUTE = ["cpu_write -> region 0 pattern %d",
         "dma_l2 region 0 -> region 1"]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_route_whose_last_hop_needs_power(seed):
    """09: the inferred dma_sram has a state guard; the domain is turned on
    in front of the first one only, after the hops that need no power."""
    assert _trace("09_powered_route.pss", seed) == [
        *(x.replace("%d", "7") for x in ROUTE),
        "sram_power_on",
        "dma_sram region 1 -> region 2",
        "checksum region 2 pattern 7",
        *(x.replace("%d", "9") for x in ROUTE),
        "dma_sram region 1 -> region 2",
        "checksum region 2 pattern 9",
    ]


@pytest.mark.parametrize("seed", [1, 2])
def test_a_traversed_action_with_a_buffer_input_meets_its_state_guard(seed, tmp_path):
    """The same guard on an action the activity names: its writer is
    inferred before its buffer input is arranged."""
    src = open(os.path.join(EXAMPLES, "09_powered_route.pss")).read()
    act = src[src.index("    activity {"):src.index("  }\n}")]
    p = tmp_path / "m.pss"
    p.write_text(src.replace(act, "    activity { do dma_sram; }\n  "))
    out = _trace(str(p), seed)
    assert [x.split()[0] for x in out] == ["sram_power_on", "cpu_write", "dma_l2", "dma_sram"]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_consumers_of_one_pool_reuse_what_fits_and_chain_what_does_not(seed):
    """10: the second checksum reads the L2 object the first chain made and
    adds one hop; pattern 9 needs a new chain; the last reads an SRAM3 object
    again, so nothing is inferred for it."""
    assert _trace("10_shared_route.pss", seed) == [
        *(x.replace("%d", "7") for x in ROUTE),
        "checksum region 1 pattern 7",
        "dma_sram region 1 -> region 2",
        "checksum region 2 pattern 7",
        *(x.replace("%d", "9") for x in ROUTE),
        "dma_sram region 1 -> region 2",
        "checksum region 2 pattern 9",
        "checksum region 2 pattern 7",
    ]


@pytest.mark.parametrize("seed", [1, 2])
def test_an_object_at_another_value_is_not_reused(seed, tmp_path):
    """Same place, different pattern: the first chain's object must not
    satisfy the second consumer, which gets its own chain."""
    src = open(os.path.join(EXAMPLES, "10_shared_route.pss")).read()
    act = src[src.index("    activity {"):src.index("  }\n}")]
    p = tmp_path / "m.pss"
    p.write_text(src.replace(act, "    activity {\n"
                             "      do checksum with { i.region == L2; i.pattern == 7; };\n"
                             "      do checksum with { i.region == L2; i.pattern == 9; };\n"
                             "    }\n  "))
    assert _trace(str(p), seed) == [
        *(x.replace("%d", "7") for x in ROUTE), "checksum region 1 pattern 7",
        *(x.replace("%d", "9") for x in ROUTE), "checksum region 1 pattern 9",
    ]


def _copies(path, seed, monkeypatch):
    """11: the run's lines, each dma_copy tagged with whether it ran before
    the parallel (the engine hoisted it, G5) or inside its branch."""
    from zuspec.be.bc.interp import activation
    marks = []
    par_infer = activation.Activation.par_infer

    def spy(self, scope, seed, comp):
        p = par_infer(self, scope, seed, comp)
        if p is not None and self.t.nodes[p].type_qname == "pss_top::dma_copy":
            marks.append(p)
        return p

    monkeypatch.setattr(activation.Activation, "par_infer", spy)
    hoisted, out = 0, []
    for line in _trace(path, seed):
        if line.startswith("dma_copy"):
            before = len(marks) > hoisted
            hoisted += before
            line = ("before " if before else "branch ") + line
        out.append(line)
    assert hoisted == len(marks)
    return out


def _chan(line):
    return int(line.split("chan[")[1].split("]")[0])


def _check_copies(lines):
    """Both checksums are fed; the copies in the branches and `busy` are
    concurrent, so they hold different channels (LRM 11.3.4)."""
    assert sorted(x for x in lines if x.startswith("checksum")) == [
        "checksum region 1 pattern 7", "checksum region 2 pattern 9"]
    copies = [x for x in lines if "dma_copy" in x]
    assert sorted(x.split(": ")[1] for x in copies) == [
        "region 0 -> region 1 pattern 7", "region 0 -> region 2 pattern 9"]
    held = [_chan(x) for x in lines if x.startswith(("branch", "busy"))]
    assert len(held) == len(set(held)), lines
    return [x.split()[0] for x in copies]


def _channels(n, tmp_path):
    src = open(os.path.join(EXAMPLES, "11_parallel_copies.pss")).read()
    p = tmp_path / "m.pss"
    p.write_text(src.replace("pool [2] chan_r chan;", "pool [%d] chan_r chan;" % n))
    return str(p)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_inferred_copies_never_share_a_channel_with_a_concurrent_action(seed, monkeypatch):
    """11: two channels, three concurrent lockers; at least one copy runs
    before the parallel, and the others take the channels left."""
    where = _check_copies(_copies("11_parallel_copies.pss", seed, monkeypatch))
    assert "before" in where


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_inferred_copies_stay_in_their_branches_when_channels_suffice(seed, monkeypatch, tmp_path):
    """Three channels: nothing is hoisted, each copy on its own channel."""
    lines = _copies(_channels(3, tmp_path), seed, monkeypatch)
    assert _check_copies(lines) == ["branch", "branch"]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_inferred_copies_run_before_the_parallel_when_busy_holds_the_only_channel(
        seed, monkeypatch, tmp_path):
    """One channel, held by `busy` for its branch: both copies run first."""
    lines = _copies(_channels(1, tmp_path), seed, monkeypatch)
    assert _check_copies(lines) == ["before", "before"]
    assert lines[-1] == "busy holds chan[0] for the whole branch"


def test_concurrent_explicit_locks_of_the_only_channel_are_refused(tmp_path):
    """Contrast: two `busy` written in the parallel cannot be moved, so one
    channel for both is a refusal that names the branch and the pool."""
    src = open(os.path.join(EXAMPLES, "11_parallel_copies.pss")).read()
    act = src[src.index("    activity {"):src.index("  }\n}")]
    p = tmp_path / "m.pss"
    p.write_text(src.replace("pool [2] chan_r chan;", "pool [1] chan_r chan;").replace(
        act, "    activity {\n      parallel { do busy; do busy; }\n    }\n  "))
    with pytest.raises(Exception, match=r"cannot lock.*chan"):
        _trace(str(p), 1)


def _sram(p):
    return [*(x.replace("%d", str(p)) for x in ROUTE), "dma_sram region 1 -> region 2",
            "checksum region 2 pattern %d" % p]


@pytest.mark.parametrize("seed", list(range(1, 13)))
def test_chains_follow_repeat_select_and_a_random_if(seed):
    """12: a new route per `repeat (k : 3)` iteration (k differs), one route
    for both `repeat (2)` iterations (same object), a route only for the
    select branch taken (the short one for L2), and one for the `if` body
    only when `flip` is 1."""
    lines = _trace("12_control_flow.pss", seed)
    l2 = "checksum region 1 pattern 20" in lines
    flip = "checksum region 2 pattern 40" in lines
    assert lines == [
        *_sram(1), *_sram(2), *_sram(3), *_sram(7), "checksum region 2 pattern 7",
        *([*(x.replace("%d", "20") for x in ROUTE), "checksum region 1 pattern 20"]
          if l2 else _sram(30)),
        *(_sram(40) if flip else []),
    ]


def test_seeds_take_both_select_branches_and_both_if_values():
    seen = {(("checksum region 1 pattern 20" in t), ("checksum region 2 pattern 40" in t))
            for t in (_trace("12_control_flow.pss", s) for s in (1, 3, 5, 6))}
    assert seen == {(False, False), (True, False), (True, True), (False, True)}


def _control(tmp_path, activity):
    src = open(os.path.join(EXAMPLES, "12_control_flow.pss")).read()
    act = src[src.index("    activity {"):src.index("  }\n}")]
    p = tmp_path / "m.pss"
    p.write_text(src.replace(act, "    activity {\n" + activity + "    }\n  "))
    return str(p)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_a_select_branch_no_chain_can_feed_is_never_taken(seed, tmp_path):
    """No action makes data in region 3: that branch is pruned, never a
    refusal, and the other branch gets its route."""
    p = _control(tmp_path, "      select {\n"
                 "        do checksum with { i.region == 3; i.pattern == 20; };\n"
                 "        do checksum with { i.region == SRAM3; i.pattern == 30; };\n"
                 "      }\n")
    assert _trace(p, seed) == _sram(30)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_a_repeat_in_a_random_if_builds_its_chains_only_when_taken(seed, tmp_path):
    p = _control(tmp_path, "      if (flip) {\n"
                 "        repeat (k : 2) { do checksum with { i.region == SRAM3; i.pattern == k + 50; }; }\n"
                 "      } else {\n"
                 "        do checksum with { i.region == L2; i.pattern == 60; };\n"
                 "      }\n")
    lines = _trace(p, seed)
    assert lines in ([*_sram(50), *_sram(51)],
                     [*(x.replace("%d", "60") for x in ROUTE), "checksum region 1 pattern 60"])


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_a_random_if_whose_body_no_chain_can_feed_is_not_taken(seed, tmp_path):
    """Seeds 5 and 6 draw flip == 1 in 12; with the if body needing data in
    region 3, which no action makes, the scenario is still legal with
    flip == 0, so it must not be refused: main's flip is solved with the
    blocked branch's condition negated (3d2)."""
    p = _control(tmp_path, "      if (flip) {\n"
                 "        do checksum with { i.region == 3; i.pattern == 40; };\n"
                 "      }\n"
                 "      do checksum with { i.region == L2; i.pattern == 60; };\n")
    assert _trace(p, seed) == [*(x.replace("%d", "60") for x in ROUTE),
                               "checksum region 1 pattern 60"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_a_random_else_no_chain_can_feed_is_not_taken(seed, tmp_path):
    """3d2, the else side: an else body needing data in region 3 leaves
    flip == 1, so the then branch always runs."""
    p = _control(tmp_path, "      if (flip) {\n"
                 "        do checksum with { i.region == L2; i.pattern == 60; };\n"
                 "      } else {\n"
                 "        do checksum with { i.region == 3; i.pattern == 40; };\n"
                 "      }\n")
    assert _trace(p, seed) == [*(x.replace("%d", "60") for x in ROUTE),
                               "checksum region 1 pattern 60"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_a_random_if_with_neither_branch_fed_is_refused(seed, tmp_path):
    """3d2: with both branches blocked, flip has no value left: refused."""
    p = _control(tmp_path, "      if (flip) {\n"
                 "        do checksum with { i.region == 3; i.pattern == 60; };\n"
                 "      } else {\n"
                 "        do checksum with { i.region == 3; i.pattern == 40; };\n"
                 "      }\n")
    with pytest.raises(Exception, match=r"'<root>' \(pss_top::main\).*!flip; flip"):
        _trace(p, seed)


def _bound(tmp_path, activity):
    src = open(os.path.join(EXAMPLES, "13_with_bind.pss")).read()
    act = src[src.index("    activity {"):src.index("  }\n}")]
    p = tmp_path / "m.pss"
    p.write_text(src.replace(act, "    activity {\n" + activity + "    }\n  "))
    return str(p)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_with_and_bind_reach_inferred_actions(seed):
    """13: the `with` on s's output is decided by the inferred cpu_write two
    hops back; the two consumers bound to each other get one inferred
    route to L2."""
    assert _trace("13_with_bind.pss", seed) == [
        *_sram(7), *(x.replace("%d", "9") for x in ROUTE),
        "checksum region 1 pattern 9", "verify region 1 pattern 9"]


def test_the_with_through_inferred_hops_needs_lookahead():
    """4a calibration: without lookahead the inferred cpu_write in front of
    s draws its pattern blind, and s's `with` fails."""
    from zuspec.be.bc.interp import NativeBlobBackend, run_model
    from zuspec.be.bc.interp.activation import ScopeUnsatError
    from .integration.test_activity_bc_runs import _lower
    src = open(os.path.join(EXAMPLES, "13_with_bind.pss")).read()
    model = _lower(src, "pss_top::main", lookahead=False)
    unsat = 0
    for seed in (1, 2, 3):
        try:
            run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                      out=lambda _: None)
        except ScopeUnsatError:
            unsat += 1
    assert unsat


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_named_action_type_is_also_inferred_for_another_consumer(seed, tmp_path):
    """4a2: s is a dma_sram the activity names, bound to c; the pair bound
    to each other wants SRAM3 too, so a second dma_sram is inferred."""
    p = _bound(tmp_path, "      s: do dma_sram with { o.pattern == 7; };\n"
               "      c: do checksum;\n      bind s.o c.i;\n"
               "      k: do checksum;\n"
               "      v: do verify with { i.region == SRAM3; i.pattern == 9; };\n"
               "      bind k.i v.i;\n")
    assert _trace(p, seed) == [*_sram(7), *_sram(9), "verify region 2 pattern 9"]


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("first", [True, False])
def test_two_bound_inputs_get_one_inferred_producer(seed, first, tmp_path):
    """`bind k.i v.i`: one object, which no traversal makes, so one producer
    is inferred for both, whichever side holds the `with`."""
    want = "with { i.region == DDR; i.pattern == 9; }"
    p = _bound(tmp_path, "      k: do checksum %s;\n      v: do verify %s;\n"
               "      bind k.i v.i;\n" % ((want, "") if first else ("", want)))
    assert _trace(p, seed) == ["cpu_write -> region 0 pattern 9",
                               "checksum region 0 pattern 9", "verify region 0 pattern 9"]


def _route(p):
    return ["cpu_write -> region 0 pattern %d" % p, "dma_l2 region 0 -> region 1",
            "checksum region 1 pattern %d" % p]


def _sched(tmp_path, activity):
    src = open(os.path.join(EXAMPLES, "14_schedule_replicate.pss")).read()
    act = src[src.index("    activity {"):src.index("  }\n}")]
    p = tmp_path / "m.pss"
    p.write_text(src.replace(act, "    activity {\n" + activity + "    }\n  "))
    return str(p)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_schedule_and_replicate_each_pull_inferred_chains(seed):
    """14: one power_on is inferred for the two scheduled tests, at a level
    both accept; each replicated checksum pulls its own two-hop route."""
    got = _trace("14_schedule_replicate.pss", seed)
    lvl = int(got[0].split()[-1])
    assert lvl in (2, 3)
    assert got == ["power_on -> level %d" % lvl, "test_a level %d" % lvl,
                   "test_b level %d" % lvl, *_route(5), *_route(6), *_route(7)]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_replicate_pulls_a_chain_for_each_copy(seed, tmp_path):
    p = _sched(tmp_path, "      replicate (j: 4) chk[]: {\n"
               "        do checksum with { i.region == L2; i.pattern == 5 + j; };\n"
               "      }\n")
    assert _trace(p, seed) == [*_route(5), *_route(6), *_route(7), *_route(8)]


@pytest.mark.parametrize("sched", [True, False], ids=["schedule", "sequence"])
def test_an_inferred_state_writer_looks_ahead_to_every_reader_of_its_object(sched, tmp_path):
    """4b2: the power_on inferred for test_a ends at a level test_b accepts
    too, though test_b is not in test_a's cone."""
    body = "        do test_a;\n        do test_b;\n"
    p = _sched(tmp_path, "      schedule {\n%s      }\n" % body if sched else body)
    for seed in range(1, 21):
        got = _trace(p, seed)
        assert got[0] in ("power_on -> level 2", "power_on -> level 3"), (seed, got)


def test_the_writer_for_two_readers_needs_lookahead(tmp_path):
    """4b2 calibration: without lookahead the power_on inferred for test_a
    picks a level blind to test_b, which then has none it accepts."""
    from zuspec.be.bc.interp import NativeBlobBackend, run_model
    from zuspec.be.bc.interp.activation import ScopeUnsatError
    from .integration.test_activity_bc_runs import _lower
    p = _sched(tmp_path, "        do test_a;\n        do test_b;\n")
    model = _lower(open(p).read(), "pss_top::main", lookahead=False)
    unsat = 0
    for seed in range(1, 11):
        try:
            run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                      out=lambda _: None)
        except ScopeUnsatError:
            unsat += 1
    assert unsat


def _bursts(lines):
    """The checksum patterns of each burst, after checking every checksum
    follows its own cpu_write and dma_l2 at its pattern."""
    pats = []
    for i, ln in enumerate(lines):
        if ln.startswith("checksum"):
            p = int(ln.split()[-1])
            assert ln == "checksum region 1 pattern %d" % p, lines
            if lines[i - 2:i] == _route(p)[:2]:
                pats.append(p)
            else:  # an L2 object an earlier route left is reused
                assert "dma_l2 region 0 -> region 1" in lines[:i], lines
                assert "cpu_write -> region 0 pattern %d" % p in lines[:i], lines
                pats.append(p)
    return [pats[i:i + 3] for i in range(0, len(pats), 3)]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_each_traversal_of_a_compound_pulls_routes_for_its_own_values(seed):
    """15: a repeated compound fixes three checksum patterns in one solve;
    each checksum pulls a two-hop route at its pattern."""
    got = _trace("15_pipelined_compound.pss", seed)
    assert got == [ln for b in _bursts(got) for p in b for ln in _route(p)]
    bursts = _bursts(got)
    assert len(bursts) == 3
    for b in bursts:
        assert b == [b[0], b[0] + 1, b[0] + 2] and b[0] < 200


def _pipe(activity):
    src = open(os.path.join(EXAMPLES, "15_pipelined_compound.pss")).read()
    act = src[src.index("    activity {\n      repeat"):src.index("  }\n}")]
    return src.replace(act, "    activity {\n" + activity + "    }\n  ")


def _pipe_runs(src, seeds, reuse):
    from zuspec.be.bc.interp import NativeBlobBackend, run_model
    from zuspec.be.bc.interp.solve_cache import SolveCache
    from .integration.test_activity_bc_runs import _lower
    model = _lower(src, "pss_top::main")
    for table in model.activations.values():
        table.reuse = reuse
    for seed in seeds:
        lines, cache = [], SolveCache()
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                  out=lines.append, solve_cache=cache)
        cache.clear()
        yield [" ".join(x.split()) for x in lines if x.strip()], cache.reused


@pytest.mark.parametrize("reuse", [True, False], ids=["reuse", "solve_each"])
def test_a_compounds_children_reuse_its_solve_and_still_pull_their_routes(reuse):
    """4c: the checksums take their patterns from burst's solve and the
    routes in front of them follow, with cone reuse on or off; the next
    traversal solves again and does not repeat the last one's pattern.
    With reuse on, a child fed by an inferred chain takes its values from
    the cone's last solution when its object matches it (4c2)."""
    src = _pipe("      repeat (4) {\n        do burst;\n      }\n")
    firsts = set()
    for lines, reused in _pipe_runs(src, range(1, 11), reuse):
        assert (reused > 0) == reuse
        bursts = _bursts(lines)
        assert len(bursts) == 4, lines
        for b in bursts:
            assert b == [b[0], b[0] + 1, b[0] + 2], lines
        firsts.update(b[0] for b in bursts)
    assert len(firsts) > 10


@pytest.mark.parametrize("reuse", [True, False], ids=["reuse", "solve_each"])
def test_overlapping_traversals_of_a_compound_reuse_what_the_last_one_left(reuse):
    """4c: burst at 5 then at 6 -- patterns 6 and 7 are already in L2. The
    second burst either reuses those objects or chains new ones, but its
    checksums still see 6, 7 and 8, whichever the cone reuse did."""
    src = _pipe("      do burst with { p == 5; };\n      do burst with { p == 6; };\n")
    for lines, _ in _pipe_runs(src, range(1, 11), reuse):
        assert _bursts(lines) == [[5, 6, 7], [6, 7, 8]], lines


def _wide(tmp_path, target):
    """examples/inference/07_wide_pipeline.pss with R wanting *target*."""
    src = open(os.path.join(EXAMPLES, "07_wide_pipeline.pss")).read()
    p = tmp_path / "m.pss"
    p.write_text(src.replace("const int TARGET = 152;", "const int TARGET = %d;" % target))
    return str(p)


def test_seeds_spread_over_every_shortest_chain(tmp_path):
    """v == 10 is two transforms from the source seven ways (T2+T8 ..
    T8+T2); seeds 1..50 pick each of them, none most of the time, and
    never a longer chain."""
    path = _wide(tmp_path, 10)
    seen = {}
    for seed in range(1, 51):
        ch = tuple(x.split()[0] for x in _trace(path, seed))
        assert ch[0] == "S" and ch[-1] == "R" and len(ch) == 4, ch
        assert sum(int(t[1:]) for t in ch[1:3]) == 10, ch
        seen[ch] = seen.get(ch, 0) + 1
    assert len(seen) == 7, seen
    assert max(seen.values()) <= 20, seen


def test_one_seed_gives_the_same_chain_and_values_every_run(tmp_path):
    path = _wide(tmp_path, 15)
    assert _trace(path, 7) == _trace(path, 7)


def _unsat(tmp_path, name, old, new):
    """examples/inference/*name* with *old* replaced by *new*: run, and the
    refusal's message, which must come before any growth (well under 5 s)."""
    src = open(os.path.join(EXAMPLES, name)).read()
    assert old in src
    p = tmp_path / "m.pss"
    p.write_text(src.replace(old, new, 1))
    t0 = time.time()
    with pytest.raises(ScopeUnsatError) as e:
        _trace(str(p), 1)
    assert time.time() - t0 < 5, "a refusal from the hulls takes no growth"
    return str(e.value)


_ROUTE_REACH = ("none can, at any depth: the inferred producers reach region 0..2 "
                "(pss_top::cpu_write 0; pss_top::dma_l2 1; pss_top::dma_sram 2), "
                "and the input needs 3")


@pytest.mark.parametrize("name,old", [
    ("09_powered_route.pss", "i.region == SRAM3; i.pattern == 7;"),
    ("10_shared_route.pss", "i.region == SRAM3; i.pattern == 9;"),
    ("12_control_flow.pss", "i.region == SRAM3; i.pattern == k + 1;"),
])
def test_a_region_no_route_reaches_is_refused_naming_leaf_producers_and_demand(
        name, old, tmp_path):
    """7: a checksum in region 3, which no copy writes, in the state+buffer
    (09), reuse (10) and control-flow (12) models."""
    msg = _unsat(tmp_path, name, old, old.replace("SRAM3", "3"))
    assert "buffer input 'i'" in msg and "(pss_top::checksum)" in msg
    assert _ROUTE_REACH in msg


def test_a_region_the_parallel_copies_cannot_reach_is_refused(tmp_path):
    """7, 11: the copy writes L2 only, so SRAM3 is out of reach."""
    msg = _unsat(tmp_path, "11_parallel_copies.pss", "o.region != DDR &&", "o.region == L2 &&")
    assert "buffer input 'i'" in msg and "(pss_top::checksum)" in msg
    assert ("the inferred producers reach region 0..1 (pss_top::cpu_write 0; "
            "pss_top::dma_copy 1), and the input needs 2") in msg


def test_a_state_guard_no_writer_meets_is_named_with_its_writers_and_demand(tmp_path):
    """7, 09: sram_power_on leaves the domain off, so dma_sram's guard is
    never met: the message names the state leaf, the writer and the guard."""
    msg = _unsat(tmp_path, "09_powered_route.pss", "i.sram_on == 0 && o.sram_on == 1;",
                 "i.sram_on == 0 && o.sram_on == 0;")
    assert "(pss_top::dma_sram)" in msg
    assert msg.endswith("nor is its state input met: the inferred writers "
                        "(pss_top::sram_power_on) reach: sram_on reaches 0, "
                        "and it needs p.sram_on == 1"), msg
