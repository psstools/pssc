"""A replicate count must be known when the scenario is solved (LRM
11.5.1.1 d, design E-d): one that reads an attribute an exec block assigns
at run time is refused; a ``repeat`` count may read it."""
import pytest

from .test_replicate_gaps import _lower, _src

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


@pytest.mark.parametrize("t", [
    "Q q; activity { q; replicate (q.n) { do P; } }",
    "Q q; activity { q; replicate (q.n + 1) R[]: { p: do P; } }",
    "Q q; activity { q; sequence { replicate (i : q.n) { do P; } } }",
])
def test_count_assigned_at_run_time_is_refused(t):
    with pytest.raises(Exception, match=r"replicate count reads 'q\.n', which exec body "
                                         r"of 'Q' assigns at run time.*11\.5\.1\.1 d"):
        _lower(_src(t))


@pytest.mark.parametrize("t", [
    "Q q; activity { q; repeat (q.n) { do P; } }",
    "Q q; activity { replicate (q.n) { do P; } q; }",
    "P p; activity { p; replicate (p.v) { do P; } }",
])
def test_count_known_at_solve_time_is_accepted(t):
    assert _lower(_src(t))
