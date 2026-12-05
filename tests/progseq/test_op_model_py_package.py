"""op-model-py's package layout: options, tree, imports, naming, hooks.

Plan: docs/design/py-package-reg-objects-plan.md, phase 3.
"""

import argparse
from pathlib import Path

import pytest

from pssc.driver import CompileError
from pssc.targets.py import naming
from pssc.targets.py.backend import PyOpModelBackend
from pssc.targets.py_progseq_tgt import PyProgSeqTarget


def _opts(**kw):
    return argparse.Namespace(**kw)


# --- 3.1: the options -------------------------------------------------------

def test_the_reg_api_defaults_to_the_one_that_goes_with_the_layout():
    tgt = PyProgSeqTarget()
    assert tgt.layout_for(_opts(py_layout="module")) == ("module", "methods")


def test_module_with_register_objects_is_refused():
    with pytest.raises(CompileError, match="needs --py-layout package"):
        PyProgSeqTarget().layout_for(
            _opts(py_layout="module", py_reg_api="objects"))


def test_no_core_copy_with_the_package_layout_is_refused():
    with pytest.raises(CompileError, match="--no-core-copy"):
        PyProgSeqTarget().layout_for(
            _opts(py_layout="package", progseq_core_copy=False))


def test_no_core_copy_with_the_module_layout_is_accepted():
    assert PyProgSeqTarget().layout_for(
        _opts(py_layout="module", progseq_core_copy=False)) == \
        ("module", "methods")


def test_abi_settings_name_layout_reg_api_and_await():
    assert PyProgSeqTarget().abi_settings(
        _opts(py_layout="module", py_await="async")) == {
            "py_layout": "module", "py_reg_api": "methods",
            "py_await": "async"}


# --- 3.2: the list of files -------------------------------------------------

FIXTURE = Path(__file__).parent / "data" / "py_two_groups.pss"


def _model(out):
    from pssc import driver
    tgt = PyProgSeqTarget()
    ns = _opts(progseq_root="pss_top", output_dir=str(out),
               sources=driver.source_list([str(FIXTURE)]))
    ctx = driver.translate(ns.sources, prelude=driver.prelude_units(tgt, ns))
    return tgt.build_model(ctx, ns)


def test_the_module_layout_is_one_file_holding_the_module_sections(tmp_path):
    model = _model(tmp_path)
    be = PyOpModelBackend(layout="module")
    files = be.package_modules(model)
    assert [rel for rel, _ in files] == ["pss_top.py"]
    assert [s for s, _ in files[0][1]] == \
        [s for s, _ in be.module_sections(model)]
    assert be.emit_file(files[0][1], model) == be.emit_module(model)
    assert all(k.startswith("pss_top.py:") for k in be.sections(model))


class _ExtraFile(PyOpModelBackend):
    def __init__(self, rel, **kw):
        super().__init__(**kw)
        self.rel = rel

    def package_modules(self, model):
        return super().package_modules(model) + [
            (self.rel, [("body", lambda m: "X = 1")])]


def test_generate_writes_every_listed_file(tmp_path):
    model = _model(tmp_path)
    paths = _ExtraFile("sub/extra.py").generate(model)
    assert paths == [tmp_path / "pss_top.py", tmp_path / "sub" / "extra.py"]
    assert (tmp_path / "sub" / "extra.py").read_text() == "X = 1\n"


@pytest.mark.parametrize("rel", ["../escape.py", "/abs.py", "a/../../b.py"])
def test_a_file_outside_the_output_is_refused_before_writing(tmp_path, rel):
    model = _model(tmp_path / "out")
    with pytest.raises(ValueError, match="must be relative"):
        _ExtraFile(rel).generate(model)
    assert not (tmp_path / "out" / "pss_top.py").exists()


# --- 3.3: names -------------------------------------------------------------

def test_a_package_named_like_a_stdlib_module_gets_an_underscore():
    assert naming.package_name("types_c") == "types_"
    assert naming.package_name("wb_dma_c") == "wb_dma"
    assert naming.package_name("x_c", py_module="json") == "json_"
    assert naming.package_name("pkg::class_c") == "class_"


def test_a_component_named_like_a_package_module_gets_an_underscore():
    assert naming.component_module("api_c") == "api_"
    assert naming.component_module("regs") == "regs_"
    assert naming.component_module("dma_c") == "dma"
    assert naming.component_module("p::import_c") == "import_"


def test_two_components_in_one_module_is_a_compile_error():
    assert naming.component_modules(["a_c", "b_c"]) == {"a_c": "a", "b_c": "b"}
    with pytest.raises(CompileError, match="'p::dma_c' and 'q::dma_c'"):
        naming.component_modules(["p::dma_c", "q::dma_c"])


def test_regs_modules_are_keyed_by_pss_package():
    assert naming.regs_module("") == "_global"
    assert naming.regs_module("a::b") == "a__b"
    assert naming.regs_module("class") == "class_"


# --- 3.2b: the package's shared files ---------------------------------------

_RT = Path(__file__).resolve().parents[2] / "src" / "pssc" / "share" / "py" / "_rt"

_IMPORT_ALL = """
import sys, pathlib, importlib
sys.path.insert(0, ".")
pkg = sys.argv[1]
p = importlib.import_module(pkg)
for f in sorted(pathlib.Path(pkg).rglob("*.py")):
    importlib.import_module(".".join(f.with_suffix("").parts)
                            .removesuffix(".__init__"))
print(sorted(p.__all__))
"""


def _package(tmp_path, monkeypatch, sources, root, argv=()):
    """Generate through the driver with the package layout forced (the CLI
    refuses it until plan 3.5), with `_rt` copied in, as 3.5 will do."""
    import shutil
    from pssc import cli, driver
    monkeypatch.setattr(PyProgSeqTarget, "layout_for",
                        lambda self, o: ("package", "methods"))
    ns = cli.build_parser().parse_args(
        ["compile", *sources, "-t", "op-model-py", "-o", str(tmp_path),
         "--root", root, *argv])
    res = driver.compile(sources, target="op-model-py", opts=ns)
    pkg = Path(res.outputs[0]).parent
    shutil.copytree(_RT, pkg / "_rt",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return pkg, res.outputs


def _import_all(pkg):
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-I", "-c", _IMPORT_ALL, pkg.name],
                       cwd=pkg.parent, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_the_fixture_package_has_only_the_files_it_needs(tmp_path,
                                                         monkeypatch):
    pkg, outs = _package(tmp_path, monkeypatch, [str(FIXTURE)], "pss_top")
    assert [Path(p).relative_to(pkg).as_posix() for p in outs
            if Path(p).parent == pkg] == [
        "__init__.py", "py.typed", "api.py", "_components.py"]
    assert (pkg / "py.typed").read_text() == ""
    assert "'PssTop', 'PssTopImportApi'" in _import_all(pkg)
    assert "from pss_top._rt import MemoryBus" in \
        (pkg / "__init__.py").read_text()


@pytest.mark.parametrize("await_style", ["sync", "async"])
def test_every_module_of_the_wb_dma_package_imports(tmp_path, monkeypatch,
                                                    await_style):
    from progseq.op_model import op_model_sources
    pkg, _ = _package(tmp_path, monkeypatch, op_model_sources(), "wb_dma_c",
                      ("--py-await", await_style))
    assert "'wb_dma_csr_s'" in _import_all(pkg)
    comps = (pkg / "_components.py").read_text()
    chan = ("AsyncChan1 as Chan1" if await_style == "async" else "Chan1, ")
    assert f"from ._rt import {chan}" in comps
    for f in pkg.rglob("*.py"):       # no helper is inlined
        if "_rt" not in f.parts:
            text = f.read_text()
            assert "class _RegValue" not in text
            assert "class _Struct" not in text
            assert "def _pss_error" not in text
