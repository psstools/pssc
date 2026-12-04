"""Lookahead calibration for the cuts bc takes between nodes
(docs/design/cut-points.md §3, §8 steps 5-6).

A cut that keeps lookahead (13.4.9) has a calibrated test: it passes on
every seed, and fails on some with ``PSSToScenarioPass(lookahead=False)``.
Resource claims are such cuts: a claim's instance and the resource's
attributes are variables of the cone.

A state input reads its pool's current object, and an unbound buffer input
picks a completed one: both are pinned when the consumer is solved. Where
the activity says which producer that is, the tree ties the input to the
producer's output (a flow tie, step 6), and the producer looks ahead.
Where it does not (a producer in a ``select`` branch), the cut stays
inexact: a strict xfail here, listed by ``pssc cuts`` (``test_cuts.py``),
and the run's error names the producer.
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


# -- states and picked buffers: tied where the producer is known ------------------

_STATE = """
  state S { rand bit[8] v; constraint initial -> v == 0; }
  pool S sp; bind sp *;
  action W { input S i; output S o; constraint i.v == 0;
             exec body { message(NONE, "W %u", o.v); } }
  action R { input S i; constraint i.v in [1..3]; exec body { message(NONE, "R %u", i.v); } }
  action T { W w; W w2; R r; activity { @ACT@ } }
"""

_PICK = """
  buffer d_b { rand bit[8] v; }
  pool d_b dp; bind dp *;
  action P { output d_b o; exec body { message(NONE, "P %u", o.v); } }
  action C { input d_b i; constraint i.v < 3; exec body { message(NONE, "C %u", i.v); } }
  action T { P p; P p2; C c; activity { @ACT@ } }
"""

#: _PICK where each P spends a token, one per traversed P (@MAX@), so no
#: extra P can be inferred for c and only the traversed ones can serve it
_PICK_TOK = _PICK.replace(
    "  action P { output d_b o;",
    "  state Tok { rand bit[8] n; constraint initial -> n == 0; }\n"
    "  pool Tok tp; bind tp *;\n"
    "  action P { output d_b o; input Tok ti; output Tok to;\n"
    "             constraint ti.n < @MAX@; constraint to.n == ti.n + 1;")

#: a state written along a chain: s must choose 3 for r (the step's
#: writers each add 1); an inferred writer could also make it 5, so the
#: test reads the trace, which then holds an extra line
_CHAIN = """
  state S { rand bit[8] v; rand bit[1] inc;
            constraint initial -> v == 0 && inc == 0;
            constraint inc == 1 -> v == prev.v + 1; }
  pool S sp; bind sp *;
  action Set { output S o; constraint o.inc == 0;
               exec body { message(NONE, "Set %u", o.v); } }
  action Inc { output S o; constraint o.inc == 1;
               exec body { message(NONE, "Inc %u", o.v); } }
  action R { input S i; constraint i.v == 5; exec body { message(NONE, "R %u", i.v); } }
  action T { Set s; Inc a; Inc b; R r; activity { s; a; b; r; } }
"""

def _act(body, activity):
    return body.replace("@ACT@", activity)


_GAP = ("inexact cut (cut-points §3): which producer ran is known only at run "
        "time, so no flow tie is made, and the producer chooses without "
        "lookahead to the consumer's constraints")


def test_a_state_writer_looks_ahead_to_its_reader():
    """w writes the state r reads, and only a value in [1..3] lets r run;
    no second writer can be inferred (W needs the initial value)."""
    done, failed = _runs(_act(_STATE, "w; r;"))
    assert failed == 0
    assert all(1 <= int(w[1]) <= 3 for w, _ in done)


def test_a_producer_looks_ahead_to_the_input_that_picks_its_output():
    done, failed = _runs(_act(_PICK, "p; c;"))
    assert failed == 0
    assert all(int(p[1]) < 3 for p, _ in done)


def test_of_two_producers_the_later_looks_ahead_only_when_it_must():
    """c picks p's object or p2's: p2 is held to c's constraint only when
    p's object will not do, so p ranges freely."""
    done, failed = _runs(_act(_PICK, "p; p2; c;"))
    assert failed == 0
    assert all(int(p[1]) < 3 or int(p2[1]) < 3 for p, p2, _ in done)
    assert any(int(p[1]) >= 3 for p, _, _ in done)
    assert all(int(c[1]) < 3 for _, _, c in done)


def test_a_chain_of_state_writers_looks_ahead_to_its_end():
    done, failed = _runs(_CHAIN)
    assert failed == 0
    assert done and all(d == [["Set", "3"], ["Inc", "4"], ["Inc", "5"], ["R", "5"]]
                        for d in done)


def test_without_lookahead_each_flow_test_fails_on_some_seed():
    assert _runs(_act(_STATE, "w; r;"), lookahead=False)[1] > 0


@pytest.mark.parametrize("act,lines", [("p; c;", 2), ("p; p2; c;", 3)], ids=["buffer", "buffers"])
def test_without_lookahead_a_pick_fails_or_needs_inference(act, lines):
    """P may also be inferred for c (4a2): without lookahead the run either
    fails or holds an extra P."""
    done, failed = _runs(_act(_PICK, act), lookahead=False)
    assert failed or any(len(d) != lines for d in done)


def test_without_lookahead_the_chain_needs_inference():
    done, failed = _runs(_CHAIN, lookahead=False)
    assert failed or any(len(d) != 4 for d in done)


@pytest.mark.xfail(strict=True, reason=_GAP)
@pytest.mark.parametrize("body", [_act(_STATE, "select { w; w2; } r;"),
                                  _act(_PICK_TOK, "select { p; p2; } c;").replace("@MAX@", "1")],
                         ids=["state", "buffer"])
def test_a_producer_in_a_branch_looks_ahead(body):
    assert _runs(body)[1] == 0


def test_a_producer_in_a_branch_is_backed_by_an_inferred_one():
    """Where c cannot be sure of the branch's P, an inferred P serves it."""
    done, failed = _runs(_act(_PICK, "select { p; p2; } c;"))
    assert failed == 0
    assert all(int(d[-1][1]) < 3 for d in done)


@pytest.mark.parametrize("body,who", [(_act(_STATE, "select { w; w2; } r;"),
                                       "sp@0's current object was output by 'w"),
                                      (_act(_PICK_TOK, "select { p; p2; } c;").replace("@MAX@", "1"),
                                       "(pss_top::P) output it")],
                         ids=["state", "buffer"])
def test_the_error_names_the_producer_that_chose_without_lookahead(body, who):
    model = _lower(_HDR + body + "}\n")
    with pytest.raises(ScopeUnsatError, match="without lookahead") as e:
        for seed in SEEDS:
            run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                      out=lambda _: None)
    assert who in str(e.value) and "cut-points.md §3" in str(e.value)


def test_a_producer_whose_state_is_spent_gives_way_to_one_that_can_run():
    """With the token spent, an inferred P cannot run; a free Q serves c."""
    body = _act(_PICK_TOK, "select { p; p2; } c;").replace("@MAX@", "1").replace(
        "  action C {",
        '  action Q { output d_b o; exec body { message(NONE, "Q %u", o.v); } }\n'
        "  action C {")
    done, failed = _runs(body)
    assert failed == 0
    assert all(int(d[-1][1]) < 3 for d in done)
    assert any(ln[0] == "Q" for d in done for ln in d)

