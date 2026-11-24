"""The built-in ``uid`` of actions and components on bc (PSS 3.1, clause 9).

A ``uid`` is not random: it is fixed before any solve reads it, so exec
bodies print it and constraints relate other fields to it. Each action
traversal in a run has its own uid -- a loop's second traversal is a new
action -- and each component instance has one too, from a range of its own
(ir-core comp_tree ``COMP_UID_BASE``).
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

COMP_UID_BASE = 0x40000000

_SRC = """import std_pkg::*;
component pss_top {
  action A { exec body { message(NONE, "A %d", uid); } }
  action B { rand bit[32] t; exec body { message(NONE, "B %d %d", t, this.uid); } }
  action T { A a1, a2; B b; constraint b.t == a2.uid + 100;
    activity { a1; repeat (@N@) { a2; } b; } }
}
"""

_COMP = """import std_pkg::*;
component sub_c {
  action S { exec body { message(NONE, "S %d %d", comp.uid, uid); } }
}
component pss_top {
  sub_c s1, s2;
  action T { activity { do sub_c::S; do sub_c::S; } }
}
"""


def _lines(model, seed):
    out = []
    run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=out.append)
    return [ln.split() for ln in out if ln.strip()]


def _uids(src, seeds=range(4), root="pss_top::T"):
    model = _lower(src, root=root)
    return [_lines(model, s) for s in seeds]


def test_each_action_has_its_own_uid():
    for run in _uids(_SRC.replace("@N@", "1")):
        uids = [int(ln[-1]) for ln in run]
        assert len(set(uids)) == len(uids) == 3
        assert all(0 < u < COMP_UID_BASE for u in uids)


def test_a_constraint_reads_a_sibling_uid():
    for run in _uids(_SRC.replace("@N@", "1")):
        a2 = int(run[1][1])
        assert int(run[2][1]) == a2 + 100


def test_an_action_traversed_again_gets_a_new_uid():
    # the second a2 is a new action; b sees the last one
    for run in _uids(_SRC.replace("@N@", "3")):
        uids = [int(ln[-1]) for ln in run]
        assert len(set(uids)) == len(uids) == 5
        assert int(run[-1][1]) == int(run[-2][1]) + 100


def test_components_have_distinct_uids_of_their_own_range():
    # each S runs on s1 or s2 (bc picks): two component uids over the seeds
    comps = set()
    for run in _uids(_COMP, seeds=range(12)):
        (c1, u1), (c2, u2) = [(int(ln[1]), int(ln[2])) for ln in run]
        comps |= {c1, c2}
        assert u1 != u2 and max(u1, u2) < COMP_UID_BASE
    assert len(comps) == 2 and min(comps) >= COMP_UID_BASE


def test_uids_survive_a_saved_image():
    from zuspec.be.bc.model import ZbcModel

    model = _lower(_SRC.replace("@N@", "2"), root="pss_top::T")
    back = ZbcModel.from_bytes(model.to_bytes())
    for seed in range(3):
        assert _lines(back, seed) == _lines(model, seed)
