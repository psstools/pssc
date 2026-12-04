"""An action's covergroups are sampled when the action completes (LRM 15.6):
after ``exec body`` for an atomic action, after the activity for a compound
one; once per traversal, also when the body ends in a ``return``."""
import pathlib
import sys

import pytest


def _run(tmp_path, pss: str, root_action: str):
    root = pathlib.Path(__file__).resolve().parents[3]
    for d in (root / "tests" / "compliance", root / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.run import RunOpts, run

    src = tmp_path / "t.pss"
    src.write_text(pss)
    diags = []
    _outcome, _detail, model = pssc_bc.lower([str(src)], root_action, diags)
    assert model is not None, diags
    model = ZbcModel.from_bytes(model.to_bytes())
    r = run(model, None, None, 1,
            RunOpts(solve_backend=NativeBlobBackend(), out=lambda _l: None))
    assert r.ok, r.error
    return r


_ATOMIC = """
component pss_top {
  action A {
    rand bit[4] x;
    bit[4] y;
    constraint { x == 3; }
    exec body { y = x + 1; }
    covergroup { cp_y: coverpoint y; } cs;
  }
}
"""


def test_an_atomic_action_samples_after_its_body(tmp_path):
    r = _run(tmp_path, _ATOMIC, "pss_top::A")
    assert r.cov_samples == [(0, [4])]


_RETURN = """
component pss_top {
  action A {
    rand bit[4] x;
    bit[4] y;
    constraint { x == 3; }
    exec body {
      y = 5;
      if (x == 3) { return; }
      y = 9;
    }
    covergroup { cp_y: coverpoint y; } cs;
  }
}
"""


def test_a_return_in_the_body_samples_once(tmp_path):
    r = _run(tmp_path, _RETURN, "pss_top::A")
    assert r.cov_samples == [(0, [5])]


_COMPOUND = """
component pss_top {
  action C {
    bit[4] z;
    exec body { z = 7; }
  }
  action P {
    C c;
    activity { c; }
    covergroup { cp_z: coverpoint c.z; } cs;
  }
}
"""


def test_a_compound_action_samples_after_its_activity(tmp_path):
    r = _run(tmp_path, _COMPOUND, "pss_top::P")
    assert r.cov_samples == [(0, [7])]
