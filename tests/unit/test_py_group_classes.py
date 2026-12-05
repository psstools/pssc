"""op-model-py's register-group classes (plan 5.2): one class per group type,
written into `regs/<pkg>.py`, whose addresses are the accessor methods'.

Each generated package is loaded and every register its group classes reach
(`RegGroup._pss_walk`) is compared, by path, with `collect_accessors`: the
address, the bus width and the direction.
"""
from __future__ import annotations

import asyncio
import importlib
import itertools
import re
from pathlib import Path

import pytest
import zuspec.ir.core as ir

from pssc import cli, driver
from pssc.targets.py.lower_reg_model import group_class_name
from pssc.targets.reg_layout import _comp_groups, collect_accessors
from pssc.testing import load_py_model, load_py_runtime

_ROOT = Path(__file__).resolve().parents[2]
_OP_MODEL = _ROOT / "examples" / "op_model" / "pss"


def _wb_dma():
    return [str(_OP_MODEL / re.sub(r"^src/pss/", "", ln.strip()))
            for ln in (_OP_MODEL / "files.f").read_text().splitlines()
            if ln.strip() and not ln.startswith("#")]


MODELS = {
    "wb_dma": (_wb_dma, "wb_dma_c"),
    "py_two_groups": (lambda: [str(_ROOT / "tests/progseq/data/py_two_groups.pss")],
                      "pss_top"),
}


def _generate(tmp_path, model, await_style="sync"):
    srcs, root = MODELS[model][0](), MODELS[model][1]
    ns = cli.build_parser().parse_args(
        ["compile", *srcs, "-t", "op-model-py", "-o", str(tmp_path),
         "--root", root, "--py-await", await_style])
    driver.compile(srcs, target="op-model-py", opts=ns)
    pkg = load_py_model(tmp_path)
    return pkg, importlib.import_module(pkg.__name__ + ".regs")


def _components(srcs):
    ctx = driver.translate(srcs)
    assert not ctx.errors, ctx.errors
    seen, out = set(), []
    for dt in ctx.type_map.values():
        if id(dt) not in seen and isinstance(dt, ir.DataTypeComponent):
            seen.add(id(dt))
            if any(True for _ in _comp_groups(dt)):
                out.append(dt)
    return out


def _expected(comp):
    """`{path: (addr, bits, access)}` from the accessors, base 0."""
    out = {}
    for acc in collect_accessors(comp):
        segs = list(acc.segs) + [acc.name]
        for idx in itertools.product(*(range(n) for n in acc.counts)):
            names = list(segs)
            for at, i in zip(acc.array_at, idx):
                names[at] += f"[{i}]"
            addr = acc.const_off + sum(i * s for i, s in zip(idx, acc.strides))
            out[".".join(names)] = (addr, acc.prim_bits, acc.access)
    return out


def _walked(regs, comp, bus):
    """The same, from the group classes: a root group per component group
    field (each element of a group array), walked."""
    out = {}
    for f, g, off, n, stride in _comp_groups(comp):
        cls = getattr(regs, group_class_name(g))
        roots = ([cls(bus, off, f.name)] if n is None else
                 [cls(bus, off + i * stride, f"{f.name}[{i}]")
                  for i in range(n)])
        for root in roots:
            for path, spec, grp in root._pss_walk():
                addr = grp._pss_addr() + spec.offset
                if hasattr(spec, "count"):
                    for k in range(spec.count):
                        out[f"{path}[{k}]"] = (addr + k * spec.stride,
                                               spec.bits, spec.access)
                else:
                    out[path] = (addr, spec.bits, spec.access)
    return out


@pytest.mark.parametrize("model", sorted(MODELS))
@pytest.mark.parametrize("await_style", ["sync", "async"])
def test_group_classes_reach_every_accessor_address(tmp_path, model,
                                                    await_style):
    _pkg, regs = _generate(tmp_path, model, await_style)
    comps = _components(MODELS[model][0]())
    assert comps
    for comp in comps:
        exp = _expected(comp)
        assert exp and _walked(regs, comp, None) == exp, comp.name


def test_wb_dma_group_class_drives_the_bus(tmp_path):
    pkg, regs = _generate(tmp_path, "wb_dma")
    rt = load_py_runtime(model=pkg)
    bus = rt.MemoryBus()
    top = regs.wb_dma_regs_c(bus, base=0x1000)
    top.bank[2].sz.write_val(7)
    assert top.bank[2].sz.read_val() == 7
    assert top.bank[2].sz.addr == 0x1000 + 0x20 + 2 * 0x20 + 0x4
    assert isinstance(top.csr.read(), regs.wb_dma_gcsr_s)
    assert not hasattr(top.int_src_a, "write_val")      # READONLY
    assert [e for e in bus.log if e[0] != "message"][:2] == [
        ("write", 32, 0x1064, 7), ("read", 32, 0x1064, 7)]


def test_async_group_classes_are_coroutine_groups(tmp_path):
    pkg, regs = _generate(tmp_path, "wb_dma", "async")
    aio = load_py_runtime(model=pkg, which="async")
    assert issubclass(regs.wb_dma_regs_c, aio.RegGroup)
    bus = aio.AsyncMemoryBus()
    top = regs.wb_dma_regs_c(bus, base=0x1000)

    async def run():
        await top.bank[1].csr.write_val(3)
        return await top.bank[1].csr.read_val()
    assert asyncio.run(run()) == 3


def test_module_layout_has_no_group_classes(tmp_path):
    srcs = MODELS["py_two_groups"][0]()
    ns = cli.build_parser().parse_args(
        ["compile", *srcs, "-t", "op-model-py", "-o", str(tmp_path),
         "--root", "pss_top", "--py-layout", "module"])
    driver.compile(srcs, target="op-model-py", opts=ns)
    text = "".join(p.read_text() for p in tmp_path.glob("*.py"))
    assert "RegGroup" not in text and "class ctrl_regs_c" not in text
