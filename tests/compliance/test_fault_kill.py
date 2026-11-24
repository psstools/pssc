"""Fault-injection kill matrix (M9a9; plan F9.3): every fault deliberately
broken into bc makes some corpus test fail.

The twin of the checker's cheat mutations: those prove the checker catches a
bad trace, these prove the corpus catches a bad tool. The matrix -- fault ->
the corpus tests that kill it -- is ``expected/fault_kill.toml``; the faults are
be-bc's ``zuspec.be.bc.interp.faults.ALL`` (pyvm only), switched on in-process
around the bc adapter's run. A (test, seed) kills a fault when the checker's
verdict is not PASS or the run raises.
"""
import os

import pytest

try:
    import tomllib
except ImportError:                                      # Python < 3.11
    import tomli as tomllib

from conftest import CORPUS
from pss_corpus import PASS, check_run, discover

from adapters import pssc_bc
from test_compliance_bc import EXPECTED
from zuspec.be.bc.interp import faults

_MATRIX = os.path.join(os.path.dirname(__file__), "expected", "fault_kill.toml")

with open(_MATRIX, "rb") as _fp:
    MATRIX = tomllib.load(_fp)
TESTS = {t.id: t for t in discover(os.path.join(CORPUS, "compliance"))}


def _passes(test, seed, out):
    try:
        pssc_bc.run(test.sources, test.root, seed, out)
        return check_run(test, out, seed=seed).verdict == PASS
    except Exception:
        return False


def test_matrix_lists_every_fault_and_real_tests():
    assert sorted(MATRIX) == sorted(faults.ALL), \
        "fault_kill.toml and faults.ALL differ: %s" % sorted(set(MATRIX) ^ set(faults.ALL))
    for name, row in MATRIX.items():
        assert row.get("tests"), f"{name}: no killer tests listed"
        unknown = [t for t in row["tests"] if t not in TESTS]
        assert not unknown, f"{name}: no such corpus tests {unknown}"
        known_bad = [t for t in row["tests"] if t in EXPECTED]
        assert not known_bad, f"{name}: {known_bad} already fail on bc (expected/bc.toml)"


@pytest.mark.parametrize("fault", faults.ALL)
def test_fault_is_killed(tmp_path, fault):
    cases = [(TESTS[t], s) for t in MATRIX.get(fault, {}).get("tests", []) for s in TESTS[t].seeds]
    with faults.inject(fault):
        for i, (test, seed) in enumerate(cases):
            if not _passes(test, seed, str(tmp_path / str(i))):
                break
        else:
            pytest.fail(f"fault {fault!r} survives: all {len(cases)} (test, seed) runs of "
                        f"{MATRIX.get(fault, {}).get('tests')} pass with it on")
    # the kill is the fault's, not the harness's: the same run passes without it
    assert _passes(test, seed, str(tmp_path / "clean")), \
        f"{test.id} seed {seed} fails even without fault {fault!r}"
