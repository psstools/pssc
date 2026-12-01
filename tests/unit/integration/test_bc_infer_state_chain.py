"""Chains of inferred state writers on bc: power-state models whose target is
many transitions from the initial state (LRM 18.2; inference-scaling report,
``docs/design/inference-scaling-report.md``).

bc plans the whole chain in one solve of the reader's cone, over the graph of
states the writers reach (be-bc ``interp/state_chain.py``, on dv-solve's
reach constraint). A chain too short fails in propagation, so no chain length
needs refuting by search. Calibrated: with the planner off, the probe search
(``_infer_next``, which proves every shorter chain wrong one at a time)
exhausts its budget on the plain search.
"""
import re

import pytest

from zuspec.be.bc.interp import (NativeBlobBackend, SolveBudgetError, SolveCache,
                                 run_model)
from zuspec.be.bc.interp import state_chain

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_STATE = """\
import std_pkg::*;
component pss_top {
  state pwr_s {
    rand bit[3] d0; rand bit[3] d1; rand bit[3] d2; rand bit[3] d3;
    constraint d0 <= 5 && d1 <= 5 && d2 <= 5 && d3 <= 5;
    constraint d1 <= d0 && d2 <= d1 && d3 <= d1;
    constraint initial -> (d0 == 0 && d1 == 0 && d2 == 0 && d3 == 0);
  }
  pool pwr_s pp;
  bind pp *;
%s
  action reach {
    input pwr_s i;
    constraint i.d0 == TGT && i.d1 == TGT && i.d2 == TGT && i.d3 == TGT;
    exec body { message(NONE, "reached %%d %%d %%d %%d", i.d0, i.d1, i.d2, i.d3); }
  }
  action T { activity { do reach; } }
}
"""

# Four power domains, levels 0..5; a child never above its parent. One
# transition moves one domain one level, up or down, the solver picking which.
_GENERIC = """\
  action transition {
    input  pwr_s i;
    output pwr_s o;
    rand bit[2] dom;
    rand bit up;
%s
    exec body { message(NONE, "step %%d %%d %%d %%d", o.d0, o.d1, o.d2, o.d3); }
  }""" % "\n".join(
    "    constraint (dom == %d && up == %d) -> { %s; %s; }" % (
        k, up, "; ".join("o.d%d == i.d%d" % (j, j) for j in range(4) if j != k),
        ("o.d%d == i.d%d + 1" if up else "o.d%d + 1 == i.d%d") % (k, k))
    for k in range(4) for up in (1, 0))

# The same moves as one action per domain and direction: 8 writers.
_PER_DOMAIN = "\n".join("""\
  action d%d_%s {
    input  pwr_s i;
    output pwr_s o;
    constraint %s; constraint %s;
    exec body { message(NONE, "step %%d %%d %%d %%d", o.d0, o.d1, o.d2, o.d3); }
  }""" % (k, "up" if up else "down",
          " && ".join("o.d%d == i.d%d" % (j, j) for j in range(4) if j != k),
          ("o.d%d == i.d%d + 1" if up else "o.d%d + 1 == i.d%d") % (k, k))
    for k in range(4) for up in (1, 0))


def _model(writers, tgt):
    return _lower(("const int TGT = %d;\n" % tgt) + _STATE % writers)


@pytest.fixture(scope="module")
def power():
    return _model(_GENERIC, 2)


def _states(lines):
    return [tuple(int(x) for x in m.group(2).split())
            for m in (re.search(r"(step|reached) ([\d ]+)$", ln.strip()) for ln in lines)
            if m]


def _check(lines, tgt):
    states = _states(lines)
    want = (tgt,) * 4
    assert states[-1] == want and states[-2] == want
    steps = [(0, 0, 0, 0)] + states[:-1]
    # the shortest chain: 4*tgt transitions, each one domain one level, legal
    assert len(steps) == 4 * tgt + 1, steps
    for a, b in zip(steps, steps[1:]):
        assert sorted(abs(x - y) for x, y in zip(a, b)) == [0, 0, 0, 1], (a, b)
        assert b[1] <= b[0] and b[2] <= b[1] and b[3] <= b[1], b


@pytest.mark.parametrize("seed", range(3))
def test_a_chain_of_8_writers_is_inferred(power, seed):
    lines = []
    run_model(power, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
    _check(lines, 2)


@pytest.mark.parametrize("writers", ["generic", "per_domain"])
def test_a_chain_of_20_writers_is_inferred(writers):
    """Past the 8 levels of inferred nodes ir-core lays out: the plan runs
    each writer through the reader's own inferred node, one step at a time."""
    m = _model(_GENERIC if writers == "generic" else _PER_DOMAIN, 5)
    for seed in range(2):
        lines = []
        run_model(m, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        _check(lines, 5)


def test_an_unreachable_target_is_reported():
    """No writer raises d3: all-1 is a legal state no chain reaches."""
    from zuspec.be.bc.interp.activation import ScopeUnsatError
    no_d3_up = re.sub(r"  action d3_up \{.*?\n  \}\n?", "", _PER_DOMAIN, flags=re.S)
    assert "d3_up" not in no_d3_up and "d3_down" in no_d3_up
    m = _model(no_d3_up, 1)
    with pytest.raises(ScopeUnsatError):
        run_model(m, seed=0, solve_backend=NativeBlobBackend(), out=lambda _: None)


def test_the_planner_needs_no_clause_learning(power):
    lines = []
    run_model(power, seed=0, solve_backend=NativeBlobBackend(), out=lines.append,
              solve_cache=SolveCache(use_lcg=False, max_restarts=200))
    _check(lines, 2)


def test_without_the_planner_the_short_chains_are_not_refuted(power, monkeypatch):
    # calibration: the probe search, on the plain search, runs out of budget
    monkeypatch.setattr(state_chain, "ENABLED", False)
    with pytest.raises(SolveBudgetError):
        run_model(power, seed=0, solve_backend=NativeBlobBackend(),
                  out=lambda _: None,
                  solve_cache=SolveCache(use_lcg=False, max_restarts=200))


# Writers lock one of two controllers, and a parallel branch holds one too:
# the chain's writers run in the reader's branch and take the other (LRM
# 11.3.4). Their sites sit in the parallel beside the reader's, and each was
# a branch of its own; the reader was probed with inference off.
_LOCKED = (_STATE.replace("  pool pwr_s pp;", "  resource ctl_r { }\n  pool [2] ctl_r ctl;\n"
                          "  bind ctl *;\n  pool pwr_s pp;")
           .replace("action T { activity { do reach; } }",
                    "action busy {\n    lock ctl_r c;\n"
                    "    exec body { message(NONE, \"busy %%d\", c.instance_id); }\n  }\n"
                    "  action T { activity { parallel { do reach; do busy; } } }")
           % _GENERIC.replace("    rand bit up;\n", "    rand bit up;\n    lock ctl_r c;\n")
           .replace('"step %d %d %d %d", o.d0', '"step %d %d %d %d ctl %d", o.d0')
           .replace("o.d3);", "o.d3, c.instance_id);"))


@pytest.mark.parametrize("seed", range(4))
def test_a_chain_in_a_parallel_locks_what_the_other_branch_does_not(seed):
    lines = []
    run_model(_lower("const int TGT = 1;\n" + _LOCKED), seed=seed,
              solve_backend=NativeBlobBackend(), out=lines.append)
    busy = [int(m.group(1)) for m in (re.search(r"busy (\d+)", ln) for ln in lines) if m]
    ctl = [int(m.group(1)) for m in (re.search(r"ctl (\d+)$", ln.strip()) for ln in lines) if m]
    assert len(busy) == 1 and len(ctl) == 4, lines
    assert set(ctl) == {1 - busy[0]}, lines
    _check([re.sub(r" ctl \d+$", "", ln.strip()) for ln in lines if "busy" not in ln], 1)


# The reader locks too, so its branch is probed. Inference is off in a
# probe: with its state input pinned to the initial state it found nothing,
# and the parallel was refused; and the inferred writers' unconstrained
# instance ids went into the footprint (minutes of arithmetic on them).
_LOCKED_READER = (_LOCKED.replace("pool [2] ctl_r ctl;", "pool [3] ctl_r ctl;")
                  .replace("    input pwr_s i;\n    constraint i.d0 == TGT",
                           "    input pwr_s i;\n    lock ctl_r c;\n    constraint i.d0 == TGT")
                  .replace('"reached %d %d %d %d", i.d0, i.d1, i.d2, i.d3);',
                           '"reached %d %d %d %d ctl %d", i.d0, i.d1, i.d2, i.d3, c.instance_id);'))


@pytest.mark.parametrize("seed", range(4))
def test_a_reader_that_locks_in_a_parallel_is_probed_without_its_chain(seed):
    lines = []
    run_model(_lower("const int TGT = 1;\n" + _LOCKED_READER), seed=seed,
              solve_backend=NativeBlobBackend(), out=lines.append)
    busy = [int(m.group(1)) for m in (re.search(r"busy (\d+)", ln) for ln in lines) if m]
    ctl = [int(m.group(1)) for m in (re.search(r"ctl (\d+)$", ln.strip()) for ln in lines) if m]
    assert len(busy) == 1 and len(ctl) == 5, lines
    assert busy[0] not in ctl, lines
    _check([re.sub(r" ctl \d+$", "", ln.strip()) for ln in lines if "busy" not in ln], 1)
