"""F8.6a: an action locks or shares an array of resources (``lock R r[2]``):
each element is its own claim of a distinct pool instance (LRM 15.2), and
one action never claims one instance twice, array or not."""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from zuspec.be.bc.interp.activation import ScopeUnsatError

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """\
component pss_top {
  function void probe(bit[8] x) { }
  resource rs_s { }
  pool[4] rs_s rp;
  bind rp *;
  action LA {
    lock rs_s r[2];
    exec body { comp.probe(r[0].instance_id); comp.probe(r[1].instance_id); }
  }
  action LC {
    lock rs_s r[2];
    constraint { r[0].instance_id == 3; }
    exec body { comp.probe(r[0].instance_id); comp.probe(r[1].instance_id); }
  }
  action SA {
    share rs_s r[3];
    exec body { comp.probe(r[0].instance_id); comp.probe(r[1].instance_id);
                comp.probe(r[2].instance_id); }
  }
  action L2 {
    lock rs_s a; lock rs_s b;
    exec body { comp.probe(a.instance_id); comp.probe(b.instance_id); }
  }
  action T_lock { activity { do LA; } }
  action T_constrained { activity { do LC; } }
  action T_share { activity { do SA; } }
  action T_two { activity { do L2; } }
  action T_par { activity { parallel { do LA; do LA; } } }
}
"""


def _lower(tmp_path_factory, text, name):
    p = tmp_path_factory.mktemp(name) / "m.pss"
    p.write_text(text)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", debug=True)


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    return _lower(tmp_path_factory, MODEL, "rarr")


def _run(model, action, seed=1):
    calls = []
    entry = next(i for i, c in enumerate(model.coros) if c.name == action)
    result, _ = bc_session.run(model, entry, seed, out=lambda line: None,
                               bindings={"pss_top::probe": calls.append})
    return result, calls


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
@pytest.mark.parametrize("action,n", [("T_lock", 2), ("T_share", 3), ("T_two", 2)])
def test_elements_claim_distinct_instances(model, action, n, seed):
    result, ids = _run(model, action, seed)
    assert result.verdict == "ok", result.error
    assert len(ids) == n and len(set(ids)) == n and all(0 <= i < 4 for i in ids)


def test_a_constraint_on_an_element_holds(model):
    result, ids = _run(model, "T_constrained")
    assert result.verdict == "ok", result.error
    assert ids[0] == 3 and ids[1] != 3


@pytest.mark.parametrize("seed", [1, 2])
def test_parallel_array_locks_take_four_distinct_instances(model, seed):
    result, ids = _run(model, "T_par", seed)
    assert result.verdict == "ok", result.error
    assert sorted(ids) == [0, 1, 2, 3]


@pytest.mark.parametrize("decl", ["lock rs_s r[2];", "lock rs_s a; lock rs_s b;"])
def test_a_pool_too_small_is_an_error(tmp_path_factory, decl):
    text = MODEL.split("  action LA")[0].replace("pool[4]", "pool[1]") + (
        "  action L { %s exec body { comp.probe(0); } }\n  action T { activity { do L; } }\n}\n" % decl)
    m = _lower(tmp_path_factory, text, "small")
    # refused before any solve, at L (M8a6 FlowChecks)
    with pytest.raises(ScopeUnsatError, match=r"m\.pss:6: 'L' claims 2 instances of resource pool rp"):
        _run(m, "T")


# F8.6b: a resource's rand attributes are one value per pool instance,
# whichever actions claim it, and satisfy the constraints of all of them
# (LRM 16.4.4).
ATTRS = """\
component pss_top {
  function void probe(bit[8] x) { }
  enum rsrc_kind_e {A, B, C, D};
  resource rsrc_obj { rand rsrc_kind_e kind; }
  pool[2] rsrc_obj rsrc_pool;
  bind rsrc_pool *;
  resource ra_s { rand bit[4] attr; constraint attr < 12; }
  pool[3] ra_s rp;
  bind rp *;
  action do_something {
    share rsrc_obj my_rsrc_inst;
    constraint my_rsrc_inst.kind != A;
    exec body { comp.probe(my_rsrc_inst.instance_id); comp.probe(my_rsrc_inst.kind); }
  }
  action do_something_else {
    lock rsrc_obj my_rsrc_inst;
    exec body { comp.probe(my_rsrc_inst.instance_id); comp.probe(my_rsrc_inst.kind); }
  }
  // LRM Example 148
  action T_ex148 {
    do_something a1, a2;
    do_something_else a3, a4;
    activity {
      parallel {
        a1 with { my_rsrc_inst.kind != B; };
        a2 with { my_rsrc_inst.kind != C; };
        a3;
      }
      a4 with { my_rsrc_inst.kind == A; };
    }
  }
  action L {
    lock ra_s r;
    exec body { comp.probe(r.instance_id); comp.probe(r.attr); }
  }
  action L1 {
    lock ra_s r;
    constraint r.attr == 1;
    exec body { comp.probe(r.instance_id); comp.probe(r.attr); }
  }
  action LA {
    lock ra_s r[2];
    constraint r[0].attr == r[1].attr + 5;
    exec body { comp.probe(r[0].attr); comp.probe(r[1].attr); }
  }
  action T_one { activity { do L1; } }
  action T_same { activity { repeat (8) { do L; } } }
  action T_arr { activity { do LA; } }
  action T_spread { activity { do L with { r.attr == 1; }; do L with { r.attr == 2; };
                               do L with { r.attr == 3; }; } }
  action T_none { activity { do L with { r.attr == 1; }; do L with { r.attr == 2; };
                             do L with { r.attr == 3; }; do L with { r.attr == 4; }; } }
  action S {
    share ra_s r;
    exec body { comp.probe(r.instance_id); comp.probe(r.attr); }
  }
  action T_sel { activity { select { do L with { r.attr == 3; }; do S with { r.attr == 5; }; } } }
}
"""


@pytest.fixture(scope="module")
def attrs(tmp_path_factory):
    return _lower(tmp_path_factory, ATTRS, "rattr")


def _pairs(calls):
    return list(zip(calls[0::2], calls[1::2]))


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_a_constraint_on_an_attribute_holds(attrs, seed):
    result, calls = _run(attrs, "T_one", seed)
    assert result.verdict == "ok", result.error
    assert calls[1] == 1


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_one_instance_keeps_its_attributes(attrs, seed):
    result, calls = _run(attrs, "T_same", seed)
    assert result.verdict == "ok", result.error
    seen = {}
    for iid, a in _pairs(calls):
        assert seen.setdefault(iid, a) == a and a < 12
    assert len(_pairs(calls)) == 8


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_lrm_example_148(attrs, seed):
    result, calls = _run(attrs, "T_ex148", seed)
    assert result.verdict == "ok", result.error
    got = _pairs(calls)
    by_kind = {k: [p for p in got if p[1] == k] for k in range(4)}
    # a1 and a2 share the instance of kind D; a3 locks the other, which a4
    # (kind A) then takes
    assert len(by_kind[3]) == 2 and by_kind[3][0][0] == by_kind[3][1][0]
    assert len(by_kind[0]) == 2 and by_kind[0][0][0] == by_kind[0][1][0]
    assert by_kind[0][0][0] != by_kind[3][0][0]


@pytest.mark.parametrize("seed", [1, 2])
def test_array_elements_have_their_own_attributes(attrs, seed):
    result, calls = _run(attrs, "T_arr", seed)
    assert result.verdict == "ok", result.error
    assert calls[0] == calls[1] + 5


@pytest.mark.parametrize("seed", [1, 2])
def test_claims_spread_over_instances_to_satisfy_attributes(attrs, seed):
    result, calls = _run(attrs, "T_spread", seed)
    assert result.verdict == "ok", result.error
    got = _pairs(calls)
    assert [a for _, a in got] == [1, 2, 3] and len({i for i, _ in got}) == 3


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_a_branch_not_taken_leaves_attributes_free(attrs, seed):
    # F8.6e: the instances' attributes are not fixed before the select
    # chooses a branch, so either branch finds an instance to its liking
    result, calls = _run(attrs, "T_sel", seed)
    assert result.verdict == "ok", result.error
    assert len(calls) == 2 and calls[1] in (3, 5)


def test_more_attribute_values_than_instances_is_unsat(attrs):
    with pytest.raises(ScopeUnsatError):
        _run(attrs, "T_none")


def test_attributes_run_the_same_on_the_c_engine(tmp_path):
    pytest.importorskip("zuspec.rt.eng.host")
    from zuspec.be.bc.interp.extern import ImportProvider, Memory

    class Log(ImportProvider):
        def __init__(self):
            self.xs = []

        def call(self, fn_id, args):
            self.xs.append(args[0])
            return 0

    p = tmp_path / "n.pss"
    p.write_text("import function void probe(int x);\n" + ATTRS.replace(
        "  function void probe(bit[8] x) { }\n", "").replace("comp.probe", "probe"))
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top", functions=["*"])
    for name in ("T_ex148", "T_spread", "T_same"):
        entry = next(i for i, co in enumerate(m.coros) if co.name == name)
        logs = []
        for engine in ("py", "c"):
            log = Log()
            s = bc_session.Session(m, seed=1, memory=Memory(), imports=log, engine=engine)
            s.run_entry(entry, name)
            logs.append(log.xs)
        if name == "T_ex148":
            # parallel branches interleave their calls differently per engine
            logs = [sorted(x) for x in logs]
        assert logs[0] == logs[1] and logs[0], name


BIG = """\
component pss_top {
  function void probe(bit[8] x) { }
  resource rs_s { }
  pool[100] rs_s rp;
  bind rp *;
  action L99 { lock rs_s r; constraint r.instance_id == 99;
               exec body { comp.probe(r.instance_id); } }
  action L3 { lock rs_s r[3]; exec body { comp.probe(r[0].instance_id); } }
  action LA { lock rs_s r[70]; exec body { comp.probe(r[0].instance_id); } }
  action LB { lock rs_s r[30]; exec body { comp.probe(r[0].instance_id); } }
  action LC { lock rs_s r[31]; exec body { comp.probe(r[0].instance_id); } }
  action T_hi { activity { do L99; } }
  action T_mix { activity { parallel { do L99; do L3; } } }
  action T_arr { activity { parallel { do L99; do LA; } } }
  action T_full { activity { parallel { do LA; do LB; } } }
  action T_over { activity { parallel { do LA; do LC; } } }
  action T_clash { activity { parallel { do L99; do L99; } } }
  action T_seq { activity { repeat (3) { do LA; } } }
}
"""


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    return _lower(tmp_path_factory, BIG, "rbig")


def _iids(result):
    return [v for k, v in result.solved.items() if k.endswith("instance_id")]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_pool_over_63_instances_reaches_its_last_one(big, seed):
    assert _run(big, "T_hi", seed)[1] == [99]
    _, calls = _run(big, "T_mix", seed)
    assert 99 in calls and len(set(calls)) == 2


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_concurrent_locks_over_a_large_pool_are_distinct(big, seed):
    got = _iids(_run(big, "T_arr", seed)[0])
    assert len(got) == 71 and len(set(got)) == 71 and 99 in got
    got = _iids(_run(big, "T_full", seed)[0])
    assert sorted(got) == list(range(100))


def test_a_large_pool_reuses_instances_in_sequence(big):
    result, calls = _run(big, "T_seq")
    assert result.verdict == "ok" and len(calls) == 3


def test_a_large_pool_oversubscribed_is_unsat(big):
    with pytest.raises(ScopeUnsatError):
        _run(big, "T_clash")
    # 101 locks of 100: refused by counting, before the solver (F8.11)
    with pytest.raises(ScopeUnsatError, match="no instance of rp"):
        _run(big, "T_over")


def test_the_c_engine_refuses_a_pool_over_63_instances(tmp_path):
    pytest.importorskip("zuspec.rt.eng.host")
    from zuspec.be.bc.interp.extern import Memory

    p = tmp_path / "b.pss"
    p.write_text(BIG)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top", functions=["*"])
    entry = next(i for i, co in enumerate(m.coros) if co.name == "T_hi")
    with pytest.raises(Exception) as e:
        bc_session.Session(m, seed=1, memory=Memory(), engine="c").run_entry(entry, "T_hi")
    print("C:", type(e.value).__name__, e.value)
