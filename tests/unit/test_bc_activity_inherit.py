"""Activities and inheritance (LRM 17.1, Table 27): a derived action's
activity shadows its base's and may run it with `super;`; a derived action
with no activity of its own runs its base's (pssc ``activity_inherit``)."""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, sources

HEAD = """\
component pss_top {
  function void probe(int x) { }
  action X { rand bit[8] v; constraint v in [1..9]; exec body { comp.probe(v); } }
  action P { X a, b;
    constraint a.v == 1; constraint b.v == 2;
    activity { a; b; } }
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


def test_a_derived_action_with_no_activity_runs_its_bases(tmp_path):
    """F1d: the derived action adds a constraint on the base's sub-action
    and declares no activity; the base's runs, under the new constraint."""
    body = ("  action T : P { constraint b.v == 2 && a.v + b.v == 3; }\n"
            "  action U : P { }\n")
    assert _calls(tmp_path, body) == [1, 2]
    assert _calls(tmp_path, body, "U") == [1, 2]


def test_inherited_activity_reaches_two_levels(tmp_path):
    body = ("  action Q : P { }\n"
            "  action T : Q { }\n")
    assert _calls(tmp_path, body) == [1, 2]


def test_super_runs_the_base_activity_in_place(tmp_path):
    """F1c: `super;` runs the base's activity where it is written."""
    body = ("  action T : P { X c; constraint c.v == 3;\n"
            "    activity { c; super; { c; } } }\n")
    assert _calls(tmp_path, body) == [3, 1, 2, 3]


def test_super_in_a_nested_block(tmp_path):
    body = ("  action T : P { X c; constraint c.v == 3;\n"
            "    activity { repeat (2) { super; } c; } }\n")
    assert _calls(tmp_path, body) == [1, 2, 1, 2, 3]


def test_super_reaches_an_inherited_activity(tmp_path):
    """The base of T declares no activity: `super;` runs the one it
    inherits."""
    body = ("  action Q : P { }\n"
            "  action T : Q { X c; constraint c.v == 3;\n"
            "    activity { super; c; } }\n")
    assert _calls(tmp_path, body) == [1, 2, 3]


def test_super_with_no_base_is_an_error(tmp_path):
    with pytest.raises(driver.CompileError):
        c = _translate(tmp_path, "  action T { X c; activity { super; c; } }\n")
        assert any("super" in str(e) for e in c.errors), c.errors


def test_a_derived_activity_shadows_the_bases(tmp_path):
    body = ("  action T : P { activity { b; } }\n")
    assert _calls(tmp_path, body) == [2]


# -- LRM 9.2.1 a: a compound action has no `exec body` (C3c) -----------------

def _errors(tmp_path, body):
    return [str(e) for e in _translate(tmp_path, body).errors]


def test_a_compound_action_with_an_exec_body_is_refused(tmp_path):
    """C3c: the body would never run; it used to be dropped silently."""
    errs = _errors(tmp_path, "  action T { exec body { comp.probe(7); }\n"
                             "    activity { do X; } }\n")
    assert any("compound action" in e and "9.2.1" in e for e in errs), errs


def test_an_inherited_activity_with_an_own_body_is_refused(tmp_path):
    errs = _errors(tmp_path, "  action T : P { exec body { comp.probe(7); } }\n")
    assert any("compound action" in e for e in errs), errs


def test_an_activity_over_an_inherited_body_is_refused(tmp_path):
    errs = _errors(tmp_path, "  action T : X { activity { do X; } }\n")
    assert any("compound action" in e and "inherited from" in e
               for e in errs), errs


def test_an_atomic_action_keeps_its_body(tmp_path):
    assert _calls(tmp_path, "  action T : X { constraint v == 5; }\n") == [5]
