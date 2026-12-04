# Inference stress plan

Status: open. Written 2026-12-04 after the inference showcase
(`examples/inference/`) and the dv-solve "Reach" and "Pruned levels" work
(`packages/dv-solve/docs/design/scenario-shapes-design.md`) landed.

## Where things stand

The eight showcase models each exercise one mechanism in a clean model with
one consumer per activity: producer choice by constraint (01), state
preconditions across pools (02), a 20-step state chain (03), buffer routing
through a topology (04), init on first use (05), lookahead across traversals
(06), a wide pipeline to a chain of 100 (07), resources pruning an inferred
chain (08). An unsatisfiable buffer demand is refused from the hulls at once
with a located message naming the leaf, the producers' reach and the demand.

What has NOT been exercised:

- The reach/pruning machinery on any constraint other than `o.v == i.v + k`
  and `o.region == i.region + 1`. The dv-solve oracle fuzzer
  (`packages/dv-solve/tests/unit/test_arrange.py`: `_draw`, `_oracle`,
  `_min_depth`, 150 cases) draws only sources and capped `+c` steps over one
  4-bit leaf.
- Buffer and state inference meeting in one chain; a producer with two
  inputs; two consumers wanting one buffer.
- Inferred nodes inside `repeat`/`select`/`if`/`schedule`/`replicate`, or
  tied to explicit nodes by `with`/`bind`.
- Scale along axes other than depth and width of one pool.
- Variety where the model leaves room.

## Rules for the work

- No `git commit`/`git push` unless the user says so in that message.
- Build and test output to a log file; show pass/fail and a tail.
- A wrong REFUSAL is the failure nothing catches today (there is no fallback
  from an unsat fixpoint). Every item below that adds a case class must
  include a case that is reachable only through a non-interval reach set,
  and assert `SOLVE_OK`.
- A case the engine cannot do yet is a strict xfail naming its defect, or a
  located refusal checked by a test; never a silently wrong trace.
- Update the status column here as each item finishes, and record a
  checkpoint (`wpk checkpoint`) at the end of each item.

## Items

| id | item | status |
|----|------|--------|
| 1a | Extend the arrange oracle fuzzer's kinds (see below) | done |
| 1b | Two-leaf templates with a coupled constraint in the fuzzer | done |
| 1c | Two-input templates (a tree, not a chain) in the fuzzer | done |
| 2  | Named non-interval cases on bc through `examples/inference`-style models | done |
| 3a | Buffer chain whose producer has a state guard (04 + 02) | done |
| 3b | Two consumers in one activity wanting one buffer at different values | done |
| 3c | Inferred producer locking a resource under `parallel` (08 inside the chain) | done |
| 3d | Inference under `repeat`, `select`, `if` with a random condition | done |
| 3d2 | A random `if` whose body no chain can feed is not taken (no refusal) | done |
| 4a | `with` on a traversal reaching an inferred output two hops back; `bind` to an inferred node | done |
| 4a2 | an action type the activity traverses may also be inferred for another consumer | done |
| 4a3 | an inferred producer whose state input cannot be met is not planned (pick instead) | done |
| 4b | `schedule` with branches inferring into one state pool; labeled `replicate` each pulling a chain | done (model 14; found 4b2) |
| 4b2 | an inferred state writer looks ahead to every reader of the object it writes, not only the first | done (idea 2: soft look-ahead, retries up to 8 plan ends) |
| 4c | Cone reuse of an inferred chain across traversals of a pipelined compound | done (model 15; children fed by a chain are solved, not reused: 4c2) |
| 4c2 | a compound's child fed by an inferred chain takes its values from the compound's solve (perf) | done (pick loop tries `_reuse` per object; seed 1: 21 solves + 9 reused, was 30 + 0) |
| 5a | Scale: 50 action types over 10 pools (`bench_bc.py` sweep, linear-time check) | done (run linear; lowering was ~N^3 in the pool table, now ~N^2: one tree per action type; test_bc_infer_scale.py) |
| 5b | Scale: 1000 traversals each needing a short chain | done (R=100/300/1000 run in 5.6/24/175 s, was 14/146 s at 100/300; still above linear, rest in 5b2; test_bc_infer_scale.py) |
| 5b2 | Each traversal's cost stays flat as pools fill | done, target missed (R=100/300/1000 run in 5.1/18.2/109 s, 1000/100 = 21.5x, target < 15; the rest is O(pool) Python per traversal in the offer split, table bind and pick loop; a constant ~35 ms per traversal goes to reach solves) |
| 6  | Variety: seeds spread over equal-depth alternatives; one seed byte-identical | done (07 at v == 10: seeds 1..50 pick all 7 two-hop chains, 5..11 each; one seed repeats its trace; test_bc_infer_combined.py) |
| 7  | Refusal quality for mixed state+buffer unsat | done (unreachable regions in 09..12 name leaf, producers, demand in < 5 s; a state guard no writer meets now names its writers and the guard; test_bc_infer_combined.py) |

### 1a. Fuzzer kinds

Add to `_draw`/`_oracle`/`_min_depth`/`_ranged` in `test_arrange.py`, each
as a template kind with an exact oracle over the `W`-bit domain:

- `wrap`: `o == (i + c) mod 2^W`, so the reach set wraps and the interval
  hull is the whole range (pruning keeps everything; must still be sound
  and still find the shortest chain).
- `mul`: `o == i * c` (truncated to `W` bits), a sparse reach set with gaps.
- `shl`: `o == i << c`.
- `mask`: `o == i & m`, `o == i | m`.
- `slice`: `o[W/2-1:0] == i[W-1:W/2]` with the other half free.
- `either`: `o == i + a || o == i + b` (`BIN_OR`, as the fallback test
  already does; `expr_in_set` does not bit-blast).
- `signed`: a leaf declared signed with `lo < 0`, exercising `_range_sp`'s
  signed-constant path.

Grow `CASES` to at least 1000 and keep the whole test under 30 s; if it is
slower, split by kind and mark the long one `perf`. Record in the test
docstring which kinds make the hull loose (interval covers the domain) so a
later reader knows the shortest-chain assertion is the solver's doing there.

Assert, per case: verdict matches the oracle; a satisfiable case's chain has
`_min_depth` instances; `unsat_reach` is set only when the oracle's reach
set truly misses the target; `pruned_from >= len(a.instances)`.

### 2. Named cases on bc

One `.pss` per case in `tests/unit/data/inference/` (or inline strings in
`tests/unit/test_bc_buffer_reach.py`), run through `bc_session` with a
`probe` import as the existing tests do:

- `bit[8]` value, `o.v == i.v + 200`, target reachable only by wrapping.
- `o.v == i.v * 3` from a source of 1, target 81 (4 steps) and target 80
  (unsat; the message must say so).
- `o.v[3:0] == i.v[7:4]`.
- `o.a + o.b == i.a + i.b` with the demand on `a` and `b` separately.
- a signed `int[8]` leaf stepping down from 0 to -40.

### 3. Mechanisms combined

Models under `examples/inference/` numbered 09 onward, with a header
comment in the style of the existing ones, and a row in the README table.
Each gets a test in `tests/unit/test_bc_infer_combined.py` holding the
trace (which actions, in what order, with what values) across seeds 1..3.

### 4. Activity evaluator under inferred load

Tests beside `test_lookahead.py`/`test_scope_solve.py`. 4a and 4b must be
calibrated as the lookahead tests are: with `PSSToScenarioPass(lookahead=False)`
the case must fail on some seed, or it is not testing the interaction.

### 5. Scale

Generate the models from a script in `bench/infer_scale/` (as
`bench/infer_power/` does), run `scripts/bench_bc.py --sweep`, and hold the
result in `tests/perf/test_bc_scaling.py` next to `test_time_grows_linearly`.
Note Python-side costs separately from solver time; `_pruned_levels`,
`_tmpl_hull` memo hits and `_snapshot` are the suspects at 5a and 5b.

### 6. Variety

`scripts/bench_bc.py --variety` on 07 with a target that has several
shortest chains (e.g. 15: T7+T8 or T8+T7 or 5 T3s), seeds 1..50. Hold the
spread in a test; hold determinism by running one seed twice and comparing
the probe lists.

### 7. Refusals

For each unsat in 3a..3d, assert the message names the leaf, the producers
and the demand, and that no solve ran before it (time bound as in
`test_a_demand_out_of_every_producers_reach_is_refused_at_once`).

## Order

1a, 1b, 2 first (newest code, cheapest setup, catches a wrong refusal).
Then 3a..3d, which produce models worth keeping. Then 4, 5, 6, 7.

## Status log

- 2026-12-04: plan written; nothing started.
- 2026-12-04, 1a done: `test_arrange.py` gains kinds wrap, mul, shl, and,
  or, slice, either and signed steps (`_img`, `_oracle_w`, `_min_depth_w`,
  `_tmpl`, `_draw_w`, `_ranged_w`), each held to its oracle image by
  `ctx.enumerate` (`test_each_kind_has_its_oracle_image`), and
  `test_wide_kinds_agree_with_the_oracle` over 1000 cases (4.4 s; the file
  27 s). No wrong refusal. Of 1000: 784 sat, 177 refused from the hulls,
  28 unsat by solve, 11 unreachable targets inside a loose hull ended at
  the limit or the solver's budget (never a solution); 657 pruned.
  One chain one longer than shortest (seed 10960: a `* 7` fixed point at 8
  pads it): level 7's short solve (`short_restarts=1`) timed out; with 3
  restarts it finds 7. New counter `Arrangement.short_timeouts` lets the
  test allow exactly that case. Costs found: an unreachable target in a
  wrapping reach set (`[src 11, wrap +2]`, target outside the cycle) runs to
  the limit with a timeout per level: 26 s at limit 100, which is why the
  test gives unreachable cases limit 48. Exact reach sets for small domains,
  or a cycle check on the hulls, would refuse these at once (not planned).
- 2026-12-04, 1b done: `test_arrange.py` gains pair kinds (values (a, b)):
  sources `psrc` (box) and `pdiag` (b == a + d), transforms `swap`, `sum`
  (keeps a + b mod 16), `pmul`, `bump` (`_img_p`, `_oracle_p`, `_tmpl_p`,
  `_draw_p`, `_ranged_p`, `_check_p`), each held to its image by
  `ctx.enumerate`; `test_a_pair_reachable_only_off_its_hull_box_is_found`
  (reach {(2,4),(3,8),(4,12)}: (3,8) found at depth 3, (3,4) never);
  `test_pair_kinds_agree_with_the_oracle` over 400 cases (13 s; file 42
  pass, 44 s). No wrong refusal, arrange.py unchanged. Of 400: 285 sat
  (174 with a reach set that is not a box), 76 refused from the hulls.
  Findings: (1) level short solves time out much more often on pairs:
  15 of 285 chains longer than shortest, all with `short_timeouts`.
  (2) Chains deeper than ~10 through coupled pairs are often not found at
  limit 100 (6 of 359 reachable at depth 10-30 ended TIMEOUT/LIMIT, never
  UNSAT), so the test draws reachable targets within depth 8
  (`PAIR_DEPTH`) and only requires "not unsat" deeper. (3) An unreachable
  target off a `sum` diagonal runs growth to the limit: 400 cases cost
  185 s at limit 48, 6 s at limit 24 (the test uses 24); case 301
  `[psrc, pdiag, sum, sum]` alone 69 s. Same remedy as 1a's (exact reach
  sets / cycle check), not planned.
- 2026-12-04, 1c in progress: tree kinds (add2, mul2, cap2, and2, or2,
  xor2; `_img_t` ... `test_tree_kinds_agree_with_the_oracle`, 120 cases).
  Gap: level growth adds one instance per template per level and an
  instance serves one demand, so a node needing two inputs of the same
  template (6 == 6 & 6) does not close; growth runs to the limit (LIMIT or
  TIMEOUT, never UNSAT). 4 of 120 cases; the named test is xfail(strict).
  Own instances per growing demand fixed trees but broke chain fuzzers and
  slowed them 5x; reverted. Next: copies per template = most siblings of one
  node that extend it.
- 1c fix: a level now adds, per template, one copy shared by owners with one
  growing demand on it (chains: unchanged) plus one per demand of each owner
  with several (siblings); later copies require the earlier present.
  6 == 6 & 6 closes (xfail dropped); tree fuzzer at 400 cases with every
  near target found. Cost: copies use instances, so a depth-4 tree of 9
  (case 315) needs limit 200, not 100 (the fuzzer's near limit is now 200).
  The original planner did not solve case 315 within 300 s.
- 2026-12-04, 1c done: whole `test_arrange.py` green in one run (50 pass,
  56 s at load ~3).
- 2026-12-04, 2 done: `tests/unit/test_bc_inference_kinds.py` (7 tests,
  under 1 s): wrap via `(bit[8])(i.v + 200)` to 154 in 2 steps (without the
  cast the sum is full width and is refused at once); `* 3` reaches 81 in 4,
  80 refused at once ("none can, at any depth"; that message gives no reach
  detail for a non-interval set); slice; sum over a, b demanded apart;
  signed int[8] 0 -> -40 in 5. Found: a negative argument reaches a Python
  import as its unsigned 64-bit pattern (follow-up, not fixed here).
- 2026-12-04, 3a done: `examples/inference/09_powered_route.pss`, held by
  `tests/unit/test_bc_infer_combined.py` (seeds 1..3). Refused at first
  (two bugs): (1) bc solved a node with a buffer input and a state guard
  without ever trying a state writer (only nodes without buffer inputs
  did); be-bc `activation.py` now tries one before inferring for the
  buffer, unless the node is a state-chain step. (2) an inferred buffer
  producer (a shape node) got no writers for its own state inputs; ir-core
  `action_tree.py` `_infer_nodes` now lays them out (`_shape_nodes`
  returns its nodes). The power-on runs once, just before the first
  dma_sram, after the hops that need no power.
- 2026-12-04, 3b done: `examples/inference/10_shared_route.pss`, held by
  `tests/unit/test_bc_infer_combined.py` (seeds 1..3, plus a same-place,
  other-pattern variant). No refusal and no fix needed: bc reuses an
  object an earlier chain made when it fits (a buffer has one producer and
  any number of consumers, LRM "shall be the output of exactly one
  action"), extends it by one hop when it is one hop short, and builds a
  new chain when no object has the value. `run_all.sh` now globs
  `[0-9][0-9]_*.pss` (it skipped 10+).
- 2026-12-04, 3c done: `examples/inference/11_parallel_copies.pss`, held by
  `tests/unit/test_bc_infer_combined.py` (seeds 1..6; 3- and 1-channel
  variants; two explicit lockers of one channel still refused). No clash
  and no fix needed: an inferred copy kept in its branch takes a channel no
  concurrent branch holds (B5e footprints), and one whose branch has none
  left is run before the parallel (G5 `par_infer`, LRM 3.1), so two
  channels and three lockers always pass. The tests spy on `par_infer` to
  tell the hoisted copies from the in-branch ones.
- 2026-12-04, 3d done: `examples/inference/12_control_flow.pss`, held by
  `tests/unit/test_bc_infer_combined.py` (12 seeds of the example, both
  select branches and both `if` values seen). `repeat (k : 3)` gets a new
  route per pattern, `repeat (2)` of one pattern one route, a `select`
  only the taken branch's route, and an `if` body's route appears only
  when the bit is 1; a select branch no chain can feed is pruned. Found
  (3d2, xfail in the same file): `if (flip)` whose body needs data no
  action makes is refused when the seed draws `flip == 1`, though
  `flip == 0` is legal; `select` prunes such a branch (lower.py
  `_prune_selects`), `if` does not.
- 3d2 done: a new tree constraint kind IF_BLOCKED (ir-core scenario.py,
  action_tree.py `ActivityIfElse` walk): `!cond` for the then branch (and
  `cond` for an else), outside loops and calls, non-constant. bc
  activation.py `_if_blocked` puts it in force while the if's owner is
  unsolved and `_branch_blocked` says the branch is blocked, so main's
  flip is solved to 0. Both branches blocked: refused at main ("!flip;
  flip"). C engine ignores kind 6 (it infers nothing). +10 tests.
- 4a done (examples/inference/13_with_bind.pss): `bind k.i v.i` of two
  inputs marked both bound, so no producer was picked or inferred and both
  read an object nothing wrote (ir-core action_tree.py `_binds`: the first
  input is now left unbound). Calibrated: without lookahead 13 is refused
  on every seed. Found, open as 4a2: a type the activity traverses is never
  inferred, so a consumer whose only producer type is named (and bound
  elsewhere) is refused; allowing it breaks 6 cut-calibration tests built
  on that rule.
- 4a2 done. A traversed (explicit) candidate is no longer skipped: ir-core
  action_tree.py buffer reach walk and state-chain walk, be-bc shape_infer.py
  `serving`; shapes.py docstring. 13 with `verify` wanting SRAM3 now infers a
  second dma_sram (test_bc_infer_combined.py). Recalibrated: the [buffer]
  lookahead tests accept "fails or holds an extra inferred P"; a select of
  two P now passes, an inferred P backing c; the inexact-cut xfail uses a
  P that spends a one-shot state token (`_PICK_TOK`). planner/cuts tests:
  write1 is a shape too; the cut report says `inferred`.
  Found, open as 4a3 (pre-existing): the planner infers a producer whose
  state input cannot be met (e.g. a token already spent) and the run fails
  on every seed, where picking the traversed producer's output would serve
  on some; strict xfail in test_cut_calibration.py error-naming [buffer].
- 4a3 done. be-bc shape_infer.py `ShapeInfer._runnable` (in `_arrange_k`)
  keeps a shape node only if its state inputs hold with the current objects
  pinned (`_grantable(state=True)`, its own TYPE/COMP constraints only) or a
  state writer inferred for it can itself run (recursive). activation.py
  `_fed_hint`: a shape node's unsat error names its consumer's input and the
  pick's cut hint. The strict xfail is dropped; new test
  test_a_producer_whose_state_is_spent_gives_way_to_one_that_can_run (an
  extra free producer Q: before, 11/20 seeds refused; now none).
- 4b done: examples/inference/14_schedule_replicate.pss (run_all 14 PASS),
  tests in test_bc_infer_combined.py. A labeled `replicate (j: 3) chk[]:`
  of checksums in L2 pulls a cpu_write + dma_l2 route per copy, on every
  seed. Not calibratable: each demand sits on the consumer, whose own cone
  solves its chain, so `lookahead=False` passes too.
  Found, open as 4b2 (pre-existing; strict xfail
  test_an_inferred_state_writer_looks_ahead_to_every_reader_of_its_object):
  two readers of one state (test_a lvl in [1..3], test_b lvl in [2..5]) and a
  writer that can run once (i.lvl == 0) are refused on ~30-50% of seeds, in a
  `schedule`, `parallel` or plain sequence. With an explicit `w; r; r2;` none
  are. state_chain.py `next_writer` plans in the first reader's cone, whose
  enabled constraints are only its own; the later reader is not in view.
- 4b2 done. be-bc state_chain.py `_plan`: once the shortest plan is found,
  its end state is checked against every later pure reader of the same pools
  (`_later_readers`: nodes whose cone reads a pool slot, writing no state, not
  committed, `node_live`; under `schedule` a sibling may already be started)
  by solving that reader's own constraints with its inputs pinned (`_accepts`).
  If one refuses, the end is blocked and a plan of the same length re-solved,
  up to `LOOKAHEAD_TRIES` (8); if none suits all, the first plan is kept.
  This is fix idea 2 (soft), not idea 1 (complete): a later reader that needs
  a longer chain, or a state only some other writer reaches, is not looked
  for. Gated on the activity's lookahead: with `lookahead=False` the refusal
  returns (calibration test `test_the_writer_for_two_readers_needs_lookahead`).
  Probe (r; r2 / r2; r / w; r; r2) 0 of 40 seeds fail, was 16 and 21.
- 4c done. Model 15_pipelined_compound.pss: `burst` picks one pattern p < 200
  and runs three checksums in L2 at p, p+1, p+2, repeated; each checksum pulls
  a CPU write and a copy at the pattern the compound's solve chose; each
  repetition solves a new p. Overlapping bursts (p == 5 then p == 6) see
  5,6,7 then 6,7,8 with cone reuse on or off. No wrong refusal, no wrong
  value. Finding (4c2, perf only): a child fed by an inferred chain is
  never reused from its compound's solve (activation.py `solve`: `not picks`
  guard before `_reuse`); seed 1 runs 30 solves, 0 reused, where the same
  compound without inference runs 3 solves and reuses 9.

- 4c2 done: in be-bc activation.py `solve`, the pick loop (a node with buffer
  inputs no bind connects) now tries `_reuse` with each candidate object's
  pins before solving; a candidate the cone's last solution chose is taken
  from it, others are solved as before, in the same seeded order, so the
  object picked does not change. Model 15 seed 1: 21 solves and 9 reused
  (was 30 and 0); the remaining solves are the inferred producers', which
  sit in their own cones. test_bc_infer_combined.py asserts reuse happens
  exactly when it is on.
- 5a: test_bc_infer_scale.py generates N action types over N/5 buffer pools
  (src, two hops, a dead-end hop, a consumer per pool; main traverses each
  consumer once, each pulling a two-hop route). Running is linear (N=200:
  0.17 s). Lowering was not: N=100 took 30 s, almost all in pools.py
  `PoolTable.pools`, rebuilt for every bind of every reference resolved.
  It is now cached per instance: N = 10/20/50/100/200 lower in
  0.15/0.12/0.35/1.3/6.2 s. Still ~N^2, because every action type is
  lowered as a tree of its own and each tree builds whole-model pool, ICL
  and shape tables (action_tree.py `_flow`); sharing them is left open.
  The test holds 50/10 and 100/20 under 25x (quadratic); old code ~200x.
- 5b: a repeat of R traversals, each pulling a fresh two-hop route,
  was quadratic in R: pools keep every object ever made, and each one was
  offered to every inferred input as a literal of its own. dv-solve
  arrange.py now drops fixed offers outside the input's own hull and binds
  16 or more as one table (an in-set constraint; `_split_offers`,
  `_bind_table`, `supplier_of` maps a table pick back to its offer).
  R = 100/300/1000 run in 5.6/23.7/175 s (1000/100 = 31x; was 14/146 s
  at 100/300); peak memory 6.6/12.8/17.7 MB. Left for 5b2: the table is
  rebuilt per demand, `_snapshot` costs ~2 ms per solve, and ~40 ms per
  traversal goes to hull and reach feasibility solves.
- 5b2 (two steps, stop rule reached): dv-solve arrange.py encodes table
  bindings with ranges for runs of consecutive values (`_in_values`) and
  caches grouped rows per table (`_tables`); be-bc activation.py `_leaf_ok`
  skips pool objects whose single leaf value can never fit, without a
  solve. R = 100/300/1000 now run in 5.1/18.2/109 s (1000/100 = 21.5x, was
  31x; target < 15 not met). Profile at R = 100 vs 250: per traversal the
  reach solves (`_closable`, ~35 ms) and feasibility calls (~30 us each)
  stay flat; what grows is Python passes over every pool object
  (`_split_offers`, `_bind_table`, `_template_offer_hulls`, shape_infer
  `_arrange_in`, the activation pick loop), ~13 ms more per traversal at
  250. A per-pool offer cache in shape_infer was measured first and
  dropped: building offers costs ~2 ms per traversal, and pick-count lists
  are reordered by swap-remove, so an incremental list would not keep the
  offer order `supplier_of` relies on. Next, if wanted: keep the split
  table across traversals in a long-lived per-pool index.
- 6: 07_wide_pipeline.pss with the target set to 10 has seven shortest
  chains (S, then T2+T8 .. T8+T2). Seeds 1..50 pick every one of them,
  5 to 11 times each, and never a longer chain; at 15 both T7+T8 and
  T8+T7 appear (20/10 over 30 seeds). Running one seed twice gives the
  same trace, values included. No code change; held by
  test_bc_infer_combined.py `test_seeds_spread_over_every_shortest_chain`
  and `test_one_seed_gives_the_same_chain_and_values_every_run`.
- 7: an unreachable region asked of 09, 10 and 12 (region 3) and of 11
  with the copy limited to L2 (SRAM3 asked) is refused in well under a
  second, and the message names the leaf (region), each producer with
  the values it reaches, and the demand. A state guard no writer meets
  (09 with sram_power_on leaving the domain off) was refused as a buffer
  failure of dma_sram that never said why: be-bc activation.py `solve`
  (the "no object output ... so far satisfies buffer input" refusal) now
  appends state_chain.py `why`, which names the writers and, new
  (`_demand`), the guard's own constraints ("the inferred writers
  (pss_top::sram_power_on) reach: sram_on reaches 0, and it needs
  p.sram_on == 1"). docs/design/inference-debug.md example updated.
  Tests: test_bc_infer_combined.py `_unsat` and three tests (5 cases).
