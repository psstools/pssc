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


def test_the_package_layout_is_the_default():
    assert PyProgSeqTarget().layout_for(_opts()) == ("package", "objects")


def test_module_with_register_objects_is_refused():
    with pytest.raises(CompileError, match="needs --py-layout package"):
        PyProgSeqTarget().layout_for(
            _opts(py_layout="module", py_reg_api="objects"))


def test_package_with_flat_register_methods_is_refused():
    with pytest.raises(CompileError, match="needs --py-layout module"):
        PyProgSeqTarget().layout_for(
            _opts(py_layout="package", py_reg_api="methods"))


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
    """Generate a package through the driver: `(package dir, outputs)`."""
    from pssc import cli, driver
    ns = cli.build_parser().parse_args(
        ["compile", *sources, "-t", "op-model-py", "-o", str(tmp_path),
         "--root", root, "--py-layout", "package", *argv])
    res = driver.compile(sources, target="op-model-py", opts=ns)
    pkg = Path(res.outputs[0]).parent
    return pkg, res.outputs


# --- 3.5: the runtime inside the package ------------------------------------

def test_rt_files_lists_every_runtime_file():
    assert sorted(PyProgSeqTarget.RT_FILES) == sorted(
        p.name for p in _RT.glob("*.py"))


@pytest.mark.parametrize("await_style", ["sync", "async"])
def test_generate_copies_the_runtime_into_the_package(tmp_path, monkeypatch,
                                                      await_style):
    pkg, outs = _package(tmp_path, monkeypatch, [str(FIXTURE)], "pss_top",
                         ["--py-await", await_style])
    rt = [Path(p) for p in outs if Path(p).parent == pkg / "_rt"]
    assert [p.name for p in rt] == list(PyProgSeqTarget.RT_FILES)
    for p in rt:
        assert p.read_bytes() == (_RT / p.name).read_bytes()
    assert not list(tmp_path.glob("pssc_rt*.py"))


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
        "__init__.py", "py.typed", "api.py", "pss_top.py"]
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
    comps = (pkg / "wb_dma_ch.py").read_text()
    assert "from .wb_dma_ch import WbDmaCh" in (pkg / "wb_dma.py").read_text()
    chan = "AsyncChan1 as Chan1" if await_style == "async" else "Chan1"
    assert f"from ._rt import {chan}" in comps.splitlines()
    for f in pkg.rglob("*.py"):       # no helper is inlined
        if "_rt" not in f.parts:
            text = f.read_text()
            assert "class _RegValue" not in text
            assert "class _Struct" not in text
            assert "def _pss_error" not in text


_INHERIT = """
import std_pkg::*;
component leaf_c { target function void ping() { message(NONE, "ping"); } }
component base_c {
  leaf_c lf;
  target function int f(int x) { return x + 5; }
}
component mid_c : base_c {
  target function int f(int x) { return x * 10; }
}
component leafmost_c : mid_c { }
component pss_top {
  base_c bb;
  leafmost_c l;
  target function void g() {
    message(NONE, "%d %d", bb.f(1), l.f(1));
    l.lf.ping();
  }
}
"""

_RUN_G = """
import sys
sys.path.insert(0, ".")
pkg = __import__(sys.argv[1])
bus = __import__(sys.argv[1] + "._rt")._rt.MemoryBus()
pkg.PssTop(bus).g()
print([t for k, _, _, t in bus.log if k == "message"])
"""


def test_each_component_has_a_module_importing_its_base_and_children(
        tmp_path, monkeypatch):
    """A derived class imports its base, a parent its children, from their
    own modules; every module imports, and the model runs."""
    import subprocess
    import sys
    src = tmp_path / "m.pss"
    src.write_text(_INHERIT)
    pkg, _ = _package(tmp_path / "out", monkeypatch, [str(src)], "pss_top")
    mods = sorted(p.name for p in pkg.glob("*.py"))
    assert mods == ["__init__.py", "api.py", "base.py", "leaf.py",
                    "leafmost.py", "mid.py", "pss_top.py"], mods
    assert "from .base import Base" in (pkg / "mid.py").read_text()
    assert "from .leaf import Leaf" in (pkg / "base.py").read_text()
    top = (pkg / "pss_top.py").read_text()
    assert "from .leafmost import Leafmost" in top
    _import_all(pkg)
    r = subprocess.run([sys.executable, "-I", "-c", _RUN_G, pkg.name],
                       cwd=pkg.parent, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "['6 10', 'ping']"


# --- 3.4: the module hook (R-PY8) -------------------------------------------

class _Hooked(PyOpModelBackend):
    """What a derived target writes to add a file and re-export from it."""

    def package_modules(self, model):
        return self.insert_module(
            super().package_modules(model), "api.py", "extra.py",
            [("body", lambda m: "from .api import *  # noqa\n\n"
                                "EXTRA = 42")])

    def init_exports(self, model):
        return super().init_exports(model) + [("extra.py", "EXTRA")]


def test_a_derived_target_adds_a_file_and_re_exports_a_name(tmp_path,
                                                             monkeypatch):
    monkeypatch.setattr(PyProgSeqTarget, "backend_cls", _Hooked)
    pkg, outs = _package(tmp_path, monkeypatch, [str(FIXTURE)], "pss_top")
    rels = [Path(p).relative_to(pkg).as_posix() for p in outs
            if Path(p).parent == pkg]
    assert rels[rels.index("api.py") + 1] == "extra.py"
    assert "from .extra import EXTRA" in (pkg / "__init__.py").read_text()
    assert "'EXTRA'" in _import_all(pkg)


def test_insert_module_refuses_an_unknown_anchor_and_a_duplicate_path():
    be = PyOpModelBackend(layout="package")
    mods = [("__init__.py", []), ("api.py", [])]
    with pytest.raises(KeyError, match="'api.py'"):
        be.insert_module(mods, "nope.py", "x.py", [])
    with pytest.raises(ValueError, match="already has"):
        be.insert_module(mods, "__init__.py", "api.py", [])
    assert [r for r, _ in be.insert_module(mods, "__init__.py", "x.py", [])] \
        == ["__init__.py", "x.py", "api.py"]


# --- 3.6: files an earlier run left in the package ---------------------------

def test_a_recompile_removes_files_the_run_did_not_write(tmp_path,
                                                         monkeypatch):
    pkg, _ = _package(tmp_path, monkeypatch, [str(FIXTURE)], "pss_top")
    (pkg / "old.py").write_text("STALE = 1\n")
    (pkg / "gone" / "deeper").mkdir(parents=True)
    (pkg / "gone" / "deeper" / "x.py").write_text("")
    (pkg / "_rt" / "old.py").write_text("")
    (pkg / "_rt" / "old.py").chmod(0o444)
    (pkg / "__pycache__").mkdir(exist_ok=True)
    (pkg / "__pycache__" / "old.cpython-312.pyc").write_bytes(b"")
    (tmp_path / "beside.py").write_text("")
    pkg, outs = _package(tmp_path, monkeypatch, [str(FIXTURE)], "pss_top")
    assert not (pkg / "old.py").exists()
    assert not (pkg / "_rt" / "old.py").exists()
    assert not (pkg / "gone").exists()
    assert (pkg / "__pycache__" / "old.cpython-312.pyc").exists()
    assert (tmp_path / "beside.py").exists()
    left = {p for p in pkg.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}
    assert left == {Path(p) for p in outs}


def test_the_module_layout_removes_nothing(tmp_path, monkeypatch):
    (tmp_path / "other.py").write_text("")
    _package(tmp_path, monkeypatch, [str(FIXTURE)], "pss_top",
             ["--py-layout", "module"])
    assert (tmp_path / "other.py").exists()


# --- 3.7: section keys in the package layout --------------------------------

def test_package_section_keys_name_every_written_file_by_path(tmp_path,
                                                              monkeypatch):
    pkg, outs = _package(tmp_path, monkeypatch, [str(FIXTURE)], "pss_top")
    keys = PyProgSeqTarget().sections(_model(tmp_path),
                                      _opts(progseq_root="pss_top"))
    files = {k.rsplit(":", 1)[0] for k in keys}
    assert all(f.startswith("pss_top/") for f in files)
    written = {Path(p).relative_to(tmp_path).as_posix() for p in outs
               if "_rt" not in Path(p).parts}
    assert written <= files
    assert "pss_top/api.py" in files and "pss_top/__init__.py" in files
