"""Lookahead calibration for the cuts bc takes between nodes
(docs/design/cut-points.md §3, §8 step 5).

A cut that keeps lookahead (13.4.9) has a calibrated test: it passes on
every seed, and fails on some with ``PSSToScenarioPass(lookahead=False)``.
Resource claims are such cuts: a claim's instance and the resource's
attributes are variables of the cone.

Two are not exact. A state input reads its pool's current object, and an
unbound buffer input picks a completed one: both are pinned when the
consumer is solved, so the producer chose them without lookahead to the
consumer's constraints. Each is a strict xfail here, and while it remains,
``pssc cuts`` lists it (``test_cuts.py``) and the run's error names the
producer.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.activation import ScopeUnsatError

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

SEEDS = range(40)

_HDR = "import std_pkg::*;\ncomponent pss_top {\n"


def _runs(body, lookahead=True):
    """(lines of each seed's run that finished, seeds that failed)."""
    model = _lower(_HDR + body + "}\n", lookahead=lookahead)
    done, failed = [], 0
    for seed in SEEDS:
        lines = []
        try:
            run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                      out=lines.append)
        except ScopeUnsatError:
            failed += 1
            continue
        done.append([ln.split() for ln in lines if ln.strip()])
    return done, failed


# -- resources: exact -----------------------------------------------------------

_RES_NEXT = """
  resource r_s {}
  pool [4] r_s rp; bind rp *;
  action A { lock r_s r; exec body { message(NONE, "A %u", r.instance_id); } }
  action B { lock r_s r; exec body { message(NONE, "B %u", r.instance_id); } }
  action T { A a; B b; constraint b.r.instance_id == a.r.instance_id + 1; activity { a; b; } }
"""

_RES_ATTR = """
  resource r_s { rand bit[4] k; }
  pool [4] r_s rp; bind rp *;
  action A { lock r_s r; exec body { message(NONE, "A %u %u", r.instance_id, r.k); } }
  action B { share r_s r; constraint r.k == 3;
             exec body { message(NONE, "B %u %u", r.instance_id, r.k); } }
  action T { A a; B b; constraint b.r.instance_id == a.r.instance_id; activity { a; b; } }
"""


def test_a_later_claim_constrains_an_earlier_ones_instance():
    done, failed = _runs(_RES_NEXT)
    assert failed == 0
    for (_, a), (_, b) in done:
        assert int(b) == int(a) + 1


def test_a_later_claimer_constrains_the_resources_attribute():
    done, failed = _runs(_RES_ATTR)
    assert failed == 0
    for (_, ai, ak), (_, bi, bk) in done:
        assert ai == bi and ak == bk == "3"


@pytest.mark.parametrize("body", [_RES_NEXT, _RES_ATTR], ids=["instance", "attribute"])
def test_without_lookahead_each_resource_test_fails_on_some_seed(body):
    assert _runs(body, lookahead=False)[1] > 0


# -- states and picked buffers: inexact -------------------------------------------

_STATE = """
  state S { rand bit[8] v; constraint initial -> v == 0; }
  pool S sp; bind sp *;
  action W { input S i; output S o; constraint i.v == 0;
             exec body { message(NONE, "W %u", o.v); } }
  action R { input S i; constraint i.v in [1..3]; exec body { message(NONE, "R %u", i.v); } }
  action T { W w; R r; activity { w; r; } }
"""

_PICK = """
  buffer d_b { rand bit[8] v; }
  pool d_b dp; bind dp *;
  action P { output d_b o; exec body { message(NONE, "P %u", o.v); } }
  action C { input d_b i; constraint i.v < 3; exec body { message(NONE, "C %u", i.v); } }
  action T { P p; C c; activity { p; c; } }
"""

_GAP = ("inexact cut (cut-points §3): the producer's output is pinned when "
        "its consumer is solved, so it was chosen without lookahead to the "
        "consumer's constraints")


@pytest.mark.xfail(strict=True, reason=_GAP)
def test_a_state_writer_looks_ahead_to_its_reader():
    """w writes the state r reads, and only a value in [1..3] lets r run;
    no second writer can be inferred (W needs the initial value)."""
    done, failed = _runs(_STATE)
    assert failed == 0
    assert all(1 <= int(w[1]) <= 3 for w, _ in done)


@pytest.mark.xfail(strict=True, reason=_GAP)
def test_a_producer_looks_ahead_to_the_input_that_picks_its_output():
    done, failed = _runs(_PICK)
    assert failed == 0
    assert all(int(p[1]) < 3 for p, _ in done)


@pytest.mark.parametrize("body,who", [(_STATE, "sp@0's current object was output by 'w'"),
                                      (_PICK, "'p' (pss_top::P) output it")],
                         ids=["state", "buffer"])
def test_the_error_names_the_producer_that_chose_without_lookahead(body, who):
    model = _lower(_HDR + body + "}\n")
    with pytest.raises(ScopeUnsatError, match="without lookahead") as e:
        for seed in SEEDS:
            run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                      out=lambda _: None)
    assert who in str(e.value) and "cut-points.md §3" in str(e.value)
