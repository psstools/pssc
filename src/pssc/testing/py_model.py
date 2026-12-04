"""Load what op-model-py generated, whatever its layout.

    from pssc.testing import load_py_model, load_py_runtime

    hal = load_py_model(out_dir)            # the generated module or package
    rt = load_py_runtime(out_dir)           # its runtime: MemoryBus, PssError...

op-model-py writes either one module beside a copied ``pssc_rt.py`` (the
legacy layout) or a package with its runtime vendored as ``<pkg>/_rt``. A test
that imports either by name breaks when the layout changes, and two outputs
loaded by name in one interpreter share whichever ``pssc_rt`` came first. These
helpers find the generated entry point from the manifest (or the directory),
import it under a fresh name with ``out_dir`` on ``sys.path`` only while it
loads, and give back the runtime that copy actually bound.
"""
from __future__ import annotations

import importlib
import importlib.util
import itertools
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List, Optional, Union

__all__ = ["load_py_model", "load_py_runtime", "py_source_texts"]

#: The runtime files the legacy layout copies beside the generated module.
_LEGACY_RT = ("pssc_rt", "pssc_rt_async")

_seq = itertools.count()


def _entries(out_dir: Path, manifest: Union[None, str, Path, Dict[str, Any]]
             ) -> List[str]:
    """The generated top-level names in *out_dir*: a module's file name or a
    package's directory name, runtime files excluded."""
    if manifest is not None:
        doc = manifest if isinstance(manifest, dict) else \
            json.loads(Path(str(manifest)).read_text())
        tops = []
        for f in doc.get("files", ()):
            if f.get("role") != "generated" or not f["name"].endswith(".py"):
                continue
            top = f["name"].split("/", 1)[0]
            if top not in tops:
                tops.append(top)
        return tops
    tops = []
    for p in sorted(out_dir.iterdir()):
        if p.is_dir() and (p / "__init__.py").is_file():
            tops.append(p.name)
        elif p.suffix == ".py" and p.stem not in _LEGACY_RT:
            tops.append(p.name)
    return tops


def _load(out_dir, manifest=None) -> ModuleType:
    out = Path(str(out_dir)).resolve()
    tops = _entries(out, manifest)
    if len(tops) != 1:
        raise RuntimeError("%s holds %d generated modules or packages, not 1: %s"
                           % (out, len(tops), ", ".join(tops) or "none"))
    top = out / tops[0]
    name = "_pssc_gen_%d_%s" % (next(_seq), Path(tops[0]).stem)
    if top.is_dir():
        spec = importlib.util.spec_from_file_location(
            name, top / "__init__.py", submodule_search_locations=[str(top)])
    else:
        spec = importlib.util.spec_from_file_location(name, top)
    module = importlib.util.module_from_spec(spec)
    # The legacy module imports `pssc_rt` absolutely: hide any copy another
    # output already loaded, so this one binds the copy beside it.
    saved = {k: sys.modules.pop(k) for k in _LEGACY_RT if k in sys.modules}
    sys.modules[name] = module
    sys.path.insert(0, str(out))
    try:
        spec.loader.exec_module(module)
        # The runtime is loaded with the module even where the module does
        # not import it, so a test can drive the bus the output shipped with.
        if top.is_dir():
            files = {"sync": top / "_rt" / "__init__.py",
                     "async": top / "_rt" / "aio.py"}
            names = {"sync": "%s._rt" % name, "async": "%s._rt.aio" % name}
        else:
            files = {k: out / ("%s.py" % n) for k, n in zip(("sync", "async"),
                                                         _LEGACY_RT)}
            names = dict(zip(("sync", "async"), _LEGACY_RT))
        runtime = {k: importlib.import_module(names[k])
                   for k in ("sync", "async") if files[k].is_file()}
    except BaseException:
        sys.modules.pop(name, None)
        raise
    finally:
        sys.path.remove(str(out))
        for k in _LEGACY_RT:
            sys.modules.pop(k, None)
        sys.modules.update(saved)
    module.__pssc_rt__ = runtime
    return module


def load_py_model(out_dir, manifest=None) -> ModuleType:
    """Import the module or package op-model-py wrote to *out_dir*.

    ``manifest`` (a path or the parsed document from ``--emit-manifest``)
    names the generated files; without it the one top-level module or package
    in *out_dir* that is not a runtime file is taken. Each call imports a fresh
    copy, so two outputs coexist in one interpreter."""
    return _load(out_dir, manifest)


def load_py_runtime(out_dir=None, *, model: Optional[ModuleType] = None,
                    which: str = "sync") -> ModuleType:
    """The runtime the generated code bound: ``pssc_rt`` (legacy layout) or
    ``<pkg>._rt``; with ``which="async"``, ``pssc_rt_async`` or
    ``<pkg>._rt.aio``. Pass the ``model`` from `load_py_model` to get the copy
    that model uses; otherwise *out_dir* is loaded afresh."""
    if model is None:
        model = _load(out_dir)
    runtime = getattr(model, "__pssc_rt__", {})
    if which not in runtime:
        raise LookupError("%s has no %s runtime loaded"
                          % (model.__name__, which))
    return runtime[which]


def py_source_texts(out_dir) -> Dict[str, str]:
    """Every generated ``.py`` file under *out_dir*, by posix path relative to
    it, runtime files excluded: what a test that greps the output reads."""
    out = Path(str(out_dir))
    texts = {}
    for p in sorted(out.rglob("*.py")):
        rel = p.relative_to(out).as_posix()
        if p.stem in _LEGACY_RT and p.parent == out:
            continue
        if "/_rt/" in "/" + rel or "__pycache__" in rel:
            continue
        texts[rel] = p.read_text()
    return texts
