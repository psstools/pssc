"""Random stability (F3.9): with ``seed_mode="keyed"`` (the default since
F3.9c), adding an unrelated action to an activity leaves the other actions'
random values unchanged.

``"stream"`` forks each child's seed by its position, so an action added
before or between others moves their values; that is checked too.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from . import act_sweep
from .test_activity_bc_runs import _lower

_TYPES = """
    action A { rand bit[16] a; exec body { message(NONE, "A %u", a); } }
    action B { rand bit[16] b; exec body { message(NONE, "B %u", b); } }
    action X { rand bit[16] x; exec body { message(NONE, "X %u", x); } }
"""
_SRC = ("import std_pkg::*;\ncomponent pss_top {\n%s%s\n"
        " action T { activity { %s } }\n}\n")
_SEEDS = range(4)


def _values(activity, extra="", **kw):
    """Per seed, the lines A and B printed (X's dropped)."""
    m = _lower(_SRC % (_TYPES, extra, activity))
    res = []
    for s in _SEEDS:
        lines = []
        run_model(m, seed=s, solve_backend=NativeBlobBackend(), out=lines.append, **kw)
        res.append(tuple(l for l in lines if not l.startswith("X")))
    return res


_CASES = [
    ("do A; do B;", "do A; do B;", "action Y { rand bit[8] y; }"),
    ("do A; do B;", "do A; do B; do X;", ""),
    ("do A; do B;", "do A; do X; do B;", ""),
    ("do A; do B;", "do X; do A; do B;", ""),
    ("parallel { do A; do B; }", "parallel { do A; do B; do X; }", ""),
    ("parallel { do A; do B; }", "parallel { do X; do A; do B; }", ""),
    ("repeat (3) { do A; } do B;", "do X; repeat (3) { do A; } do B;", ""),
    ("sequence { do A; } do B;", "do X; sequence { do A; } do B;", ""),
    ("a: do A; b: do B with { b > a.a; };",
     "do X; a: do A; do X; b: do B with { b > a.a; };", ""),
]
_IDS = ["unused-type", "x-after", "x-between", "x-before", "par-x-last",
        "par-x-first", "repeat", "sequence", "constrained"]
@pytest.mark.parametrize("base,changed,extra", _CASES, ids=_IDS)
def test_keyed_values_unchanged(base, changed, extra):
    assert _values(changed, extra, seed_mode="keyed") == _values(base, seed_mode="keyed")


def test_keyed_repeated_actions_differ():
    """Two traversals of one action type do not share a seed."""
    for lines in _values("do A; do A; repeat (2) { do A; }", seed_mode="keyed"):
        assert len(set(lines)) == len(lines) == 4


def test_keyed_seeds_differ():
    vals = _values("do A; do B;", seed_mode="keyed")
    assert len(set(vals)) == len(vals)


def test_keyed_is_default():
    assert _values("do X; do A; do B;") == _values("do X; do A; do B;", seed_mode="keyed")


def test_stream_is_positional():
    base = _values("do A; do B;", seed_mode="stream")
    # by position: X first takes A's seed, A takes B's
    moved = _values("do X; do A; do B;", seed_mode="stream")
    assert [m[0][2:] for m in moved] == [b[1][2:] for b in base]


def _c_values(activity, extra="", seed_mode="keyed"):
    """:func:`_values` on the C engine."""
    m = _lower(_SRC % (_TYPES, extra, activity))
    res = []
    for s in _SEEDS:
        lines, exc = act_sweep.run_c(m, s, 0, seed_mode=seed_mode)
        assert exc is None
        res.append(tuple(l for l in lines if not l.startswith("X")))
    return res


@pytest.mark.parametrize("base,changed,extra", _CASES, ids=_IDS)
def test_c_engine_keyed_values_match_python(base, changed, extra):
    """The C engine forks keyed seeds as the Python VM does (F3.9b)."""
    for act in (base, changed):
        assert _c_values(act, extra) == [
            tuple(l.strip() for l in v) for v in _values(act, extra, seed_mode="keyed")]


def test_c_engine_defaults_match_python():
    """With no seed_mode, the C engine keys seeds as the Python VM does."""
    assert _c_values("do X; do A; do B;", seed_mode="") == [
        tuple(l.strip() for l in v) for v in _values("do X; do A; do B;")]


def test_c_engine_stream_matches_python():
    assert _c_values("do X; do A; do B;", seed_mode="stream") == [
        tuple(l.strip() for l in v) for v in _values("do X; do A; do B;", seed_mode="stream")]


def test_loaded_image_keeps_seed_keys():
    """A loaded image keys its coroutines as the model it was written from
    (SEEDKEY), though it keeps no layout for a non-entry action."""
    from zuspec.be.bc.model import ZbcModel as Model
    m = _lower(_SRC % (_TYPES, "", "do A; do B;"))
    keys = list(m.coro_seed_keys())
    assert Model.from_bytes(m.to_bytes()).coro_seed_keys() == keys
