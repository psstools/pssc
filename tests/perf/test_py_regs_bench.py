"""The op-model-py package form against the module form, by size and speed
(plan 7.4; ``scripts/bench_py_regs.py``, results in
``docs/design/py-package-reg-objects-bench.md``).

Marked ``perf``: runs only with ``pytest -m perf tests/perf``. The bounds
are generous -- they catch a register access that has become an order of
magnitude slower, or per-register methods back in the root module, not
noise.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import bench_py_regs  # noqa: E402


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    return bench_py_regs.run(tmp_path_factory.mktemp("bench"), imports=3,
                             number=2000, repeat=3)


@pytest.mark.perf
def test_the_package_root_module_has_no_per_register_methods(bench):
    pkg, mod = bench["package"], bench["module"]
    assert pkg["per_register_methods"] == 0
    assert mod["per_register_methods"] >= bench["registers"]
    assert pkg["root_lines"] * 10 < mod["root_lines"]


@pytest.mark.perf
def test_the_package_imports_no_slower_than_twice_the_module(bench):
    assert (bench["package"]["cold_import_s"]
            <= 2 * bench["module"]["cold_import_s"] + 0.05)


@pytest.mark.perf
def test_a_register_access_costs_at_most_a_small_constant_more(bench):
    mod, pkg = bench["module"]["ns_per_call"], bench["package"]["ns_per_call"]
    for k in mod:
        assert pkg[k] <= 10 * mod[k] + 2000, k
