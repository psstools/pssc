"""A soft constraint over a flow object (4f; CS.45, X.4).

A consumer's soft over its input buffer is relaxable when the object is
picked: a producer's output that breaks it is still consumed. Before the
fix, every form below failed with ``ScopeUnsatError`` ("no object output to
bp@0 so far satisfies buffer input 'i'"): dv-solve answered unsat when a
pinned slot conflicted with a soft and a checkpoint followed the pin (be-bc
``SolveCache.solve`` now takes the plain search for a problem with softs).

The producer's soft wins over the consumer's (LRM 13.1.12): the producer
solves the object first, so a soft over an input ranks below every other.
"""
import pytest

from .test_bc_flow_objects import _runs

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """import std_pkg::*;
component pss_top {
    buffer B { rand bit[4] v; }
    pool B bp; bind bp *;
    action P { output B o; constraint soft o.v == 7;
        exec body { message(NONE, "P %u", o.v); } }
    action C { input B i; constraint soft i.v == @SOFT@;
        exec body { message(NONE, "C %u", i.v); } }
    action T { activity { @ACT@ } }
}"""

_FORMS = {
    "sequence": "do P; do C;",
    "two_consumers": "do P; do C; do C;",
    "bind": "P p; C c; p; c; bind p.o c.i;",
}


def _src(act, soft=9):
    return _SRC.replace("@ACT@", act).replace("@SOFT@", str(soft))


@pytest.mark.parametrize("form", sorted(_FORMS))
def test_a_conflicting_input_soft_still_runs_and_the_producer_wins(form):
    for run in _runs(_src(_FORMS[form]), seeds=range(8)):
        assert [w[1] for w in run] == ["7"] * len(run), run


@pytest.mark.parametrize("form", sorted(_FORMS))
def test_an_agreeing_input_soft_is_kept(form):
    for run in _runs(_src(_FORMS[form], soft=7), seeds=range(4)):
        assert [w[1] for w in run] == ["7"] * len(run), run


def test_an_inferred_producer_runs():
    # `do C;` infers P: the consumer and its object agree on one value
    for run in _runs(_src("do C;"), seeds=range(8)):
        assert run[0][0] == "P" and run[-1][0] == "C"
        assert run[0][1] == run[-1][1], run


@pytest.mark.xfail(strict=True, reason="4f: shape inference solves the consumer before its "
                   "inferred producer, without the producer's softs, so the input's soft wins")
def test_an_inferred_producers_soft_wins():
    for run in _runs(_src("do C;"), seeds=range(4)):
        assert run[0][1] == "7", run
