"""An `extend` written in a component body (LRM 3.1 17.3, Examples 237/238).

17.3: "Extending types in a component scope is only allowed for types that
are defined in that scope." The legal form runs on bc; the linker refuses
an extension of any other type, where it is written.
"""
from __future__ import annotations

import re

import pytest

from pssc import driver
from pssc.testing import bc_session, sources

#: LRM 3.1 Example 238, with the actions reporting their fields.
EX238 = """\
function void probe(int x) { }
component base_c {
  action base_a {
    rand int i;
    rand bit[32] b;
    constraint { i < 10; }
    constraint c { b > 7; }
    exec body { probe(i); }
  }
}
component der_c : base_c {
  action der_a : base_a {
    rand int j;
    constraint { j > 5 -> i < 5; }
    constraint c { j < 10 -> b < 128; }
    exec body { probe(100 + i); probe(1000 + j); }
  }
}
extend component der_c {
  extend action der_a {
    constraint { j > 7; }
  }
}
extend component base_c {
  extend action base_a {
    constraint { i > 2; }
  }
}
component pss_top {
  der_c c1, c2;
  action root {
    activity {
      do der_c::base_a;
      do der_c::der_a with {comp == this.comp.c1; };
    }
  }
}
"""

#: LRM 3.1 Example 237: the extensions written in the component bodies.
EX237 = """\
component base_c {
  action base_a {
    rand int i;
    constraint { i < 10; }
  }
}
component der_c : base_c {
  action der_a : base_a {
    rand int j;
    constraint { j > 5 -> i < 5; }
  }
  extend action der_a {
    constraint { j > 7; }
  }
%s}
extend component base_c {
  extend action base_a {
    constraint { i > 2; }
  }
}
"""


def _translate(tmp_path, src):
    p = tmp_path / "m.pss"
    p.write_text(src)
    return driver.translate([str(x) for x in sources.all_sources([str(p)])])


def _calls(tmp_path, src, action, seed):
    c = _translate(tmp_path, src)
    assert not c.errors, c.errors
    model = bc_session.lower(c, "pss_top", debug=True)
    calls = []
    entry = next(i for i, co in enumerate(model.coros) if co.name == action)
    result, _ = bc_session.run(model, entry, seed, out=lambda line: None,
                               bindings={"probe": calls.append})
    assert result.verdict == "ok", result.error
    return calls


def test_lrm_example_238(tmp_path):
    """base_a gets `i > 2` from base_c's extension; der_a gets `j > 7` from
    der_c's, and with it `i < 5`."""
    for seed in range(1, 9):
        i, di, dj = _calls(tmp_path, EX238, "root", seed)
        assert 2 < i < 10
        assert 2 < di - 100 < 5
        assert dj - 1000 > 7


def _constraints(c, name):
    t = next(t for q, t in c.type_map.items() if q.endswith(name))
    return sum(1 for f in t.functions if f.metadata.get('_is_constraint'))


def test_extend_in_the_declaring_body(tmp_path):
    """Ex 237's legal extensions: one in the body that declares der_a, one
    in an `extend component` of base_c. Each adds its constraint once."""
    c = _translate(tmp_path, "function void probe(int x) { }\n"
                   + EX237 % "" + "component pss_top { der_c d; }\n")
    assert not c.errors, c.errors
    assert _constraints(c, "::der_a") == 2
    assert _constraints(c, "::base_a") == 2


def test_target_declared_later_in_the_body(tmp_path):
    src = ("component pss_top {\n"
           "  extend action A { rand int y; }\n"
           "  action A { rand int x; }\n"
           "}\n")
    c = _translate(tmp_path, src)
    assert not c.errors, c.errors
    assert [f.name for f in c.type_map["pss_top::A"].fields][-2:] == ["x", "y"]


def test_enum_extended_in_its_component(tmp_path):
    src = ("component pss_top {\n"
           "  enum e_e { X }\n"
           "  extend enum e_e { Y }\n"
           "  action A { rand e_e e; constraint { e == Y; } }\n"
           "}\n")
    c = _translate(tmp_path, src)
    assert not c.errors, c.errors
    assert c.type_map["e_e"].items == {"X": 0, "Y": 1}


_ILLEGAL = r"cannot extend unknown (type|enum) '%s' in '%s'; " \
           r"only the component's own types may be extended \(17\.3\)"


@pytest.mark.parametrize("src, name, comp, line", [
    # Ex 237's ILLEGAL line: base_a is base_c's, extended from der_c.
    (EX237 % "  extend action base_a { }\n", "base_a", "der_c", 15),
    ("enum e_e { X }\ncomponent pss_top { extend enum e_e { Y } }\n",
     "e_e", "pss_top", 2),
    ("component o { action A { } }\ncomponent q { extend action o::A { } }\n",
     "A", "q", 2),
])
def test_extend_of_another_scopes_type_is_an_error(tmp_path, src, name, comp, line):
    with pytest.raises(driver.CompileError) as ei:
        _translate(tmp_path, src)
    hits = [e for e in ei.value.errors if re.search(_ILLEGAL % (name, comp), e)]
    assert hits, ei.value.errors
    assert f"m.pss:{line}:" in hits[0], hits
