"""`%d` of an unsigned value (LRM 21.1.1 c) prints the value, not its
reinterpretation as signed at its own width.

Rule c) says an unsigned value "is converted to signed type before being
formatted" and gives no width. pssc converts to a signed type wide enough to
keep the value, as SystemVerilog's `%d` does: a `bit[3]` holding 7 prints 7
(it printed -1), a `bit[8]` 200 prints 200 (it printed -56). A signed value
is unchanged: a negative one still prints negative.

Every formatter is held to this: the Python VM (be-bc `interp/fmt.py`), the C
engine (rt-eng `zbc_fmt.c`) and op-model-py's `_pss_fmt` (which the C/C++
seam is held to by `tests/progseq/test_c_message_format.py`).
"""
from __future__ import annotations

import pytest

from pssc.targets.py import pss_format as pf

MODEL = """\
import std_pkg::*;
component pss_top {
  action T {
    exec body {
      bit[3] a = 7;
      bit[8] b = 200;
      bit[32] c = 0xFFFFFFFF;
      int[8] d = -56;
      int e = -1;
      message(NONE, "a=%d b=%d c=%d d=%d e=%d", a, b, c, d, e);
    }
  }
  action E {
    exec body {
      bit[3] a = 7;
      bit[8] b = 200;
      int[8] d = -56;
      error("a=%d b=%+d d=%d", a, b, d);
    }
  }
}
"""

WANT = "a=7 b=200 c=4294967295 d=-56 e=-1"
WANT_ERR = "a=7 b=+200 d=-56"


@pytest.mark.parametrize("fmt,arg,want", [
    ("%d", (7, ("i", 3, False)), "7"),
    ("%d", (200, ("i", 8, False)), "200"),
    ("%+d", (200, ("i", 8, False)), "+200"),
    ("%d", ((1 << 64) - 1, ("i", 64, False)), "18446744073709551615"),
    ("%d", (-56, ("i", 8, True)), "-56"),
    ("%d", (-1, ("i", 3, True)), "-1"),
])
def test_op_model_py_formatter(fmt, arg, want):
    assert pf._pss_fmt(fmt, arg) == want


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    pytest.importorskip("pssparser")
    pytest.importorskip("zuspec.be.bc")
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path_factory.mktemp("fmtd") / "m.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top")


def _entry(model, name):
    return model.entries[name].coro


def test_python_vm(model):
    from pssc.testing import bc_session
    lines = []
    result, _ = bc_session.run(model, _entry(model, "T"), 1,
                               out=lines.append)
    assert result.verdict == "ok", result.error
    assert any(line.endswith(WANT) for line in lines), lines


def test_python_vm_error_text(model):
    from pssc.testing import bc_session
    from zuspec.be.bc.interp.vm import VMError
    try:
        result, _ = bc_session.run(model, _entry(model, "E"), 1,
                                   out=lambda line: None)
    except VMError as e:
        text = str(e)
    else:
        text = str(result.error)
    assert WANT_ERR in text, text


def test_c_engine_error_text(model):
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.rt.eng.host import NativeError
    with pytest.raises(NativeError) as ei:
        native.run_test(model, "E", 1)
    assert WANT_ERR in str(ei.value), str(ei.value)
