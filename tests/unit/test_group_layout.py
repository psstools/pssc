"""`reg_layout.group_layout`: register offsets as a function of the group TYPE.

A backend that generates one class per register group type (the Python
target's register objects) needs each group's members at offsets from the
group's own base, independent of the path that reached it. `collect_accessors`
is now a path-accumulating walk over `group_layout`, so the two cannot disagree
by construction; the equivalence test below checks the claim from the outside
anyway, by enumerating every index of every array, because an address is the
one thing a golden snapshot cannot check.
"""
from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest

import zuspec.ir.core as ir
from pssc import driver
from pssc.targets import progseq_model as pm
from pssc.targets.reg_layout import (_comp_groups, collect_accessors,
                                     group_layout, reachable_group_types)

_ROOT = Path(__file__).resolve().parents[2]
_OP_MODEL = _ROOT / "examples" / "op_model" / "pss"

#: Index combinations enumerated per register; past this, the first
#: `_CAP` in lexical order are checked and the cap is reported.
_CAP = 4096


def _wb_dma():
    return [str(_OP_MODEL / re.sub(r"^src/pss/", "", ln.strip()))
            for ln in (_OP_MODEL / "files.f").read_text().splitlines()
            if ln.strip() and not ln.startswith("#")]


def _small():
    from pssc.testing import op_model_sources
    return list(op_model_sources())


MODELS = {
    "wb_dma": _wb_dma,
    "small": _small,
    "py_two_groups": lambda: [str(_ROOT / "tests/progseq/data/py_two_groups.pss")],
    "offset_fold": lambda: [str(_ROOT / "tests/progseq/data/offset_fold.pss")],
    "hal_fixture": lambda: [str(_ROOT / "tests/plugins/pssc_hal_fixture/model/dev.pss")],
}


def _translate_text(src: str):
    from pssc.ast2ir import AstToIrTranslator
    from pssc.frontend import Parser
    p = Parser()
    p.parses([("m.pss", src)])
    ctx = AstToIrTranslator().translate(p.link(), files=p.file_map)
    assert not ctx.errors, ctx.errors
    return ctx


def _components(ctx):
    """Every component type with register groups whose offsets all fold
    (an unfoldable one is a refusal, tested separately)."""
    seen = {}
    for dt in ctx.type_map.values():
        if not isinstance(dt, ir.DataTypeComponent) or id(dt) in seen:
            continue
        try:
            if not list(_comp_groups(dt)):
                continue
            collect_accessors(dt)
        except (pm.OffsetFoldError, driver.CompileError):
            continue
        seen[id(dt)] = dt
    return list(seen.values())


def _segments(comp, acc):
    """``[(offset, stride, count)]`` along ``acc.path``, read from
    `group_layout` one level at a time: the type-based view of the address."""
    by_name = {f.name: (g, off, n, st)
               for f, g, off, n, st in _comp_groups(comp)}
    g, off, n, st = by_name[acc.path[0]]
    segs = [(off, st, n)]
    for name in acc.path[1:]:
        child = {c.name: c for c in group_layout(g)}[name]
        segs.append((child.offset, child.stride, child.count))
        g = child.dtype
    return segs


def _check_equivalent(comp, acc, capped):
    segs = _segments(comp, acc)
    arrays = [s for s in segs if s[2] is not None]
    assert [s[1] for s in arrays] == list(acc.strides), acc.path
    assert [s[2] for s in arrays] == list(acc.counts), acc.path
    combos = itertools.product(*(range(s[2]) for s in arrays))
    n = 0
    for idx in combos:
        if n == _CAP:
            capped.append(".".join(acc.path))
            break
        n += 1
        flat = acc.const_off + sum(i * s for i, s in zip(idx, acc.strides))
        it = iter(idx)
        typed = sum(o + (next(it) * st if c is not None else 0)
                    for o, st, c in segs)
        assert flat == typed, (acc.path, idx, hex(flat), hex(typed))


@pytest.mark.parametrize("model", sorted(MODELS))
def test_group_offsets_sum_to_every_accessor_address(model):
    ctx = driver.translate(MODELS[model]())
    assert not ctx.errors, ctx.errors
    comps = _components(ctx)
    assert comps, f"{model}: no component with register groups"
    capped, checked = [], 0
    for comp in comps:
        for acc in collect_accessors(comp):
            _check_equivalent(comp, acc, capped)
            checked += 1
    assert checked
    if capped:
        print(f"{model}: enumeration capped at {_CAP} for {capped}")


SHARED = """
import std_pkg::*;
import addr_reg_pkg::*;

pure component leaf_regs_c : reg_group_c {
    reg_c<bit[32], READWRITE, 32> A;
    reg_c<bit[32], READONLY, 32>  B[2];
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["A"]: return 0x0; default: return -1; }
    }
    function bit[64] get_offset_of_instance_array(string name, int index) {
        match (name) { ["B"]: return 0x8 + index*0x4; default: return -1; }
    }
}

pure component mid_regs_c : reg_group_c {
    leaf_regs_c x;
    leaf_regs_c y[3];
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["x"]: return 0x100; default: return -1; }
    }
    function bit[64] get_offset_of_instance_array(string name, int index) {
        match (name) { ["y"]: return 0x200 + index*0x40; default: return -1; }
    }
}

component pss_top {
    mid_regs_c m;
    leaf_regs_c l;
}
"""


def test_a_group_type_reached_twice_is_listed_once_children_first():
    ctx = _translate_text(SHARED)
    top = ctx.type_map["pss_top"]
    names = [g.name.split("::")[-1] for g in reachable_group_types(top)]
    assert names == ["leaf_regs_c", "mid_regs_c"]


def test_layout_is_one_level_in_declaration_order():
    ctx = _translate_text(SHARED)
    mid = ctx.type_map["mid_regs_c"]
    got = [(c.name, c.kind, c.offset, c.count, c.stride)
           for c in group_layout(mid)]
    assert got == [("x", "group", 0x100, None, None),
                   ("y", "group", 0x200, 3, 0x40)]
    leaf = {c.name: c for c in group_layout(ctx.type_map["leaf_regs_c"])}
    assert (leaf["B"].kind, leaf["B"].offset, leaf["B"].count,
            leaf["B"].stride, leaf["B"].access) == ("reg", 0x8, 2, 0x4,
                                                    "READONLY")
    assert leaf["A"].value_bits == 32 and leaf["A"].prim_bits == 32
    assert group_layout(mid) is group_layout(mid)      # memoised


def test_an_unfoldable_offset_refuses_the_same_way_through_both():
    src = SHARED.replace('["x"]: return 0x100;', '["z"]: return 0x100;')
    ctx = _translate_text(src)
    top, mid = ctx.type_map["pss_top"], ctx.type_map["mid_regs_c"]
    with pytest.raises(pm.OffsetFoldError) as via_layout:
        group_layout(mid)
    with pytest.raises(pm.OffsetFoldError) as via_accessors:
        collect_accessors(top)
    assert str(via_layout.value) == str(via_accessors.value)
    assert via_layout.value.node is via_accessors.value.node
    assert via_layout.value.node.name == "x"


def test_check_register_offsets_message_is_unchanged():
    from types import SimpleNamespace
    from pssc.targets.op_model import OpModelTarget
    src = SHARED.replace('["x"]: return 0x100;', '["z"]: return 0x100;')
    top = _translate_text(src).type_map["pss_top"]
    with pytest.raises(driver.CompileError) as e:
        OpModelTarget.check_register_offsets(
            None, SimpleNamespace(comp_dtypes=[top]))
    assert str(e.value) == "1 register offset(s) cannot be evaluated"
    diags = [str(d) for d in e.value.errors]
    # Located at the `x` field of mid_regs_c: the innermost declaration.
    assert diags == ["m.pss:17:17: pss_top: register group 'mid_regs_c' declares no "
                     "instance named 'x' (its get_offset_of_instance would "
                     "return the -1 error sentinel)"], diags


def test_a_register_wider_than_64_bits_is_refused():
    src = SHARED.replace("reg_c<bit[32], READWRITE, 32> A;",
                         "reg_c<bit[128], READWRITE, 128> A;")
    ctx = _translate_text(src)
    with pytest.raises(driver.CompileError, match="128 bits"):
        group_layout(ctx.type_map["leaf_regs_c"])
    with pytest.raises(driver.CompileError, match="register 'm.x.A' is 128"):
        collect_accessors(ctx.type_map["pss_top"])
