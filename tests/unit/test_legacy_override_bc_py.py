"""A legacy executor override (no descriptor parameter; pssparser
``override-fewer-params``, PSS162) called with and without a descriptor:
bc and op-model-py issue the same bus accesses.

The caller writes against the base prototype ``read32(h, d = {})``, so
``read32(h, d)`` is legal; the descriptor argument, which the override
leaves out, is dropped on both targets.
"""
from __future__ import annotations

import argparse

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, load_py_model, load_py_runtime

ALLOW = ["override-fewer-params"]

_PSS = """import std_pkg::*;
import addr_reg_pkg::*;
import executor_pkg::*;
component core_c : executor_c<> {
  target function bit[32] read32(addr_handle_t h) {
    return (bit[32])addr_value(h) + 5;
  }
}
component pss_top {
  core_c core;
  exec init_down { set_executor(core); }
  target function void g(addr_handle_t h) {
    mem_access_desc_s d;
    write64(h, read32(h));
    write64(h, read32(h, d) + 1);
  }
}
"""

#: read32 never reaches the bus (the override answers it); write64 does.
WANT = [("write", 64, 0x40, 0x45), ("write", 64, 0x40, 0x46)]


def _src(tmp_path):
    src = tmp_path / "m.pss"
    src.write_text(_PSS)
    return src


def _bc_trace(tmp_path):
    ctx = driver.translate([str(_src(tmp_path))], allow=ALLOW)
    assert not ctx.errors
    model = bc_session.lower(ctx, "pss_top", functions=["*"])
    s = bc_session.Session.load(model)
    root = s.construct()
    s.vm.memory.log.clear()
    s.call(root, "g", 0x40)
    kind = {"r": "read", "w": "write"}
    return [(kind[k], n * 8, a, v) for k, a, n, v in s.vm.memory.log]


def _py_trace(tmp_path):
    out = tmp_path / "out"
    ns = argparse.Namespace(output_dir=str(out), progseq_root="pss_top",
                            allow=ALLOW)
    driver.compile([str(_src(tmp_path))], target="op-model-py", opts=ns)
    mod = load_py_model(out)
    rt = load_py_runtime(model=mod)
    bus = rt.MemoryBus()
    dut = mod.PssTop(bus)
    bus.log.clear()
    dut.g(0x40)
    return [tuple(e) for e in bus.log]


def test_op_model_py_drops_the_descriptor(tmp_path):
    assert _py_trace(tmp_path) == WANT


def test_bc_drops_the_descriptor(tmp_path):
    assert _bc_trace(tmp_path) == WANT
