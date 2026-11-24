"""The ``solve`` debug event explains each solve on bc (plan F3.10a).

With ``EV_SOLVE`` watched, every solve (a traversal's, or a procedural
``randomize``) raises one ``solve`` event: where it was, its seed, the values
chosen and the soft constraints the solution had to drop, by source line.
Watching it leaves the values and the orchestration trace unchanged.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.trace import events as ev
from zuspec.be.bc.trace.sink import MemorySink

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    action A {
        rand bit[4] val;
        %s
        exec body { message(NONE, "%%u", val); }
    }
    action T { activity { %s } }
}
"""


def _solves(a_con, act, seed=1, watch=ev.EV_SOLVE):
    model = _lower(_SRC % (a_con, act))
    sink, lines = MemorySink(), []
    run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
              out=lines.append, events=sink, watch=watch)
    return [e for e in sink.events if e.kind == ev.SOLVE], lines


def _line_of(src, text):
    return next(i for i, ln in enumerate(src.splitlines(), 1) if text in ln)


def test_a_kept_soft_is_not_dropped():
    evs, lines = _solves("constraint soft val == 7;", "do A;")
    a = [e.detail for e in evs if e.detail["type"].endswith("A")]
    assert lines == ["7"]
    assert a and list(a[0]["values"].values()) == [7]
    assert a[0]["softs"] == 1 and a[0]["dropped"] == []


def test_a_conflicting_soft_is_dropped_with_its_line():
    a_con = "constraint soft val == 7;"
    evs, lines = _solves(a_con, "do A with { val < 5; };")
    a = [e.detail for e in evs if e.detail["type"].endswith("A")][0]
    assert int(lines[0]) < 5
    assert a["softs"] == 1 and len(a["dropped"]) == 1
    d = a["dropped"][0]
    assert d["line"] == _line_of(_SRC % (a_con, ""), "soft val == 7")
    assert d["text"] == "soft val == 7" or d["text"].endswith("val == 7")


def test_the_lower_ranked_of_two_conflicting_softs_is_dropped():
    evs, lines = _solves("constraint soft val == 3;",
                         "do A with { soft val == 7; };")
    a = [e.detail for e in evs if e.detail["type"].endswith("A")][0]
    assert lines == ["7"]
    assert a["softs"] == 2 and len(a["dropped"]) == 1
    assert a["dropped"][0]["text"].endswith("== 3")


def test_each_solve_has_its_seed_and_site():
    evs, _ = _solves("", "do A; do A;")
    a = [e.detail for e in evs if e.detail["type"].endswith("A")]
    assert len(a) == 2
    assert a[0]["seed"] != a[1]["seed"]
    assert a[0]["node"] != a[1]["node"]


def test_a_procedural_randomize_is_explained():
    model = _lower("""\
import std_pkg::*;
component pss_top {
    action T {
        exec body { bit[4] x; randomize x with { soft x == 9; x < 4; };
                    message(NONE, "%u", x); }
    }
}
""")
    sink, lines = MemorySink(), []
    run_model(model, seed=1, solve_backend=NativeBlobBackend(),
              out=lines.append, events=sink, watch=ev.EV_SOLVE)
    evs = [e.detail for e in sink.events if e.kind == ev.SOLVE]
    assert int(lines[0]) < 4
    r = [d for d in evs if d["softs"]]
    assert len(r) == 1 and len(r[0]["dropped"]) == 1
    assert r[0]["dropped"][0]["line"] == 4
    assert r[0]["dropped"][0]["text"].endswith("x == 9")


def test_watching_solves_changes_no_value():
    on, a = _solves("constraint soft val == 7;", "do A with { val < 5; }; do A;",
                    seed=3)
    _, b = _solves("constraint soft val == 7;", "do A with { val < 5; }; do A;",
                   seed=3, watch=0)
    assert on and a == b


def _c_solves(a_con, act, seed=1):
    """:func:`_solves` on the C engine (F3.10b): its ``solve`` events,
    completed by the host (pssc ``native.explain_solve``), and its lines."""
    return _c_run(_lower(_SRC % (a_con, act)), seed)


def _c_run(model, seed):
    from zuspec.be.bc.interp.extern import Memory, RecordingImportProvider
    from zuspec.be.bc.trace import binary
    from zuspec.rt.eng.host import Engine, run_sync

    from pssc.testing import native

    from . import act_sweep
    symbol = act_sweep._symbol(model)
    data = bytearray()
    with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                opts="verbosity=0") as eng:
        eng.trace(data.extend, ev.EV_SOLVE | ev.EV_MESSAGE)
        run_sync(eng.call(symbol, (), seed=seed,
                          obj_slots=native._action_obj(model, symbol)),
                 Memory(), RecordingImportProvider())
    evs, lines = [], []
    for d in binary.read(bytes(data))[2]:
        det = d.get("detail") or {}
        if d["kind"] == ev.SOLVE:
            native.explain_solve(model, det)
            evs.append(det)
        elif d["kind"] == "message":
            lines.append(det.get("text"))
    return evs, lines


@pytest.mark.parametrize("a_con,act", [
    ("constraint soft val == 7;", "do A;"),
    ("constraint soft val == 7;", "do A with { val < 5; };"),
    ("constraint soft val == 3;", "do A with { soft val == 7; };"),
    ("", "do A with { dist val in [9, 12]; };"),
    ("", "do A with { dist val in [0..15 := 1, 9 := 1000]; };"),
    ("", "do A; do A;"),
    ("constraint soft val == 7;", "do A with { val < 5; }; do A;"),
])
def test_c_engine_solve_events_match_python(a_con, act):
    """The C engine raises the Python VM's ``solve`` events: same sites,
    seeds, values and dropped softs."""
    for seed in (1, 3):
        c, c_lines = _c_solves(a_con, act, seed)
        py, py_lines = _solves(a_con, act, seed)
        assert [l.strip() for l in c_lines] == [l.strip() for l in py_lines]
        assert _no_file(c) == _no_file([e.detail for e in py])


def _no_file(dets):
    """*dets* less each dropped soft's file (each run lowers its own)."""
    for d in dets:
        for x in d["dropped"]:
            assert x.pop("file").endswith(".pss")
    return dets


def test_c_engine_explains_a_procedural_randomize():
    model = _lower("""\
import std_pkg::*;
component pss_top {
    action T {
        exec body { bit[4] x; randomize x with { soft x == 9; x < 4; };
                    message(NONE, "%u", x); }
    }
}
""")
    sink, lines = MemorySink(), []
    run_model(model, seed=1, solve_backend=NativeBlobBackend(),
              out=lines.append, events=sink, watch=ev.EV_SOLVE)
    c, c_lines = _c_run(model, 1)
    assert [l.strip() for l in c_lines] == [l.strip() for l in lines]
    assert c == [e.detail for e in sink.events if e.kind == ev.SOLVE]
    assert c[-1]["dropped"][0]["line"] == 4
