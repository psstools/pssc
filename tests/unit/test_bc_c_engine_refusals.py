"""The C engine says what it lacks, rather than run a model wrong.

The C engine runs no inferred action and numbers no uid until M14. Before,
such a model ran: an inferred producer's consumer failed its solve as plain
"unsat", a stream sender ran without a partner, every uid read 0.

* What is always wrong is refused at load, before anything runs
  (docs/design/pssvm-in-practice.md §2.1, rule 2): uid numbering, and a
  stream that needs an inferred partner (through shapes since G4d; the
  image's shape section counts such streams, G7).
* An inferred state writer or buffer producer the C engine now runs
  itself, as pyvm does; a solve no inferred action can help says that
  inference is what is missing.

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
