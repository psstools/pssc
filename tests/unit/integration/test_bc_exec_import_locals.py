"""A local passed to a blocking import in an exec body (pssunit request D2).

PSSToScenarioPass splits ``exec body`` at each statement-level blocking
import: the statements around it are ScExecBlocks, the call an ScImport.
The body is still one scope (LRM 20.1), so the call's arguments are read in
it (``ScImport.kind``). They were read with no scope open, and a local the
body declared arrived as 0: pssunit's ``check_eq(5, 6)`` passed in an action.
"""
import os
import tempfile

import pytest

import pssc
from pssc.ast2ir import AstToIrTranslator
from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.extern import RecordingImportProvider
from zuspec.be.bc.lower import lower_module
from zuspec.be.bc.lower.errors import LoweringError
from zuspec.ir.core import scenario as SC
from zuspec.ir.core.xf import PSSToScenarioPass

_SRC = """\
import std_pkg::*;
import target function void put(int a, int b);
component pss_top {
    action T {
        %s
    }
}
"""


def _module(body: str):
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, (_SRC % body).encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator(floats=True).translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    assert not ctx.errors, ctx.errors
    return PSSToScenarioPass(root="pss_top", exports=["T"]).lower(ctx)


def _puts(body: str):
    """The (a, b) of each ``put`` the action makes, in order."""
    model = lower_module(_module(body), entry_action="T", solve_unconstrained=True)
    host = RecordingImportProvider()
    run_model(model, solve_backend=NativeBlobBackend(), import_provider=host,
              out=lambda ln: None)
    return [tuple(c["args"]) for c in host.calls]


def test_a_local_reaches_the_import():
    assert _puts("exec body { int x = 5; put(x, 6); }") == [(5, 6)]


def test_check_shaped_temporaries():
    # pssunit's check_rewrite: each operand in a temporary, then the call.
    assert _puts("""exec body {
            int a = 5; int b = 6; put(a, b);
            int c = 5; int d = 5; put(c, d);
        }""") == [(5, 6), (5, 5)]


def test_a_local_survives_several_splits():
    # Declared before the first import, read after the second; one declared
    # between imports, and one assigned between them.
    assert _puts("""exec body {
            int x = 5;
            put(1, 0);
            int y = x + 2;
            put(2, 0);
            x = x + 10;
            put(x, y);
        }""") == [(1, 0), (2, 0), (15, 7)]


def test_a_local_shadowing_a_field_is_the_one_read():
    # The field before the local's declaration, the local after it.
    assert _puts("""int x = 3;
        exec body {
            put(x, 0);
            int x = 4;
            put(x, 0);
        }""") == [(3, 0), (4, 0)]


def test_a_local_read_out_of_its_scope_is_an_error_not_zero():
    # Calibration: with the ScImport's exec kind dropped, its arguments are
    # read with no scope open, as they were before the fix. That must now
    # refuse to lower rather than read 0.
    module = _module("exec body { int x = 5; put(x, 6); }")
    n = 0
    for coro in module.coroutines.values():
        for s in _walk(coro.body):
            if isinstance(s, SC.ScImport):
                s.kind = None
                n += 1
    assert n == 1
    with pytest.raises(LoweringError, match="unresolved local 'x'"):
        lower_module(module, entry_action="T", solve_unconstrained=True)


def _walk(stmts):
    for s in stmts or []:
        yield s
        for f in ("body", "stmts", "branches", "then_body", "else_body"):
            v = getattr(s, f, None)
            if isinstance(v, list):
                yield from _walk(v)
