# Inference on bc: speed and scaling (power-state chains)

2026-11-30. Question: how fast is inference, and does it reach a power-state
target that needs a chain of ~20 state-change actions?

**Short answer: no.** By design it stops at a chain of 8. With the limits
lifted, a realistic power model reaches depth 16 (32 s) and fails at 20.
Three separate things cause this. Two are cheap to fix. The third is how the
search itself is built.

Models, raw logs and the measuring wrapper are in `bench/infer_power/`.

## How it works today (M9a)

* **Compile time** (ir-core `xf/pss_lower/infer.py`, `action_tree._infer_nodes`):
  for a state input, every writer of the pool becomes a *hidden node* in
  the consumer's cone. Each of those writers gets its own writers, and so on,
  up to `MAX_DEPTH = 8` levels and `MAX_SLOTS = 32` nodes per read. That is
  a tree of W^d nodes, where W is the number of writer actions.
* **Run time** (be-bc `interp/activation.py`, `_infer_next`/`_chain_probe`):
  a depth-first search over that tree. Each candidate chain is a *probe
  solve* of the whole cone with that chain's INFER constraints switched on,
  and the chain length grows by one each time. The first chain that fits is
  committed: its innermost writer runs, and the search repeats for the next
  step.

So reaching a state d steps away has to *refute* every chain shorter than d
(each one is UNSAT) before it finds one of length d.

## Models

| model | writers | target | chain depth |
|---|---|---|---|
| `counter.pss` | 1 (`step`: lvl+1) | `lvl == DEPTH` | DEPTH |
| `power_generic.pss` | 1 (`transition`: rand domain, rand up/down) | 4 domains, all at TGT, with the hierarchy d1<=d0, d2<=d1, d3<=d1 | 4·TGT |
| `power_per_domain.pss` | 8 (`dK_up`/`dK_down`) | same | 4·TGT |

`power_generic` is the usual way to write the PSS power-state example: one
transition action, and the solver chooses which domain moves.

## Results

Run times are per seed (median of 3), from `scripts/bench_bc.py`. Lifting
limits and changing the solver budget are done by
`bench/infer_power/bench_lifted.py`, which patches the code at run time and
edits nothing in the tree.

**Counter (1 writer, trivial constraints).** Default limits: depths 1–8 pass
in about 0.01 s. Depth 9 and up fails with a `ScopeUnsatError` on `reach`,
which does not mention the chain limit. With `MAX_DEPTH=64`: depth 20 takes
0.06 s and depth 32 takes 0.16 s, growing roughly quadratically. Lowering
costs a fixed 0.34 s, because the tree is laid out to `MAX_DEPTH` whatever
the target depth is (258 cone variables).

**Power, generic transition (default bc).** Every depth fails, **including
depth 4**: each seed spends 10 s and ends in `SolveBudgetError`. Probe log:
chain lengths 0 and 1 are refuted in under 1 ms, then the length-2 probe
(also UNSAT) exhausts the budget.

**Power, generic transition, with the solver fixes A and B below:**

| depth (4·TGT) | MAX_DEPTH=8 | MAX_DEPTH=24 |
|---|---|---|
| 4  | 0.01 s, 3/3 | 0.02 s, 3/3 |
| 8  | 0.15 s, 3/3 | 0.17 s, 3/3 |
| 12 | refused (limit) | 1.8 s, 3/3 |
| 16 | refused | **32 s**, 3/3 (153 solves) |
| 20 | refused | **fails** 0/3 (`SolveBudgetError` after 24 s) |

Each extra 4 steps costs about 15x. Lowering at MAX_DEPTH=24 is 1.1 s.

**Power, per-domain actions (8 writers).** Default limits: depth 4 already
fails, because the 32-slot budget runs out after about 1.5 tree levels.
With the limits lifted, depth 4 was still running after 11 minutes at
2.1 GB RSS, and I stopped it. The hidden-node tree is W^d.

## Causes

**A. bc throws away dv-solve's UNSAT proof.** `SolveCache.solve` runs the
clause-learning (LCG) search first, but it keeps only a SAT answer. An LCG
"unsat" is settled again by the plain chronological search
(`solve_cache.py:153–159`). LCG refutes these probes in under 1 ms. The
plain search needs about 9 s or never finishes. A refutation is exactly
what each "this chain is too short" probe needs. This one thing is why
depth 4 fails today. If LCG UNSAT is sound in dv-solve (it should be: it is
a learned-clause refutation), trust it. If there was a reason not to, that
reason needs a dv-solve fix.

**B. The LCG pre-solve gets only 5 restarts.** On deeper probes LCG gives
up (rc TIMEOUT), and the plain search then takes about 9 s for each
refutation (`lcg_g2.log`: 0.12 s total in LCG against 36 s in plain). With
`lcg_restarts=2000`, depth 8 drops from 27 s to 0.15 s. The fallback order
is probably backwards for this kind of problem.

**C. The search is built to need refutations (structural).**

* Iterative deepening by probing means proving "no chain of length k < d
  reaches the target" for every k. That is a counting argument, and CDCL
  is weak at those. It is what makes depth 16 to 20 explode even with A
  and B fixed.
* Per-writer hidden nodes make the compile-time tree W^d. A model that
  writes one action per transition (the natural style for many users) has
  no chance past depth about 3.
* The tree is laid out to `MAX_DEPTH` whatever the target needs, so the
  cone and the lowering grow with the limit, not with the problem.

## Options to reach depth about 20

1. **A and B (small, be-bc `solve_cache.py`).** Trust LCG UNSAT and give LCG
   a real budget. This makes chains of 8 to 12 cheap. On its own it does
   not reach 20.
2. **One solve with optional steps (SAT planning with no-ops).** Lay out D
   chain *positions* rather than a tree of writers. Each position is "any
   writer of the pool, or skip" (a choice variable, with the INFER
   constraints conditional on it). One solve then finds any chain of length
   at most D, and that direction is SAT, with no refutation of shorter
   lengths. The node count is D·W, not W^d. For variety, randomize which
   positions are skips. This is the standard bounded-planning encoding, and
   it fits the existing cone/INFER machinery: a position is a hidden node
   that has `type` as a variable, as `comp` already is (P1-D4).
3. **Explicit-state search when the state space is small.** The power state
   here is 4 fields × 6 values = 1296 states. A BFS or random-walk planner
   over (state → writer → state), where each edge is a small solve or is
   enumerated once, finds shortest or random paths of depth 20 in
   milliseconds. It applies when the state's rand leaves are narrow. Fall
   back to option 2 otherwise.
4. **Report the limit properly.** Today, hitting `MAX_DEPTH` at run time
   comes out as a generic "no values satisfy" error on the consumer. It
   should say "no chain of ≤ 8 writers reaches i.lvl == 9 (MAX_DEPTH)".

I would do 1 and 4 now, since they are small and contained, and design 2 as
the real answer. 3 is an optimization on top of 2.

## Follow-up (2026-11-30): A and B fixed; the redesign is in dv-solve

**A and B, in be-bc `interp/solve_cache.py` and rt-eng `zbc_solver.c`**
(the two engines follow one policy step for step):

- An UNSAT from the clause-learning search is final. The plain search runs
  only when learning *gives up*.
- The learning search gets 20 restarts (it had 5).

The fallback to the plain search on a give-up is still needed. A single
learning solve under the full budget, with no fallback (what dv-solve's own
randomize API does), broke `test_bc_resource_arrays.py`: 70 locks drawn from
a pool of 100 is an all-different where learning thrashes and the plain
search answers at once. The restart count was picked from measurements:

| learning restarts | power model, depth 8 | `test_bc_resource_arrays.py` |
|---|---|---|
| 5 (old) | 26 s | 23 s |
| 20 | 0.14 s | 25 s |
| 50 | 0.14 s | 31 s |
| 100 | 0.14 s | 51 s |
| 1000 | 0.14 s | 184 s |

With bc's default limits, the power model now passes at depths 4 and 8
(0.01 s and 0.14 s per run; before, it failed after 10 s at every depth).
Depth 12 and up still hit `MAX_DEPTH = 8`. With the limit lifted, the
numbers match the table above: depth 16 takes 38 s and depth 20 fails.
Cause C is unchanged.

Regression test: `tests/unit/integration/test_bc_infer_state_chain.py`
(the depth-8 chain, each step checked for legality, with three seeds). It is
calibrated: it fails at HEAD, and on the plain search alone it hits
`SolveBudgetError`.

**Which engine runs when belongs in dv-solve.** Both engines still pick it
by hand, and that is the interim state. The real answer to C is a single
solve that grows its own problem as it goes, native to dv-solve:
`packages/dv-solve/docs/design/growing-problems-design.md`. It covers
optional groups, open demands that a generator extends, a table constraint
for the state-to-state relation, state chains as sequences with skip
steps, and scheduling propagators. Option 2 above is subsumed by it.

## Side findings

* `tests/perf` fails at HEAD in all 22 of its checks and 6 timing tests,
  with `KeyError: -1` in ir-core `pools.py` `_ancestors`. An inferred state
  writer of the jobs model gets component instance `-1`. This is probably
  the "pool in a parent with consumers in two sub-instances" follow-up
  noted in the plan on 2026-11-24.
* At HEAD, `tests/unit/integration/test_bc_lists.py` hangs (killed after
  600 s). `test_release_zbc.py` and `test_doc_references.py` each have one
  failure, and rt-eng `tests/test_events.py` has 3 failures
  (`'VM' object has no attribute 'cobj'`, be-bc `ops_orch.py:247`).

* Nested implication in a constraint, `dom == 0 -> { ...; up == 1 -> x; }`,
  fails in bc lowering: `cannot place ExprCall in a disjunctive clause
  (want comparisons)` (be-bc `lower/constraints.py`). Flattening it to
  `(dom == 0 && up == 1) -> {...}` works.
* `packages/dv-solve/build/lib/libdv_solve.so` was stale against its Python
  bindings (`dvs_builder_add_before` missing). I rebuilt it with the cmake
  commands in AGENTS.md.
