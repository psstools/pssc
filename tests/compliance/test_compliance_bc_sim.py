"""pss-corpus executable tier on bc in a simulator: lane S1 (F1.19).

As test_compliance_bc.py, but each image runs in be-bc's generic bench under
Verilator (adapters/pssc_bc_sim.py). The bench is built once per session.
Expected failures are in ``expected/bc-sim.toml``, strict as ``bc.toml``:
facts about the simulation lane beyond what bc itself fails (a test listed in
``bc.toml`` is expected to fail here the same way unless bc-sim.toml says
otherwise). Skipped when Verilator is not installed.

``PSSC_SIM_FUZZ=1,2,3`` also runs each passing case once per timing-fuzz seed
(the bench's ``+pssvm.tb.fuzz``, M8d3): each must pass the checker and its trace
must still be the standalone run's. Off by default (lane runtime);
:func:`test_bc_sim_fuzz` always runs a join and a stream case that way.
"""
import os
import time

import pytest

try:
    import tomllib
except ImportError:                                      # Python < 3.11
    import tomli as tomllib

from conftest import CORPUS
from pss_corpus import PASS, check_run, discover

from adapters import pssc_bc_sim

_HERE = os.path.dirname(__file__)

pytestmark = pytest.mark.skipif(pssc_bc_sim.verilator() is None,
                                reason="verilator not found")


def _expected(name):
    with open(os.path.join(_HERE, "expected", name), "rb") as fp:
        return tomllib.load(fp).get("expected", {})


EXPECTED = {**_expected("bc.toml"), **_expected("bc-sim.toml")}
SIM_ONLY = _expected("bc-sim.toml")
TESTS = list(discover(os.path.join(CORPUS, "compliance")))
CASES = [(t, s) for t in TESTS for s in t.seeds]
FUZZ = pssc_bc_sim.fuzz_seeds()


@pytest.fixture(scope="session")
def simv(tmp_path_factory):
    return pssc_bc_sim.build(str(tmp_path_factory.mktemp("bench")))


def test_expected_list_names_real_tests():
    ids = {t.id for t in TESTS}
    stale = sorted(set(SIM_ONLY) - ids)
    assert not stale, f"expected/bc-sim.toml names tests that do not exist: {stale}"


def test_one_build_serves_every_test(tmp_path, simv):
    """F1.21: images are loaded at run time, so a second test neither rebuilds
    the bench nor touches its simv; asking for the bench again is a stamp check."""
    work = os.path.dirname(os.path.dirname(simv))
    before = os.stat(simv).st_mtime_ns
    two = [t for t in TESTS if t.id not in EXPECTED][:2]
    assert len(two) == 2
    for i, t in enumerate(two):
        out = tmp_path / f"t{i}"
        assert pssc_bc_sim.run(t.sources, t.root, t.seeds[0], str(out), simv) == "ok"
    imgs = [(tmp_path / f"t{i}" / "model.zbc").read_bytes() for i in range(2)]
    assert imgs[0] != imgs[1]
    t0 = time.monotonic()
    assert pssc_bc_sim.build(work) == simv
    assert time.monotonic() - t0 < 1.0, "the bench was rebuilt"
    assert os.stat(simv).st_mtime_ns == before


def _same_as_standalone(out, seed):
    """Lane S2: the simulated run's trace is the standalone run's."""
    d, same = pssc_bc_sim.trace_diff(str(out), seed)
    assert d is None, f"trace differs from the standalone run's at {d}"
    assert same, "a debug event differs from the standalone run's"


def _check_fuzzed(out, simv, test, seed, fuzz):
    pssc_bc_sim.run(test.sources, test.root, seed, str(out), simv, fuzz=fuzz)
    if (out / "sim.log").exists():                       # not a compile diagnostic
        assert f"PSSVM-TB: fuzz seed='h{fuzz:x}" in (out / "sim.log").read_text()
    v = check_run(test, str(out), seed=seed)
    assert v.verdict == PASS, f"fuzz seed {fuzz}: {v.verdict}: {v.reason}\n{v.detail}"
    _same_as_standalone(out, seed)


@pytest.mark.parametrize("test,seed", CASES, ids=[f"{t.id}-s{s}" for t, s in CASES])
def test_bc_sim(tmp_path, simv, test, seed):
    pssc_bc_sim.run(test.sources, test.root, seed, str(tmp_path), simv)
    v = check_run(test, str(tmp_path), seed=seed)
    exp = EXPECTED.get(test.id)
    if exp is not None and seed not in exp.get("seeds", [seed]):
        exp = None                   # the entry names other seeds only
    if exp is None:
        assert v.verdict == PASS, (f"{v.verdict}: {v.reason}\n{v.detail}\n--- log ---\n"
                                   + (tmp_path / "log.txt").read_text()
                                   + "--- outcome ---\n"
                                   + (tmp_path / "outcome.json").read_text())
        _same_as_standalone(tmp_path, seed)
        for f in FUZZ:
            _check_fuzzed(tmp_path / f"fuzz{f}", simv, test, seed, f)
        return
    want = exp.get("verdict", "FAIL")
    src = "bc-sim.toml" if test.id in SIM_ONLY else "bc.toml"
    if v.verdict == PASS:
        pytest.fail(f"{test.id} now PASSES in simulation: remove it from expected/{src} "
                    f"({exp.get('reason', '')})")
    assert v.verdict == want, f"expected {want} ({exp.get('reason')}), got {v.verdict}: {v.reason}"
    pytest.xfail(f"{want}: {exp.get('reason', '')}")


FUZZ_CASES = ["flow.stream.pair.001"]


@pytest.mark.parametrize("name", FUZZ_CASES)
def test_bc_sim_fuzz(tmp_path, simv, name):
    """M8d3 (UC16 on lane S1): a stream case passes with the same trace under
    several timing-fuzz seeds. (The corpus activity cases call no imports and
    touch no memory, so the fuzz moves no time there; timed parallel
    scenarios are M8d4's, in tests/unit/test_sim_tb.py.)"""
    test = next(t for t in TESTS if t.id == name)
    assert name not in EXPECTED
    for f in (1, 2, 3):
        _check_fuzzed(tmp_path / f"fuzz{f}", simv, test, test.seeds[0], f)
