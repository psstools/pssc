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


# -- names (plan 5.2b) -------------------------------------------------------

def _generate_pss(tmp_path, text, await_style="sync"):
    src = tmp_path / "model.pss"
    src.write_text(text)
    out = tmp_path / "out"
    ns = cli.build_parser().parse_args(
        ["compile", str(src), "-t", "op-model-py", "-o", str(out),
         "--root", "pss_top", "--py-await", await_style])
    driver.compile([str(src), ], target="op-model-py", opts=ns)
    pkg = load_py_model(out)
    return pkg, importlib.import_module(pkg.__name__ + ".regs"), out


#: Register fields named like `RegGroup`'s methods or a Python keyword, and a
#: sub-group named `write`. (A field named `set_handle` hides the bind method
#: in PSS itself, and `class` is a PSS keyword: neither reaches the target.)
_NAMES = """import std_pkg::*;
import addr_reg_pkg::*;

pure component inner_c : reg_group_c {
    reg_c<bit[32], READWRITE, 32> addr;
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["addr"]: return 0x0; default: return -1; }
    }
}

pure component odd_regs_c : reg_group_c {
    reg_c<bit[32], READWRITE, 32> addr;
    reg_c<bit[32], READWRITE, 32> read;
    reg_c<bit[32], READWRITE, 32> lambda;
    inner_c write;
    function bit[64] get_offset_of_instance(string name) {
        match (name) {
            ["addr"]: return 0x0; 
            ["read"]: return 0x8; ["lambda"]: return 0xC;
            ["write"]: return 0x10;
            default: return -1; }
    }
}

component pss_top {
    solve function void initialize(addr_handle_t h) { regs.set_handle(h); }
    odd_regs_c regs;
    target function bit[32] get() { return regs.read.read_val(); }
}
"""


def test_fields_named_like_runtime_methods_get_a_trailing_underscore(
        tmp_path):
    pkg, regs, out = _generate_pss(tmp_path, _NAMES)
    text = (out / "pss_top" / "regs" / "_global.py").read_text()
    assert 'addr_ = Reg("addr", 0x0,' in text
    assert 'read_ = Reg("read", 0x8,' in text
    assert 'lambda_ = Reg("lambda", 0xc,' in text
    assert 'write_ = Group(inner_c, 0x10, name="write")' in text
    rt = load_py_runtime(model=pkg)
    bus = rt.MemoryBus()
    top = regs.odd_regs_c(bus, base=0x100)
    top.write_.addr_.write_val(5)
    assert top.write_.addr_.addr == 0x110
    assert top.read_.addr == 0x108
    assert [p for p, _s, _g in top._pss_walk()] == [
        "addr", "read", "lambda", "write.addr"]


#: Two PSS packages each with a `cfg_c`, and a group of `b` holding `a`'s.
_TWO_PKGS = """import std_pkg::*;
import addr_reg_pkg::*;

package a {
    pure component cfg_c : reg_group_c {
        reg_c<bit[32], READWRITE, 32> A;
        function bit[64] get_offset_of_instance(string name) {
            match (name) { ["A"]: return 0x0; default: return -1; }
        }
    }
}

package b {
    pure component cfg_c : reg_group_c {
        reg_c<bit[32], READWRITE, 32> B;
        function bit[64] get_offset_of_instance(string name) {
            match (name) { ["B"]: return 0x0; default: return -1; }
        }
    }
    pure component outer_c : reg_group_c {
        a::cfg_c sub;
        reg_c<bit[32], READWRITE, 32> C;
        function bit[64] get_offset_of_instance(string name) {
            match (name) { ["sub"]: return 0x0; ["C"]: return 0x10; default: return -1; }
        }
    }
}

component pss_top {
    a::cfg_c x;
    b::cfg_c y;
    b::outer_c z;
    solve function void initialize(addr_handle_t h1, addr_handle_t h2, addr_handle_t h3) {
        x.set_handle(h1); y.set_handle(h2); z.set_handle(h3);
    }
    target function bit[32] get() { return x.A.read_val() + y.B.read_val() + z.sub.A.read_val(); }
}
"""


def test_two_pss_packages_with_one_group_name_keep_their_own_classes(
        tmp_path):
    pkg, regs, out = _generate_pss(tmp_path, _TWO_PKGS)
    b = (out / "pss_top" / "regs" / "b.py").read_text()
    assert "import cfg_c as _a_cfg_c" in b
    assert "sub = Group(_a_cfg_c, 0x0)" in b
    a_mod = importlib.import_module(pkg.__name__ + ".regs.a")
    b_mod = importlib.import_module(pkg.__name__ + ".regs.b")
    assert a_mod.cfg_c is not b_mod.cfg_c
    assert b_mod.outer_c.sub.cls is a_mod.cfg_c
    # A name two modules define is re-exported by neither.
    assert "cfg_c" not in regs.__all__ and not hasattr(regs, "cfg_c")
    assert "outer_c" in regs.__all__
    bus = load_py_runtime(model=pkg).MemoryBus()
    z = b_mod.outer_c(bus, base=0x200)
    z.sub.A.write_val(1)
    z.C.write_val(2)
    assert [e[2] for e in bus.log if e[0] == "write"] == [0x200, 0x210]


def test_a_group_of_another_pss_package_is_imported_from_its_module(
        tmp_path):
    # `b::mid_c` holds `a::leaf_c`; the root holds `b::mid_c`.
    pkg, _regs, out = _generate_pss(tmp_path, _CYCLE.replace(
        "a::top_c t;", "b::mid_c t;").replace("t.mid.leaf.L", "t.leaf.L"))
    b = (out / "pss_top" / "regs" / "b.py").read_text()
    assert re.search(r"^from \S*a import leaf_c$", b, re.M), b
    mods = list(importlib.import_module(pkg.__name__ + ".regs.b")
                .__dict__)
    assert "leaf_c" in mods and "mid_c" in mods


#: `a::top_c` holds `b::mid_c`, which holds `a::leaf_c`.
_CYCLE = """import std_pkg::*;
import addr_reg_pkg::*;

package a {
    pure component leaf_c : reg_group_c {
        reg_c<bit[32], READWRITE, 32> L;
        function bit[64] get_offset_of_instance(string name) {
            match (name) { ["L"]: return 0x0; default: return -1; }
        }
    }
}

package b {
    pure component mid_c : reg_group_c {
        a::leaf_c leaf;
        function bit[64] get_offset_of_instance(string name) {
            match (name) { ["leaf"]: return 0x0; default: return -1; }
        }
    }
}

package a {
    pure component top_c : reg_group_c {
        b::mid_c mid;
        function bit[64] get_offset_of_instance(string name) {
            match (name) { ["mid"]: return 0x0; default: return -1; }
        }
    }
}

component pss_top {
    a::top_c t;
    solve function void initialize(addr_handle_t h) { t.set_handle(h); }
    target function bit[32] get() { return t.mid.leaf.L.read_val(); }
}
"""


def test_groups_of_pss_packages_in_a_cycle_are_refused(tmp_path):
    with pytest.raises(driver.CompileError) as ei:
        _generate_pss(tmp_path, _CYCLE)
    assert any("a -> b -> a contain each other in a cycle" in str(e)
               for e in ei.value.errors), ei.value.errors


#: Group types named like the runtime's classes.
_RT_NAMES = """import std_pkg::*;
import addr_reg_pkg::*;

pure component Reg : reg_group_c {
    reg_c<bit[32], READWRITE, 32> R;
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["R"]: return 0x0; default: return -1; }
    }
}

pure component Group : reg_group_c {
    Reg inner;
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["inner"]: return 0x0; default: return -1; }
    }
}

component pss_top {
    Group g;
    solve function void initialize(addr_handle_t h) { g.set_handle(h); }
    target function bit[32] get() { return g.inner.R.read_val(); }
}
"""


@pytest.mark.parametrize("await_style", ["sync", "async"])
def test_a_group_type_named_like_a_runtime_class_gets_a_trailing_underscore(
        tmp_path, await_style):
    pkg, regs, _out = _generate_pss(tmp_path, _RT_NAMES, await_style)
    assert regs.__all__ == ("Reg_", "Group_")
    assert regs.Group_.inner.cls is regs.Reg_
    assert [p for p, _s, _g in regs.Group_(None, 0)._pss_walk()] == [
        "inner.R"]


# -- components hold their group objects (plan 6.1, 6.2) ----------------------

def _group_objects(obj, pkg, regs_base, path="top"):
    """`[(path, folded base, group object)]` for *obj* and every component
    under it: each `_pss_base_<g>` beside the object `<g>` it moves."""
    out = []
    for name, val in sorted(vars(obj).items()):
        if name.startswith("_pss_base_"):
            g = name[len("_pss_base_"):]
            out.append((f"{path}.{g}", val, getattr(obj, g)))
        elif name.startswith("_"):
            continue
        else:
            for i, v in enumerate(val if isinstance(val, list) else [val]):
                if (type(v).__module__.startswith(pkg.__name__ + ".")
                        and hasattr(v, "__dict__")
                        and not isinstance(v, regs_base)):
                    out += _group_objects(v, pkg, regs_base,
                                          f"{path}.{name}[{i}]")
    return out


@pytest.mark.parametrize("await_style", ["sync", "async"])
@pytest.mark.parametrize("model,args", [("py_two_groups", (0x100, 0x200)),
                                        ("wb_dma", (0x1000,))])
def test_components_build_group_objects_at_their_bound_base(
        tmp_path, model, args, await_style):
    pkg, _regs = _generate(tmp_path, model, await_style)
    bus = (load_py_runtime(model=pkg).MemoryBus() if await_style == "sync"
           else load_py_runtime(model=pkg, which="async").AsyncMemoryBus())
    top = getattr(pkg, pkg.__all__[0])(bus, *args)
    found = _group_objects(top, pkg, _rt_group_base(pkg))
    assert len(found) >= len(args)
    for path, base, grp in found:
        assert grp._pss_addr() == base, path
        assert grp._pss_port is bus, path
    assert {b for _p, b, _g in found} >= set(args)


def _rt_group_base(pkg):
    return importlib.import_module(pkg.__name__ + "._rt.regs").RegGroup


def test_group_object_set_handle_follows_initialize(tmp_path):
    pkg, _regs = _generate(tmp_path, "py_two_groups")
    bus = load_py_runtime(model=pkg).MemoryBus()
    top = pkg.PssTop(bus, 0x100, 0x200)
    top.ctrl.CTRL.write_val(5)
    assert top.ctrl.CTRL.addr == top.ctrl_CTRL_addr() == 0x100
    assert top.stat.STAT.addr == top.stat_STAT_addr() == 0x204
    assert [e for e in bus.log if e[0] == "write"] == [("write", 32, 0x100, 5)]


def test_methods_register_api_builds_no_group_objects(tmp_path):
    srcs = MODELS["py_two_groups"][0]()
    ns = cli.build_parser().parse_args(
        ["compile", *srcs, "-t", "op-model-py", "-o", str(tmp_path),
         "--root", "pss_top", "--py-reg-api", "methods"])
    driver.compile(srcs, target="op-model-py", opts=ns)
    text = (tmp_path / "pss_top" / "pss_top.py").read_text()
    assert "self._pss_base_ctrl = ctrl_h" in text
    assert "ctrl_regs_c(" not in text and "set_handle" not in text
