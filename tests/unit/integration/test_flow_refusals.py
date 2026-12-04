"""Static flow-object and resource refusals (M8a6, design §4 item 8): models
no plan can run are refused before any solve, with a location.

ir-core ``xf/pss_lower/flow_checks.py`` finds them over the pool and ICL
tables; the bc action-tree builder raises the first one.
"""
import pytest

from zuspec.ir.core.xf.pss_lower.flow_checks import (
    BIND, CLAIMS, PARALLEL, STATE_ARRAY, STREAM, FlowChecks)
from zuspec.ir.core.xf.pss_lower.icl import IclTable
from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_pool_binding import _table

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _fc(src, root="pss_top::T"):
    ctx, t = _table(src)
    return FlowChecks(IclTable(t, root_action=root))


def _kinds(fc):
    return sorted(p.kind for p in fc.problems)


_STREAM = """
stream data_s { rand bit[8] v; }
component pss_top {
    pool data_s sp;
    bind sp *;
    action R { input data_s i; }
    %s
    action T { activity { parallel { do R; %s } } }
}
"""


def test_a_stream_input_with_no_producer_can_never_pair():
    fc = _fc(_STREAM % ("", ""))
    assert _kinds(fc) == [STREAM]
    p = fc.problems[0]
    assert "stream input 'i' of 'R' can never pair" in p.message
    assert "sp@<root>" in p.message and p.loc is not None and p.loc.line == 6


def test_a_stream_with_a_producer_is_fine():
    fc = _fc(_STREAM % ("action S { output data_s o; }", "do S;"))
    assert fc.problems == []


_CLAIMS = """
resource r_s {}
component pss_top {
    pool [2] r_s rp;
    bind rp *;
    action A { lock r_s r[%d]; %s }
    action T { activity { do A; } }
}
"""


def test_a_claim_array_larger_than_the_pool_is_refused():
    assert _fc(_CLAIMS % (2, "")).problems == []
    fc = _fc(_CLAIMS % (3, ""))
    assert _kinds(fc) == [CLAIMS]
    assert "'A' claims 3 instances of resource pool rp@<root>, which has 2" \
        in fc.problems[0].message
    assert fc.problems[0].loc is not None


def test_separate_claims_add_up():
    fc = _fc(_CLAIMS % (2, "share r_s s;"))
    assert _kinds(fc) == [CLAIMS]


def test_a_state_array_on_one_pool_is_refused():
    """9.3.4: each element of a state array must be bound to a different
    pool, input or output alike (a pool holds one state object)."""
    src = """
state st_s { rand bit[4] v; }
component pss_top {
    pool st_s sp;
    bind sp *;
    action A { %s st_s s[2]; }
    action T { activity { do A; } }
}
"""
    for kind in ("input", "output"):
        fc = _fc(src % kind)
        assert _kinds(fc) == [STATE_ARRAY]
        assert "state reference array 's' of 'A'" in fc.problems[0].message


_BIND = """
buffer b_s { rand bit[8] v; }
buffer c_s { rand bit[8] v; }
stream s_s { rand bit[8] v; }
component pss_top {
    pool b_s bp1; pool b_s bp2; pool s_s ssp;
    bind bp1 {P.o};
    bind bp2 {C.i};
    bind ssp *;
    action P { output b_s o; }
    action C { input b_s i; }
    action Q { output s_s o; }
    action U { input s_s i; }
    action T { P p; C c; Q q; activity { p; c; q; bind %s; } }
}
"""


def test_a_bind_across_pools_is_refused():
    fc = _fc(_BIND % "p.o c.i")
    assert _kinds(fc) == [BIND]
    assert "different pools, bp1@<root> and bp2@<root>" in fc.problems[0].message
    assert fc.problems[0].loc is not None


def test_a_bind_across_kinds_is_refused():
    fc = _fc(_BIND % "q.o c.i")
    assert _kinds(fc) == [BIND]
    assert "different kinds" in fc.problems[0].message


_PAR = """
resource r_s {}
component pss_top {
    pool [4] r_s rp;
    bind rp *;
    action L2 { lock r_s r[2]; }
    action L3 { lock r_s r[3]; }
    action N { }
    action S { share r_s r; }
    action T { activity { parallel { do L2; %s } } }
}
"""


def test_parallel_shares_need_an_instance_no_branch_locks():
    # shares may all use one instance; L2 + L2 leaves none for them
    assert _fc(_PAR % "do S; do S;").problems == []
    fc = _fc(_PAR % "do L2; do S;")
    assert _kinds(fc) == [PARALLEL]
    assert "lock 4 instances of resource pool rp@<root> at once on every path " \
        "and share another; it has 4" in fc.problems[0].message


def test_parallel_lock_demand_over_the_pool_is_refused():
    fc = _fc(_PAR % "do L3;")
    assert _kinds(fc) == [PARALLEL]
    assert "lock 5 instances of resource pool rp@<root> at once on every path; " \
        "it has 4" in fc.problems[0].message


def test_parallel_demand_takes_the_cheapest_path():
    # one branch may start with N, so the two need not overlap
    assert _fc(_PAR % "select { do L3; do N; }").problems == []
    assert _fc(_PAR % "{ do N; do L3; }").problems == []
    assert _kinds(_fc(_PAR % "select { do L3; { do L3; } }")) == [PARALLEL]


def test_raise_first_is_located():
    fc = _fc(_CLAIMS % (3, ""))
    with pytest.raises(UnsupportedConstructError) as e:
        fc.raise_first()
    assert "claims 3 instances" in str(e.value)


def test_untraversed_actions_are_not_checked():
    fc = _fc(_CLAIMS.replace("do A;", "") % (3, ""))
    assert fc.problems == []
