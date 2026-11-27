"""Field overrides, ``comp=``, root candidates and the catalog on pyvm's
host ABI (pssvm-plan step 8a; pssvm-in-practice.md 3.0.3, 3.0.7).

What ``pssvm_if::traverse(name, overrides)`` stands on: an action object
made under an instance handle runs in that instance, ``pin`` fixes a field
by its path from the value's text, and the catalog queries list root
candidates, exported actions, their fields and the instances. Driven
through the shim's ``Engine``, as SV drives it, with no simulator.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pssc import cli

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "pssc" / "share" / "py"))
import pssvm_dpi_shim as shim  # noqa: E402

MODEL = """\
package p {
    enum mode_e { A, B = 4 };

    component w_c {
        bit[8] tag;

        action xfer_a {
            rand bit[16] sz;
            rand mode_e  mode;
            rand bool    flag;
            rand bit[8]  t;
            constraint { sz in [1..100]; t == comp.tag; }
            exec body { }
        }

        action par_a {
            rand bit[16] total;
            xfer_a x1, x2;
            constraint { x1.sz + x2.sz == total; }
            activity { x1; x2; }
        }
    }

    component top_c {
        w_c w1, w2;
        exec init_down { w1.tag = 1; w2.tag = 2; }
    }
}
"""


@pytest.fixture(scope="module")
def image(tmp_path_factory):
    d = tmp_path_factory.mktemp("ovr")
    (d / "m.pss").write_text(MODEL)
    out = d / "m.zbc"
    rc = cli.main(["build", "--api", "--image", str(out), "--root", "p::top_c",
                   "--root", "p::w_c", "--export-action", "*", str(d / "m.pss")])
    assert rc == 0
    return out


@pytest.fixture
def eng(image):
    e = shim.Engine()
    assert e.load(str(image)) == 0, e.error(0)
    return e


def _list(fn):
    out, i = [], 0
    while (v := fn(i)) != "":
        out.append(v)
        i += 1
    return out


def _traverse(eng, obj):
    """Run a traversal of action object ``obj`` to its end: its status."""
    h = eng.call_obj(obj, "")
    assert h > 0, eng.error(0)
    st = eng.run(h)
    err = eng.error(h)
    eng.call_end(h)
    return st, err


def test_catalog(eng):
    assert _list(eng.root_candidate) == ["p::top_c", "p::w_c"]
    assert _list(eng.action_name) == ["p::w_c::par_a", "p::w_c::xfer_a"]
    assert _list(lambda i: eng.action_field("p::w_c::xfer_a", i)) == [
        "sz bit[16]", "mode enum mode_e", "flag bool", "t bit[8]"]
    fields = _list(lambda i: eng.action_field("p::w_c::par_a", i))
    assert "total bit[16]" in fields and "x1.sz bit[16]" in fields
    assert not any("$" in f or f.startswith("x1 ") for f in fields), fields
    assert _list(eng.instance_type) == ["p::top_c", "p::w_c", "p::w_c"]
    assert [eng.instance_path(i) for i in range(3)] == ["", "w1", "w2"]
    assert eng.action_field("p::w_c::nope", 0) == ""
    assert "no exported action" in eng.error(0)


@pytest.mark.parametrize("text, want", [
    ("64", 64), ("0x40", 64), ("16'h20", 32), ("1_0", 10)])
def test_pin_an_integer(eng, text, want):
    root = eng.new_obj("p::top_c", 0)
    a = eng.new_obj("p::w_c::xfer_a", root)
    assert eng.pin(a, "sz", text) == 0, eng.error(0)
    assert _traverse(eng, a)[0] == 0
    assert eng.field(a, "sz") == want


def test_pin_an_enum_a_bool_and_a_sub_action_field(eng):
    root = eng.new_obj("p::top_c", 0)
    a = eng.new_obj("p::w_c::xfer_a", root)
    assert eng.pin(a, "mode", "B") == 0
    assert eng.pin(a, "flag", "true") == 0
    assert _traverse(eng, a)[0] == 0
    assert (eng.field(a, "mode"), eng.field(a, "flag")) == (4, 1)
    p = eng.new_obj("p::w_c::par_a", root)
    assert eng.pin(p, "total", "50") == 0
    assert eng.pin(p, "x1.sz", "7") == 0
    assert _traverse(eng, p)[0] == 0
    assert (eng.field(p, "x1.sz"), eng.field(p, "x2.sz")) == (7, 43)


@pytest.mark.parametrize("path, text, why", [
    ("nope", "1", "has no field 'nope' to override (fields: sz, mode"),
    ("x1", "1", "has no field 'x1'"),
    ("sz", "65536", "override sz=65536: out of range for bit[16] (0..65535)"),
    ("sz", "-1", "out of range"),
    ("sz", "big", "not an integer"),
    ("mode", "C", "not an item of enum mode_e (A, B)"),
    ("mode", "1", "not an item"),
    ("flag", "yes", "not a bool"),
])
def test_a_bad_override_is_refused_before_anything_runs(eng, path, text, why):
    root = eng.new_obj("p::top_c", 0)
    act = "p::w_c::par_a" if path == "x1" else "p::w_c::xfer_a"
    a = eng.new_obj(act, root)
    assert eng.pin(a, path, text) == -1
    assert why in eng.error(0), eng.error(0)


def test_an_override_the_constraints_reject_fails_the_call(eng):
    root = eng.new_obj("p::top_c", 0)
    a = eng.new_obj("p::w_c::xfer_a", root)
    assert eng.pin(a, "sz", "200") == 0
    st, err = _traverse(eng, a)
    assert st == -1, (st, err)      # ERROR: unsat, the override named
    assert "satisfy the constraints in force" in err and "sz=200" in err, err
    # the VM goes on: the next call runs
    b = eng.new_obj("p::w_c::xfer_a", root)
    assert _traverse(eng, b)[0] == 0


def test_comp_chooses_the_instance(eng):
    root = eng.new_obj("p::top_c", 0)
    for path, tag in (("w1", 1), ("w2", 2)):
        a = eng.new_obj("p::w_c::xfer_a", eng.sub(root, path))
        assert a > 0, eng.error(0)
        assert _traverse(eng, a)[0] == 0
        assert eng.field(a, "t") == tag
    # from the root, the solve chooses one
    a = eng.new_obj("p::w_c::xfer_a", root)
    assert _traverse(eng, a)[0] == 0
    assert eng.field(a, "t") in (1, 2)


def test_comp_must_be_an_instance_the_action_runs_in(eng):
    root = eng.new_obj("p::top_c", 0)
    assert eng.new_obj("p::w_c::xfer_a", eng.sub(root, "")) == 0
    assert "does not run in <root> (p::top_c): its instances are w1, w2" \
        in eng.error(0), eng.error(0)


def test_new_switches_to_another_root_candidate(eng):
    w = eng.new_obj("p::w_c", 0)
    assert w > 0, eng.error(0)
    assert _list(eng.instance_type) == ["p::w_c"]
    a = eng.new_obj("p::w_c::xfer_a", w)
    assert eng.pin(a, "sz", "9") == 0
    assert _traverse(eng, a)[0] == 0
    assert eng.field(a, "sz") == 9
    # one root per engine: switching back needs the tree released
    assert eng.new_obj("p::top_c", 0) == 0
    assert eng.release_obj(w) == 0
    assert eng.new_obj("p::top_c", 0) > 0, eng.error(0)
