"""Multi-dimensional component arrays on bc (4b2: COMP.5, PSS 3.1, LRM Ex 49).

`codec_c codecs[3][2]` places six instances, `codecs[0][0]` .. `codecs[2][1]`
in row-major order. Before 4b2 the layout unwrapped one array level, so the
element type was not found and a traversal of `codec_c::A` was refused as
"not instantiated under 'pss_top'".
"""
import pytest

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_activity_bc_runs import trace

_SRC = """\
import std_pkg::*;
component codec_c {
    bit[8] id;
    function bit[8] twice() { return id * 2; }
    action A { exec body { message(NONE, "A%%d", comp.id); } }
}
component pss_top {
    codec_c codecs[3][2];
    exec init_down { %s }
    action T { activity { %s } }
}
"""

_IDS = "foreach (codecs[i]) { foreach (codecs[i][j]) { codecs[i][j].id = i * 10 + j; } }"


def _run(body, init=_IDS):
    return trace(_SRC % (init, body))


@pytest.mark.parametrize("body,want", [
    ("do codec_c::A with { comp == this.comp.codecs[2][1]; };", ["A21"]),
    ("do codec_c::A with { comp == this.comp.codecs[1][0]; };"
     " do codec_c::A with { comp == this.comp.codecs[0][1]; };", ["A10", "A1"]),
])
def test_comp_names_one_element(body, want):
    assert _run(body) == want


def test_every_element_is_an_instance():
    got = set()
    for seed in range(12):
        got |= set(trace(_SRC % (_IDS, "repeat (6) { do codec_c::A; }"), seed=seed))
    assert got == {"A0", "A1", "A10", "A11", "A20", "A21"}


@pytest.mark.parametrize("init", [
    "repeat (i : 3) { repeat (j : 2) { codecs[i][j].id = i * 10 + j; } }",
    "foreach (codecs[i]) { repeat (j : 2) { codecs[i][j].id = i * 10 + j; } }",
    "codecs[2][1].id = 21;",
])
def test_elements_are_reached_by_constant_and_loop_indices(init):
    assert _run("do codec_c::A with { comp == this.comp.codecs[2][1]; };", init) == ["A21"]


@pytest.mark.parametrize("init,msg", [
    ("codecs[3][0].id = 1;", "index 3 is out of bounds of component array 'codecs'"),
    ("codecs[0][0][0].id = 1;", "'codecs' has 2 dimensions; 3 subscripts were given"),
])
def test_bad_subscripts_are_refused(init, msg):
    with pytest.raises(Exception, match=msg.replace("[", r"\[")):
        _run("do codec_c::A;", init)


def test_a_row_is_not_an_instance_for_comp():
    with pytest.raises(UnsupportedConstructError, match="not a component instance"):
        _run("do codec_c::A with { comp == this.comp.codecs[1]; };")


def test_a_function_of_an_element_runs_in_that_instance():
    init = "codecs[1][0].id = 5; codecs[2][1].id = codecs[1][0].twice();"
    assert _run("do codec_c::A with { comp == this.comp.codecs[2][1]; };", init) == ["A10"]
