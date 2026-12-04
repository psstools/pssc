"""The run-time join of ``join_none`` and ``join_first(N)``, on ``parallel``
and ``schedule`` (LRM 11.3.6 c/d; plan step 4n; ACT-JOIN.4/5/6).

A branch ``sequence { do A; do A; do A; }`` takes three scheduling turns,
``do B`` one, so the trace shows where the statement after the block (``do
C``) starts relative to the branches' ends.

Calibrated: with ``_op_join`` (be-bc interp/ops_orch.py) joining every live
child whatever ``imm`` says, the four ``join_first(1)`` cases fail (C comes
last). Before 4n, a satisfied ``join_first`` cancelled the branches still
running, on pyvm and on C: ``join_first(1) { sequence { do A; do A; do A; }
do B; } do C;`` ran ``A B C`` -- the two later A's never ran; restoring that
fails the join_first cases here on both engines.
"""
import pytest

from .test_bc_join_scope import _model, _run

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_AAA = "sequence { do A; do A; do A; }"


def _check(trace, joined_last, a=3, b=1):
    """C starts after the branches ``joined_last`` names end; every branch
    runs to its end (none is cancelled)."""
    t = trace.split()
    assert t.count("A") == a and t.count("B") == b and t.count("C") == 1, trace
    c = t.index("C")
    if joined_last is None:
        return c
    last = max(i for i, x in enumerate(t) if x == joined_last)
    assert last < c, trace
    return c


# (body, the trace on pyvm, what C must follow, A's still to run after C)
_CASES = {
    "par_all": (f"parallel {{ {_AAA} do B; }} do C;", "A B A A C", "A", 0),
    "par_none": (f"parallel join_none {{ {_AAA} do B; }} do C;", "C A B A A", None, 3),
    "par_first1": (f"parallel join_first(1) {{ {_AAA} do B; }} do C;",
                   "A B A C A", "B", 1),
    "par_first2": (f"parallel join_first(2) {{ {_AAA} do B; "
                   "sequence { do B; do B; } } do C;", "A B B A B A C", "B", 0),
    "par_first0": (f"parallel join_first(0) {{ {_AAA} do B; }} do C;",
                   "C A B A A", None, 3),
    "sched_none": (f"schedule join_none {{ {_AAA} do B; }} do C;", "C A B A A", None, 3),
    "sched_first1": (f"schedule join_first(1) {{ {_AAA} do B; }} do C;",
                     "A B A C A", "B", 1),
}


def _b_count(body):
    return body.count("do B")


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
@pytest.mark.parametrize("case", list(_CASES))
def test_the_next_statement_waits_only_for_the_join(case, image):
    body, want, after, a_later = _CASES[case]
    got = _run(_model(body, image=image))
    c = _check(got, after, b=_b_count(body))
    assert got.split()[c + 1:].count("A") == a_later, got
    assert got == want


@pytest.mark.parametrize("case", list(_CASES))
def test_the_c_engine_joins_the_same(case):
    from . import act_sweep
    body, want = _CASES[case][:2]
    lines, exc = act_sweep.run_c(_model(body), 1, 0)
    assert exc is None
    assert " ".join(x.strip() for x in lines if x.strip()) == want


@pytest.mark.parametrize("kind", ["parallel", "schedule"])
def test_the_surplus_of_join_first_ends_with_its_block(kind):
    """The branches join_first leaves running are joined at the end of the
    containing sequence (ACT-JOIN.7), so C after it comes last."""
    body = f"sequence {{ {kind} join_first(1) {{ {_AAA} do B; }} }} do C;"
    assert _run(_model(body)) == "A B A A C"
