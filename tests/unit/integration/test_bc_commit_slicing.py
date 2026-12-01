"""A traversal solves the slice of its cone it needs (K1,
docs/design/cut-points.md §8 step 4).

From the traversed node's variables, the slice takes every constraint in
force and its variables, through free variables only: a committed or
otherwise pinned value is an input, and nothing past it can change the
choice. So a node tied to a committed hub, or to the committed results of
the traversal before it, solves a piece of constant size however large its
cone is, and a free value still carries the lookahead (13.4.9).

Slicing is on by default in pyvm (``ActivationTable.slicing``; owner
ruling, 2026-12-01, step 6b). A table read from an image and the C engine
still solve whole cones, so a run compared with them turns it off
(``act_sweep.whole_cones``).
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp import activation as A
from zuspec.be.bc.interp.solve_cache import SolveCache

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _runs(model, seeds, monkeypatch, slicing=True, fast=True):
    """Each seed's run: its lines split into words, the solves reused, and
    the size (variables) of each slice solved or reused, by node path.
    (*fast* False walks every slice: the fast path takes a witness's
    values without one, step 6c, test_bc_fast_reuse.py.)"""
    for table in model.activations.values():
        table.slicing, table.fast = slicing, fast
    sizes = []
    orig = A.Activation._slice

    def rec(self, node, *a):
        got = orig(self, node, *a)
        sizes.append((self.t.nodes[node].path, len(got[1])))
        return got
    monkeypatch.setattr(A.Activation, "_slice", rec)
    out = []
    for seed in seeds:
        lines, cache = [], SolveCache()
        del sizes[:]
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                  out=lines.append, solve_cache=cache)
        cache.clear()
        out.append(([ln.split() for ln in lines if ln.strip()], cache.reused, list(sizes)))
    return out


def _results_chain(n):
    # each traversal's window is set by the one before's result, which an
    # exec computes: no witness serves it, so every traversal solves
    act = " ".join("a[%d];" % i for i in range(n))
    cons = " ".join("a[%d].x > a[%d].y; a[%d].x < a[%d].y + 10;" % (i + 1, i, i + 1, i)
                    for i in range(n - 1))
    return """import std_pkg::*;
component pss_top {
  action S {
    rand bit[16] x; bit[16] y;
    exec post_solve { y = x + 1; }
    exec body { message(NONE, "S %%u", x); }
  }
  action T { S a[%d]; constraint { %s } activity { %s } }
}
""" % (n, cons, act)


def test_a_chain_of_results_solves_pieces_of_constant_size(monkeypatch):
    n = 24
    model = _lower(_results_chain(n))
    for lines, _, sizes in _runs(model, range(6), monkeypatch):
        xs = [int(w[1]) for w in lines]
        assert len(xs) == n
        for i in range(n - 1):
            assert xs[i] + 1 < xs[i + 1] < xs[i] + 11, (i, xs)
        # past the first, a node's slice is its own x and y, its
        # predecessor's y (pinned) and its successor's x and y, reached
        # through the constraint on its own y: not the cone's 2n variables
        assert max(sz for p, sz in sizes if p) <= 5, sizes


def test_without_slicing_the_same_chain_holds_too(monkeypatch):
    n = 12
    model = _lower(_results_chain(n))
    for lines, _, sizes in _runs(model, range(4), monkeypatch, slicing=False):
        xs = [int(w[1]) for w in lines]
        assert not sizes
        for i in range(n - 1):
            assert xs[i] + 1 < xs[i + 1] < xs[i] + 11


_HUB = """import std_pkg::*;
component pss_top {
  action B { rand bit[8] x; exec body { message(NONE, "B %%u", x); } }
  action T {
    rand bit[8] h;
    B b[%d];
    constraint { %s }
    exec post_solve { message(NONE, "T %%u", h); }
    activity { %s }
  }
}
"""


def test_a_hub_once_committed_cuts_its_cone(monkeypatch):
    n = 20
    model = _lower(_HUB % (n, " ".join("b[%d].x != h;" % i for i in range(n)),
                           " ".join("b[%d];" % i for i in range(n))))
    for lines, _, sizes in _runs(model, range(6), monkeypatch, fast=False):
        h = int(lines[0][1])
        assert len(lines) == n + 1 and all(int(w[1]) != h for w in lines[1:])
        root = [sz for p, sz in sizes if not p]
        assert root == [n + 1]                  # the root's solve: the whole cone
        assert max(sz for p, sz in sizes if p) <= 2, sizes


_LOOKAHEAD = """import std_pkg::*;
component pss_top {
  action S { rand bit[8] x; constraint x < 3; exec body { message(NONE, "S %u", x); } }
  action T {
    S a, b, c;
    constraint b.x > a.x; constraint c.x > b.x;
    activity { a; b; c; }
  }
}
"""


def test_a_free_value_carries_the_lookahead(monkeypatch):
    """a's slice reaches c through b, both free: a must take 0."""
    model = _lower(_LOOKAHEAD)
    for lines, _, sizes in _runs(model, range(20), monkeypatch):
        assert [int(w[1]) for w in lines] == [0, 1, 2]
        assert sizes[0] == ("a", 3)


_UNSHARED = """import std_pkg::*;
component pss_top {
  action P { rand bit[8] v; exec body { message(NONE, "P %u", v); } }
  action Q {
    rand bit[8] v; rand bit[8] w;
    constraint w < 5;
    exec body { message(NONE, "Q %u %u", v, w); }
  }
  action T {
    P p; Q q;
    constraint q.v == p.v;
    activity { repeat (4) { p; q; } }
  }
}
"""


def test_a_node_the_slice_reaches_comes_whole(monkeypatch):
    """q.w is tied to nothing p reaches, yet p's slice takes it, so q takes
    its values from p's solution: before that, q always solved again."""
    model = _lower(_UNSHARED)
    for lines, reused, _ in _runs(model, range(6), monkeypatch):
        for i in range(0, len(lines), 2):
            p, q = lines[i], lines[i + 1]
            assert q[1] == p[1] and int(q[2]) < 5
        assert reused == 4


def test_a_constraint_blob_does_not_grow_with_its_cone():
    """Each constraint's blob declares the variables it reads, not the
    cone's: lowering a cone costs its constraints, not their product with
    its variables."""
    def biggest(n):
        model = _lower(_HUB % (n, " ".join("b[%d].x != h;" % i for i in range(n)),
                               " ".join("b[%d];" % i for i in range(n))))
        table = next(iter(model.activations.values()))
        _, cons, _ = table.cone_image(table.cones[0].id)
        return max(len(c) for c in cons)
    assert biggest(8) == biggest(64)
