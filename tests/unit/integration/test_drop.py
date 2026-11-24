"""M8d5a: a run's drop set (be-bc ``RunOpts.drop``): a dropped action is
still solved and scheduled, but calls no import, and its errors do not end
the run; every other action's values and stim ids stay the same."""

import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.activation import PlanLog
from zuspec.be.bc.interp.extern import RecordingImportProvider

from .test_activity_bc_runs import _lower

_SRC = """\
import std_pkg::*;
package api { import function int poke(int v); }
component pss_top {
    import api::*;
    action A {
        rand bit[8] x; constraint x < 100;
        exec body { bit[32] r = poke(x); message(NONE, "A %d", r); }
    }
    action B {
        rand bit[8] y; constraint y >= 100;
        exec body { if (poke(y) != 7) { error("B saw %d", y); } }
    }
    action T {
        A a; B b;
        activity { a; b; }
    }
}
"""


def _run(seed, drop=()):
    log, lines = PlanLog(), []
    imports = RecordingImportProvider(returns={0: 7})
    model = _lower(_SRC)
    run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
              import_provider=imports, out=lines.append, plan=log, drop=drop)
    occ = [(o["stim"], o["type"], o["fields"]) for o in log.occurrences]
    return occ, [list(c["args"]) for c in imports.calls], lines


def test_dropped_action_calls_nothing_and_keeps_the_plan():
    occ, calls, lines = _run(3)
    stims = [s for s, _t, _f in occ]
    assert stims == ["T#0", "T#0.a#0", "T#0.b#0"]
    x, y = occ[1][2]["x"], occ[2][2]["y"]
    assert calls == [[x], [y]]
    assert lines == ["A 7"]

    d_occ, d_calls, d_lines = _run(3, drop=["T#0.a#0"])
    assert d_occ == occ                     # same seed: same plan and values
    assert d_calls == [[y]]
    assert d_lines == ["A 0"]               # a dropped import reads 0


def test_dropped_action_error_does_not_count():
    # B errors when its import does not return 7: dropped, it reads 0 but
    # its error() is not raised
    _run(1, drop=["T#0.b#0"])
    with pytest.raises(Exception, match="B saw"):
        run_model(_lower(_SRC), seed=1, solve_backend=NativeBlobBackend(),
                  import_provider=RecordingImportProvider(returns={0: 3}),
                  out=lambda _l: None)


def test_drop_of_the_root_drops_everything():
    occ, calls, _ = _run(2, drop=["T#0"])
    assert [s for s, _t, _f in occ] == ["T#0", "T#0.a#0", "T#0.b#0"]
    assert calls == []
