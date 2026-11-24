"""F8.8a: `override { type A with B; }` in an action (LRM 20.5) replaces the
type of the action fields and `do` traversals it reaches, down the action's
containment tree; the outermost override wins, a derived action inherits its
base's block, and an override of an action type in a component is an error.
F8.8b: `instance a1.x with B;` retypes one named field.
F8.8c1: overrides in a component retype component instance fields.
F8.8c2: overrides in an action retype its struct attribute fields."""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, sources

HEAD = """\
component pss_top {
  function void probe(int x) { }
  action A { exec body { comp.probe(1); } }
  action B : A { exec body { comp.probe(2); } }
  action C : A { exec body { comp.probe(3); } }
  abstract action AB { }
  action AC : AB { exec body { comp.probe(4); } }
"""


def _translate(tmp_path, body):
    p = tmp_path / "m.pss"
    p.write_text(HEAD + body + "}\n")
    return driver.translate([str(x) for x in sources.all_sources([str(p)])])


def _calls(tmp_path, body, action="T"):
    c = _translate(tmp_path, body)
    assert not c.errors, c.errors
    model = bc_session.lower(c, "pss_top", debug=True)
    calls = []
    entry = next(i for i, co in enumerate(model.coros) if co.name == action)
    result, _ = bc_session.run(model, entry, 1, out=lambda line: None,
                               bindings={"pss_top::probe": calls.append})
    assert result.verdict == "ok", result.error
    return calls


def test_no_override_runs_the_declared_type(tmp_path):
    assert _calls(tmp_path, "  action T { A a; activity { do A; a; } }\n") == [1, 1]


def test_type_override_replaces_do_and_handle(tmp_path):
    body = ("  action T { override { type A with B; } A a;\n"
            "    activity { do A; a; } }\n")
    assert _calls(tmp_path, body) == [2, 2]


def test_override_reaches_a_nested_action_field(tmp_path):
    body = ("  action M { A a; activity { a; do A; } }\n"
            "  action T { override { type A with B; } M m; activity { m; do M; } }\n")
    assert _calls(tmp_path, body) == [2, 2, 2, 2]
    # M itself, run on its own, is unchanged.
    assert _calls(tmp_path, body, "M") == [1, 1]


def test_a_base_actions_override_is_inherited(tmp_path):
    body = ("  action TB { override { type A with B; } }\n"
            "  action T : TB { activity { do A; } }\n")
    assert _calls(tmp_path, body) == [2]


def test_a_derived_block_comes_after_its_bases(tmp_path):
    body = ("  action TB { override { type A with B; } }\n"
            "  action T : TB { override { type A with C; } activity { do A; } }\n")
    assert _calls(tmp_path, body) == [3]


def test_the_outer_override_wins(tmp_path):
    body = ("  action M { override { type A with B; } activity { do A; } }\n"
            "  action T { override { type A with C; } activity { do M; } }\n")
    assert _calls(tmp_path, body) == [3]
    assert _calls(tmp_path, body, "M") == [2]


def test_an_override_makes_an_abstract_do_run(tmp_path):
    body = "  action T { override { type AB with AC; } activity { do AB; } }\n"
    assert _calls(tmp_path, body) == [4]


def test_with_type_must_be_a_subtype(tmp_path):
    c = _translate(tmp_path, "  action T { override { type A with AC; } "
                             "activity { do A; } }\n")
    assert any("line 8" in str(e) and "'pss_top::AC' does not inherit from "
               "'pss_top::A'" in str(e) for e in c.errors), c.errors


def test_an_action_type_override_in_a_component_is_an_error(tmp_path):
    c = _translate(tmp_path, "  override { type A with B; }\n"
                             "  action T { activity { do A; } }\n")
    assert any("line 8" in str(e) and "an override of an action type in "
               "component 'pss_top' is an error" in str(e)
               for e in c.errors), c.errors


def test_instance_override_retypes_one_field(tmp_path):
    body = ("  action T { override { instance a1 with B; } A a1; A a2;\n"
            "    activity { a1; a2; do A; } }\n")
    assert _calls(tmp_path, body) == [2, 1, 1]


def test_instance_beats_type_in_one_container(tmp_path):
    body = ("  action T { override { instance a1 with C; type A with B; }\n"
            "    A a1; A a2; activity { a1; a2; } }\n")
    assert _calls(tmp_path, body) == [3, 2]


def test_an_outer_type_override_beats_an_inner_instance(tmp_path):
    body = ("  action M { override { instance a with C; } A a; activity { a; } }\n"
            "  action T { override { type A with B; } M m; activity { m; } }\n")
    assert _calls(tmp_path, body) == [2]
    assert _calls(tmp_path, body, "M") == [3]


def test_instance_path_must_name_an_action_field(tmp_path):
    # (an unknown name is a link error in the parser)
    c = _translate(tmp_path, "  action T { override { instance n with B; } "
                             "int n; A a; activity { a; } }\n")
    assert any("'n' in 'instance n' is not an action field"
               in str(e) for e in c.errors), c.errors
    c = _translate(tmp_path, "  action T { override { instance a with AC; } "
                             "A a; activity { a; } }\n")
    assert any("'pss_top::AC' does not inherit from 'pss_top::A'"
               in str(e) for e in c.errors), c.errors


EX226 = """\
  action axi_write_action { exec body { comp.probe(0); } }
  action xlator_action {
    axi_write_action axi_action;
    axi_write_action other_axi_action;
    activity {
      axi_action;        // overridden by instance
      other_axi_action;  // overridden by type
    }
  }
  action axi_write_action_x : axi_write_action { exec body { comp.probe(10); } }
  action axi_write_action_x2 : axi_write_action_x { exec body { comp.probe(20); } }
  action axi_write_action_x3 : axi_write_action_x { exec body { comp.probe(30); } }
  action axi_write_action_x4 : axi_write_action_x { exec body { comp.probe(40); } }
  action reg2axi_top {
    override {
      type axi_write_action with axi_write_action_x;
      instance xlator.axi_action with axi_write_action_x2;
    }
    xlator_action xlator;
    activity { repeat (2) { xlator; } }
  }
  action reg2axi_top_x : reg2axi_top {
    override {
      type axi_write_action with axi_write_action_x4;
      instance xlator.axi_action with axi_write_action_x3;
    }
  }
"""


def test_lrm_example_226(tmp_path):
    """LRM 20.5.2 Example 226: type and instance overrides with inheritance."""
    assert _calls(tmp_path, EX226, "reg2axi_top") == [20, 10, 20, 10]
    # reg2axi_top_x inherits its activity, which bc does not run yet (a
    # derived action without an activity runs nothing): check its types.
    c = _translate(tmp_path, EX226)
    tm = c.type_map
    base = tm[tm["pss_top::reg2axi_top_x"].super.ref_name]
    xl = tm[next(f.type_qname for f in base.fields if f.name == "xlator")]
    got = {f.name: f.type_qname for f in xl.fields}
    assert got == {"axi_action": "pss_top::axi_write_action_x3",
                   "other_axi_action": "pss_top::axi_write_action_x4"}
    assert _calls(tmp_path, EX226, "xlator_action") == [0, 0]


# -- F8.8c1: component instance fields ---------------------------------------

COMPS = """\
function void probe(int x) { }
component leaf_c {
  int k;
  exec init_down { k = 1; }
  action L { exec body { probe(comp.k); } }
}
component leaf2_c : leaf_c { exec init_down { k = 2; } }
component leaf3_c : leaf_c { exec init_down { k = 3; } }
component mid_c { %s leaf_c a; leaf_c b; }
component pss_top {
  %s
  mid_c m;
  leaf_c l;
  action T { activity { repeat (24) { do leaf_c::L; } } }
}
"""


def _comp(tmp_path, mid="", top=""):
    p = tmp_path / "c.pss"
    p.write_text(COMPS % (mid, top))
    return driver.translate([str(x) for x in sources.all_sources([str(p)])])


def _comp_calls(tmp_path, mid="", top=""):
    c = _comp(tmp_path, mid, top)
    assert not c.errors, c.errors
    model = bc_session.lower(c, "pss_top", debug=True)
    calls = []
    entry = next(i for i, co in enumerate(model.coros) if co.name == "T")
    result, _ = bc_session.run(model, entry, 1, out=lambda line: None,
                               bindings={"probe": calls.append})
    assert result.verdict == "ok", result.error
    return set(calls)


def _fields(c, comp):
    return {f.name: f.type_qname for f in c.type_map[comp].fields
            if f.name in ("a", "b", "l")}


def test_component_type_override_retypes_instances(tmp_path):
    assert _comp_calls(tmp_path) == {1}
    assert _comp_calls(tmp_path, top="override { type leaf_c with leaf2_c; }") == {2}


def test_component_instance_beats_type(tmp_path):
    top = "override { type leaf_c with leaf2_c; instance m.b with leaf3_c; }"
    c = _comp(tmp_path, top=top)
    assert _fields(c, "mid_c") == {"a": "leaf2_c", "b": "leaf3_c"}
    assert _fields(c, "pss_top") == {"l": "leaf2_c"}
    assert _comp_calls(tmp_path, top=top) == {2, 3}


def test_component_outer_override_wins(tmp_path):
    c = _comp(tmp_path, mid="override { type leaf_c with leaf3_c; }",
              top="override { type leaf_c with leaf2_c; }")
    assert not c.errors, c.errors
    assert _fields(c, "mid_c") == {"a": "leaf2_c", "b": "leaf2_c"}


def test_component_later_override_wins(tmp_path):
    assert _comp_calls(tmp_path, top="override { type leaf_c with leaf2_c; } "
                       "override { type leaf_c with leaf3_c; }") == {3}


def test_component_override_must_be_a_subtype(tmp_path):
    c = _comp(tmp_path, top="override { type leaf_c with mid_c; }")
    assert any("'mid_c' does not inherit from 'leaf_c'" in str(e)
               for e in c.errors), c.errors


def test_component_reached_with_two_results_is_refused(tmp_path):
    top = ("override { instance m.a with leaf2_c; }\n"
           "  mid_c m2;\n")
    c = _comp(tmp_path, top=top)
    assert any("component 'mid_c' is reached at" in str(e)
               and "not supported yet" in str(e) for e in c.errors), c.errors


def test_a_with_type_with_component_fields_is_not_a_root(tmp_path):
    # mid2_c is only reached as m's override, with leaf_c -> leaf2_c.
    top = ("override { type leaf_c with leaf2_c; type mid_c with mid2_c; }")
    p = tmp_path / "c.pss"
    p.write_text((COMPS % ("", top)).replace(
        "component pss_top", "component mid2_c : mid_c { leaf_c c; }\n"
        "component pss_top"))
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    assert {f.name: f.type_qname for f in c.type_map["mid2_c"].fields} \
        == {"c": "leaf2_c"}


STRUCTS = """\
  struct S { rand bit[8] v; constraint v < 10; }
  struct S2 : S { constraint v == 7; }
  struct S3 : S { constraint v == 5; }
  action U { rand S s; exec body { comp.probe(s.v); } }
"""


def test_struct_type_override_retypes_attribute_fields(tmp_path):
    body = STRUCTS + ("  action T { override { type S with S2; } rand S s;\n"
                      "    exec body { comp.probe(s.v); } }\n")
    assert _calls(tmp_path, body) == [7]


def test_struct_override_reaches_a_nested_action(tmp_path):
    body = STRUCTS + ("  action T { override { type S with S2; } U u;\n"
                      "    activity { u; do U; } }\n")
    assert _calls(tmp_path, body) == [7, 7]


def test_struct_instance_beats_type(tmp_path):
    body = STRUCTS + ("  action T { override { type S with S2; instance u.s with S3; }\n"
                      "    U u; U w; activity { u; w; } }\n")
    assert _calls(tmp_path, body) == [5, 7]


def test_struct_override_must_be_a_subtype(tmp_path):
    c = _translate(tmp_path, STRUCTS + "  struct X { rand bit[8] v; }\n"
                   "  action T { override { type S with X; } rand S s; }\n")
    assert any("'pss_top::X' does not inherit from 'pss_top::S'"
               in str(e) for e in c.errors), c.errors


def test_struct_field_inside_a_struct_is_refused(tmp_path):
    c = _translate(tmp_path, STRUCTS + "  struct W { rand S s; }\n"
                   "  action T { override { type S with S2; } rand W w; }\n")
    assert any("the type of a field of struct 'W', is not supported yet"
               in str(e) for e in c.errors), c.errors
