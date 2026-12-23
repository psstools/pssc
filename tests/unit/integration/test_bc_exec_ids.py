"""Executor ids on host requests (pssc full-PSS plan F5.4a).

A component's ``set_executor(x)`` puts executor ``x`` in force for its
actions: the requests they issue carry ``x``'s row in the image's EXEC table
(instance order), and the host maps that back to the executor's path.
"""
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from zuspec.be import bc
from zuspec.be.bc.interp.host import CallTable, HostCall
from zuspec.be.bc.interp.vm import VM
from zuspec.be.bc.model import ZbcModel

from .test_activity_bc_runs import _lower, trace

# be-bc's own test helper, from the checkout zuspec.be.bc is imported from
sys.path.insert(0, str(Path(bc.__file__).resolve().parents[4]
                       / "tests/unit/interp"))
from abi_script import ScriptedHost  # noqa: E402

_SRC = """\
import std_pkg::*;
import addr_reg_pkg::*;
import executor_pkg::*;
component core_c : executor_c<> { }
component dev0_c {
    core_c core;
    addr_handle_t ram;
    exec init_down { %s }
    action W { exec body { write32(comp.ram, 1); } }
}
component dev1_c {
    core_c core;
    addr_handle_t ram;
    exec init_down { %s }
    action W { exec body { write32(make_handle_from_handle(comp.ram, 4), 2); } }
}
component pss_top {
    transparent_addr_space_c<> sys_mem;
    dev0_c d0;
    dev1_c d1;
    exec init_down {
        transparent_addr_region_s<> r;
        r.size = 0x1000;
        r.addr = 0x8000;
        d0.ram = sys_mem.add_region(r);
        d1.ram = d0.ram;
    }
    action T { activity { do dev0_c::W; do dev1_c::W; } }
}
"""


def _executors(init: str):
    """(image executor paths, each request's (address, executor))."""
    model = _lower(_SRC % (init, init))
    model = ZbcModel.from_container(model.to_container())   # through the EXEC section
    vm = VM(model, out=lambda ln: None)
    host = ScriptedHost(HostCall(vm, vm.root_frame(model.entry_coro, 0)))
    host.run()
    return [e["path"] for e in model.executors], [(s.what, s.executor) for s in host.taken]


def test_each_sub_components_requests_carry_its_executor():
    paths, reqs = _executors("set_executor(core);")
    # the root sets none: an inferred default executor, path "" (pssvm 8e)
    assert paths == ["d0.core", "d1.core", ""]
    assert reqs == [("w@0x8000", 0), ("w@0x8004", 1)]


def test_without_set_executor_requests_carry_the_default_executor():
    """Every model has an executor (owner ruling, 2026-11-26): with none
    set, one is inferred, and every component runs on it."""
    paths, reqs = _executors("")
    assert paths == ["d0.core", "d1.core", ""]
    assert [e for _, e in reqs] == [2, 2]


def _c_executors(init: str, src: str = None):
    """``_executors`` on the C engine (F5.4a2): the image's executor paths
    (``exec_path``, checked against ``exec_id``) and each request's
    (address, executor), as its host takes them."""
    from zuspec.rt.eng.host import DONE, ERROR, REQS, Engine

    from pssc.testing import native

    from . import act_sweep
    model = _lower(src if src is not None else _SRC % (init, init))
    symbol = act_sweep._symbol(model)
    reqs = []
    with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                opts="verbosity=0") as eng:
        paths = [eng.exec_path(i) for i in range(len(model.executors))]
        assert [eng.exec_id(p) for p in paths] == list(range(len(paths)))
        assert eng.exec_id("no.such") == -1 and eng.exec_path(len(paths)) == ""
        call = eng.call(symbol, (), obj_slots=native._action_obj(model, symbol))
        try:
            while (r := call.run()).status != DONE:
                assert r.status == REQS, r.error if r.status == ERROR else r
                while (q := call.take()) is not None:
                    reqs.append((f"{q.kind}@{q.addr:#x}", q.executor))
                    call.complete(q.req_id, 0 if q.kind == "r" else None)
        finally:
            call.end()
    return paths, reqs


def test_the_c_engine_carries_the_same_executor_ids():
    paths, reqs = _c_executors("set_executor(core);")
    assert paths == ["d0.core", "d1.core", ""]
    assert reqs == [("w@0x8000", 0), ("w@0x8004", 1)]
    assert [e for _, e in _c_executors("")[1]] == [2, 2]


# A template's type argument is kept (F5.4b1): `executor_claim_s<t_s>` and
# `executor_c<t_s>` have a `trait` of type t_s, so its fields can be
# constrained and assigned; the claim takes the trait of the executor it is
# assigned (F5.4b3).
_TRAIT = """\
import std_pkg::*;
import executor_pkg::*;
struct t_s : executor_trait_s { rand int in [0..3] cid; }
component core_c : executor_c<t_s> { }
component pss_top {
    executor_c<t_s> e;
    core_c c;
    executor_group_c<t_s> g;
    exec init_down {
        e.trait.cid = 2;
        c.trait.cid = 3;
        g.add_executor(e);
        g.add_executor(c);
    }
    action A {
        rand executor_claim_s<t_s> ec;
        constraint ec.trait.cid > 2;
        exec body {
            message(NONE, "ec=%d e=%d c=%d", ec.trait.cid,
                    comp.e.trait.cid, comp.c.trait.cid);
        }
    }
}
"""


def test_type_arguments_give_the_trait_its_fields():
    assert trace(_TRAIT, "pss_top::A") == ["ec=3 e=2 c=3"]


# Executor groups (24.6.1.2): `add_executor` in an init block fills a group,
# resolved when the model is lowered; the image's EXEC section lists each
# group with its trait type and members (executor ids).
_GROUPS = """\
import std_pkg::*;
import executor_pkg::*;
struct t_s : executor_trait_s { rand int in [0..3] cid; }
component core_c : executor_c<t_s> { }
component bfm_c : executor_c<t_s> { }
component hybrid_c : executor_group_c<t_s> {
    core_c cores[2];
    bfm_c bfms[1];
    exec init_down {
        foreach (c: cores) { add_executor(c); }
        foreach (b: bfms) { add_executor(b); }
    }
}
component C {
    executor_c<> e;
    executor_group_c<> eg;
    exec init_down { eg.add_executor(e); }
}
component pss_top {
    executor_group_c<t_s> g;
    executor_c<t_s> e0, e1;
    executor_c<> d;
    hybrid_c h;
    C c1, c2;
    exec init_down { %s }
    action A { exec body { message(NONE, "A"); } }
}
"""


def _groups(init: str):
    model = _lower(_GROUPS % init, "pss_top::A")
    model = ZbcModel.from_container(model.to_container())   # through the EXEC section
    paths = [e["path"] for e in model.executors]
    return ({e["path"]: e["trait"] for e in model.executors},
            [(g["path"], g["trait"], [paths[m] for m in g["members"]])
             for g in model.exec_groups])


def test_add_executor_fills_groups_with_their_trait():
    traits, groups = _groups("g.add_executor(e1); g.add_executor(h.cores[1]);")
    assert traits["e0"] == "t_s" and traits["d"] == "executor_pkg::empty_executor_trait_s"
    assert groups == [
        ("g", "t_s", ["e1", "h.cores[1]"]),
        ("h", "t_s", ["h.cores[0]", "h.cores[1]", "h.bfms[0]"]),     # LRM Ex 291
        ("c1.eg", "executor_pkg::empty_executor_trait_s", ["c1.e"]),  # LRM Ex 292
        ("c2.eg", "executor_pkg::empty_executor_trait_s", ["c2.e"]),
    ]


def _group_error(init: str) -> str:
    try:
        _lower(_GROUPS % init, "pss_top::A")
    except Exception as ex:      # noqa: BLE001 - the message is the check
        return str(ex)
    raise AssertionError("no error")


def test_add_executor_twice_to_a_group_is_an_error():
    assert "already in group 'g'" in _group_error("g.add_executor(e0); g.add_executor(e0);")


def test_add_executor_of_another_trait_type_is_an_error():
    msg = _group_error("g.add_executor(d);")
    assert "trait type 'executor_pkg::empty_executor_trait_s'" in msg and "has 't_s'" in msg


def test_add_executor_under_a_condition_is_refused():
    assert "not a top-level statement" in _group_error("if (true) { g.add_executor(e0); }")


# Executor claims (24.6.2.3): an action's `executor_claim_s<T>` is assigned
# an executor of the nearest group of trait T, solved with the action, so
# its trait fields are the executor's; the action's requests carry it.
_CLAIM = """\
import std_pkg::*;
import addr_reg_pkg::*;
import executor_pkg::*;
struct t_s : executor_trait_s { rand int in [0..3] cid; }
component sub_c {
    executor_c<t_s> x;
    action S {
        rand executor_claim_s<t_s> ec;
        exec body { write32(make_handle_from_handle(comp.ram, 0x10 + 4 * ec.trait.cid), 0); }
    }
    addr_handle_t ram;
}
component pss_top {
    transparent_addr_space_c<> sys_mem;
    addr_handle_t ram;
    executor_group_c<t_s> g;
    executor_c<t_s> e0, e1;
    sub_c s;
    exec init_down {
        transparent_addr_region_s<> r;
        r.size = 0x1000;
        r.addr = 0x8000;
        ram = sys_mem.add_region(r);
        s.ram = ram;
        e0.trait.cid = 0;
        e1.trait.cid = 1;
        s.x.trait.cid = 2;
        g.add_executor(e0);
        g.add_executor(e1);
        %s
    }
    action A {
        rand executor_claim_s<t_s> ec;
        %s
        exec body { write32(make_handle_from_handle(comp.ram, 4 * ec.trait.cid), 0); }
    }
    action T { activity { do A; do A; do sub_c::S; } }
}
"""


def _claims(init: str = "", constraint: str = "", seed: int = 0):
    """(executor paths, each request's (address offset, executor path))."""
    model = _lower(_CLAIM % (init, constraint))
    model = ZbcModel.from_container(model.to_container())
    vm = VM(model, out=lambda ln: None)
    host = ScriptedHost(HostCall(vm, vm.root_frame(model.entry_coro, seed)))
    host.run()
    paths = [e["path"] for e in model.executors]
    return paths, [(int(s.what[2:], 16) - 0x8000, paths[s.executor]) for s in host.taken]


def test_a_claim_takes_the_executor_its_trait_constraint_picks():
    paths, reqs = _claims(constraint="constraint ec.trait.cid == 1;")
    assert paths == ["e0", "e1", "s.x", ""]
    assert reqs[:2] == [(4, "e1"), (4, "e1")]
    # S's context is s: no group there, so the nearest is pss_top's g
    assert reqs[2][1] in ("e0", "e1") and reqs[2][0] == 0x10 + 4 * int(reqs[2][1][1])


def test_an_unconstrained_claim_takes_a_member_and_its_trait():
    seen = set()
    for seed in range(8):
        for v, ex in _claims(seed=seed)[1][:2]:
            assert ex in ("e0", "e1") and v == 4 * int(ex[1])
            seen.add(ex)
    assert seen == {"e0", "e1"}


def test_the_nearest_group_wins():
    # a group in S's own context (s.gs) is nearer than pss_top's g
    src = _CLAIM.replace("    executor_c<t_s> x;\n",
                         "    executor_c<t_s> x;\n    executor_group_c<t_s> gs;\n"
                         "    exec init_down { gs.add_executor(x); }\n")
    model = _lower(src % ("", ""))
    vm = VM(model, out=lambda ln: None)
    host = ScriptedHost(HostCall(vm, vm.root_frame(model.entry_coro, 0)))
    host.run()
    paths = [e["path"] for e in model.executors]
    assert (host.taken[2].what, paths[host.taken[2].executor]) == ("w@0x8018", "s.x")


def test_a_claim_with_no_matching_group_is_an_error():
    msg = _group_error_of(_CLAIM.replace("g.add_executor(e0);", "")
                          .replace("g.add_executor(e1);", "")
                          .replace("executor_group_c<t_s> g;", ""))
    assert "no executor group of trait" in msg


def test_two_claims_in_an_action_are_an_error():
    msg = _group_error_of(_CLAIM % ("", "rand executor_claim_s<t_s> ec2;"), raw=True)
    assert "2 executor claims" in msg


def _group_error_of(src: str, raw: bool = False) -> str:
    try:
        _lower(src if raw else src % ("", ""))
    except Exception as ex:      # noqa: BLE001 - the message is the check
        return str(ex)
    raise AssertionError("no error")


def test_the_c_engine_assigns_the_same_claims():
    paths, reqs = _c_executors("", _CLAIM % ("", "constraint ec.trait.cid == 1;"))
    assert paths == ["e0", "e1", "s.x", ""]
    assert reqs[:2] == [("w@0x8004", 1), ("w@0x8004", 1)]
    off = int(reqs[2][0][2:], 16) - 0x8010
    assert reqs[2][1] in (0, 1) and off == 4 * reqs[2][1]



_QUERY = _SRC.replace("write32(comp.ram, 1);",
                      "if (executor() != null) { write32(comp.ram, 1); } "
                      "else { write32(make_handle_from_handle(comp.ram, 8), 1); }"
                      ).replace("write32(make_handle_from_handle(comp.ram, 4), 2);",
                                "if (executor() == null) { write32(comp.ram, 2); } "
                                "else { write32(make_handle_from_handle(comp.ram, 4), 2); }")


def _query(init: str):
    """``executor()`` (24.6.2.5, F5.4c): each request's (address, executor)."""
    model = _lower(_QUERY % (init, init))
    model = ZbcModel.from_container(model.to_container())
    vm = VM(model, out=lambda ln: None)
    host = ScriptedHost(HostCall(vm, vm.root_frame(model.entry_coro, 0)))
    host.run()
    return [(s.what, s.executor) for s in host.taken]


def test_executor_is_the_default_without_an_executor_and_set_with_one():
    # with none set, the inferred default: never null (owner ruling, 2026-11-26)
    assert _query("") == [("w@0x8000", 2), ("w@0x8004", 2)]
    assert _query("set_executor(core);") == [("w@0x8000", 0), ("w@0x8004", 1)]


def test_the_c_engine_answers_executor_the_same():
    for init in ("", "set_executor(core);"):
        assert _c_executors(init, _QUERY % (init, init))[1] == _query(init)


def test_executor_is_the_claimed_one():
    src = _CLAIM.replace(
        "exec body { write32(make_handle_from_handle(comp.ram, 4 * ec.trait.cid), 0); }",
        "exec body { if (executor() != null) "
        "{ write32(make_handle_from_handle(comp.ram, 4 * ec.trait.cid), 0); } }", 1)
    assert src != _CLAIM
    model = _lower(src % ("", "constraint ec.trait.cid == 1;"))
    vm = VM(model, out=lambda ln: None)
    host = ScriptedHost(HostCall(vm, vm.root_frame(model.entry_coro, 0)))
    host.run()
    assert [(s.what, s.executor) for s in host.taken][:2] == [("w@0x8004", 1)] * 2


# `get_context()` (LRM 21.7.1.1.1): an executor's context in the scenario that
# asks. An import handed one can compare it with the context its own request
# carries, which is what a bench gives a later call back.
_CONTEXT = """\
import executor_pkg::*;
import target function void host_ctx(int id, chandle c);
component ex_c : executor_c<> { int k; }
component pss_top {
    ex_c e0, e1;
    exec init_down { set_executor(e0); %(init)s }
    function void who(int id) { host_ctx(id, executor().get_context()); }
    exec run_start { host_ctx(6, executor().get_context()); }
    action A {
        exec pre_solve { %(pre_solve)s }
        exec body {
            chandle c;
            ex_c x;
            c = executor().get_context();
            host_ctx(1, c);
            host_ctx(2, executor().get_context());
            %(assign)s
            host_ctx(3, x.get_context());
            host_ctx(4, comp.e1.get_context());
            comp.who(5);
        }
    }
}
"""


def _context_model(init="", pre_solve="", assign="x = executor();"):
    model = _lower(_CONTEXT % dict(init=init, pre_solve=pre_solve, assign=assign),
                   "pss_top::A")
    return ZbcModel.from_container(model.to_container())


@contextmanager
def _pyvm_host(model):
    t = CallTable(VM(model, out=lambda ln: None))
    yield t.new, t.call, []


@contextmanager
def _c_host(model):
    from zuspec.rt.eng.host import Engine

    from pssc.testing import native
    with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                opts="verbosity=0") as eng:
        said = []
        eng.on_message(lambda sev, level, text: said.append(text))
        yield eng.new_obj, eng.call_obj, said


def _contexts(host, model):
    """Two scenarios of ``A`` side by side, a request of each in turn: for
    each, [(id, value, the request's context, its executor)] and the context
    of ``e1``; and the message a run-time error ended it with, or None."""
    from zuspec.be.bc.interp.host import DONE, ERROR, REQS
    with host(model) as (new, call, said):
        root = new("pss_top", 0)
        calls = [call(new("A", root)) for _ in range(2)]
        got, e1, errors = [[], []], [0, 0], [None, None]
        live = [0, 1]
        while live:
            for i in list(live):
                r = calls[i].run()
                if r.status != REQS:
                    assert r.status in (DONE, ERROR), r
                    if r.status == ERROR:       # the C engine says why in a message
                        errors[i] = " ".join([str(r.error or r.exc), *said])
                    live.remove(i)
                    continue
                e1[i] = calls[i].context(1)
                while (q := calls[i].take()) is not None:
                    got[i].append((*q.args, q.ctx, q.executor))
                    calls[i].complete(q.req_id)
        for c in calls:
            c.end()
    return got, e1, errors


@pytest.mark.parametrize("host", [_pyvm_host, _c_host], ids=["pyvm", "native"])
def test_get_context_is_the_context_the_requests_carry(host):
    got, e1, errors = _contexts(host, _context_model())
    assert errors == [None, None]
    for reqs, other in zip(got, e1):
        assert [r[0] for r in reqs] == [6, 1, 2, 3, 4, 5]
        assert {r[3] for r in reqs} == {0}                   # all on e0
        mine = reqs[0][2]
        assert mine and other and mine != other
        assert [r[2] for r in reqs] == [mine] * 6
        assert [r[1] for r in reqs] == [mine] * 4 + [other, mine]
    # each scenario has its own
    assert not {got[0][0][2], e1[0]} & {got[1][0][2], e1[1]}


@pytest.mark.parametrize("host", [_pyvm_host, _c_host], ids=["pyvm", "native"])
@pytest.mark.parametrize("assign", ["", "x = null;"], ids=["unassigned", "null"])
def test_get_context_of_a_null_executor_is_a_run_time_error(host, assign):
    got, _, errors = _contexts(host, _context_model(assign=assign))
    assert [r[0] for r in got[0]] == [6, 1, 2]
    assert "get_context() of a null executor reference" in errors[0]


@pytest.mark.parametrize("where", [
    dict(init="who(9);"),                                   # through a function
    dict(init="chandle q; q = e0.get_context();"),
    dict(pre_solve="chandle q; q = executor().get_context();"),
], ids=["init_function", "init", "pre_solve"])
def test_get_context_is_refused_before_the_scenario_runs(where):
    with pytest.raises(Exception, match=r"get_context(\(\)|') is a target function"):
        _context_model(**where)


# An exported function's code serves every instance of its component type, so
# an executor it names is known only when it is the one of its type.
_CONTEXT_FN = """\
import executor_pkg::*;
import target function void host_ctx(int id, chandle c);
component tap_c : executor_c<> {
    target function void ping(int id) { host_ctx(id, get_context()); }
}
component mon_c : executor_c<> {
    target function void ping(int id) { host_ctx(id, get_context()); }
}
component pss_top {
    tap_c tap%(n)s;
    mon_c mon;
    target function void run() {
        host_ctx(1, tap%(i)s.get_context());
        host_ctx(2, mon.get_context());
        tap%(i)s.ping(3);
        mon.ping(4);
    }
}
"""


def _context_fn_model(tmp_path, **kw):
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "m.pss").write_text(_CONTEXT_FN % kw)
    model = bc_session.lower(driver.translate([str(tmp_path / "m.pss")]),
                             "pss_top", functions=["*"])
    return ZbcModel.from_container(model.to_container())


@pytest.mark.parametrize("host", [_pyvm_host, _c_host], ids=["pyvm", "native"])
def test_an_exported_function_asks_a_named_executor(host, tmp_path):
    from zuspec.be.bc.interp.host import DONE, REQS
    got = []
    with host(_context_fn_model(tmp_path, n="", i="")) as (new, call, said):
        c = call(new("pss_top", 0), "run")
        while (r := c.run()).status == REQS:
            while (q := c.take()) is not None:
                got.append(tuple(q.args))
                c.complete(q.req_id)
        assert r.status == DONE, (r, said)
        tap, mon = c.context(0), c.context(1)
        c.end()
    assert tap and mon and tap != mon
    assert got == [(1, tap), (2, mon), (3, tap), (4, mon)]


_CONTEXT_OF_TWO = """\
import executor_pkg::*;
import target function void host_ctx(int id, chandle c);
component tap_c : executor_c<> {
    target function void ping(int id) { host_ctx(id, get_context()); }
}
component grp_c {
    tap_c near, far;
    exec init_down { set_executor(near); }
    target function void both(int id) {
        host_ctx(id, near.get_context());
        host_ctx(id + 1, far.get_context());
    }
    action A {
        exec body {
            host_ctx(1, comp.far.get_context());
            comp.near.ping(2);
            comp.both(4);
        }
    }
}
component pss_top {
    tap_c tap[2];
    grp_c g[2];
    target function void run() {
        host_ctx(1, tap[1].get_context());
        tap[0].ping(2);
        tap[1].ping(3);
        g[1].both(4);
    }
}
"""


@pytest.mark.parametrize("host", [_pyvm_host, _c_host], ids=["pyvm", "native"])
def test_an_exported_function_asks_one_of_several_executors(host, tmp_path):
    """The code is shared by the instances: each gets its own context. Rows:
    tap[0], tap[1], g[0].near, g[0].far, g[1].near, g[1].far."""
    from pssc import driver
    from pssc.testing import bc_session
    from zuspec.be.bc.interp.host import DONE, REQS
    (tmp_path / "m.pss").write_text(_CONTEXT_OF_TWO)
    model = bc_session.lower(driver.translate([str(tmp_path / "m.pss")]), "pss_top",
                             functions=["*"])
    model = ZbcModel.from_container(model.to_container())

    def rows(c):
        got = []
        while (r := c.run()).status == REQS:
            while (q := c.take()) is not None:
                got.append(tuple(q.args))
                c.complete(q.req_id)
        assert r.status == DONE, (r, said)
        ctx = [c.context(k) for k in range(6)]
        c.end()
        assert len(set(ctx)) == 6 and all(ctx)
        return [(i, ctx.index(v)) for i, v in got]

    with host(model) as (new, call, said):
        top, sub = new("pss_top", 0), new.__self__.sub
        assert rows(call(top, "run")) == [(1, 1), (2, 0), (3, 1), (4, 4), (5, 5)]
        assert rows(call(sub(top, "tap[0]"), "ping", [7])) == [(7, 0)]
        assert rows(call(sub(top, "tap[1]"), "ping", [7])) == [(7, 1)]
        for k in (0, 1):
            g, near = sub(top, f"g[{k}]"), 2 + 2 * k
            assert rows(call(g, "both", [7])) == [(7, near), (8, near + 1)]
            assert rows(call(new("grp_c::A", g))) == [
                (1, near + 1), (2, near), (4, near), (5, near + 1)]


_NULL = """\
import std_pkg::*;
import executor_pkg::*;
component ex_c : executor_c<> { }
component pss_top {
    ex_c e0;
    exec init_down { set_executor(e0); }
    action A {
        exec body {
            ex_c x;
            %s
            if (x == null) { message(NONE, "null"); } else { message(NONE, "set"); }
        }
    }
}
"""


def test_an_executor_handle_is_null_until_it_is_assigned():
    assert trace(_NULL % "", "pss_top::A") == ["null"]
    assert trace(_NULL % "x = executor();", "pss_top::A") == ["set"]
