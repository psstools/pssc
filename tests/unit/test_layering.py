"""Layering: no ``zuspec.*`` package imports pssc (full-PSS plan F1.1).

pssc is a front end over the Zuspec packages (ir-core, be-bc, rt-core,
rt-eng). Code that needs pssc belongs in pssc; this test scans the sources of
each Zuspec package checked out under ``packages/`` (be-bc has the same test
for itself).
"""

import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PACKAGES = sorted((ROOT / "packages").glob("zuspec-*/src"))


def _pssc_imports(root):
    """Yield ``(path, line, module)`` for every import of ``pssc`` under *root*."""
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            elif (isinstance(node, ast.Call) and node.args
                  and isinstance(node.args[0], ast.Constant)
                  and isinstance(node.args[0].value, str)
                  and getattr(node.func, "attr", getattr(node.func, "id", ""))
                  in ("import_module", "__import__")):
                names = [node.args[0].value]
            for name in names:
                if name == "pssc" or name.startswith("pssc."):
                    yield path, node.lineno, name


@pytest.mark.skipif(not PACKAGES, reason="no zuspec-* packages checked out")
@pytest.mark.parametrize("src", PACKAGES, ids=lambda p: p.parent.name)
def test_no_pssc_imports(src):
    found = [f"{p.relative_to(ROOT)}:{line}: {mod}"
             for p, line, mod in _pssc_imports(src)]
    assert found == []


def test_scanner_finds_each_import_form(tmp_path):
    (tmp_path / "m.py").write_text(
        "import pssc.cli\n"
        "from pssc import x\n"
        "import importlib\n"
        "importlib.import_module('pssc')\n"
        "from .pssc import y\n"
        "import psscx\n")
    got = [(line, mod) for _, line, mod in _pssc_imports(tmp_path)]
    assert got == [(1, "pssc.cli"), (2, "pssc"), (4, "pssc")]


def test_generic_sv_runtime_reads_no_plusargs():
    """be-bc's zsp_rt_bc_pkg (both variants) reads no plusargs: pssvm_pkg,
    the PSS face, reads ``+pssvm.*`` and passes load options
    (docs/design/plusargs-plan.md R6)."""
    import pathlib
    import re
    from zuspec.be.bc.share import sv_dir
    from zuspec.rt import eng
    read = re.compile(r"\$(value|test)\$plusargs")
    bad = [f"{f}:{n}" for d in (sv_dir(), eng.SHARE_DIR)
           for f in sorted(pathlib.Path(d).rglob("*.sv*"))
           for n, line in enumerate(f.read_text().splitlines(), 1)
           if read.search(line.split("//", 1)[0])]
    assert not bad, bad
