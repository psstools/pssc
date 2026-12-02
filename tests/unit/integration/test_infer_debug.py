"""An inference that fails says why (docs/design/inference-debug.md).

Each model fails on purpose, and its message must name the actions, the
constraints and the lines that rule inference out -- not only where the
search stopped. Calibrated: before the explanations, each of the first six
tests here failed.
"""
from __future__ import annotations

import re

import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.activation import ScopeUnsatError

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _fail(src, seed=1) -> str:
    model = _lower(src)
    with pytest.raises(ScopeUnsatError) as ei:
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lambda s: None)
    return str(ei.value)


def _lines(msg) -> set:
    return {int(n) for n in re.findall(r"\.pss:(\d+)", msg)}


BUF_CONTRA = """\
buffer b_s { rand bit[8] n; }
component pss_top {
  pool b_s p; bind p *;
  action prod { output b_s o; constraint o.n < 64; }
  action cons { input b_s i; constraint i.n > 100; }
  action T { activity { do cons; } }
}
"""


@pytest.mark.xfail(strict=True, reason="an arrangement of shapes names no conflict yet "
                   "(scenario-shapes 5.2a-d: the arrangement's why); the hidden tree did")
def test_a_producer_that_never_fits_names_both_sides():
    msg = _fail(BUF_CONTRA)
    assert "pss_top::prod" in msg
    assert "o.n < 64" in msg and "i.n > 100" in msg
    assert _lines(msg) >= {4, 5}


BUF_CHAIN = """\
buffer raw_s { rand bit[8] n; }
buffer mid_s { rand bit[8] n; }
buffer fin_s { rand bit[8] n; }
component pss_top {
  pool raw_s r; bind r *;
  pool mid_s m; bind m *;
  pool fin_s f; bind f *;
  action src  { output raw_s o; constraint o.n < 10; }
  action xf1  { input raw_s i; output mid_s o; constraint o.n == i.n + 1; }
  action xf2  { input mid_s i; output fin_s o; constraint i.n > 50; }
  action cons { input fin_s i; }
  action T { activity { do cons; } }
}
"""


@pytest.mark.xfail(strict=True, reason="an arrangement of shapes names no conflict yet "
                   "(scenario-shapes 5.2a-d: the arrangement's why); the hidden tree did")
def test_a_chain_that_fails_two_levels_down_names_every_link():
    # src makes < 10, xf1 adds one, xf2 needs > 50: the conflict is the
    # chain's, not xf1's input alone
    msg = _fail(BUF_CHAIN)
    assert _lines(msg) >= {8, 9, 10}
    assert "o.n < 10" in msg and "i.n > 50" in msg
    assert "pss_top::cons <- pss_top::xf2 <- pss_top::xf1 <- pss_top::src" in msg


STATE_UNREACH = """\
state s_s { rand bit[4] lvl; constraint initial -> lvl == 0; }
component pss_top {
  pool s_s p; bind p *;
  action up   { input s_s a; output s_s b; constraint b.lvl == a.lvl + 1; constraint a.lvl < 5; }
  action need { input s_s a; constraint a.lvl == 9; }
  action T { activity { do need; } }
}
"""


def test_an_unreachable_state_says_what_is_reachable_and_what_blocks():
    msg = _fail(STATE_UNREACH)
    assert "ConstraintImplies" not in msg
    assert "lvl reaches 0..5" in msg
    assert re.search(r"pss_top::up: no step from lvl=5: a\.lvl < 5 \([^)]*\.pss:4\)", msg), msg
    assert "a.lvl == 9" in msg and 5 in _lines(msg)


STATE_GUARD = """\
state s_s { rand bit[4] lvl; rand bool en; constraint initial -> (lvl == 0 && !en); }
component pss_top {
  pool s_s p; bind p *;
  action enable { input s_s a; output s_s b; constraint b.en; constraint b.lvl == a.lvl; constraint a.lvl > 3; }
  action up     { input s_s a; output s_s b; constraint a.en; constraint b.en == a.en; constraint b.lvl == a.lvl + 1; }
  action need { input s_s a; constraint a.lvl == 6; }
  action T { activity { do need; } }
}
"""


def test_writers_that_wait_on_each_other_are_both_named():
    msg = _fail(STATE_GUARD)
    assert "lvl reaches 0" in msg and "en reaches 0" in msg
    assert re.search(r"pss_top::enable: no step from lvl=0, en=0: a\.lvl > 3", msg), msg
    assert re.search(r"pss_top::up: no step from lvl=0, en=0: a\.en\b", msg), msg


def test_an_implication_is_printed_as_written():
    from zuspec.be.bc.interp.activation import describe
    from zuspec.ir.core import constraint as C, expr as E

    x = E.ExprRefField(base=None, index=0)
    c = C.ConstraintImplies(
        antecedent=E.ExprBin(lhs=x, op=E.BinOp.Gt, rhs=E.ExprConstant(value=1)),
        body=[C.ConstraintExpr(expr=E.ExprBin(lhs=x, op=E.BinOp.Lt, rhs=E.ExprConstant(value=5)))])
    assert describe(c, ["a.x"]) == "a.x > 1 -> a.x < 5"


def test_a_conflict_with_the_current_state_names_the_value():
    # need's own constraint conflicts only with the state it reads now
    msg = _fail(STATE_UNREACH)
    assert "given #0.a.lvl=0" in msg


def test_a_planner_past_its_limits_says_which(monkeypatch):
    from zuspec.be.bc.interp import state_chain
    monkeypatch.setattr(state_chain, "MAX_STATES", 2)
    msg = _fail(STATE_UNREACH)
    assert "the writer planner stopped past its limits" in msg
    assert "MAX_STATES 2" in msg
