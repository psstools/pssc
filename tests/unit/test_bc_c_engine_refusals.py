"""The C engine says what it lacks, rather than run a model wrong.

The C engine infers no stream partner and numbers no uid yet. Before,
such a model ran: a stream sender ran without a partner, every uid read 0.

* What is always wrong is refused at load, before anything runs
  (docs/design/pssvm-in-practice.md §2.1, rule 2): uid numbering, and a
  stream that needs an inferred partner (through shapes since G4d; the
  image's shape section counts such streams, G7).
* An inferred state writer or buffer producer the C engine now runs
  itself, as pyvm does; a buffer input no inferred action can feed fails
  in pyvm's words (pssc native._infer_unsat).

The models are the corpus cases bc-sim.toml lists for these defects.
"""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(__file__)
CORPUS = os.path.join(HERE, "..", "..", "packages", "pss-corpus", "compliance")
ADAPTERS = os.path.join(HERE, "..", "compliance", "adapters")


@pytest.mark.parametrize("case, why", [
    ("flow/stream_infer", "image not runnable: action inference"),   # at load
    ("act/uid", "image not runnable: action uid numbering"),         # at load
])
def test_the_c_engine_refuses_what_it_cannot_run(case, why):
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.rt.eng.host import Engine, NativeError, run_sync
    model = _lower_corpus(case)
    img = model.to_bytes()
    with pytest.raises(NativeError, match=why):
        eng = Engine(native.engine_lib(True), img)
        entry = next(n for n, e in model.entries.items() if e.coro == model.entry_coro)
        run_sync(eng.call("", obj_slots=native._action_obj(model, entry)))


def test_the_c_engine_infers_a_missing_state_writer():
    """The C engine runs an inferred state writer before the reader, as
    pyvm does, rather than refuse the solve."""
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.rt.eng.host import Engine, run_sync
    model = _lower_corpus("flow/state_infer_writer")
    eng = Engine(native.engine_lib(True), model.to_bytes())
    entry = next(n for n, e in model.entries.items() if e.coro == model.entry_coro)
    run_sync(eng.call("", obj_slots=native._action_obj(model, entry)))


def test_the_c_engine_infers_a_missing_buffer_producer():
    """The C engine runs an inferred buffer producer before its consumer,
    with its output pinned to what the consumer accepts, as pyvm does."""
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.rt.eng.host import Engine, run_sync
    model = _lower_corpus("flow/buffer_infer_data")
    eng = Engine(native.engine_lib(True), model.to_bytes())
    entry = next(n for n, e in model.entries.items() if e.coro == model.entry_coro)
    run_sync(eng.call("", obj_slots=native._action_obj(model, entry)))


def _lower_corpus(case):
    src = os.path.join(CORPUS, case, "test.pss")
    if not os.path.exists(src):
        pytest.skip("pss-corpus is not checked out")
    # Lowered as the corpus lanes lower it: the one export, pss_top::t.
    sys.path.insert(0, ADAPTERS)
    try:
        import pssc_bc
    finally:
        sys.path.remove(ADAPTERS)
    outcome, detail, model = pssc_bc.lower([src], "pss_top::t", [])
    assert outcome == "ok", detail
    return model


def test_the_c_engine_refuses_an_action_picking_several_buffer_objects(tmp_path):
    """pssc 4k2b2a: pyvm picks every buffer input of an action together;
    the C engine's pick takes one, so the image is refused at load."""
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.rt.eng.host import Engine, NativeError, run_sync
    src = tmp_path / "test.pss"
    src.write_text("""
buffer s_t { rand bit[4] v; }
component pss_top { pool s_t sp; bind sp *;
    action P { output s_t o; }
    action A { input s_t x[2]; }
    action t { activity { do P; do P; do A; } } }
""")
    sys.path.insert(0, ADAPTERS)
    try:
        import pssc_bc
    finally:
        sys.path.remove(ADAPTERS)
    outcome, detail, model = pssc_bc.lower([str(src)], "pss_top::t", [])
    assert outcome == "ok", detail
    with pytest.raises(NativeError, match="several buffer inputs"):
        eng = Engine(native.engine_lib(True), model.to_bytes())
        entry = next(n for n, e in model.entries.items() if e.coro == model.entry_coro)
        run_sync(eng.call("", obj_slots=native._action_obj(model, entry)))


@pytest.mark.parametrize("bound, reads", [("10", False), ("30", True)])
def test_the_c_engine_select_skips_a_branch_nothing_can_feed(tmp_path, bound, reads):
    """pyvm Activation._blocked: a select branch whose buffer input no
    completed object fits and no inferred producer can make is not chosen.
    The C engine picks the branches pyvm picks, seed for seed."""
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.run import RunOpts, run as bc_run
    from zuspec.rt.eng.host import Engine, run_sync
    src = tmp_path / "test.pss"
    src.write_text("""import std_pkg::*;
component pss_top {
  buffer buf_s { rand bit[8] v; }
  pool buf_s bp;
  bind bp *;
  action w1 { output buf_s o; constraint o.v < %s; }
  action read {
    input buf_s i;
    constraint i.v > 20;
    exec body { message(NONE, "read"); }
  }
  action other { exec body { message(NONE, "other"); } }
  action t { activity { repeat (4) { select { do read; do other; } } } }
}
""" % bound)
    sys.path.insert(0, ADAPTERS)
    try:
        import pssc_bc
    finally:
        sys.path.remove(ADAPTERS)
    outcome, detail, model = pssc_bc.lower([str(src)], "pss_top::t", [])
    assert outcome == "ok", detail
    entry = next(n for n, e in model.entries.items() if e.coro == model.entry_coro)
    any_read = False
    for seed in range(4):
        py = []
        res = bc_run(model, None, None, seed, RunOpts(
            solve_backend=NativeBlobBackend(), out=py.append))
        assert res.ok, res.error
        c = []
        eng = Engine(native.engine_lib(True), model.to_bytes())
        eng.on_message(lambda sev, lvl, text: c.append(text))
        run_sync(eng.call("", seed=seed, obj_slots=native._action_obj(model, entry)))
        n_py = sum("read" in l for l in py)
        assert sum("read" in l for l in c) == n_py
        any_read |= n_py > 0
    assert any_read == reads


def test_the_c_engine_says_no_action_can_feed_a_buffer_input_as_pyvm(tmp_path):
    """A buffer input no completed object fits and no inferred producer can
    make: the C engine's error has pyvm's words up to the arrangement's own
    reason (pssc native._infer_unsat)."""
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.run import RunOpts, run as bc_run
    from zuspec.rt.eng.host import Engine, NativeError, run_sync
    src = tmp_path / "test.pss"
    src.write_text("""import std_pkg::*;
component pss_top {
  buffer buf_s { rand bit[8] v; }
  pool buf_s bp;
  bind bp *;
  action w1 { output buf_s o; constraint o.v < 10; }
  action read { input buf_s i; constraint i.v > 20; }
  action t { activity { do read; } }
}
""")
    sys.path.insert(0, ADAPTERS)
    try:
        import pssc_bc
    finally:
        sys.path.remove(ADAPTERS)
    outcome, detail, model = pssc_bc.lower([str(src)], "pss_top::t", [])
    assert outcome == "ok", detail
    entry = next(n for n, e in model.entries.items() if e.coro == model.entry_coro)
    res = bc_run(model, None, None, 0, RunOpts(solve_backend=NativeBlobBackend(),
                                               out=lambda line: None))
    assert not res.ok
    eng = Engine(native.engine_lib(True), model.to_bytes())
    with pytest.raises(NativeError) as ei:
        run_sync(eng.call("", seed=0, obj_slots=native._action_obj(model, entry)))
    native.explain_unsat(model, ei.value)
    msg = str(ei.value)
    assert msg.startswith("no object output to bp@0 so far satisfies buffer input 'i'")
    assert str(res.error).startswith(msg)
