"""Hierarchical references through named sub-activities (11.8.3, Ex 98;
plan step 1d; ACT-NAME.3).

Calibrated: before 1d the parent's ``b1.my_seq.a.x == 2`` was silently
ignored, ``b2 with { my_seq.my_rep.a.x == 4; }`` failed with an unlocated
ExprAttribute error, and (once resolved) a ``with`` over a compound
action's sub-action was dropped at run time: the compound action, solved
by no cone of its own, never recorded the site it was traversed through.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

# Ex 98, with each traversal printing its x.
_SRC = """\
import std_pkg::*;
component pss_top {
  action A { rand bit[8] x; exec body { message(NONE, "%d", x); } }
  action B {
    A a;
    activity {
      a;
      my_seq: sequence {
        A a;
        a;
        parallel {
          my_rep: repeat (3) { A a; a; };
          sequence { A a; a; };
        };
      };
    };
  };
  action C {
    B b1, b2;
    constraint b1.a.x == 1;
    constraint b1.my_seq.a.x == 2;
    constraint b1.my_seq.my_rep.a.x == 3;
    activity { b1; b2 with { my_seq.my_rep.a.x == 4; }; }
  };
  action D {
    activity {
      L: sequence { A a; a; };
      P: parallel { M: sequence { A a; a; }; sequence { A a; a; }; };
      do A with { x == L.a.x + 1; };
      do A with { x == P.M.a.x + 2; };
    }
  };
}
"""


def _runs(root):
    model = _lower(_SRC, "pss_top::" + root)
    for seed in range(20):
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        yield [int(v) for v in lines]


def test_parent_and_with_paths_through_labels():
    free = set()
    for xs in _runs("C"):
        b1, b2 = xs[:6], xs[6:]
        assert b1[:2] == [1, 2]
        # the parallel interleaves my_rep's three with the unnamed block's one
        assert sorted(b1[2:]).count(3) >= 3 and sorted(b2[2:]).count(4) >= 3
        free.add(b2[0])
    assert len(free) > 5        # b2.a is not constrained


def test_label_paths_in_the_same_activity():
    for xs in _runs("D"):
        l_a, p1, p2, d1, d2 = xs
        assert d1 == (l_a + 1) % 256 and d2 in ((p1 + 2) % 256, (p2 + 2) % 256)
