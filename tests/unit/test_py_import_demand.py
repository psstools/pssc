"""op-model-py's import demand (plan 6.4): the import API's members are
recorded while the code is rendered (`ImportDemand`), not read back off the
text. On every legacy (`reg_api == "methods"`) model the two must agree, which
is what proves the demand rule before it replaces the text scan.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

from pssc import driver
from pssc.targets.py import lower_import_api as impapi
from pssc.targets.py.backend import PyOpModelBackend
from pssc.targets.py_progseq_tgt import PyProgSeqTarget

_ROOT = Path(__file__).resolve().parents[2]
_OP_MODEL = _ROOT / "examples" / "op_model" / "pss"

_HEAD = "import std_pkg::*;\nimport addr_reg_pkg::*;\nimport executor_pkg::*;\n"

_REGS = """
pure component r_c : reg_group_c {
  reg_c<bit[32], READWRITE, 32> A;
  reg_c<bit[32], READONLY, 32> B;
  reg_c<bit[16], WRITEONLY, 16> W;
  function bit[64] get_offset_of_instance(string name) {
    match (name) {
      ["A"]: return 0x0;
      ["B"]: return 0x8;
      ["W"]: return 0x10;
    }
    return 0;
  }
}
"""

_MAP = """
  transparent_addr_space_c<> sys_mem;
  addr_handle_t h0;
  exec init_down {
    %s
    transparent_addr_region_s<> mmio;
    mmio.size = 0x1000;
    mmio.addr = 0x40000000;
    h0 = sys_mem.add_nonallocatable_region(mmio);
    regs.set_handle(h0);
  }
"""

#: Executors: an override calling `super`, registers delegated, a primitive
#: the override leaves to the default.
_EXECUTORS = _HEAD + _REGS + """
component tap_c : executor_c<> {
  target function bit[32] read32(addr_handle_t h,
                                 mem_access_desc_s d = {}) {
    message(NONE, "tap");
    return super.read32(h, d);
  }
}
component pss_top {
  tap_c tap;
  r_c regs;
""" + _MAP % "set_executor(tap);" + """
  target function void g() {
    bit[32] v;
    v = regs.B.read();
    regs.A.write(v);
    write8(h0, 1);
  }
}
"""

#: No executors: a declared import (called and not), `message`, registers
#: of two widths, a raw primitive.
_IMPORTS = _HEAD + _REGS + """
import target function void ping(int x);
import target function void unused_fn();
component pss_top {
  r_c regs;
""" + _MAP % "" + """
  target function void g() {
    bit[32] v;
    v = regs.B.read();
    regs.W.write(1);
    ping(1);
    message(NONE, "hi");
    write64(h0, 0);
  }
}
"""


def _wb_dma():
    return [str(_OP_MODEL / re.sub(r"^src/pss/", "", ln.strip()))
            for ln in (_OP_MODEL / "files.f").read_text().splitlines()
            if ln.strip() and not ln.startswith("#")]


def _model(srcs, root, tmp_path):
    tgt = PyProgSeqTarget()
    ns = argparse.Namespace(progseq_root=root, output_dir=str(tmp_path),
                            sources=driver.source_list(srcs))
    ctx = driver.translate(ns.sources, prelude=driver.prelude_units(tgt, ns))
    return tgt.build_model(ctx, ns)


def _inline(text):
    def make(tmp_path):
        p = tmp_path / "m.pss"
        p.write_text(text)
        return [str(p)]
    return make


MODELS = {
    "wb_dma": (lambda _t: _wb_dma(), "wb_dma_c"),
    "py_two_groups": (lambda _t: [str(
        _ROOT / "tests/progseq/data/py_two_groups.pss")], "pss_top"),
    "executors": (_inline(_EXECUTORS), "pss_top"),
    "imports": (_inline(_IMPORTS), "pss_top"),
}


@pytest.mark.parametrize("await_style", ["sync", "async"])
@pytest.mark.parametrize("name", sorted(MODELS))
def test_the_demand_equals_the_text_scan_on_legacy_models(
        tmp_path, name, await_style):
    srcs, root = MODELS[name]
    model = _model(srcs(tmp_path), root, tmp_path)
    be = PyOpModelBackend(await_style=await_style, layout="module",
                          reg_api="methods")
    text = be._bodies_text(model)
    assert set(be.import_demand(model)) == impapi.imports_used(text)
    assert be._default_primitives(model) == \
        be._default_primitives_text(model)


def test_the_demand_records_what_each_case_reaches(tmp_path):
    model = _model(_inline(_IMPORTS)(tmp_path), "pss_top", tmp_path)
    d = PyOpModelBackend(layout="package", reg_api="objects") \
        .import_demand(model)
    assert set(d) == {"read32", "write32", "write16", "ping", "message",
                      "write64"}
    assert not d.executor and not d.super_


def test_with_executors_registers_reach_the_seam_through_the_default(
        tmp_path):
    model = _model(_inline(_EXECUTORS)(tmp_path), "pss_top", tmp_path)
    be = PyOpModelBackend(layout="package", reg_api="objects")
    d = be.import_demand(model)
    assert d.executor == {"read32", "write32", "write16", "write8"}
    assert d.super_ == {"read32"}
    # `message` from the override's body; the primitives the default defines.
    assert set(d) == {"message", "read32", "write32", "write16", "write8"}
