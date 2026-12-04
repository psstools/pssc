"""F8.4a: a ``with`` inside an activity loop (``repeat`` or ``foreach`` over a
fixed-size array) reads the loop's index, and subscripts an array of the
parent action by it (the index is pinned per iteration; ``arr[j]`` chooses
among the elements); a foreach iterator reads as ``arr[<index>]``.

F8.4b: ``aa[i]`` over a handle array traverses the element the index picks at
run time (each element is its own node of the action tree)."""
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
  action T_index { activity { repeat (j : 3) { do A with { x == j; }; } } }
  action T_elem {
    rand bit[8] arr[3];
    constraint { arr[0] == 10; arr[1] == 20; arr[2] == 30; }
    activity { repeat (j : 3) { do A with { x == arr[j] + j; }; } }
  }
  action T_free {
    rand bit[8] arr[4];
    constraint { arr[0] < arr[1]; arr[1] < arr[2]; arr[2] < arr[3]; }
    activity { repeat (j : 4) { do A with { x == arr[j]; }; } }
  }
  action T_foreach {
    rand bit[8] arr[3];
    constraint { arr[0] == 7; arr[1] == 8; arr[2] == 9; }
    activity { foreach (arr[j]) { do A with { x == arr[j]; }; } }
  }
  action T_foreach_iter {
    rand bit[8] arr[3];
    constraint { arr[0] == 4; arr[1] == 5; arr[2] == 6; }
    activity { foreach (e : arr) { do A with { x == e; }; } }
  }
  action T_foreach_both {
    rand bit[8] arr[3];
    constraint { arr[0] == 40; arr[1] == 50; arr[2] == 60; }
    activity { foreach (e : arr[j]) { do A with { x == e + j; }; } }
  }
  action T_harr {
    A aa[3];
    constraint { aa[0].x == 1; aa[1].x == 2; aa[2].x == 3; }
    activity { repeat (i : 3) { aa[i]; } }
  }
  action T_harr_rev {
    A aa[3];
    constraint { aa[0].x == 1; aa[1].x == 2; aa[2].x == 3; }
    activity { repeat (i : 3) { aa[2 - i]; } }
  }
  action T_harr_with {
    A aa[3];
    activity { repeat (i : 3) { aa[i] with { x == i + 5; }; } }
  }
  action T_harr_foreach {
    A aa[3];
    constraint { aa[0].x == 4; aa[1].x == 5; aa[2].x == 6; }
    activity { foreach (h : aa) { h; } }
  }
  action T_harr_whole {
    A aa[3];
    constraint { aa[0].x == 4; aa[1].x == 5; aa[2].x == 6; }
    activity { aa; }
  }
  action T_harr_whole_par {
    A aa[3];
    constraint { aa[0].x == 4; aa[1].x == 5; aa[2].x == 6; }
    activity { parallel { aa; } }
  }
  action T_harr_whole_sched {
    A aa[3];
    constraint { aa[0].x == 4; aa[1].x == 5; aa[2].x == 6; }
    activity { schedule { aa; } }
  }
  action T_harr_whole_select {
    A aa[3];
    constraint { aa[0].x == 4; aa[1].x == 5; aa[2].x == 6; }
    activity { select { do A with { x == 9; }; [2]: aa; } }
  }
  action T_harr_chain {
    A aa[4];
    constraint { aa[0].x < aa[1].x; aa[1].x < aa[2].x; aa[2].x < aa[3].x;
                 aa[3].x < 8; }
    activity { repeat (i : 4) { aa[i]; } }
  }
  action T_harr_chain_foreach {
    A aa[4];
    constraint { aa[0].x < aa[1].x; aa[1].x < aa[2].x; aa[2].x < aa[3].x;
                 aa[3].x < 8; }
    activity { foreach (aa[i]) { aa[i]; } }
  }
  action T_harr_chain_iter {
    A aa[4];
    constraint { aa[0].x < aa[1].x; aa[1].x < aa[2].x; aa[2].x < aa[3].x;
                 aa[3].x < 8; }
    activity { foreach (h : aa) { h; } }
  }
  list<bit[8]> cl;
  exec init_down { cl.push_back(11); cl.push_back(12); }
  action T_list {
    list<bit[8]> lst;
    exec pre_solve { lst.push_back(3); lst.push_back(1); lst.push_back(2); }
    activity { foreach (e : lst) { do A with { x == e; }; } }
  }
  action T_list_idx {
    list<bit[8]> lst;
    exec pre_solve { lst.push_back(3); lst.push_back(1); }
    activity { foreach (e : lst[j]) { do A with { x == e + j * 10; }; } }
  }
  action T_list_empty {
    list<bit[8]> lst;
    activity { foreach (e : lst) { do A with { x == e; }; } }
  }
  action T_set {
    set<bit[8]> s;
    exec pre_solve { s.insert(5); s.insert(3); s.insert(5); s.insert(9); }
    activity { foreach (e : s) { do A with { x == e; }; } }
  }
  action T_set_empty {
    set<bit[8]> s;
    activity { foreach (e : s) { do A with { x == e; }; } }
  }
  action T_comp_list {
    activity { foreach (e : comp.cl) { do A with { x == e; }; } }
  }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    p = tmp_path_factory.mktemp("loops") / "m.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", debug=True)


def _run(model, action, seed=1):
    calls = []
    entry = next(i for i, c in enumerate(model.coros) if c.name == action)
    result, _ = bc_session.run(model, entry, seed, out=lambda line: None,
                               bindings={"pss_top::probe": calls.append})
    assert result.verdict == "ok", result.error
    return calls


def test_a_with_reads_the_loop_index(model):
    assert _run(model, "T_index") == [0, 1, 2]


def test_a_with_subscripts_a_parent_array_by_the_index(model):
    assert _run(model, "T_elem") == [10, 21, 32]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_elements_read_are_the_parents_solved_values(model, seed):
    xs = _run(model, "T_free", seed)
    assert len(xs) == 4 and xs == sorted(set(xs))


def test_foreach_traverses_once_per_element(model):
    assert _run(model, "T_foreach") == [7, 8, 9]


def test_foreach_iterator_reads_the_element(model):
    assert _run(model, "T_foreach_iter") == [4, 5, 6]


def test_foreach_iterator_and_index(model):
    assert _run(model, "T_foreach_both") == [40, 51, 62]


def test_a_computed_index_traverses_that_element(model):
    assert _run(model, "T_harr") == [1, 2, 3]


def test_a_computed_index_can_be_an_expression(model):
    assert _run(model, "T_harr_rev") == [3, 2, 1]


def test_a_picked_element_takes_a_with_on_the_index(model):
    assert _run(model, "T_harr_with") == [5, 6, 7]


@pytest.mark.parametrize("action,want", [
    ("T_list", [3, 1, 2]), ("T_list_idx", [3, 11]), ("T_list_empty", []),
    ("T_comp_list", [11, 12]), ("T_set", [5, 3, 9]), ("T_set_empty", [])])
def test_foreach_over_a_list_traverses_once_per_element(model, action, want):
    """ACT-CF.7: the loop runs the list's (or set's) run-time size; the
    iterator and index read the element and its position (a set's in
    insertion order)."""
    assert _run(model, action) == want


def test_foreach_over_a_handle_array_traverses_each_element(model):
    assert _run(model, "T_harr_foreach") == [4, 5, 6]


def test_a_whole_handle_array_traverses_its_elements_in_order(model):
    # LRM 12.3.2, Table 21: `aa;` in a sequence is aa[0]; aa[1]; aa[2];
    assert _run(model, "T_harr_whole") == [4, 5, 6]


@pytest.mark.parametrize("action", ["T_harr_whole_par", "T_harr_whole_sched"])
def test_a_whole_handle_array_in_parallel_traverses_every_element(model, action):
    assert sorted(_run(model, action)) == [4, 5, 6]


def test_a_whole_handle_array_in_select_traverses_one_element(model):
    # Table 21: one element is selected at random and traversed; the
    # weight is given to each element (LRM 12.4.4 d, Example 83).
    seen = set()
    for seed in range(1, 41):
        xs = _run(model, "T_harr_whole_select", seed)
        assert len(xs) == 1, xs
        seen.add(xs[0])
    assert seen == {4, 5, 6, 9}


@pytest.mark.parametrize("trav,msg", [
    ("aa with { 1 == 1; }", "on the whole handle array 'aa' is not allowed"),
    ("aa with { comp == comp; }", "on the whole handle array 'aa' is not allowed"),
    # A field of the element is left unbound by the linker: still located.
    ("aa with { x == 1; }", "'x' was left unbound"),
    ("aa {.x = 1};", "'x' was left unbound"),
])
def test_a_with_on_a_whole_handle_array_is_refused(tmp_path, trav, msg):
    # LRM 12.3.2 / ACT-HARR.5: only an element takes a `with` or initializer.
    p = tmp_path / "w.pss"
    p.write_text("component pss_top { action A { rand bit[8] x; }\n"
                 "  action T { A aa[3];\n"
                 "    activity { %s } } }\n" % trav)
    try:
        errs = driver.translate(
            [str(x) for x in sources.all_sources([str(p)])]).errors
    except driver.CompileError as e:
        errs = e.errors
    assert any("w.pss:3:" in e and msg in e for e in errs), errs


@pytest.mark.parametrize("action", ["T_harr_chain", "T_harr_chain_foreach",
                                    "T_harr_chain_iter"])
@pytest.mark.parametrize("seed", range(1, 9))
def test_elements_picked_by_a_loop_keep_their_constraints(model, action, seed):
    # Each element is its own node: one picked on a later iteration is
    # solved against those committed before it (a loop body's nodes are
    # reset on each iteration, so the loop is unrolled onto its elements).
    xs = _run(model, action, seed)
    assert len(xs) == 4 and xs == sorted(set(xs)) and xs[-1] < 8, xs


def test_a_loop_picking_elements_needs_a_constant_count(tmp_path):
    p = tmp_path / "n.pss"
    p.write_text("component pss_top { action A { }\n"
                 "  action T { rand bit[2] n; A aa[3];\n"
                 "    activity { repeat (i : n) { aa[i]; } } } }\n")
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    with pytest.raises(Exception, match="must have a constant count"):
        bc_session.lower(c, "pss_top")


def test_a_loop_past_the_end_of_a_handle_array_is_refused(tmp_path):
    p = tmp_path / "o.pss"
    p.write_text("component pss_top { action A { }\n"
                 "  action T { A aa[3]; activity { repeat (i : 4) { aa[i]; } } } }\n")
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    with pytest.raises(Exception, match="runs past the end of the handle array 'aa'"):
        bc_session.lower(c, "pss_top")


NATIVE = """\
import function void probe(int x);
component pss_top {
  action A { rand bit[8] x; exec body { probe(x); } }
  action T_fe {
    rand bit[8] arr[3];
    constraint { arr[0] == 7; arr[1] == 8; arr[2] == 9; }
    activity { foreach (e : arr[j]) { do A with { x == e + j; }; } }
  }
  action T_ha {
    A aa[3];
    constraint { aa[0].x == 1; aa[1].x == 2; aa[2].x == 3; }
    activity { repeat (i : 3) { aa[2 - i]; } }
  }
}
"""


def test_foreach_runs_the_same_on_the_c_engine(tmp_path):
    pytest.importorskip("zuspec.rt.eng.host")
    from zuspec.be.bc.interp.extern import ImportProvider, Memory

    class Log(ImportProvider):
        def __init__(self):
            self.xs = []

        def call(self, fn_id, args):
            self.xs.append(args[0])
            return 0

    p = tmp_path / "n.pss"
    p.write_text(NATIVE)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top", functions=["*"])
    for name, want in (("T_fe", [7, 9, 11]), ("T_ha", [3, 2, 1])):
        entry = next(i for i, co in enumerate(m.coros) if co.name == name)
        for engine in ("py", "c"):
            log = Log()
            s = bc_session.Session(m, seed=1, memory=Memory(), imports=log, engine=engine)
            s.run_entry(entry, name)
            assert log.xs == want, (name, engine)
