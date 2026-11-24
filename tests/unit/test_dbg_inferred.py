"""M9b1a (F9.5): the debugger names an inferred action as such -- a run
stopped in an action bc inferred lists its thread with the action it was
inferred for, and ``pssc dbg threads`` and the DAP thread list show it."""

from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc.devenv.debug import sessions
from pssc.devenv.debug.frontend import thread_name

SRC = """\
import pssunit_pkg::*;

component pss_top {
  buffer raw_s { rand bit[8] v; }
  pool raw_s rp;
  bind rp *;

  action src {
    output raw_s o;
    exec body {
      o.v = o.v;
    }
  }
  action sink {
    input raw_s i;
    exec body { }
  }

  // sink alone: src is inferred to produce its input
  @pssunit_pkg::test
  action t : test_a {
    activity { do sink; }
  }
}
"""


def test_a_thread_in_an_inferred_action_says_what_it_was_inferred_for(tmp_path, monkeypatch):
    (tmp_path / "inf.pss").write_text(SRC)
    monkeypatch.chdir(tmp_path)
    reg = sessions.Registry()
    try:
        live = reg.start(["inf.pss"], "pss_top::t", seed=1, platform="fake")
        line = SRC.splitlines().index("      o.v = o.v;") + 1
        [bp] = live.debug.set_breakpoints("inf.pss", [{"line": line}])
        assert bp["verified"], bp
        rec = live.debug.cont()
        assert rec["event"] == "stopped" and rec["source"]["line"] == line, rec
        ts = {t["name"]: t for t in live.debug.threads()}
        assert ts["src"]["inferred_for"] == "t#0.#0#0"     # sink's stimulus id
        assert "inferred_for" not in ts["sink"] and "inferred_for" not in ts["t"]
        assert thread_name(ts["src"]) == "src (inferred for t#0.#0#0)"
        assert thread_name(ts["sink"]) == "sink"
        assert live.debug.cont()["event"] == "exited"
    finally:
        reg.end_all()


def test_a_bench_failure_blamed_on_an_inferred_action_says_what_it_was_inferred_for(
        tmp_path, monkeypatch):
    """M9b1b: the simulation log's attribution line for a bench failure
    while an inferred action runs names the action it was inferred for."""
    from zuspec.be.bc.share.py.pssvm_dpi_shim import attribution_line
    (tmp_path / "inf.pss").write_text(SRC)
    monkeypatch.chdir(tmp_path)
    reg = sessions.Registry()
    try:
        live = reg.start(["inf.pss"], "pss_top::t", seed=1, platform="fake")
        line = SRC.splitlines().index("      o.v = o.v;") + 1
        live.debug.set_breakpoints("inf.pss", [{"line": line}])
        assert live.debug.cont()["event"] == "stopped"
        r = live.session.vm.bench_report("uvm", "error", "bad data", "SB")
        assert r["stim"] == r["in_flight"][-1]["stim"]       # src, the newest
        src = r["stim"]
        assert attribution_line(r) == (
            "PSSVM: uvm error SB: action src pss#%s (temporal), inferred for"
            " pss#t#0.#0#0; in flight: pss#t#0 t pss#t#0.#0#0 sink"
            " pss#%s src (inferred for pss#t#0.#0#0)" % (src, src))
    finally:
        reg.end_all()
