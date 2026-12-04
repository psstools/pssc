"""Buffer inference on bc with transforms whose reach is not an interval
(dv-solve ``arrange``; the oracle fuzzer in its ``test_arrange.py`` covers
the same kinds at random): a wrapping add, a multiply, a slice, a sum over
two coupled leaves and a signed leaf. Each runs end to end, and a demand
off the reach set is refused before any growth."""
from __future__ import annotations

import time

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from zuspec.be.bc.interp.activation import ScopeUnsatError

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """\
component pss_top {
  function void probe(int x) { }
  buffer val_b { %s }
  pool val_b vp;
  bind vp *;
  action S { output val_b o; constraint %s; exec body { comp.probe(o.v); } }
  action T { input val_b i; output val_b o; constraint %s; exec body { comp.probe(o.v); } }
  action R { input val_b i; constraint %s; exec body { %s } }
  action main { activity { do R; } }
}
"""


def _run(tmp_path_factory, name, fields, source, step, demand,
         body="comp.probe(i.v);"):
    p = tmp_path_factory.mktemp(name) / "m.pss"
    p.write_text(MODEL % (fields, source, step, demand, body))
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    model = bc_session.lower(c, "pss_top", debug=True)
    entry = next(i for i, c in enumerate(model.coros) if c.name == "main")
    calls = []
    result, _ = bc_session.run(model, entry, 1, out=lambda line: None,
                               bindings={"pss_top::probe": calls.append})
    assert result.verdict == "ok", result.error
    return calls


def test_a_target_reached_only_by_wrapping(tmp_path_factory):
    """10 + 200 = 210, then 410 wraps to 154 in 8 bits."""
    calls = _run(tmp_path_factory, "wrap", "rand bit[8] v;", "o.v == 10",
                 "o.v == (bit[8])(i.v + 200)", "i.v == 154")
    assert calls == [10, 210, 154, 154]


def test_without_the_cast_the_sum_does_not_wrap(tmp_path_factory):
    """``o.v == i.v + 200`` is compared at full width, so no 8-bit output
    reaches 154 from 10: refused at once."""
    t0 = time.time()
    with pytest.raises(ScopeUnsatError) as e:
        _run(tmp_path_factory, "nowrap", "rand bit[8] v;", "o.v == 10",
             "o.v == i.v + 200", "i.v == 154")
    assert "none can, at any depth" in str(e.value)
    assert time.time() - t0 < 5


def test_a_multiply_chain_of_four(tmp_path_factory):
    calls = _run(tmp_path_factory, "mul81", "rand bit[16] v;", "o.v == 1",
                 "o.v == i.v * 3", "i.v == 81")
    assert calls == [1, 3, 9, 27, 81, 81]


def test_a_multiply_never_reaching_the_target_is_refused(tmp_path_factory):
    """80 lies in the hull of 1, 3, 9, ... but is no power of 3."""
    t0 = time.time()
    with pytest.raises(ScopeUnsatError) as e:
        _run(tmp_path_factory, "mul80", "rand bit[16] v;", "o.v == 1",
             "o.v == i.v * 3", "i.v == 80")
    assert "none can, at any depth" in str(e.value)
    assert time.time() - t0 < 5


def test_a_slice_moves_the_high_nibble_down(tmp_path_factory):
    calls = _run(tmp_path_factory, "slice", "rand bit[8] v;", "o.v == 0xA0",
                 "o.v[3:0] == i.v[7:4]", "i.v[3:0] == 0xA")
    assert calls[0] == 0xA0 and len(calls) == 3
    assert calls[1] & 0xF == 0xA and calls[2] == calls[1]


def test_a_sum_over_two_leaves_with_each_demanded(tmp_path_factory):
    """T keeps a + b; the demand sets a and b apart (3 + 4 -> 5 + 2)."""
    calls = _run(tmp_path_factory, "sum",
                 "rand bit[8] v; rand bit[8] a; rand bit[8] b;",
                 "o.a == 3 && o.b == 4 && o.v == 0",
                 "o.a + o.b == i.a + i.b && o.v == i.v + 1",
                 "i.a == 5 && i.b == 2",
                 body="comp.probe(i.a); comp.probe(i.b);")
    assert calls == [0, 1, 5, 2]


def test_a_signed_leaf_steps_below_zero(tmp_path_factory):
    calls = _run(tmp_path_factory, "signed", "rand int[8] v;", "o.v == 0",
                 "o.v == i.v - 8", "i.v == -40")
    # bc hands a negative argument to a Python import as its 64-bit pattern
    calls = [x - (1 << 64) if x >= 1 << 63 else x for x in calls]
    assert calls == [0, -8, -16, -24, -32, -40, -40]
