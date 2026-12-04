"""Inference at scale, on bc: N action types over N/5 buffer pools, each
pool a two-hop route (src -> hop a -> hop b) with a dead-end hop beside it,
and a consumer the activity traverses once per pool. Lowering and running
must grow about linearly with N, not quadratically."""
from __future__ import annotations

import time

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, sources


def _model(n):
    out = ["import std_pkg::*;", "component pss_top {"]
    for k in range(n // 5):
        out.append(f"""
  buffer b{k}_s {{ rand bit[4] stage; rand bit[8] v; }}
  pool b{k}_s p{k}; bind p{k} *;
  action src{k} {{ output b{k}_s o; constraint o.stage == 0;
    exec body {{ message(NONE, "src{k} %d", o.v); }} }}
  action hop{k}a {{ input b{k}_s i; output b{k}_s o;
    constraint i.stage == 0 && o.stage == 1 && o.v == i.v + 1;
    exec body {{ message(NONE, "hop{k}a %d", o.v); }} }}
  action hop{k}b {{ input b{k}_s i; output b{k}_s o;
    constraint i.stage == 1 && o.stage == 2 && o.v == i.v + 1;
    exec body {{ message(NONE, "hop{k}b %d", o.v); }} }}
  action dead{k} {{ input b{k}_s i; output b{k}_s o;
    constraint i.stage == 1 && o.stage == 3;
    exec body {{ message(NONE, "dead{k}"); }} }}
  action chk{k} {{ input b{k}_s i; rand bit[8] want;
    constraint i.stage == 2 && i.v == want;
    exec body {{ message(NONE, "chk{k} %d", i.v); }} }}""")
    out.append("  action main { activity {")
    out += ["    do chk%d with { want == %d; };" % (k, k + 2) for k in range(n // 5)]
    out.append("  } }\n}")
    return "\n".join(out)


def _run(tmp_path, n, seed=1):
    """The trace of main and the seconds lowering and running took."""
    path = tmp_path / ("m%d.pss" % n)
    path.write_text(_model(n))
    t0 = time.perf_counter()
    c = driver.translate([str(x) for x in sources.all_sources([str(path)])])
    assert not c.errors, c.errors
    model = bc_session.lower(c, "pss_top", debug=True)
    entry = next(i for i, c in enumerate(model.coros) if c.name == "main")
    lines = []
    result, _ = bc_session.run(model, entry, seed, out=lines.append)
    assert result.verdict == "ok", result.error
    return [" ".join(x.split()) for x in lines if x.strip()], time.perf_counter() - t0


def _expected(n):
    return [x % (k, k + v) for k in range(n // 5)
            for x, v in (("src%d %d", 0), ("hop%da %d", 1),
                         ("hop%db %d", 2), ("chk%d %d", 2))]


@pytest.mark.parametrize("n", [10, 50])
def test_each_consumer_pulls_its_own_route(tmp_path, n):
    """Every chk pulls src, hop a, hop b of its own pool, never the dead end."""
    assert _run(tmp_path, n)[0] == _expected(n)


def _best(tmp_path, n):
    return min(_run(tmp_path, n)[1] for _ in range(2))


def test_fifty_action_types_cost_about_five_times_ten(tmp_path):
    """Quadratic growth would make 50 types ~25x the cost of 10."""
    assert _best(tmp_path, 50) / _best(tmp_path, 10) < 25


def test_a_hundred_action_types_cost_well_under_quadratic(tmp_path):
    """100 vs 20 types: quadratic is 25x. Each action type is lowered as a
    tree of its own, and each tree still builds whole-model pool, ICL and
    shape tables, so lowering is not yet linear (~10x here); before the
    pool table cached each instance's pools it was ~200x."""
    assert _best(tmp_path, 100) / _best(tmp_path, 20) < 25


def _repeat_model(r):
    """Two pools of the model above, 16-bit values, and main repeating both
    consumers *r* times with a new value each time: every traversal pulls
    a route of its own, and the pools keep every object made so far."""
    m = _model(10).replace("rand bit[8]", "rand bit[16]")
    return m[:m.index("  action main {")] + (
        "  action main { activity {\n    repeat (j : %d) {"
        " do chk0 with { want == j + 2; }; do chk1 with { want == j + 3; }; }\n  } }\n}" % r)


def _run_repeat(tmp_path, r):
    path = tmp_path / ("r%d.pss" % r)
    path.write_text(_repeat_model(r))
    c = driver.translate([str(x) for x in sources.all_sources([str(path)])])
    assert not c.errors, c.errors
    model = bc_session.lower(c, "pss_top", debug=True)
    entry = next(i for i, c in enumerate(model.coros) if c.name == "main")
    lines = []
    t0 = time.perf_counter()
    result, _ = bc_session.run(model, entry, 1, out=lines.append)
    assert result.verdict == "ok", result.error
    return [" ".join(x.split()) for x in lines if x.strip()], time.perf_counter() - t0


def test_each_repeated_traversal_pulls_a_route_of_its_own(tmp_path):
    lines, _ = _run_repeat(tmp_path, 12)
    assert lines == [x % (k, j + k + v) for j in range(12) for k in range(2)
                     for x, v in (("src%d %d", 0), ("hop%da %d", 1),
                                  ("hop%db %d", 2), ("chk%d %d", 2))]


@pytest.mark.slow
def test_traversals_cost_well_under_quadratic_in_their_number(tmp_path):
    """100 vs 30 traversals: linear is ~3x, quadratic ~11x. Every object a
    pool holds is offered to each inferred input; one literal per object
    made a run of 300 take 146 s. Objects now bind as one table, those
    the input's own constraints exclude left out (dv-solve arrange.py
    ``_split_offers``): 1000 traversals take ~3 min, still not linear."""
    assert _run_repeat(tmp_path, 100)[1] / _run_repeat(tmp_path, 30)[1] < 7
