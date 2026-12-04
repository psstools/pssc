"""`soft` and `dist` reach the IR as statements of their constraint block
(plan F3.1), not as a note that something was left out.

``StmtSoft`` keeps the expression; ``StmtDist`` keeps the target and each
item's value or range, weight and operator (``DistWeight.per_value`` is True
for ``:/``, the weight divided across the range, as in the SV backend). The
solver lowering takes a top-level ``soft`` (F3.2, test_bc_soft_priority.py) and
``dist`` (F3.3, test_bc_dist.py), and refuses either under a condition, by line.

PSS has no ``solve ... before`` (``solve`` is only an exec kind in the
grammar), so there is nothing of it to translate.
"""
import os
import tempfile

import pytest

import pssc
from pssc.ast2ir import AstToIrTranslator
from zuspec.ir import core as ir

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _translate(src: str):
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        return AstToIrTranslator().translate(parser.link())
    finally:
        os.unlink(fname)


def _block(body: str, name="c"):
    ctx = _translate("component pss_top { action A { rand bit[8] x; rand bit[8] y; "
                     "constraint %s { %s } } }" % (name, body))
    assert not ctx.errors, ctx.errors
    fns = [f for f in ctx.type_map["pss_top::A"].functions if f.name == name]
    assert len(fns) == 1
    assert fns[0].metadata == {"_is_constraint": True}
    return fns[0].body


def _const(e):
    assert isinstance(e, ir.ExprConstant), e
    return e.value


def test_soft_keeps_its_expression_and_line():
    (s,) = _block("soft x == 3;")
    assert isinstance(s, ir.StmtSoft)
    assert isinstance(s.expr, ir.ExprBin) and s.expr.op is ir.BinOp.Eq
    assert _const(s.expr.rhs) == 3
    assert s.loc is not None and s.loc.line == 1


def test_softs_keep_declaration_order_among_hard_constraints():
    body = _block("soft x == 1; x < 10; soft x == 2;")
    assert [type(s).__name__ for s in body] == ["StmtSoft", "StmtExpr", "StmtSoft"]
    assert [_const(body[i].expr.rhs) for i in (0, 2)] == [1, 2]


def test_dist_items_keep_value_range_weight_and_operator():
    (d,) = _block("dist x in [1 := 10, 2..4 :/ 30, 5];")
    assert isinstance(d, ir.StmtDist)
    assert d.target is not None
    got = [(_const(w.rng.lower),
            None if w.rng.upper is None else _const(w.rng.upper),
            None if w.weight is None else _const(w.weight),
            w.per_value) for w in d.weights]
    assert got == [(1, None, 10, False), (2, 4, 30, True), (5, None, None, False)]


def test_soft_and_dist_nest_under_if_and_implication():
    (i,) = _block("if (y > 1) { soft x == 1; } else { dist x in [0..3]; }")
    assert [type(s).__name__ for s in i.body] == ["StmtSoft"]
    assert [type(s).__name__ for s in i.orelse] == ["StmtDist"]


def test_dist_in_a_with_block_translates():
    ctx = _translate("component pss_top { action B { rand bit[4] x; } "
                     "action A { B b1; activity { b1 with { dist x in [0..3]; }; } } }")
    assert not ctx.errors, ctx.errors


def test_dist_under_if_in_a_with_block_is_still_an_error():
    ctx = _translate("component pss_top { action B { rand bit[4] x; } "
                     "action A { B b1; activity { b1 with { "
                     "if (x > 1) { dist x in [0..3]; } }; } } }")
    assert any("'dist' under 'if' inside an inline 'with' constraint" in e
               for e in ctx.errors), ctx.errors


@pytest.mark.parametrize("body,kind", [("if (x > 1) { dist x in [0..3 := 1]; }", "dist"),
                                       ("foreach (a[i]) { dist x in [0..3]; }", "dist")])
def test_the_solver_lowering_refuses_them_by_name(body, kind):
    from zuspec.ir.core.xf import PSSToScenarioPass
    from zuspec.ir.core.xf.validate import UnsupportedConstructError
    ctx = _translate("component pss_top { action A { rand bit[8] x; rand bit[4] a[2]; "
                     "constraint c1 { x < 10; %s } } }" % body)
    assert not ctx.errors, ctx.errors
    with pytest.raises(UnsupportedConstructError,
                       match=r"'%s' constraint in 'c1' is not supported yet" % kind):
        PSSToScenarioPass(root="pss_top", exports=["A"]).lower(ctx)
