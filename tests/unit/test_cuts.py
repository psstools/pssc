"""``pssc cuts`` (docs/design/cut-points.md §5): the pieces an export is solved
in, how each scales, and the located construct that merged it."""
import json

import pytest

from pssc import cli, cuts, driver

_CHAIN = """
component pss_top {
  action A { rand bit[16] x; constraint x < 1000; }
  action T {
    A a[%d];
    constraint { %s }
    activity { %s }
  }
}
"""

_HANDLES = """
component pss_top {
  action A { rand bit[16] x; }
  action T {
    A a0; A a1; A a2;
    constraint { a1.x > a0.x; a2.x > a1.x; }
    activity { a0; a1; a2; }
  }
}
"""

_RESOURCE = """
component pss_top {
  resource R { rand bit[8] v; }
  pool[2] R rp;
  bind rp *;
  action A { lock R r; constraint r.v < 10; }
  action B { share R r; constraint r.v > 5; }
  action T { activity { do A; do B; } }
}
"""

_INFER = """
component pss_top {
  buffer D { rand bit[8] x; }
  pool D dp;
  bind dp *;
  action P { output D o; }
  action C { input D i; constraint i.x == 3; }
  action T { activity { do C; } }
}
"""

_FREE = """
component pss_top {
  action A { rand bit[8] x; }
  action T { A a; A b; activity { a; b; } }
}
"""


def _chain(n):
    cons = " ".join("a[%d].x > a[%d].x;" % (i + 1, i) for i in range(n - 1))
    act = " ".join("a[%d];" % i for i in range(n))
    return _CHAIN % (n, cons, act)


def _report(tmp_path, text, export="T"):
    f = tmp_path / "m.pss"
    f.write_text(text)
    ctx = driver.translate([str(f)])
    assert not ctx.errors, ctx.errors
    (rep,) = cuts.reports(ctx, "pss_top", [export])
    return rep, str(f)


@pytest.mark.parametrize("n", [3, 6])
def test_a_chain_over_a_handle_array_grows_with_its_size(tmp_path, n):
    rep, path = _report(tmp_path, _chain(n))
    (p,) = rep.pieces
    assert p.scaling == "O(count)"
    assert p.repeated == ["a[*]"]
    assert len(p.nodes) == n
    (m,) = p.merges
    assert m.cause == "sub-action" and m.count == n - 1
    # located: every constraint of the chain, on the line it is written
    assert {loc[1] for loc in m.locs} == {6}
    assert all(loc[0] == path for loc in m.locs)


def test_explicit_handles_are_fixed_by_the_model(tmp_path):
    rep, _ = _report(tmp_path, _HANDLES)
    (p,) = rep.pieces
    assert p.scaling == "O(1)" and len(p.nodes) == 3


def test_a_shared_resource_attribute_is_a_hub(tmp_path):
    rep, _ = _report(tmp_path, _RESOURCE)
    (p,) = rep.pieces
    assert p.scaling == "hub"
    assert "resource-attr" in [m.cause for m in p.merges]


def test_an_inferred_producer_is_bounded_by_the_model(tmp_path):
    rep, _ = _report(tmp_path, _INFER)
    (p,) = rep.pieces
    assert p.scaling == "model"
    assert [m.cause for m in p.merges] == ["inference"]


def test_untied_actions_are_solved_alone(tmp_path):
    rep, _ = _report(tmp_path, _FREE)
    assert rep.pieces == []
    assert sorted(rep.alone) == ["", "a", "b"]


def test_cli_text_json_and_strict(tmp_path, capsys):
    f = tmp_path / "m.pss"
    f.write_text(_chain(4))
    assert cli.main(["cuts", str(f), "--root", "pss_top", "--export", "T"]) == 0
    out = capsys.readouterr().out
    assert "[O(count)]" in out and "grows with: a[*]" in out
    assert "%s:6:" % f in out and "LRM 13.4.10" in out
    assert cli.main(["cuts", str(f), "--root", "pss_top", "--strict"]) == 1
    capsys.readouterr()
    assert cli.main(["cuts", str(f), "--root", "pss_top", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["pieces"][0]["scaling"] == "O(count)"
    g = tmp_path / "h.pss"
    g.write_text(_HANDLES)
    assert cli.main(["cuts", str(g), "--root", "pss_top", "--strict"]) == 0


def test_a_construct_bc_cannot_lower_is_reported_not_a_crash(tmp_path, capsys):
    f = tmp_path / "m.pss"
    f.write_text("""
component pss_top {
  action A { rand bit[8] x; }
  action T { activity { A a; a; a; } }
}
""")
    assert cli.main(["cuts", str(f), "--root", "pss_top"]) == 1
    err = capsys.readouterr().err
    assert "pssc cuts:" in err and "%s:4" % f in err


# -- inexact cuts (cut-points §3, steps 5-6) ---------------------------------

_STATE_READ = """
component pss_top {
  state S { rand bit[8] v; constraint initial -> v == 0; }
  pool S sp;
  bind sp *;
  action W { input S i; output S o; constraint i.v == 0; }
  action R { input S i;%s }
  action T { W w; W w2; R r; activity { %s } }
}
"""

_PICK = """
component pss_top {
  buffer D { rand bit[8] v; constraint v != 7; }
  pool D dp;
  bind dp *;
  action P { output D o; }
  action C { input D i;%s }
  action T { P p; P p2; C c;%s activity { %s } }
}
"""

#: which writer ran is not known until the run: the cut stays inexact
_SEL_STATE = "select { w; w2; } r;"
_SEL_PICK = "select { p; p2; } c;"


def _ties(rep):
    return [m for p in rep.pieces for m in p.merges if m.cause == "flow-tie"]


def test_a_read_of_a_known_producer_is_tied_to_it(tmp_path):
    """Step 6: where the activity says which producer an input reads, the
    two are tied (a flow tie) and the cut is exact, so not listed."""
    for text in (_STATE_READ % (" constraint i.v in [1..3];", "w; r;"),
                 _PICK % (" constraint i.v < 3;", "", "p; c;"),
                 _PICK % (" constraint i.v < 3;", "", "p; p2; c;")):
        rep, _ = _report(tmp_path, text)
        assert rep.inexact == [] and len(_ties(rep)) == 1, text


def test_a_state_read_constrained_past_its_writer_is_an_inexact_cut(tmp_path, capsys):
    rep, f = _report(tmp_path, _STATE_READ % (" constraint i.v in [1..3];", _SEL_STATE))
    (x,) = rep.inexact
    assert (x.kind, x.consumer, x.ref, x.pool, x.producers) == (
        "state", "r", "i", "sp", ["w", "w2"])
    assert x.locs[0][:2] == (f, 7) and x.count == 1
    assert cli.main(["cuts", f, "--root", "pss_top", "--export", "T"]) == 0
    out = capsys.readouterr().out
    assert "%s:7:" % f in out and "inexact cut: the state input r.i is chosen by w" in out
    assert cli.main(["cuts", f, "--root", "pss_top", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["inexact"][0]["consumer"] == "r"


def test_a_picked_buffer_constrained_past_its_producer_is_an_inexact_cut(tmp_path):
    rep, f = _report(tmp_path, _PICK % (" constraint i.v < 3;", "", _SEL_PICK))
    (x,) = rep.inexact
    # P is traversed, and may also be inferred for c (4a2)
    assert (x.kind, x.consumer, x.ref, x.producers, x.inferred) == (
        "buffer", "c", "i", ["p", "p2"], True)
    # a parent's constraint on the input counts the same
    rep, f = _report(tmp_path, _PICK % ("", " constraint c.i.v < 3;", _SEL_PICK))
    (x,) = rep.inexact
    assert x.locs[0][:2] == (f, 8)


def test_an_input_only_its_object_type_constrains_is_cut_exactly(tmp_path):
    """The object type's own constraints hold for the producer's output
    too, and a read nothing constrains needs no lookahead: neither is
    reported."""
    assert _report(tmp_path, _STATE_READ % ("", _SEL_STATE))[0].inexact == []
    assert _report(tmp_path, _PICK % ("", "", _SEL_PICK))[0].inexact == []
    assert _report(tmp_path, _INFER)[0].inexact == []        # no explicit producer
    assert _report(tmp_path, _RESOURCE)[0].inexact == []


_STEPS = """
component pss_top {
  state S { rand bit[8] v; constraint initial -> v == 0; }
  pool S sp;
  bind sp *;
  action step { input S i; output S o; rand bit[2] d; constraint o.v == i.v + d; }
  action T { %s }
}
"""


def test_only_a_producer_that_may_run_first_is_listed(tmp_path):
    """s0 and s1 read the initial object (a variable of the cone: exact),
    as one select's branches neither runs before the other; s2's input
    comes from either, never s3, which runs after it."""
    rep, _ = _report(tmp_path, _STEPS % "step s0; step s1; step s2; step s3; "
                                        "activity { select { s0; s1; } s2; s3; }")
    got = {x.consumer: x.producers for x in rep.inexact}
    assert got == {"s2": ["s0", "s1"]}
    # s3 reads s2's output, surely: tied
    assert len(_ties(rep)) == 1
    # a sequence is a chain of ties, in the activity's order, not the
    # declarations'
    rep, _ = _report(tmp_path, _STEPS % "step s0; step s1; activity { s1; s0; }")
    assert rep.inexact == [] and len(_ties(rep)) == 1
    # parallel branches run in either order
    rep, _ = _report(tmp_path, _STEPS % "step s0; step s1; activity { parallel { s0; s1; } }")
    assert {x.consumer: x.producers for x in rep.inexact} == {"s0": ["s1"], "s1": ["s0"]}


def test_a_loop_reads_what_its_last_iteration_wrote(tmp_path):
    rep, _ = _report(tmp_path, _STEPS % "step s; activity { repeat (3) { s; } }")
    assert {x.consumer: x.producers for x in rep.inexact} == {"s": ["s"]}
    rep, _ = _report(tmp_path, _STEPS % "step s; activity { s; }")
    assert rep.inexact == []
