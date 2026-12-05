"""Register objects in the Python package (plan 6.6, "Tests:").

Nested group and register arrays, group binding driven through the bus,
and the import Protocol compared with the legacy module form's.
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path

import pytest

from pssc import driver
from pssc.testing import load_py_model, load_py_runtime, py_source_texts

_ROOT = Path(__file__).resolve().parents[2]
_OP_MODEL = _ROOT / "examples" / "op_model" / "pss"

_HEAD = "import std_pkg::*;\nimport addr_reg_pkg::*;\n"

#: Two nested arrays: `g.blk[i].R[j]`, at 0x100 + i*0x40 + 0x8 + j*4.
NESTED = _HEAD + """
pure component blk_regs_c : reg_group_c {
    reg_c<bit[32], READWRITE, 32> R[4];
    function bit[64] get_offset_of_instance(string name) { return -1; }
    function bit[64] get_offset_of_instance_array(string name, int index) {
        match (name) { ["R"]: return 0x8 + index*0x4; default: return -1; }
    }
}

pure component top_regs_c : reg_group_c {
    blk_regs_c blk[3];
    function bit[64] get_offset_of_instance(string name) { return -1; }
    function bit[64] get_offset_of_instance_array(string name, int index) {
        match (name) { ["blk"]: return 0x100 + index*0x40; default: return -1; }
    }
}

component pss_top {
    top_regs_c g;

    solve function void initialize(addr_handle_t h) {
        g.set_handle(h);
    }

    target function void put(int i, int j, bit[32] v) {
        g.blk[i].R[j].write_val(v);
    }

    target function bit[32] get(int i, int j) {
        return g.blk[i].R[j].read_val();
    }
}
"""

_IJ = [(0, 0), (0, 3), (1, 2), (2, 1), (2, 3)]


def _addr(base, i, j):
    return base + 0x100 + i * 0x40 + 0x8 + j * 4


def _compile(tmp_path, text, root="pss_top", **kw):
    src = tmp_path / "m.pss"
    src.write_text(text)
    out = tmp_path / "out"
    ns = argparse.Namespace(output_dir=str(out), progseq_root=root, **kw)
    driver.compile([str(src)], target="op-model-py", opts=ns)
    return out


def _load(out, which="sync"):
    mod = load_py_model(out)
    rt = load_py_runtime(model=mod, which=which)
    if which == "async":
        # AsyncMemoryBus imports `pssc_rt` by its absolute name, lazily.
        sys.modules["pssc_rt"] = load_py_runtime(model=mod, which="sync")
    return mod, rt


def _accesses(bus):
    return [(k, a, v) for k, _w, a, v in bus.log if k in ("read", "write")]


# -- nested arrays -----------------------------------------------------------

def test_nested_arrays_subscript_each_segment(tmp_path):
    out = _compile(tmp_path, NESTED)
    text = "".join(py_source_texts(out).values())
    assert re.search(r"\.g\.blk\[i\]\.R\[j\]\.write_val\(", text), text
    assert re.search(r"\.g\.blk\[i\]\.R\[j\]\.read_val\(", text)


def test_nested_arrays_reach_their_addresses(tmp_path):
    mod, rt = _load(_compile(tmp_path, NESTED))
    bus = rt.MemoryBus()
    top = mod.PssTop(bus, 0x4000)
    for n, (i, j) in enumerate(_IJ):
        top.put(i, j, 0x10 + n)
    assert _accesses(bus) == [("write", _addr(0x4000, i, j), 0x10 + n)
                              for n, (i, j) in enumerate(_IJ)]
    for n, (i, j) in enumerate(_IJ):
        assert top.get(i, j) == 0x10 + n
        assert top.g.blk[i].R[j].addr == _addr(0x4000, i, j)


def test_nested_arrays_reach_their_addresses_async(tmp_path):
    mod, rt = _load(_compile(tmp_path, NESTED, py_await="async"), "async")
    bus = rt.AsyncMemoryBus()
    top = mod.PssTop(bus, 0x4000)

    async def run():
        for n, (i, j) in enumerate(_IJ):
            await top.put(i, j, 0x10 + n)
        return [await top.get(i, j) for i, j in _IJ]
    assert asyncio.run(run()) == [0x10 + n for n in range(len(_IJ))]
    assert [e for e in _accesses(bus) if e[0] == "write"] == [
        ("write", _addr(0x4000, i, j), 0x10 + n)
        for n, (i, j) in enumerate(_IJ)]


def test_an_index_out_of_range_is_refused(tmp_path):
    mod, rt = _load(_compile(tmp_path, NESTED))
    top = mod.PssTop(rt.MemoryBus(), 0)
    with pytest.raises(IndexError):
        top.put(3, 0, 1)
    with pytest.raises(IndexError):
        top.put(0, 4, 1)


# -- group binding -----------------------------------------------------------

def test_rebinding_after_construction_moves_the_nested_groups(tmp_path):
    mod, rt = _load(_compile(tmp_path, NESTED))
    bus = rt.MemoryBus()
    top = mod.PssTop(bus, 0x4000)
    top.g.set_handle(0x8000)
    top.put(2, 1, 9)
    assert top.g.blk[2].R[1].addr == _addr(0x8000, 2, 1)
    assert _accesses(bus) == [("write", _addr(0x8000, 2, 1), 9)]


IMPLICIT = _HEAD + """
pure component one_regs_c : reg_group_c {
    reg_c<bit[32], READWRITE, 32> V;
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["V"]: return 0x4; default: return -1; }
    }
}

component leaf_c {
    one_regs_c regs;
    solve function void initialize(addr_handle_t at) { }
    target function void poke(bit[32] v) { regs.V.write_val(v); }
}

component other_c {
    one_regs_c regs;
    solve function void initialize(addr_handle_t at) { }
    target function void poke(bit[32] v) { regs.V.write_val(v); }
}

component pss_top {
    leaf_c a;
    other_c b;
    solve function void initialize(addr_handle_t p, addr_handle_t q) {
        a.initialize(p);
        b.initialize(q);
        b.regs.set_handle(p);
    }
}
"""


def test_implicit_binding_and_a_parent_binding_a_sub_components_group(
        tmp_path):
    """`leaf_c` binds its group implicitly to its own handle; the parent
    binds `other_c`'s group to `p`, not to the `q` that `b` was given. (The
    gate is per component type: a type whose group some parent binds is
    never bound implicitly, so the two need two types.)"""
    mod, rt = _load(_compile(tmp_path, IMPLICIT))
    bus = rt.MemoryBus()
    top = mod.PssTop(bus, 0x1000, 0x2000)
    top.a.poke(1)
    top.b.poke(2)
    assert _accesses(bus) == [("write", 0x1004, 1), ("write", 0x1004, 2)]


# -- the import Protocol -----------------------------------------------------

def _wb_dma():
    return [str(_OP_MODEL / re.sub(r"^src/pss/", "", ln.strip()))
            for ln in (_OP_MODEL / "files.f").read_text().splitlines()
            if ln.strip() and not ln.startswith("#")]


def _protocol(out):
    """The `class ...(Protocol)` block of the generated output, with the
    docstring dropped (it names the layout's runtime module)."""
    text = "".join(py_source_texts(out).values())
    m = re.search(r"^class \w+\(Protocol\):\n((?:    .*\n|\n)*)", text, re.M)
    assert m, "no Protocol class"
    body = re.sub(r'    """.*?"""\n', "", m.group(1), flags=re.S)
    return [ln.strip() for ln in body.splitlines()
            if re.match(r"(async )?def ", ln.strip())]


@pytest.mark.parametrize("model", ["wb_dma", "nested", "implicit"])
@pytest.mark.parametrize("await_style", ["sync", "async"])
def test_the_package_protocol_equals_the_module_protocol(tmp_path, model,
                                                         await_style):
    if model == "wb_dma":
        srcs, root = _wb_dma(), "wb_dma_c"
    else:
        src = tmp_path / "m.pss"
        src.write_text(NESTED if model == "nested" else IMPLICIT)
        srcs, root = [str(src)], "pss_top"
    protos = []
    for layout in ("package", "module"):
        out = tmp_path / layout
        driver.compile(srcs, target="op-model-py", opts=argparse.Namespace(
            output_dir=str(out), progseq_root=root, py_layout=layout,
            py_await=await_style))
        protos.append(_protocol(out))
    assert protos[0] and protos[0] == protos[1]


READ_ONLY_16 = _HEAD + """
pure component ro_regs_c : reg_group_c {
    reg_c<bit[16], READONLY, 16> A;
    reg_c<bit[16], READONLY, 16> B[2];
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["A"]: return 0x0; default: return -1; }
    }
    function bit[64] get_offset_of_instance_array(string name, int index) {
        match (name) { ["B"]: return 0x2 + index*0x2; default: return -1; }
    }
}

component pss_top {
    ro_regs_c g;
    solve function void initialize(addr_handle_t h) { g.set_handle(h); }
    target function bit[16] sum() { return g.A.read_val() + g.B[1].read_val(); }
}
"""


def test_a_read_only_16_bit_model_asks_only_for_read16(tmp_path):
    out = _compile(tmp_path, READ_ONLY_16)
    names = [re.search(r"def (\w+)", d).group(1) for d in _protocol(out)]
    assert "read16" in names
    assert not {"write16", "read32", "write32", "read8", "write8",
                "read64", "write64"} & set(names), names
    mod, rt = _load(out)
    bus = rt.MemoryBus()
    bus.write16(0x500, 3)
    bus.write16(0x504, 4)
    assert mod.PssTop(bus, 0x500).sum() == 7
