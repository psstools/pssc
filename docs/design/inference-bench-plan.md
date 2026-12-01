# Inference: benchmark suite and performance plan

2026-11-30. Goal: a benchmark suite for action inference (state- and
buffer-driven first, then stream, with resources involved) and a plan to make
inference fast by **segmenting** it: solving small pieces, never the whole
inferred network in one solve.

Read with `docs/design/inference-scaling-report.md` (the diagnosis of power
chains, same date) and `docs/design/activity-flow-resource-bc-design.md` §5.2
(the original two-level design).

## Status

| step | what | state |
|---|---|---|
| I0 | harness, telemetry, suite skeleton, baseline | not started |
| I1 | quick wins (LCG UNSAT, LCG budget, limit message, lazy layout) | not started |
| I2 | static pruning (abstract reachability, resource capacity) | not started |
| I3 | segmented state-chain planner | not started |
| I4 | segmented buffer/stream demands | not started |
| I5 | coupling merge, caches, resource-heavy cases | not started |
| I6 | completeness and variety validation; CI gate | not started |

Next action: confirm the targets in §2 and the open questions in §9, then I0.

2026-11-30, state chains (I3) went ahead through dv-solve instead
(`packages/dv-solve/docs/design/growing-problems-plan.md`, R1-R5): be-bc
`interp/state_chain.py` plans a chain in one solve on `add_reach`, its edges
from `dvs_solver_enumerate`. With an aliasing bug in the enumeration fixed,
`test_bc_infer_state_chain.py` passes, power depth 20 included (generic
0.2 s, per-domain 0.7 s a run; both meet §2). `bench/infer_hard/out3/`:
all 8 models pass 3/3 seeds. `resource.pss` (a reader whose inferred
writers lock a pool that the other branch of a `parallel` locks too) had
two faults in the footprints (`interp/activation.py`, B5e). An inferred
node's site sits in the parallel beside its consumer's, so each writer was
a branch of its own; `ActivationTable.site_home` now puts it in its
consumer's branch, and the reader, whose only lockers are optional, is not
probed (a probe runs with inference off). And the spare instance was dealt
at random, often to the branch that held one already; a branch holding
none now gets one first. Test:
`test_a_chain_in_a_parallel_locks_what_the_other_branch_does_not`
(fails without either fix).

2026-12-01, the last footprint fault: a reader that locks a pool itself is
probed (its branch has a locker of its own), and with inference off its
state input was pinned to the initial state, so the probe found nothing and
the parallel was refused. The probe now retries with the state input free
when inferred writers can feed it (it only chooses locks; the traversal
plans the chain). And a probe no longer reserves for an optional locker:
an inferred writer's constraints are off there, so its instance id was
unconstrained, went into the footprint as a huge bit, and a run took
minutes. Test: `test_a_reader_that_locks_in_a_parallel_is_probed_without_its_chain`
(fails without the retry, times out without the skip); bench model
`bench/infer_hard/locked_reader.pss`. Hard bench: 9 models, 3/3 seeds.

## 1. Where it stands

From the engine survey (code refs as of commit 4d39d98):

* **Compile time** (ir-core `xf/pss_lower/infer.py` `InferPlanner`,
  `action_tree._infer_nodes`): every candidate producer of every demand
  becomes a hidden `ScActionNode`, recursively, up to `MAX_DEPTH=8` levels and
  `MAX_SLOTS=32` per demand. That makes a tree of W^d nodes.
* **Every hidden node joins its consumer's cone** (`action_tree._cones`
  union-find over INFER constraints). So a cone grows with the candidate tree,
  not with the chain that is actually used.
* **Run time** (be-bc `interp/activation.py` `_infer_next`, `_chain_probe`):
  seeded chronological search. One probe solve of the **whole cone** per
  candidate, with chain length deepened one step at a time. Reaching depth d
  means refuting every shorter chain first.
* **Numbers** (scaling report): the generic power model fails at depth 4 with
  default settings. With solver fixes A and B, depth 16 takes 32 s and depth
  20 fails. The per-domain model (8 writers) runs out of memory at depth 4.
  `counter` passes to depth 32 only with the limits lifted.
* **Existing infrastructure**:
  * `scripts/bench_bc.py` gives stage times, RSS, solve counts and cone shape,
    with `--check` and `--variety`.
  * `tests/perf/` has timing tests on `jobs.pss`, which has **no inference**.
  * `bench/infer_power/` (untracked) has the power models and
    `bench_lifted.py`, which lifts the limits.
* **Coverage gaps** (corpus survey): 25 compliance tests cover inference.
  None infers deeper than 2 or chooses among more than 2 producers. Nothing
  mixes kinds. Nothing infers a stream *producer*. Only one test has a
  resource gating inference. No realistic model with inference is larger
  than `wb_dma_infer_xfer.pss`. No case checks that an unsatisfiable model
  fails quickly with a located error.

So the problem is not tuning constants. The data structure (the candidate
tree in one cone) and the search (refuting shorter chains by probing) both
grow exponentially. The suite must show that, and then show it gone.

## 2. What "excellent" means (proposed targets, to confirm)

These are per seed on pyvm (the C engine may lag, see memory), on one core.

| shape | target |
|---|---|
| state chain, 1 writer, depth 64 | < 0.2 s |
| power, generic writer, 4 domains, depth 20 | < 0.5 s |
| power, per-domain writers (W=8), depth 20 | < 1 s |
| buffer pipeline D=8 stages × W=8 producer types per stage | < 0.3 s |
| M independent demands in sequence | time linear in M (fitted exponent ≤ 1.1) |
| stream pairs, `parallel replicate(32)` | < 0.5 s |
| unsat within bound (e.g. unreachable state) | located error in < 1 s, naming the bound if a bound was hit |
| lowering time and RSS | independent of `MAX_DEPTH`; grow with the model, not the limits |
| **largest single solve** | bounded by the *coupling* of one step, not by chain depth or demand count |

The last row is the one that defines "segmented". Every bench run reports it
(§4), so a regression toward one-big-solve is visible even when wall time
still looks fine.

Correctness goes beside speed. Each run's trace passes the corpus checker
(inferred actions complete and justified, COMPLIANCE-DESIGN §6.5). On small
models, the enumeration oracle (`tests/compliance/test_enum_oracle.py`) shows
inference finds a plan whenever one exists within the bound, so there is no
false UNSAT. The distribution of chosen plans must not collapse (§7).

## 3. The suite

Location: `bench/infer/`, absorbing `bench/infer_power/` (if that directory
belongs to the other session, ask before moving it). Each case is one row in
`bench/infer/cases.yaml`:

```yaml
- id: S2-power-generic
  model: gen/power.py            # or a .pss file
  params: {domains: 4, levels: 6, style: generic}
  export: pss_top::reach
  sweep: {TGT: [1, 2, 3, 4, 5]}  # passed as -D constants
  seeds: 1-5
  expect: ok                     # ok | unsat | refused
  tier: scale                    # smoke | scale | stress
  check: corpus                  # run the corpus checker on the trace
```

### T0 — correctness seeds (exist; run for every change)
The 25 compliance flow and resource tests, plus `neg/infer_limit` and the
inference integration tests. They make sure a speed-up does not drop a
legal plan or infer an illegal one.

### T1 — published and realistic models (transcribe)

| id | source | kinds | why |
|---|---|---|---|
| R1 | LRM 3.0 Ex 162–168 (partial flows, equality, resource, pool, out-of-tree and data-constraint inference) | all | the normative small cases; check their numbering against the corpus's |
| R2 | MOESI cache-line walk, "PSS in the Real World" (Breker; DVCon, year unverified) | state, `count == N` | state walk of any depth, with real guards |
| R3 | DDR page management, same deck | state `prev` | state sequencing with addresses |
| R4 | display controller, same deck (6 pipes × 4 overlays × 5 interfaces, 1–4 streams) | resource, stream | dense resource infeasibility |
| R5 | AMD AIE tile DMA, "User Experiences with PSS" (DVCon 2023) | state + stream + buffer, `replicate` | the "huge constraint space, sparse solutions" case |
| R6 | config-mode state (same paper) | state inferred before buffer work | the most common SoC idiom |
| R7 | DMA mem2mem + UART power (theartofverification.com) | buffer, resource, state | small, complete source available |
| R8 | `examples/fw_wb_dma_uvm/.../wb_dma_infer_xfer.pss` | buffer, real memory map | already in tree |
| R9 | Accellera DVCon 2025 workshop archive | ? | download and triage; contents unverified |

Transcribe from the published text, under a header citing the source. Do not
copy vendor IP wholesale; slide snippets are short, so rewriting each one
is fine.

### T2 — synthetic, parameterized (the main tuning workload)
Generators in `bench/infer/gen/`, one `.py` each. Each writes a PSS model
from parameters, so one case is a whole scaling curve.

| id | shape | knobs | stresses |
|---|---|---|---|
| S1 | counter chain | D | raw depth, lowering vs limit |
| S2 | multi-domain power ladder | domains N, levels L, hierarchy constraints on/off, style generic/per-domain | depth × width; the report's models |
| S3 | random state graph | \|V\|, out-degree, guard tightness, dead-end ratio, target distance | reachability with distractors (Blocksworld-like) |
| S4 | coverage walk | edges, `count` target | long scenarios, many inferred steps |
| S5 | buffer pipeline | stages D, producer types per stage W, constraint selectivity σ | candidate breadth, data-driven choice |
| S6 | buffer fan-in / fan-out | inputs per consumer k, consumers per object | several demands per action; reuse versus infer |
| S7 | data relations across hops | `addr`/`size` relations between hops | Ex 163/167/168 at depth; demands whose solves are coupled |
| S8 | stream pairs | `parallel replicate(n)`, partner types p, inferred producer or consumer | pairing, stream producer inference |
| S9 | resource-gated producers | lock pool size R, concurrency C > R, `share` vs `lock` | resources pruning candidates, never causing inference |
| S10 | state-gated buffers | producers need a `config_s` mode reached by inferred transitions | state and buffer inference in one demand |
| S11 | SoC composite | IPs N: power bring-up → per-IP DMA chains → stream to UART, executors locked | everything at once, scaling in N |
| S12 | independent demands | M consumers, each needing its own chain | **segmentation linearity** |
| S13 | coupled demands | M consumers with one constraint linking their inputs (sum, distinct) | worst case for segmentation; must degrade gracefully |
| S14 | unsat / near-unsat | target 1 beyond the bound, or unreachable; σ → 0 | fast refutation, located message |

Each generator also emits a `.meta.json` with the ground truth it knows: the
shortest chain length, and whether the case is satisfiable. A run can then
check plan length and verdict, not only "it finished".

### T4 — motivating applications
See `inference-applications.md` (cases A1–L1): bring-up as declared
preconditions, init on first use, data routing, teardown obligations, and
others. These are also candidates for `examples/`.

### T3 — planning-benchmark transliterations (later, for breadth)
IPC domains that map onto PSS directly, with known optimal plan lengths as
ground truth: Satellite (power and calibration modes, so state), Logistics
and Depots (multi-hop buffer relay), Childsnack (producer/consumer with
constraints), Pipesworld (streams), Barman and Elevators (resources), and
Blocksworld (deep state). Use small instances only; this tier is about shape
variety, not size.

## 4. Measuring

Extend `scripts/bench_bc.py`. Do not add a second harness.

* **`bench/infer/run.py`** reads `cases.yaml`, calls `bench_bc` per case and
  sweep point, and appends one JSON line per (case, point, seed) to
  `bench/infer/results/<git-sha>.jsonl`.
* **Metrics per run:**
  * wall time split into lower and run; peak RSS;
  * verdict (ok, unsat, limit, budget) and checker verdict;
  * the inferred-action count and plan length, against `.meta.json`;
  * solves, probe solves, SAT and UNSAT probes, and the time in each;
  * **largest solve (variables, constraints)** and **sum of variables over
    all solves**;
  * segments per demand.
* **Inference telemetry in be-bc.** The ad hoc `PSSC_PROBE_LOG` in
  `bench_lifted.py` becomes a permanent, off-by-default event stream
  (`run_model(on_infer=...)`, like `on_solve`). It records one event per
  demand opened, candidate tried, probe (size, result, time), commit, and
  limit hit. Every later optimization is argued from this stream.
* **Limits as options.** `MAX_DEPTH` and `MAX_SLOTS` become compile options,
  so the bench does not need run-time patching. `bench_lifted.py` retires.
* **`bench/infer/compare.py A.jsonl B.jsonl`** prints per-case speed-ups,
  verdict changes and the fitted scaling exponent per sweep, and flags
  regressions.
* **CI gate.**
  * `tests/perf/test_infer_scaling.py` runs the `smoke` tier by default:
    small sizes, verdict and checker only, fast.
  * Under `-m perf` it also fits exponents on the `scale` tier and asserts
    the §2 targets.
  * The `stress` tier is run by hand.
  * As in `tests/perf`, it asserts shapes and ratios, not absolute times,
    except for the stated targets.

## 5. How to segment (the design to tune toward)

The rule: **a demand's supplier is planned against the flow object's
interface, not inside its consumer's cone.** The interface between a consumer
and its supplier chain is the object's attributes (state fields, buffer
leaves, stream leaves) plus any resource claims. Everything else on either
side is private to that side.

**Level 0: static, at compile time, no solving.**
* *Abstract reachability per pool* (GraphPlan / relaxed-plan style). For each
  pool, project each writer's constraints onto the object's fields as domain
  transfer: interval or bit-domain propagation, or exact enumeration when the
  domain is small (the power example has 1296 states).
* This gives, per demand, which writers can contribute at all and a lower
  bound on chain length. Candidates that cannot reach the goal predicate are
  dropped before any solve.
* *Landmarks*: a writer every plan needs is committed without search.
* *Resource capacity*: a candidate whose lock can never be granted under the
  pool's size and the claims already in force is dropped by counting, not by
  probing.
* Output: an **`InferTable`** in ir-core `xf/pss_lower`, alongside
  `IclTable`/`PoolTable`. Every target reads it; no second walk in a target,
  per the static-elaboration rule.

**Level 1: per demand, at run time.**
1. Solve the consumer's cone with the demanded object's leaves **free**
   (lookahead already does this for untraversed nodes). The result is a goal:
   the consumer's constraints projected onto the interface.
2. Plan the supplier chain to that goal, one step at a time:
   * **State**: a positional bounded plan, not a writer tree (report option
     2). There are D positions, each "some writer of the pool, or skip", so
     there are D·W nodes rather than W^d. When the projected state space is
     small, explicit BFS or a random walk over the Level-0 transition
     relation finds the path in milliseconds (report option 3), and each
     step is then *concretized* by a solve of that one action against two
     adjacent objects. This solve stays small however long the chain is.
     Deepen incrementally, keeping learned clauses (incremental-horizon SAT
     planning), rather than refuting each length afresh.
   * **Buffer**: goal regression. Choose a producer from the Level-0
     candidates in seeded order. Solve it with its output pinned to the
     goal, and with its own inputs free. Its inputs become new demands,
     recursively. Each solve is one action plus its interfaces.
   * **Stream**: a pairing problem per `parallel` block, which is bipartite
     matching with constraints. Solve one pair per solve. Only the pairs
     coupled by a constraint are merged.
3. If a step is UNSAT, record a **nogood on the interface** (this goal region
   cannot be met by this producer from this state) and go back to the
   nearest choice point, not to the beginning. This is design §5.2's
   unsat-core idea, but at interface granularity. It needs no unsat cores
   from dv-solve, only the projected goal.

**Level 2: merge only what is coupled.**
* Two demands share a segment only when a constraint, a shared state pool
  written by both chains, or a contended resource links them.
* A segment is a connected component of the *demand coupling graph*, built
  from the Level-0 tables. `ConeTable` (telemetry only today, D18) is where
  that graph is reported.
* S12 should give M segments, and S13 one segment. Then measure how big S13
  can grow before it needs its own method, such as positional encoding
  across demands.

**Caches** (keyed on interface, so they survive across seeds and demands):
* (pool, abstract start state, goal predicate) → plan or nogood;
* (producer type, goal region) → SAT or UNSAT;
* the existing per-cone compiled-problem cache, which is now hit far more,
  since segment problems repeat.

**Must not regress:**
* LRM rules (infer only when required; resources may prevent but never cause
  inference; values chosen with lookahead);
* located refusals;
* the checker verdicts in T0;
* reuse of existing pool objects before inferring (that stays first).

## 6. Quick wins (I1), already identified

From the scaling report, all in be-bc and small:

* **A.** Trust dv-solve's LCG UNSAT in `solve_cache.py` (or fix dv-solve if
  it is not sound).
* **B.** Give LCG a real restart budget. Today it gets 5, and the plain
  fallback is what takes the time.
* **Limit message.** "No chain of ≤ 8 writers reaches `i.lvl == 9`
  (MAX_DEPTH)" instead of a generic `ScopeUnsatError`.
* **Lazy layout.** Lay out hidden nodes to what the demand can need (the
  Level-0 lower and upper bounds), not to `MAX_DEPTH`, so lowering stops
  scaling with the limit.

These are what the I0 baseline is compared against first. They are not the
answer to depth (the report shows depth 20 still fails after A and B).

## 7. Variety (randomness must survive speed)

A segmented planner that always picks the first feasible producer is fast
and useless for stimulus. For each case, measure:

* the distribution of inferred-plan *shapes* (which producer types, chain
  length, skip positions) over 200 seeds, via `--variety`;
* for small T0 and S-cases, the distribution against the enumeration
  oracle's set of legal plans: coverage (fraction of legal shapes ever hit)
  and normalized entropy.

Targets: coverage of 1.0 on the oracle-sized cases, and entropy no worse
than today's engine on the same cases. Seeded orders apply at every choice
point: the producer order, BFS tie-breaks, and random restarts of the walk.
Shortest-plan bias is a choice we document, not an accident: by default,
choose uniformly among plans of length ≤ shortest + k.

## 8. Steps

* **I0 — measure.**
  * `bench/infer/` with `cases.yaml`, `run.py` and `compare.py`; generators
    S1, S2, S5, S9, S12 and S14 first; T0 wired in.
  * Inference telemetry stream; limits as options.
  * Baseline jsonl on the current sha.
  * *Exit:* one command reproduces the scaling report's table and prints
    largest-solve sizes.
* **I1 — quick wins** (§6). *Exit:* T0 green, the baseline re-run, the
  speed-up recorded.
* **I2 — Level 0.** `InferTable`: abstract reachability, chain-length
  bounds, landmarks, resource capacity pruning. *Exit:* S5/S9 candidate
  counts drop as predicted, and no T0 or oracle regression.
* **I3 — state segmentation.**
  * Positional plan, BFS/random-walk planner for small projected domains,
    per-step concretization, incremental deepening.
  * Generators S3 and S4, transcriptions R2 and R6.
  * *Exit:* the §2 state targets are met; the largest solve is independent
    of depth.
* **I4 — buffer and stream segmentation.**
  * Goal regression per demand, interface nogoods, stream pairing per
    `parallel`.
  * Generators S6, S7 and S8, transcriptions R1, R5 and R8.
  * *Exit:* the §2 buffer and stream targets are met; S12 is linear.
* **I5 — coupling and resources.**
  * Demand coupling graph, segment merge, caches.
  * Generators S10, S11 and S13, transcriptions R4 and R7.
  * *Exit:* the S11 scaling exponent is recorded and S13 degrades
    gracefully.
* **I6 — validation.**
  * The §7 variety metrics, completeness against the oracle, and the
    `tests/perf/test_infer_scaling.py` gate.
  * T3 transliterations as a breadth check.

Each step ends with the bench re-run, the jsonl kept under
`bench/infer/results/`, and this file's status table updated.

## 9. Open questions

1. **Targets.** Are the §2 numbers the right ambition? The depth-20 power
   case is the user-visible one.
2. **Engine scope.** Is this pyvm only? (Per memory, the C engine may lag;
   it does not infer at all until M14.)
3. **Optimality.** Must inferred chains be shortest, or is "short and
   varied" acceptable (§7's ≤ shortest + k)?
4. **Owner of `bench/infer_power/` and the scaling report.** Both are
   untracked and were written today. If they belong to the other live
   session, coordinate before moving them under `bench/infer/`.
5. **dv-solve.** Is LCG UNSAT considered sound? (This decides whether quick
   win A is a one-liner or a dv-solve fix.)
