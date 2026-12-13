"""replicate over a handle array declared outside it (design §3.5, E-g′).

Each copy of ``replicate (i : N) { c[e(i)]; }`` traverses its own element;
an element past the array's end, or one traversed by two copies, is refused.
"""
import pytest

from .test_replicate_gaps import _lower, _src, _traces

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


@pytest.mark.parametrize("t", [
    "P c[2]; activity { replicate (i : 2) { c[i]; } }",
    "P c[4]; activity { replicate (i : 3) { c[i+1]; } }",
    "P c[4]; activity { replicate (i : 2) { c[i*2]; c[i*2+1]; } }",
    "P c[4]; activity { replicate (i : 2) R[]: { c[i*2]; c[i*2+1]; } }",
    "P c[4]; activity { parallel { replicate (i : 4) { c[i]; } } }",
    "P c[4]; activity { replicate (i : 2) { repeat (j : 2) { c[i*2+j]; } } }",
    "P c[2]; activity { replicate (1) { c[0]; } }",
])
def test_distinct_elements_are_accepted(t):
    assert _lower(_src(t))


def test_each_copy_runs_its_element():
    t = ("P c[3]; constraint c[0].v == 1; constraint c[1].v == 2;"
         " constraint c[2].v == 3; activity { replicate (i : 3) { c[i]; } }")
    for r in _traces(t, seeds=range(3)):
        assert r == [1, 2, 3], r


@pytest.mark.parametrize("t,k", [
    ("P c[2]; activity { replicate (i : 3) { c[i]; } }", "c[2]"),
    ("P c[4]; activity { replicate (i : 4) { c[i+1]; } }", "c[4]"),
])
def test_element_past_the_end_is_refused(t, k):
    with pytest.raises(Exception, match=r"%s does not exist.*copy" % k.replace("[", r"\[")
                       .replace("]", r"\]")):
        _lower(_src(t))


@pytest.mark.parametrize("t", [
    "P c[2]; activity { replicate (i : 2) { c[0]; } }",
    "P c[4]; activity { replicate (i : 2) { c[i*0]; } }",
    "P c[4]; activity { replicate (2) { if (1 > 0) { c[1]; } } }",
])
def test_same_element_in_two_copies_is_refused(t):
    with pytest.raises(Exception, match=r"traversed by copies 0 and 1.*11\.5\.1\.1 g"):
        _lower(_src(t))
