"""The C engine's image catalog gives the Python engine's exact strings
(c-engine-catchup-plan A2): root candidates, exported actions and the
fields an override can fix, component instances' paths and types; and its
API hashes and checks (api_hash, import_hash/sigs, entry_hash, api_id,
api_check)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WB_TESTS = ROOT / "examples" / "op_model" / "tests"
# be-bc's own shim, not pssc's (which serves pssunit's imports itself): the
# C engine's import hash covers those
shim = pytest.importorskip("zuspec.be.bc.share.py.pssvm_dpi_shim")
pytest.importorskip("zuspec.rt.eng.host")

# two root candidates, a tree of three instances, and two exported actions
# whose fields cover every kind an override fixes (bit, int, bool, enum);
# imports (plain, target, with a string) and a component function to hash
SMALL = """\
enum mode_e { A, B, C };
import function void put32(bit[32] a);
import target function bit[8] get8(string s);
component sub_c { }
component pss_top {
    sub_c s1, s2;
    action xfer {
        rand bit[16] sz;
        rand int[8] off;
        rand bool en;
        rand mode_e mode;
    }
    action other { rand bit[4] x; }
    function bit[8] twice(bit[8] x) { return x + x; }
}
"""


def _build(cwd, args, out):
    r = subprocess.run([sys.executable, "-m", "pssc", "build", *args,
                        "-o", str(out)],
                       cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(ROOT / "src"),
                            "PSSC_NO_DAEMON": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    return out


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    d = tmp_path_factory.mktemp("small")
    (d / "m.pss").write_text(SMALL)
    return _build(d, ["m.pss", "--api", "--root", "pss_top", "--root", "sub_c",
                      "--export-action", "pss_top::xfer",
                      "--export-action", "pss_top::other"], d / "m.zbc")


@pytest.fixture(scope="module")
def wb(tmp_path_factory):
    out = tmp_path_factory.mktemp("wb") / "wb.zbc"
    return _build(WB_TESTS, ["@model.f", ".", "--root", "wb_dma_fx_c"], out)


def _rows(eng, actions):
    out = []
    for q in ("root_candidate", "action_name", "instance_path", "instance_type"):
        out += [(q, i, getattr(eng, q)(i)) for i in range(-1, 24)]
    for a in actions:
        out += [("action_field", a, i, eng.action_field(a, i)) for i in range(-1, 12)]
    return out


def _hashes(py, eng):
    m = py.session.model
    syms = sorted(m.entries) + ["nope"]
    names = [a["name"] for a in m.apis or ()] + ["mem", "config", "seq", "*", "nope"]
    fns = [(s, e) for s, e in sorted(m.entries.items()) if e.kind == "function"]
    specs = ["", "nope::f(a)", ";;"]
    for s, e in fns:
        ps = ",".join(n for n, _ in e.params)
        r = "->r" if e.returns is not None else ""
        specs += [f"{s}({ps}){r}", f"{s}({ps},zz){r}", f"{s}({ps})" + ("" if r else "->r"),
                  f"{s}({ps}){r};nope::g()"]
    return ([("api_hash", eng.api_hash()), ("import_hash", eng.import_hash()),
             ("import_sigs", eng.import_sigs())]
            + [("entry_hash", s, eng.entry_hash(s)) for s in syms]
            + [("api_id", n, eng.api_id(n)) for n in names]
            + [("api_check", s, eng.api_check(s)) for s in specs])


def _engines(image):
    from pssc.testing import native
    from zuspec.rt.eng.host import Engine
    py = shim.Engine()
    assert py.load(str(image), "platform=fake") == 0
    return py, Engine(native.engine_lib(True), image.read_bytes())


@pytest.mark.parametrize("which", ["small", "wb"])
def test_catalog_matches_pyvm(request, which):
    py, c = _engines(request.getfixturevalue(which))
    actions = [a for a in (py.action_name(i) for i in range(24)) if a]
    want = _rows(py, actions)
    assert _rows(c, actions) == want
    if which == "small":
        assert ("action_field", "pss_top::xfer", 3, "mode enum mode_e") in want
        assert ("root_candidate", 1, "sub_c") in want
        assert ("instance_path", 2, "s2") in want


@pytest.mark.parametrize("which", ["small", "wb"])
def test_hashes_match_pyvm(request, which):
    py, c = _engines(request.getfixturevalue(which))
    want = _hashes(py, py)
    assert _hashes(py, c) == want
    if which == "small":
        d = dict((r[0], r[-1]) for r in want if len(r) == 2)
        assert d["api_hash"] and d["import_hash"]
        assert "put32" in d["import_sigs"] and "get8" in d["import_sigs"]
        assert any(r[0] == "api_check" and "parameters" in r[-1] for r in want)


def test_unknown_action_is_an_error(small):
    _, c = _engines(small)
    with pytest.raises(KeyError, match="no exported action 'pss_top::nope'"):
        c.action_field("pss_top::nope", 0)


def test_host_apis_leave_the_import_api(wb):
    """A2c: the APIs pssc serves itself (HOST_APIS: pssunit's checks) are
    not the host's imports, on C as on pssc's pyvm face."""
    from pssc.image_api import HOST_APIS
    py, c = _engines(wb)
    before = c.import_hash()
    py.HOST_APIS = HOST_APIS
    c.set_host_apis(HOST_APIS)
    assert c.import_hash() == py.import_hash() != before
    assert c.import_sigs() == py.import_sigs()
    assert "pssunit_pkg" not in c.import_sigs()
    c.set_host_apis(())
    assert c.import_hash() == before
