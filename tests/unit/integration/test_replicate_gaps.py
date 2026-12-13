"""`replicate` gaps (docs/design/replicate-design.md §2), one probe per gap.

Phase P0 of the design: each gap the survey found is a named, strict xfail
here, so the phase that closes it turns it into a pass (and must then drop
the marker). The K1 tests come first: they are calibrated against today's
miscompile (a later node constrained only against the *last* iteration of a
loop node), which was confirmed when they were written.

A test that expects a refusal matches the LRM clause in the message, so an
unrelated error elsewhere in the flow does not satisfy it.
"""
import subprocess
import sys
import textwrap

import pytest

from .test_activity_bc_runs import _lower, trace

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    enum e_t { E0, E1 };
    action P { rand bit[4] v; exec body { message(NONE, "v%%d", v); } }
    action Q { int n; exec body { n = 2; } }
    action C { activity { %s } }
    action T {
        %s
    }
}
"""


def _src(t, c=""):
    return _SRC % (c, t)


def _traces(t, c="", seeds=range(20)):
    return [[int(x[1:]) for x in trace(_src(t, c), seed=s)] for s in seeds]


def _gap(gap, why):
    return pytest.mark.xfail(strict=True, reason="%s: %s" % (gap, why))


# --- K1: a loop node in a cone with a later outer node (§9) -----------------

_K1 = "P c; %s activity { %s (%s) { do P with { v < c.v; }; } c; }"


@pytest.mark.parametrize("count,decl", [
    ("3", ""),
    ("n", "rand bit[3] n; constraint n == 3;"),
])
def test_k1_replicate_couples_every_copy_to_a_later_node(count, decl):
    for r in _traces(_K1 % (decl, "replicate", count), seeds=range(30)):
        assert len(r) == 4 and r[3] > max(r[:3]), r


def test_k1_a_rand_count_couples_only_the_copies_that_run():
    # BOUNDED (P4.4): 3 copies, copy k under `if (n > k)`; only those run
    # bind c, so the count still varies.
    rs = _traces(_K1 % ("rand bit[3] n; constraint n in [1..3];", "replicate", "n"),
                 seeds=range(30))
    for r in rs:
        assert 2 <= len(r) <= 4 and r[-1] > max(r[:-1]), r
    assert len({len(r) for r in rs}) > 1, rs


@pytest.mark.parametrize("decl,count", [
    ("rand int n;", "n"),                    # no upper bound at all
    ("rand bit[8] n;", "n"),                 # 255: above the limit (D5, 64)
    ("rand bit[4] n; rand int m;", "n + m"),
])
def test_k1_a_coupled_count_with_no_bound_is_refused(decl, count):
    # E-cap (design §4), P4.5
    with pytest.raises(Exception, match=r"needs a bounded count because a constraint "
                       r"in its body reads c.*'%s' has no upper bound below 64"
                       % count.replace("+", r"\+")):
        _lower(_src(_K1 % (decl, "replicate", count)))


def test_k1_repeat_in_a_cone_with_a_later_node_is_refused():
    with pytest.raises(Exception, match=r"repeat body reads c, traversed after"):
        _lower(_src(_K1 % ("", "repeat", "3")))


# --- L2: the count's type and sign ------------------------------------------

def test_l2_negative_constant_count_is_refused():
    with pytest.raises(Exception, match=r"negative.*11\.5\.1\.1"):
        _lower(_src("activity { replicate (-1) { do P; } }"))


def test_l2_enum_count_is_refused():
    with pytest.raises(Exception, match=r"integer.*11\.5\.1\.1"):
        _lower(_src("rand e_t k; activity { replicate (k) { do P; } }"))



@pytest.mark.parametrize("body", [
    "static const int N = -2; activity { replicate (N) { do P; } }",
    "activity { replicate (-(2)) { do P; } }",
])
def test_l2_negative_folded_count_is_refused(body):
    with pytest.raises(Exception, match=r"is -2; it must not be negative.*11\.5\.1\.1"):
        _lower(_src(body))


@pytest.mark.parametrize("body", [
    # A plain field's initializer may change before the activity runs, so it
    # is not folded: a negative value is caught at run time instead.
    "int n = -1; activity { replicate (n) { do P; } }",
    "rand bit[4] n; activity { replicate (n) { do P; } }",
    "static const int N = 2; activity { replicate (N + 1) { do P; } }",
    "activity { replicate (0) { do P; } }",
])
def test_l2_integer_counts_are_accepted(body):
    _lower(_src(body))

_RUN_NEG = textwrap.dedent("""
    import sys
    sys.path.insert(0, %r)
    from integration.test_activity_bc_runs import trace
    trace(%r)
""")


@pytest.mark.parametrize("kw", ["replicate", "repeat"])
def test_l2_negative_count_at_run_time_is_an_error(kw):
    src = _src("rand int in [-2..-1] n; activity { %s (n) { do P; } }" % kw)
    tests_unit = __file__.rsplit("/integration/", 1)[0]
    try:
        p = subprocess.run([sys.executable, "-c", _RUN_NEG % (tests_unit, src)],
                           capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        pytest.fail("hung")
    assert p.returncode != 0 and "evaluated to -" in p.stderr, p.stderr[-500:]


# --- L3: in-place expansion with a non-constant count -----------------------

@pytest.mark.parametrize("kind", ["parallel", "schedule"])
def test_l3_rand_count_under_parallel_runs(kind):
    # BOUNDED (P5.1): 4 branches, branch k under `if (n > k)`
    t = ("rand bit[3] n; constraint n in [1..4];"
         " activity { %s { replicate (n) { do P with { v == 9; }; } } }" % kind)
    lens = {len(r) for r in _traces(t)}
    assert lens <= {1, 2, 3, 4} and len(lens) > 1, lens


def test_l3_rand_count_under_parallel_with_index_and_a_static_branch():
    t = ("rand bit[3] n; constraint n in [0..3];"
         " activity { parallel { do P with { v == 7; };"
         " replicate (i : n) { do P with { v == i; }; } } }")
    rs = _traces(t)
    for r in rs:
        assert sorted(r) == sorted([7] + list(range(len(r) - 1))), r
    assert len({len(r) for r in rs}) > 1, rs


# P5.2: under a join that counts branches, an inactive copy is no branch at
# all (one alternative of the block per count). A sequence of three A's takes
# three turns, B one; C after the block shows where the join released it.
_JOIN_SRC = """\
import std_pkg::*;
component pss_top {
  action A { exec body { message(NONE, "A"); } }
  action B { exec body { message(NONE, "B"); } }
  action C { exec body { message(NONE, "C"); } }
  action T { rand bit[2] n; constraint n <= 2; activity { %s } }
}
"""
_AAA = "sequence { do A; do A; do A; }"


@pytest.mark.parametrize("join,want", [
    ("parallel join_first(1)", {"A A A C", "A B A C A", "A B B A C A"}),
    ("schedule join_first(1)", {"A A A C", "A B A C A", "A B B A C A"}),
    ("parallel join_select(1)", {"A A A C", "A B A A C", "A B A C A", "A B B A C A"}),
    ("parallel join_branch(L1)", {"A A A C", "A B A A C", "A B B A A C"}),
])
def test_l3_rand_count_under_a_counting_join(join, want):
    from .test_bc_join_scope import _run
    label = "L1: " if "join_branch" in join else ""
    m = _lower(_JOIN_SRC % ("%s { %s%s replicate (n) { do B; } } do C;"
                            % (join, label, _AAA)), "pss_top::T")
    got = {_run(m, seed=s) for s in range(16)}
    # n == 0 must not release the join at once ("A C A A")
    assert got == want, got


def test_l3_two_rand_counts_under_join_first():
    from .test_bc_join_scope import _run
    m = _lower(_JOIN_SRC % ("parallel join_first(1) { replicate (n) { do B; }"
                            " replicate (i : n) { sequence { do A; do A; } } } do C;"),
               "pss_top::T")
    assert {_run(m, seed=s) for s in range(16)} == {"C", "B A A C", "B B A A A A C"}


# P5.3: a label array with a bounded rand count under parallel/schedule;
# branch k is the named sub-activity R[k] under `if (n > k)`.
@pytest.mark.parametrize("kind", ["parallel", "schedule"])
def test_l3_rand_count_label_array_under_parallel(kind):
    t = ("rand bit[3] n; constraint n in [1..3];"
         " activity { %s { replicate (n) R[]: { p: do P; } } }"
         " constraint R[0].p.v == 4;" % kind)
    rs = _traces(t)
    for r in rs:
        assert 1 <= len(r) <= 3 and 4 in r, r
    assert {len(r) for r in rs} == {1, 2, 3}


def test_l3_rand_count_label_array_under_parallel_reference_implies_the_copy():
    t = ("rand bit[3] n; constraint n in [1..3];"
         " activity { parallel { replicate (n) R[]: { p: do P; } } }"
         " constraint R[2].p.v == 4;")
    assert all(len(r) == 3 and 4 in r for r in _traces(t))


def test_l3_rand_count_label_array_under_parallel_size_and_foreach():
    t = ("rand bit[3] n; constraint n in [0..3];"
         " activity { parallel { replicate (n) R[]: { p: do P; } }"
         " if (R.size() == 2) { do P with { v == 11; }; } }"
         " constraint foreach (R[i]) { R[i].p.v == 5; }")
    rs = _traces(t)
    for r in rs:
        fives = [v for v in r if v == 5]
        assert r == fives + ([11] if len(fives) == 2 else []), r
    assert {r.count(5) for r in rs} == {0, 1, 2, 3}


# P5.4: a bounded rand count directly in a select: one alternative per
# possible copy, alternative k eligible only when n > k.
def test_l3_rand_count_under_select_picks_a_live_copy():
    t = ("rand bit[3] n; constraint n in [0..2];"
         " activity { select { replicate (i : n) { do P with { v == i; }; }"
         " do P with { v == 9; }; } }")
    rs = _traces(t, seeds=range(40))
    assert all(len(r) == 1 for r in rs), rs
    assert {r[0] for r in rs} == {0, 1, 9}


def test_l3_rand_count_label_array_under_select():
    t = ("rand bit[3] n; constraint n in [1..3];"
         " activity { select { replicate (i : n) R[]: { p: do P with { v == i + 4; }; }"
         " do P with { v == 9; }; } }")
    rs = _traces(t, seeds=range(40))
    assert all(len(r) == 1 for r in rs), rs
    assert {r[0] for r in rs} == {4, 5, 6, 9}


def test_l3_rand_count_label_array_under_join_first():
    from .test_bc_join_scope import _run
    m = _lower(_JOIN_SRC % ("parallel join_first(1) { %s replicate (n) R[]: { do B; } }"
                            " do C;" % _AAA), "pss_top::T")
    got = {_run(m, seed=s) for s in range(16)}
    assert got == {"A A A C", "A B A C A", "A B B A C A"}, got


@pytest.mark.parametrize("body,match", [
    ("rand int n; activity { parallel { replicate (n) { do P; } } }",
     r"needs a bounded count because its copies are the branches"),
    ("rand bit[2] n; activity { parallel { L: replicate (n) { do P; } } }",
     r"label on a replicate \(L:\) directly inside parallel needs an iteration"),
])
def test_l3_rand_count_under_parallel_refusals(body, match):
    with pytest.raises(Exception, match=match):
        _lower(_src(body))


# --- L4: the count must be known at solve time ------------------------------

def test_l4_count_assigned_at_run_time_is_refused():
    t = ("Q q; activity { q; replicate (q.n) { do P; } }")
    with pytest.raises(Exception, match=r"11\.5\.1\.1 d"):
        _lower(_src(t))


# --- L5: label-array paths --------------------------------------------------

def test_l5_if_on_a_copy_under_parallel():
    t = ("activity { parallel { replicate (2) R[]: { p: do P; } }"
         " if (R[1].p.v > 100) { do P; } }")
    assert all(len(r) == 2 for r in _traces(t))


def test_l5_variable_index_in_a_constraint():
    t = ("rand bit[1] k; activity { replicate (2) R[]: { p: do P; } }"
         " constraint R[k].p.v == 5;")
    for r in _traces(t):
        assert 5 in r, r


def test_l5_rand_count_with_a_label_array():
    t = ("rand bit[3] n; constraint n in [1..3];"
         " activity { replicate (n) R[]: { p: do P; } }"
         " constraint R[0].p.v == 4;")
    rs = _traces(t)
    for r in rs:
        assert 1 <= len(r) <= 3 and r[0] == 4, r
    assert {len(r) for r in rs} == {1, 2, 3}


def test_l5_rand_count_label_array_reference_implies_the_copy():
    # D3: naming R[2] in a parent constraint makes copy 2 exist (n == 3)
    t = ("rand bit[3] n; constraint n in [1..3];"
         " activity { replicate (n) R[]: { p: do P; } }"
         " constraint R[2].p.v == 4;")
    assert all(r == r[:2] + [4] for r in _traces(t))


def test_l5_rand_count_label_array_zero_copies_and_with():
    t = ("rand bit[3] n; constraint n in [0..3];"
         " activity { replicate (n) R[]: { p: do P with { v == 9; }; }"
         " do P with { v == 1; }; }")
    rs = _traces(t)
    assert all(r == [9] * (len(r) - 1) + [1] for r in rs)
    assert {len(r) for r in rs} == {1, 2, 3, 4}


def test_l5_size_of_a_label_array():
    t = ("activity { replicate (3) R[]: { p: do P; }"
         " if (R.size() == 3) { do P with { v == 11; }; } }")
    assert all(r[-1] == 11 and len(r) == 4 for r in _traces(t))


def test_l5_foreach_over_a_label_array():
    t = ("activity { replicate (3) R[]: { p: do P; } }"
         " constraint foreach (R[i]) { R[i].p.v == i + 1; }")
    assert all(r == [1, 2, 3] for r in _traces(t))


def test_l5_parent_constraint_before_the_activity():
    t = ("constraint R[1].p.v == 6;"
         " activity { replicate (2) R[]: { p: do P; } }")
    assert all(r[1] == 6 for r in _traces(t))


# --- L6: a label in a replicate needs a label array -------------------------

@pytest.mark.parametrize("kind", ["", "parallel"])
def test_l6_label_without_a_label_array_is_refused(kind):
    rep = "replicate (2) { p: do P; }"
    t = "activity { %s }" % ("%s { %s }" % (kind, rep) if kind else rep)
    with pytest.raises(Exception, match=r"11\.5\.1\.1 f"):
        _lower(_src(t))


# --- L7: outer handles ------------------------------------------------------

@pytest.mark.parametrize("kind", ["", "parallel", "schedule"])
def test_l7_outer_handle_is_refused(kind):
    rep = "replicate (2) { p; }"
    t = "P p; activity { %s }" % ("%s { %s }" % (kind, rep) if kind else rep)
    with pytest.raises(Exception, match=r"11\.5\.1\.1 g"):
        _lower(_src(t))


def test_l7_handle_array_index_out_of_range_is_refused():
    t = "P c[2]; activity { replicate (i : 3) { c[i]; } }"
    with pytest.raises(Exception, match=r"c\[2\]|out of range|does not exist"):
        _lower(_src(t))


# --- L8: copies under parallel claim concurrently (Ex 341 shape) ------------

_L8 = """\
import std_pkg::*;
component pss_top {
    resource R {}
    pool [1] R rp; bind rp *;
    action A { lock R r; exec body { message(NONE, "a"); } }
    action T { %s }
}
"""


def test_l8_constant_copies_in_parallel_lock_concurrently():
    """Holds today: the unrolled copies are distinct nodes."""
    with pytest.raises(Exception, match=r"lock 2 instances.*\(14\.2\)"):
        _lower(_L8 % "activity { parallel { replicate (2) { do A; } } }")
    assert _lower(_L8 % "activity { replicate (2) { do A; } }")


def test_l8_rand_copies_in_parallel_lock_concurrently():
    t = ("rand bit[2] n; constraint n in [2..3];"
         " activity { parallel { replicate (n) { do A; } } }")
    with pytest.raises(Exception, match=r"lock .*\(14\.2\)"):
        _lower(_L8 % t)


# --- L10: lookahead over a rand count (Ex 115 shape) ------------------------

def test_l10_ex115_shape():
    t = ("rand int in [2..4] count;"
         " activity { replicate (count) RL[]: { a: do P; }"
         " if (RL[count-1].a.v > 7) { do P with { v == 0; }; } }"
         " constraint RL[0].a.v == 10;")
    for r in _traces(t):
        assert r[0] == 10 and 2 <= len(r) <= 5, r
        # the extra P runs exactly when the last live copy's v > 7
        n = len(r) - 1 if len(r) >= 3 and r[-1] == 0 and r[-2] > 7 else len(r)
        assert 2 <= n <= 4 and (r[n - 1] > 7) == (len(r) == n + 1), r


# --- P5.6: the standard's own replicate examples ----------------------------
# Numbered as in the design doc (PDF numbering); in
# resources/Portable_Test_Stimulus_Standard_v3.0.md they are Example 86
# (Ex 112), the my_ip_c example in 24.x (Ex 332), Example 300 (Ex 341) and
# Example 302 (Ex 343).

def test_p56_ex112_rand_count_of_sequences_under_parallel():
    t = ("rand int in [2..4] count;"
         " activity { parallel { replicate (count) {"
         " do P with { v == 1; }; do P with { v == 2; }; } } }")
    rs = _traces(t)
    for r in rs:
        k = r.count(1)
        assert 2 <= k <= 4 and r.count(2) == k and len(r) == 2 * k, r
        # each copy's B follows its own A
        assert all(r[:i].count(1) >= r[:i].count(2) for i in range(len(r))), r
    assert len({len(r) for r in rs}) > 1, rs


_EX332 = """\
import std_pkg::*;
component pss_top {
    resource core_r {}
    pool [8] core_r core_pool; bind core_pool *;
    action op1 { lock core_r core; exec body { message(NONE, "1%%d", core.instance_id); } }
    action op2 { share core_r core; exec body { message(NONE, "2%%d", core.instance_id); } }
    action T { %s activity { schedule { replicate (%s) { select { do op1; do op2; } } } } }
}
"""


@pytest.mark.parametrize("decl,count,lens", [
    ("", "10", {10}),
    ("rand bit[4] n; constraint n in [8..10];", "n", {8, 9, 10}),
])
def test_p56_ex332_replicated_select_under_schedule(decl, count, lens):
    rs = [[int(x) for x in trace(_EX332 % (decl, count), seed=s)]
          for s in range(10)]
    for r in rs:
        assert len(r) in lens and all(x // 10 in (1, 2) and x % 10 < 8
                                      for x in r), r
    assert len({x // 10 for r in rs for x in r}) == 2, rs
    if len(lens) > 1:
        assert len({len(r) for r in rs}) > 1, rs


_EX341 = """\
import std_pkg::*;
import addr_reg_pkg::*;
component pss_top {
  action my_op { rand addr_claim_s<> claim; constraint claim.size == 20; }
  contiguous_addr_space_c<> mem;
  exec init_up {
    addr_region_s<> region1, region2;
    region1.size = 50; (void)mem.add_region(region1);
    region2.size = 10; (void)mem.add_region(region2);
  }
  action T { activity { repeat (3) { do my_op; } } }
}
"""


@_gap("L8", "address claims are not allocated by pssc at all yet "
            "(address-space-bc-design.md); Ex 341 test1 cannot run")
def test_p56_ex341_as_written_repeat_recycles_claims():
    assert _lower(_EX341)


def test_p56_ex341_lock_analogue_is_unsat():
    # Ex 341's test2 with a pool lock in place of the address claim: three
    # concurrent copies, room for one.
    with pytest.raises(Exception, match=r"lock .*\(14\.2\)"):
        _lower(_L8 % "activity { parallel { replicate (3) { do A; } } }")


_L8_2 = _L8.replace("pool [1]", "pool [2]")


def test_p56_ex341_rand_count_is_limited_by_concurrent_locks():
    # P5.7: `n <= 2` from the pool's size (ir-core `_lock_limits`); the
    # copy guarded `n > 2` is not probed for locks (be-bc `unlockable`)
    t = ("rand bit[2] n; constraint n in [1..3];"
         " activity { parallel { replicate (n) { do A; } } }")
    for s in range(5):
        assert 1 <= len(trace(_L8_2 % t, seed=s)) <= 2


@pytest.mark.parametrize("c1,c2,decl", [
    ("1", "2", ""),
    ("a", "b", "rand bit[2] a; rand bit[2] b; constraint { a in [0..1]; b in [1..2]; }"),
])
def test_p56_ex343_two_replicates_side_by_side_under_parallel(c1, c2, decl):
    t = ("%s activity { parallel { replicate (%s) do P with { v == 1; };"
         " replicate (%s) do P with { v == 2; }; } }" % (decl, c1, c2))
    rs = _traces(t)
    for r in rs:
        assert sorted(r) == [1] * r.count(1) + [2] * r.count(2), r
        assert r.count(1) <= 1 and 1 <= r.count(2) <= 2, r
    if decl:
        assert len({(r.count(1), r.count(2)) for r in rs}) > 1, rs
    else:
        assert all(sorted(r) == [1, 2, 2] for r in rs), rs
