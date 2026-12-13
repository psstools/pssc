"""Paths into label arrays and named sub-activities (replicate design §3.4, P3).

Each test reads a node through its labeled path and checks the value the
path reaches, so a path that resolves to the wrong copy fails.
"""
import pytest

from .test_replicate_gaps import _traces

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_THEN = "{ do P with { v == 0; }; }"


@pytest.mark.parametrize("t,taken", [
    # a copy of a label array, the replicate under parallel (P3.1)
    ("activity { parallel { replicate (2) R[]: { p: do P; } }"
     " if (R[1].p.v == 12) %s } constraint R[1].p.v == 12;" % _THEN, True),
    # the other copy: the path must not reach R[1]
    ("activity { parallel { replicate (2) R[]: { p: do P; } }"
     " if (R[0].p.v == 12) %s } constraint R[1].p.v == 12;"
     " constraint R[0].p.v != 12;" % _THEN, False),
    # labeled blocks, sequential and nested (general to labels, 11.8.3)
    ("activity { L: { p: do P; } if (L.p.v == 7) %s }"
     " constraint L.p.v == 7;" % _THEN, True),
    ("activity { M: { L: { p: do P; } } if (M.L.p.v == 7) %s }"
     " constraint M.L.p.v == 7;" % _THEN, True),
    ("activity { L: parallel { p: do P; } if (L.p.v == 7) %s }"
     " constraint L.p.v == 7;" % _THEN, True),
    # a labeled replicate's copies, through the outer label
    ("activity { L: replicate (2) R[]: { p: do P; }"
     " if (L.R[1].p.v == 9) %s } constraint L.R[1].p.v == 9;" % _THEN, True),
])
def test_if_reads_a_labeled_path(t, taken):
    """The `if` is taken exactly when the path reaches the constrained node."""
    nodes = 2 if "(2)" in t else 1
    for r in _traces(t, seeds=range(6)):
        assert len(r) == nodes + taken, r
        if taken:
            assert r[-1] == 0, r


def test_if_in_a_parallel_branch_reads_its_own_handle():
    t = ("activity { parallel { { p: do P with { v == 9; };"
         " if (p.v > 7) %s } } }" % _THEN)
    assert all(r == [9, 0] for r in _traces(t, seeds=range(6)))


# --- a copy chosen by a variable index, R[k] (P3.2) --------------------------

@pytest.mark.parametrize("k", [0, 1, 2])
def test_constraint_on_a_variable_copy(k):
    """`R[k].p.v == 6` constrains exactly copy k."""
    t = ("rand bit[2] k; constraint k == %d;"
         " activity { replicate (3) R[]: { p: do P; } }"
         " constraint R[k].p.v == 6; constraint 6 != R[0].p.v || k == 0;"
         " constraint 6 != R[1].p.v || k == 1; constraint 6 != R[2].p.v || k == 2;"
         % k)
    for r in _traces(t, seeds=range(4)):
        assert [i for i, v in enumerate(r) if v == 6] == [k], r


def test_constraint_on_a_variable_copy_through_a_label():
    t = ("rand bit[1] k; activity { L: replicate (2) R[]: { p: do P; } }"
         " constraint L.R[k].p.v == 7; constraint k == 1;")
    for r in _traces(t, seeds=range(4)):
        assert r[1] == 7, r


def test_variable_copy_past_the_end_cannot_be_solved():
    """A reference to copy k implies the copy exists (design D3)."""
    t = ("rand bit[2] k; constraint k == 3;"
         " activity { replicate (3) R[]: { p: do P; } } constraint R[k].p.v == 6;")
    with pytest.raises(Exception, match="satisfy the constraints"):
        _traces(t, seeds=range(1))


@pytest.mark.parametrize("k,taken", [(1, True), (0, False)])
def test_if_reads_a_variable_copy(k, taken):
    """`if (R[k].p.v ...)` dispatches on k at run time."""
    t = ("rand bit[1] k; constraint k == %d;"
         " activity { replicate (2) R[]: { p: do P; } if (R[k].p.v == 12) %s }"
         " constraint R[1].p.v == 12; constraint R[0].p.v != 12;" % (k, _THEN))
    for r in _traces(t, seeds=range(4)):
        assert len(r) == 2 + taken, r


# --- P3.3: R.size() -----------------------------------------------------------

@pytest.mark.parametrize("n", [1, 3])
def test_if_reads_the_size_of_a_label_array(n):
    """`R.size()` in an `if` is the replicate count."""
    t = ("activity { replicate (%d) R[]: { p: do P; }"
         " if (R.size() == 3) %s }" % (n, _THEN))
    for r in _traces(t, seeds=range(4)):
        assert len(r) == n + (n == 3), r


def test_size_of_a_label_array_through_a_label():
    t = ("activity { L: { replicate (2) R[]: { p: do P; } }"
         " if (L.R.size() == 2) %s }" % _THEN)
    for r in _traces(t, seeds=range(4)):
        assert len(r) == 3, r


def test_constraint_reads_the_size_of_a_label_array():
    """`R.size()` in a constraint is the replicate count."""
    t = ("activity { replicate (3) R[]: { p: do P; }"
         " do P with { v == R.size() + 4; }; }")
    for r in _traces(t, seeds=range(4)):
        assert r[-1] == 7, r


def test_size_of_a_labeled_block_is_refused():
    """Only a label array has a size; a plain label does not."""
    t = "activity { L: { p: do P; } if (L.size() == 1) %s }" % _THEN
    with pytest.raises(Exception, match="no member named 'size'"):
        _traces(t, seeds=range(1))


def test_size_of_a_label_array_of_one_statement():
    t = "activity { replicate (2) R[]: do P; if (R.size() == 2) %s }" % _THEN
    for r in _traces(t, seeds=range(4)):
        assert len(r) == 3, r


# --- P3.4: foreach (R[i]) in a constraint -------------------------------------

def test_foreach_over_a_label_array_through_a_label():
    t = ("activity { L: { replicate (3) R[]: { p: do P; } } }"
         " constraint foreach (L.R[i]) { L.R[i].p.v == i + 4; }")
    assert all(r == [4, 5, 6] for r in _traces(t, seeds=range(3)))


def test_foreach_over_a_label_array_relates_neighbouring_copies():
    """`if (i > 0)` drops the first copy's `R[-1]`; the rest increase."""
    t = ("activity { replicate (4) R[]: { p: do P; } }"
         " constraint foreach (R[i]) { if (i > 0) { R[i].p.v > R[i-1].p.v; } }")
    for r in _traces(t, seeds=range(4)):
        assert len(r) == 4 and r == sorted(set(r)), r


def test_foreach_over_a_label_array_in_a_constraint_block():
    t = ("activity { replicate (2) R[]: { p: do P; } }"
         " constraint { foreach (R[i]) { R[i].p.v == i + 1; } }")
    assert all(r == [1, 2] for r in _traces(t, seeds=range(3)))


# --- P3.5: a constraint written before the activity -------------------------

@pytest.mark.parametrize("t, want", [
    ("constraint L.R[0].p.v == 3; activity { L: { replicate (2) R[]: { p: do P; } } }", 3),
    ("constraint foreach (R[i]) { R[i].p.v == i + 7; }"
     " activity { replicate (2) R[]: { p: do P; } }", 7),
])
def test_constraint_before_the_activity_reaches_a_copy(t, want):
    assert all(r[0] == want for r in _traces(t, seeds=range(3)))


# --- P4.2: a bounded (rand count) label array sees only its live copies ------

_B = "rand bit[3] n; constraint n in [1..3];"


def test_bounded_size_is_the_count():
    t = (_B + " activity { replicate (n) R[]: { p: do P with { v == 1; }; }"
         " if (R.size() == n) { do P with { v == 11; }; } }")
    rs = _traces(t)
    assert all(r[-1] == 11 and r[:-1] == [1] * (len(r) - 1) for r in rs), rs
    assert {len(r) for r in rs} == {2, 3, 4}


def test_bounded_size_in_a_constraint_sets_the_count():
    t = (_B + " activity { replicate (n) R[]: { p: do P; } }"
         " constraint R.size() == 2;")
    assert all(len(r) == 2 for r in _traces(t))


def test_bounded_foreach_covers_only_live_copies():
    t = (_B + " activity { replicate (n) R[]: { p: do P; } }"
         " constraint foreach (R[i]) { R[i].p.v == i + 1; }")
    rs = _traces(t)
    assert all(r == list(range(1, len(r) + 1)) for r in rs), rs
    assert {len(r) for r in rs} == {1, 2, 3}


def test_bounded_variable_copy_is_a_live_copy():
    t = (_B + " rand bit[2] j;"
         " activity { replicate (n) R[]: { p: do P; } }"
         " constraint R[j].p.v == 7;")
    rs = _traces(t)
    assert all(7 in r for r in rs), rs
    assert {len(r) for r in rs} == {1, 2, 3}
