"""A traversal takes its values from its cone's last solution without the
slice walk when nothing since that solve can have changed what the walk
would find (docs/design/cut-points.md §8 step 6c; be-bc
``Activation._fast``).

Nothing has changed when no constraint has come into force since and no
variable has become free again (no block entered, no node reset, nothing
untied or inferred), and every value the witness pinned or chose that is
pinned now is still the object's: each write to the object is checked
against the witness before the next solve, and one that differs drops it.
The node's own pins (its state input, a loop index) are asked directly.

``ActivationTable.check_fast`` makes the walk too after each fast reuse and
requires that it would have reused the witness as well.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp import activation as A
from zuspec.be.bc.interp.solve_cache import SolveCache

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _run(model, seed, fast=True, check=True):
    """The run's lines, split into words."""
    for t in model.activations.values():
        t.fast, t.check_fast = fast, check and fast
    lines, cache = [], SolveCache()
    run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
              out=lines.append, solve_cache=cache)
    return [ln.split() for ln in lines if ln.strip()]


def _walks(monkeypatch):
    n = [0]
    orig = A.Activation._slice

    def rec(self, *a):
        n[0] += 1
        return orig(self, *a)
    monkeypatch.setattr(A.Activation, "_slice", rec)
    return n


def _state_chain(n):
    # each step's state input is tied to the step before's output (step 6a),
    # so the first solve chooses the whole chain and R's constraint is met
    decl = " ".join("step s%d;" % i for i in range(n))
    act = " ".join("s%d;" % i for i in range(n))
    return """import std_pkg::*;
component pss_top {
  state S { rand bit[16] v; constraint initial -> v == 0; }
  pool S sp; bind sp *;
  action step { input S i; output S o; rand bit[2] d; constraint o.v == i.v + d;
    exec body { message(NONE, "s %%u", o.v); } }
  action R { input S i; constraint i.v == %d; exec body { message(NONE, "R %%u", i.v); } }
  action T { %s R r; activity { %s r; } }
}
""" % (n, decl, act)


def test_a_state_chain_is_walked_once(monkeypatch):
    n = 40
    model = _lower(_state_chain(n))
    walks = _walks(monkeypatch)
    for seed in range(4):
        lines = _run(model, seed)            # checked against the walk
        walks[0] = 0
        assert _run(model, seed, check=False) == lines
        vs = [int(w[1]) for w in lines]
        assert len(vs) == n + 1 and vs[-1] == n
        assert all(0 <= b - a <= 3 for a, b in zip([0] + vs, vs[:-1])), vs
        # the root's walk and the first step's; every other traversal
        # takes its values from that step's solution without one
        assert walks[0] <= 3, walks[0]
        assert lines == _run(model, seed, fast=False)


_HUB = """import std_pkg::*;
component pss_top {
  action H {
    rand bit[8] x; bit[8] y;
    exec post_solve { y = x + 1; }
    exec body { message(NONE, "H %u %u", x, y); }
  }
  action M { rand bit[8] x; exec body { message(NONE, "M %u", x); } }
  action T {
    H h; M m0; M m1; M m2;
    constraint {
      h.x < 200;
      m0.x > h.x; m1.x > h.x; m2.x > h.x;
      m0.x > h.y; m1.x > h.y; m2.x > h.y;
      m0.x < h.x + 3; m1.x < h.x + 3; m2.x < h.x + 3;
    }
    activity { h; m0; m1; m2; }
  }
}
"""


def _hub_ok(lines):
    y = int(lines[0][2])
    return all(int(w[1]) > y for w in lines[1:])


def test_an_exec_write_to_a_pinned_value_drops_the_witness():
    # h's solve reaches the members through h.x, free, and chooses them with
    # h.y pinned to its initial 0; post_solve then sets y, so that solution
    # no longer serves them: a member must exceed the new y
    model = _lower(_HUB)
    for seed in range(40):
        lines = _run(model, seed)
        assert len(lines) == 4 and _hub_ok(lines), (seed, lines)


def test_without_the_write_check_the_hub_fails(monkeypatch):
    # calibration: with writes not checked against the witness, some seed
    # gives a member a value only the stale solution allowed
    monkeypatch.setattr(A.Activation, "_flush", lambda self: self.dirty.clear())
    model = _lower(_HUB)
    assert any(not _hub_ok(_run(model, seed, check=False)) for seed in range(40))
