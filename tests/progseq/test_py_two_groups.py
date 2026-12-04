"""The two-group fixture compiles for op-model-py and runs as written."""

import argparse
from pathlib import Path

from pssc import driver
from pssc.testing import load_py_model, load_py_runtime

FIXTURE = Path(__file__).parent / "data" / "py_two_groups.pss"


def test_the_two_group_fixture_runs(tmp_path):
    out = tmp_path / "out"
    driver.compile([str(FIXTURE)], target="op-model-py",
                   opts=argparse.Namespace(progseq_root="pss_top",
                                           output_dir=str(out)))
    mod = load_py_model(out)
    rt = load_py_runtime(model=mod)
    bus = rt.MemoryBus()
    top = mod.PssTop(bus, 0x1000, 0x2000)
    top.start(7)
    assert bus.mem[0x1000] == 7
    assert bus.mem[0x2004] == 8
    assert top.status() == 8
