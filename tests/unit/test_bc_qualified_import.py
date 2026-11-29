"""A call to an import function by its qualified name, `p_pkg::f(x)`, is
the same call as `f(x)` after `import p_pkg::*` (A6e). The front end names
the import either way (as ``pkg::f``, ``ExprRefUnresolved``, and as
``self.f``); bc took only the second ("call to 'f': not a known function or
import"), in a component function and in an exec body alike."""
from __future__ import annotations

import os
import tempfile

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

import pssc
from pssc.ast2ir import AstToIrTranslator
from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.extern import RecordingImportProvider
from zuspec.be.bc.lower import lower_module
from zuspec.ir.core.xf import PSSToScenarioPass

_SRC = """\
import std_pkg::*;
package bench_pkg {
  import target function void note(bit[32] v);
  import target function bit[32] twice(bit[32] v);
}
component pss_top {
  function void note2(bit[32] v) {
    %(call)s(v);
    %(call)s(%(twice)s(v) + 1);
  }
  action T {
    exec body {
      comp.note2(21);
      %(call)s(%(twice)s(21));
    }
  }
}
"""


def _notes(qualified: bool):
    names = ({"call": "bench_pkg::note", "twice": "bench_pkg::twice"} if qualified
             else {"call": "note", "twice": "twice"})
    src = _SRC % names
    if not qualified:
        src = src.replace("component pss_top {", "import bench_pkg::*;\ncomponent pss_top {")
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator().translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    assert not ctx.errors, ctx.errors
    module = PSSToScenarioPass(root="pss_top", exports=["T"]).lower(ctx)
    model = lower_module(module, entry_action="T", solve_unconstrained=True)
    ids = {n: d["fn_id"] for n, d in model.imports.items()}
    host = RecordingImportProvider(returns={ids["twice"]: lambda a: 2 * a[0]})
    run_model(model, solve_backend=NativeBlobBackend(), import_provider=host,
              out=lambda ln: None)
    return [c["args"][0] for c in host.calls if c["fn_id"] == ids["note"]]


def test_an_unqualified_import_call_runs():
    assert _notes(False) == [21, 43, 42]


def test_a_qualified_import_call_runs_as_the_unqualified_one():
    assert _notes(True) == [21, 43, 42]
