"""`match` in an activity (LRM 11.4.6, E1b): each choice is an
open_range_list (8.5.9.1) -- `[v]`, `[a, b]`, `[a..b]` -- or `default`. It
used to fail to lower ("unsupported expression ExprRangeList")."""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """\
component pss_top {
  function void probe(bit[8] x) { }
  action A { rand bit[8] x; exec body { comp.probe(x); } }
  action T {
    rand bit[8] sel;
    constraint sel in [0..9, 200..255];
    activity {
      do A with { x == sel; };
      match (sel) {
        [0]: do A with { x == 10; }
        [1, 3]: do A with { x == 11; }
        [4..6]: do A with { x == 12; }
        [200..255]: do A with { x == 13; }
        default: do A with { x == 14; }
      }
    }
  }
  action NoDefault {
    rand bit[8] sel;
    constraint sel in [0..1];
    activity { do A with { x == sel; }; match (sel) { [0]: do A with { x == 10; } } }
  }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    p = tmp_path_factory.mktemp("m") / "m.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", debug=True)


def _run(model, action, seed):
    calls = []
    entry = next(i for i, co in enumerate(model.coros) if co.name == action)
    result, _ = bc_session.run(model, entry, seed, out=lambda line: None,
                               bindings={"pss_top::probe": calls.append})
    return result, calls


def _want(sel):
    if sel == 0:
        return 10
    if sel in (1, 3):
        return 11
    if 4 <= sel <= 6:
        return 12
    if sel >= 200:
        return 13
    return 14


def test_activity_match_runs_the_choice_the_subject_selects(model):
    """Each choice form, and default; 200..255 compares unsigned."""
    seen = set()
    for seed in range(1, 61):
        result, calls = _run(model, "T", seed)
        assert result.verdict == "ok", result.error
        assert len(calls) == 2, calls
        sel, arm = calls
        assert arm == _want(sel), (seed, calls)
        seen.add(arm)
    assert {13, 14} <= seen and len(seen) >= 4, seen


def test_activity_match_with_no_match_and_no_default_is_an_error(model):
    """11.4.6 g: it used to run nothing, silently."""
    bad = 0
    for seed in range(1, 21):
        calls = []
        entry = next(i for i, co in enumerate(model.coros) if co.name == "NoDefault")
        try:
            result, _ = bc_session.run(model, entry, seed, out=lambda line: None,
                                       bindings={"pss_top::probe": calls.append})
            err = None if result.verdict == "ok" else str(result.error)
        except Exception as e:      # the VM's error, raised out of the run
            err = str(e)
        if calls[0] == 1:
            bad += 1
            assert err is not None and "11.4.6" in err, err
        else:
            assert err is None, err
            assert calls == [0, 10]
    assert bad, "sel was 0 on every seed: the no-match path was never taken"
