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
  action T { activity { repeat (2) { A a; a; } } }
}
""")
    assert cli.main(["cuts", str(f), "--root", "pss_top"]) == 1
    err = capsys.readouterr().err
    assert "pssc cuts:" in err and "%s:4" % f in err
