"""A compliance image runs under ``zuspec-bc run`` with pssc absent (F1.4/F1.5).

pssc lowers a few passing corpus tests to ``.zbc`` files here; each then runs
in a fresh ``python -I -m zuspec.be.bc run`` (no ``PYTHONPATH``, so no pssc),
and the corpus checker judges its log as it judges the adapter's.
"""
import os
import subprocess
import sys

import pytest

from pss_corpus import PASS, check_run

from adapters import pssc_bc
from test_compliance_bc import EXPECTED, TESTS

#: a handful, not the corpus: the corpus run is test_compliance_bc.py
SAMPLE = [t for t in sorted(TESTS, key=lambda t: t.id) if t.id not in EXPECTED and ".diag." not in t.id][:5]


def _image(test, path):
    import pssc
    from pssc.ast2ir import AstToIrTranslator
    from zuspec.be.bc.lower import lower_module
    from zuspec.ir.core.xf import PSSToScenarioPass

    parser = pssc.Parser()
    parser.parse(list(test.sources))
    ctx = AstToIrTranslator().translate(parser.link(), files=parser.file_map)
    assert not ctx.errors, ctx.errors
    comp, _, action = test.root.rpartition("::")
    module = PSSToScenarioPass(root=comp or None, exports=[action]).lower(ctx)
    model = lower_module(module, entry_action=action, solve_unconstrained=True)
    path.write_bytes(model.to_bytes())


def _isolated(*argv, cwd):
    return subprocess.run([sys.executable, "-I", *argv], cwd=cwd,
                          capture_output=True, text=True, timeout=120)


def test_pssc_is_absent(tmp_path):
    r = _isolated("-c", "import pssc", cwd=tmp_path)
    assert r.returncode != 0 and "No module named 'pssc'" in r.stderr


@pytest.mark.parametrize("test", SAMPLE, ids=[t.id for t in SAMPLE])
def test_image_runs_without_pssc(tmp_path, test):
    seed = test.seeds[0]
    img = tmp_path / "model.zbc"
    _image(test, img)
    r = _isolated("-m", "zuspec.be.bc", "run", str(img), "--seed", str(seed),
                  "--verbosity", str(pssc_bc.VERBOSITY), cwd=tmp_path)
    lines = r.stdout.splitlines()
    assert r.returncode == 0, r.stdout + r.stderr
    assert lines[-1] == f"PASS <entry> seed={seed}"

    out = tmp_path / "run"
    os.makedirs(out)
    (out / "log.txt").write_text("".join(l + "\n" for l in lines[:-1]))
    pssc_bc.run(test.sources, test.root, seed, str(tmp_path / "ref"))
    assert (out / "log.txt").read_text() == (tmp_path / "ref" / "log.txt").read_text()
    v = check_run(test, str(tmp_path / "ref"), seed=seed)
    assert v.verdict == PASS, v.reason
