# Cut points: solving a scenario a piece at a time

Status: exploration, 2026-12-01. It feeds `packages/dv-solve/docs/design/
scenario-shapes-design.md` §6 and §9, and works through that design's open
questions (§7 below).

## 1. The goal

Owner direction, 2026-12-01:

- Scenarios far larger than any one solve, solved a piece at a time.
- Fast enough to keep pace with hardware emulation, with the scenario well
  above the transaction level.
- Rely on cut points as much as possible, and find them aggressively.
- Tell users where a cut cannot be made, and why.
- Make it the fastest engine possible. Market fit is assessed afterwards.

Tools that solve a whole scenario at once cap how far they scale, and tools
that solve piece by piece have been slow. A **cut** is a boundary that no
solve crosses: the values on one side are fixed before the other side is
solved. A cut is **exact** when it cannot change which scenarios are
possible, and **granted** when the LRM permits it even if it is not exact.

## 2. What the LRM allows

Lookahead is mandatory (13.4.9). An earlier value must leave every later
constraint satisfiable, including "those introduced by inferred actions,
binding, and scheduling". Example 183 must behave as the single struct
solve of Example 182, and lookahead reaches into sub-actions (13.4.10).
A cut that is not exact is therefore a conformance bug unless the LRM grants
it.

**Granted cuts.** At these points the engine may commit and may fail later:

| Cut | LRM | Note |
|---|---|---|
| After an exec block that writes constraint-relevant data | Clause 14 preamble, 13.4.13, 11.3.1.1 x | "Backtracking is not performed across exec blocks"; a conflict is an error |
| Where runtime data enters (an import's result in `pre_solve`/`post_solve`, or body sampling) | Clause 1, 13.4.12 | Values that cannot be known ahead |
| Between `repeat … while` iterations | 11.4.2, Ex 105 | The condition is computed at run time |
| Between export-action calls | 20.10.1 | "Constraints and resource allocation are … not considered across" |
| Procedural `randomize` | 13.4.6 | Always a local solve |

**Exact cuts, earned by analysis.** These hold wherever the fixed side's
constraint cone does not reach the free side:

- A committed value is a constant. Anything that reaches the future only
  through committed values is cut.
- A handle reset (13.4.8) ends coupling through that handle. A loop's
  iterations are independent unless a field outside the loop, a flow object,
  a resource, an address claim or a state chain crosses them.
- An action's residual (the variables that share nothing with its ports or
  an enclosing scope) is independent of the rest (scenario-shapes §5.1).

**Never cuttable without a summary of the future.** These constructs couple
in both directions:
- compound constraints over sub-action fields, including nested ones;
- `with` and activity `constraint`, through lookahead;
- `forall`;
- flow-object attributes between producer and consumers (13.4.3), and `bind`;
- state `prev` chains;
- resource attributes shared by all claimers (13.4.4), and lock capacity;
- `comp` choice, because it fixes pool binding;
- select/if/match choices and `repeat` counts ("such that it yields legal
  scheduling");
- `replicate` counts and `schedule` order;
- address claims whose lifetimes overlap, `permanent` claims, and
  constrained transparent `addr`.

For these, a piece may still be cut if it carries a projection of what the
future needs (§4, K4).

**Freedoms we can lean on:**
- The inference limit is the tool's (Annex E c, 14.1).
- Opaque address resolution is tool-defined (21.11.2).
- Distributions are only loosely specified (13.1.13).
- Parallel exec order is free when no objects are exchanged (13.4.12).

## 3. Where bc stands

Code map (paths in `packages/`; AT = ir-core `xf/pss_lower/action_tree.py`,
ACT = be-bc `interp/activation.py`):

- A cone is one union-find component over the exported action tree
  (`_cones`, AT:2223). Every member node brings its whole layout
  (`_vars`, AT:2248), even if only one field is shared.
- Each traversal re-solves the **whole cone** (until step 4: now the
  slice it needs, §8). Committed nodes stay in the
  problem as pinned variables (ACT:1633-1905). The cone's witness is reused
  when the pins match (`_reuse`, ACT:1833); this is today's only
  amortisation.
- Hub variables owned by node 0 merge every node that touches them:
  - resource rand attributes (AT:2078);
  - state-pool initial objects (AT:1866);
  - the nearest ancestor's `comp_slot` (AT:1282).
- A compiled context is keyed by the **set of constraints in force**
  (`ActivationTable.blob`, ACT:515). Every distinct liveness pattern
  (branch, loop, `infer_on`) compiles afresh, and softs force a
  whole-problem blob. The cache is an LRU of 64 entries of about 1 MiB each.
- `ConeTable` (`cones.py`) is a static per-compound graph that "cuts no
  edge (D18)". Nothing in the pipeline uses it.
- The only cone report is `scripts/bench_bc.py`'s `cones / max vars`
  column. Nothing says which construct caused a merge.

**Census** (`bench/cut_census/`, 201 model/exports):

- **Corpus (187):**
  - 122 have no cone at all, and 29 have cones of one node.
  - The largest cone is 9 nodes and 50 variables.
  - 219 of 398 nodes are solved alone.
- **Bench (12):** every node is in a cone. Cones average 9 nodes and 79
  variables; the largest is 41 nodes, 405 variables and 713 constraints.
- **Inference builds every cone above 4 nodes:** 870 of 896 cross-node
  constraints. Its size depends on the model, not the scenario: up to
  `MAX_DEPTH` = 8 times the number of producer types.
- **The one cone that grows with scenario length** is a chain written over
  siblings, either as parent constraints (`a[i+1].x > a[i].x`) or as an
  activity constraint over labeled traversals. It grows as O(N).
  - `repeat`, labeled `replicate`, `bind` pairs, parallel locks and state
    sequences stay O(1).
  - `constraint foreach` over a handle array, and `R[0].a.x` across
    replicate iterations, are refused today. They will be O(N) once
    supported. (Since 2026-12, see `docs/design/replicate-design.md`: `R[0].a.x`
    and `foreach (R[i])` across copies are supported.)

**Cuts taken today that are not exact.** These must be reported, not just
sped up:
- State flow and buffer picks pass between nodes by pinning, with no
  lookahead. That is fast, but it is a cut 13.4.9 does not grant whenever
  the later side constrains the earlier one (calibrated in step 5, §8).
  - A state input reads its pool's current object, and an unbound buffer
    input picks a completed one. Both are pinned when the consumer is
    solved, and no constraint ties them to their producer's output before
    that.
  - Inference hides it where it can: the reader gets an inferred producer
    instead.
  - Where inference cannot help, the run fails although a solution exists:
    `W w; R r; activity { w; r; }` with `R`'s `i.v in [1..3]` fails on 40
    of 40 seeds.
  - **Since step 6** a flow tie makes the cut exact wherever the activity
    says which producer the input reads (§8 step 6). What remains inexact
    is a producer in a `select` branch, one a loop repeats before a pick,
    or a state the previous loop iteration wrote. `pssc cuts` still lists
    those.
  - Resource locks are **not** among these cuts. A claim's instance and the
    resource's attributes are variables of the cone, and calibrated tests
    show the lookahead holds.
- Inference probes chronologically (`_infer_next`/`_chain_probe`). It is
  exact only up to `MAX_DEPTH` and `MAX_SLOTS`. Past them, a valid
  completion is missed (Annex E c allows a tool limit, so this is granted).

Found on the way: `pytest -m perf tests/perf -k "jobs_seq and linear"` fails
in this checkout with `KeyError: -1` at ir-core `pools.py:83`
(`_ancestors`). It is not yet triaged.

## 4. Cut techniques, most aggressive first

| Id | Technique | Exact? | Gain | Cost |
|---|---|---|---|---|
| K1 | **Commit slicing.** A solve holds only the variables reachable from the current node through enabled constraints **without passing through a committed value**. Committed values fold to constants. | Yes | A pinned cone becomes the live frontier. Hubs vanish after their first solve. Retires committed sub-trees. | bc: a slice per solve (cached by frontier shape) |
| K2 | **Variable-level cones.** Union variables, not node layouts. A node's unshared fields are its residual (shape/residual, scenario-shapes §5.1), solved alone. | Yes | Cone size is the shared closure, not the sum of layouts | ir-core `_cones`/`_vars` rework |
| K3 | **One context per cone, constraints gated.** Compile every constraint once under an enable literal (G1a guards), and toggle by assumption instead of compiling per enabled subset. | Yes | No compile per liveness pattern. Compile costs 2-7× a solve (§6). | bc solve_cache; the G1a API is in place |
| K4 | **Interface summaries.** The future side matters only through its projection onto the cut variables. Where the projection is static per (type, site), precompute it at compile time: a unary set, an interval when exact, a table when small. Carry it as a constraint instead of the future's variables. | Yes, if the projection is exact; otherwise do not cut | Turns hubs (resource attributes, `comp`) and long chains into O(1) pieces | ir-core: exactness checks; dv-solve: `enumerate` over interface variables |
| K5 | **Iteration independence.** Prove a loop's iterations share nothing (13.4.8 reset, and no outer field, flow object, resource, claim or state crossing). | Yes | O(1) per iteration whatever the count | ir-core analysis |
| K6 | **Growth by the failed core** (scenario-shapes §4.3) | Yes, up to the limit | Inference sized to the answering chain, not W^d | G1c/G1d |
| K7 | **Granted cuts** (§2) | Granted | Exec blocks, runtime data, repeat-while, export calls | Mark them; nothing to solve across |
| K8 | **Witness reuse** (today) | Yes | The first solve of a cone pays for the rest | Exists |

Pieces that remain O(N) after K1-K5 are explicit chains over siblings and
iterations. With K1 a chain solve sees only the uncommitted tail, O(N - i).
With K8 one tail solve usually serves every later node. A long chain
therefore costs O(N) total instead of O(N²), but its first solve is O(N).
Only K4 (a summary of the tail, such as "x leaves room for N - i increasing
values") makes the first solve O(1), and only where that summary is exact.
That is the case to tell the user about (§5).

## 5. Telling users where we cannot cut

A **cut report**: static, located, and in the compiler's voice, like an
optimisation remark.

- `pssc cuts <model> [--export A]` (and a section in `--emit-manifest`)
  lists, per export:
  - each piece, with its node and variable counts;
  - its **scaling class**: O(1), O(loop count), or hub (whole-scenario on
    the first solve);
  - for each merge, the constraint that caused it, at its `file:line`.
- A warning for every piece that is not O(1), naming the construct and the
  LRM clause that forbids the cut (from §2). Example:
  `chain.pss:12: constraint a[i+1].x > a[i].x ties every traversal of a (13.4.9 lookahead); this piece grows with the replicate count`.
  - Where the semantics allow a cheaper spelling, suggest it. For example,
    when the chain is really a state, a state pool with `prev` is solved
    incrementally.
  - Make no suggestion that changes meaning.
- A run-time summary (bc `--stats`, and the SV/py hosts) gives each
  piece's solves, reuses, compiles, mean and peak solve time, and peak
  variables, so the report can be checked against reality.
- An opt-in **strict piecewise** mode makes a non-O(1) piece an error, for
  users who must hold emulation rate. It is never the default: the LRM
  requires the model to work either way.
- Inexact cuts taken today (§3) are reported the same way, as long as they
  remain.

## 6. Speed

Measured with dv-solve `bench/piece_overhead.py` at the Python API, per solve of a small cone (a chain
of N 16-bit variables):

| N | checkpoint/pin/solve/read/restore | reset+solve | build+compile |
|---|---|---|---|
| 4 | 4.6 µs | 5.0 µs | 30 µs |
| 16 | 23 µs | 16 µs | 87 µs |
| 64 | 154 µs | 139 µs | 337 µs |

- Cost per variable grows with the piece (about 1.2 µs per variable at 4,
  2.4 µs at 64). Finer cuts pay twice: smaller pieces, and each one
  cheaper per variable.
- Compile is 2-7× a solve. Session reuse is first-order; K3 turned out
  not to be on pyvm, because a run meets only a few piece signatures and
  the cache compiles each once (§8 step 3).
- Clause learning is required for arrangement solves. It took 0 ms against
  9 s without it on an unsat tree of 160 groups (scenario-shapes §6.2).
- Engine limits per context: 65,535 propagators (`uint16_t prop_id`) and
  65,535 decision levels (`dvs_ctx_reserve_levels`). Both are far above an
  O(1) piece.
- Python overhead is in every number above. At emulation pace the run loop
  must be native (rt-eng, the C engine), with Python only as a reference.
  This repeats the pyvm-first, C-engine-later ruling (memory: the C engine
  may lag); it does not change it.

## 7. The open questions, through the lens of cuts

These are scenario-shapes §9.

1. **Sharing a producer.** Within a piece, yes: offer the piece's existing
   instances. Across pieces sharing is free, because a committed producer's
   object is a fixed supplier (K1). The binding literals are bounded by the
   piece, not the scenario. **Recommend:** within a piece only.
2. **Arrangement scope.** Neither per consumer nor per cone: **per piece**,
   the consumer's K1 slice, which grows with K6 only as far as the core
   asks. Two consumers share an arrangement only when their slices meet.
3. **State demands in the arrangement.** The committed current state is a
   cut (K1). A state demand needs no lookahead past it, except where a
   buffer producer's choice depends on a state precondition. Keep it out by
   default, and pull it in only when the slice contains such an edge. The
   cut report shows when that happens.
4. **Learning at the template level.** This is the biggest speed lever for
   long runs. Pieces repeat: the same shapes and constraints with different
   pins. A clause lifted to the shape, or a nogood keyed by
   (piece signature, interface pins), carries across pieces in a session.
   **Recommend:** measure piece repetition on the bench (piece-signature
   histogram) before building it.
5. **Growth count.** A per-piece budget, reported per piece by the cut
   report, with `infer_limit` naming the piece and the demand.
6. **Throughput target.** Estimate (owner's figures, 2026-12-01):
   - An emulator at 1 MHz running a 1 GHz design covers 1 ms of design time
     per real second.
   - An NVMe controller at 1-3 M IOPS (4 KiB random) completes 1k-3k
     commands per real second.
   - At 1 to 5 actions per command, that is **1k-15k actions per real
     second, about 100 µs per action**.
   - **Target: at least 20k actions per real second per host core on an
     NVMe queue bench, with no compile on the steady-state path.**
   - Consequences:
     - pieces of a few dozen variables;
     - reused contexts (K3), since a compile is 30-340 µs;
     - inference once per queue or phase, not per command;
     - payload fills as bulk memory or import calls, never per-word PSS
       loops;
     - independent queues solved on separate cores, ahead of the emulator
       up to the queue depth.

   Earlier note on the measure: The engine's job
   is O(1) pieces, so throughput is the per-piece cost (§6) times the piece
   rate. Proposed measure: emulated actions per host second on
   `bench/infer_buffer` and a long-scenario bench (to be written) at
   N = 10^3 to 10^6 traversals.
7. **Propagator id width.** Widen it anyway. The flags use 4 bits and the
   priority 0-15, so they share one byte and `prop_id` gets 24 bits (16.7M)
   in the same 24-byte header. It is free, and it gives margin for the
   pieces that K4 cannot shrink. Do the same for decision levels.

## 8. Proposed order

Steps 1-5 are done (K3 itself deferred, see step 3; K2's static half, see
step 4). Step 6's flow ties (6a), slicing on by default in pyvm (6b) and
the fast path past the slice walk (6c) are committed. 6d, measuring a long
chain end to end before K4, found the time in lowering and in dv-solve's
variable selection, not in the first solve; both are fixed and committed.
K4 summaries are not built (owner: move on to step 7). Step 7 is under
way: G1b-G1d (dv-solve templates, instances and growth), G4a (the
shape table), G4b (bc's buffer inference on shapes, behind a switch) and
G4c (streams on shapes, and growth by level, shortest chains first) are
done; G4d is next. Each step is measured against the
census and §6 before the next.

1. **Cut report, static** (§5), from today's cones: union-find edge
   provenance in `_cones` and the scaling class. It is useful immediately,
   and it is the instrument for everything after it.
   **Done 2026-12-01:**
   - Every cone constraint carries `cause` (`ScScopeConstraint.cause`;
     never solved, never in images).
   - ir-core `xf/pss_lower/cut_report.py` classes each piece O(1),
     O(count), hub or model.
   - `pssc cuts` gives text, `--json` and `--strict`.
   - Tests: `tests/unit/test_cuts.py`; docs: `docs/cli.md`.
   - Not yet: a location for inference and resource-attribute merges
     (their constraints are generated, so they are reported with their
     nodes only); the run-time half (`--stats`).
2. **Long-scenario bench**: chains, hubs, loops and inference at N up to
   10^6. It gives the piece-signature histogram (Q4) and the throughput
   baseline (Q6).
   **Done 2026-12-01** (`long-scenario-bench.md`):
   - 9k-24k actions/s on pyvm, flat in N to 10^6, constant RSS.
   - dv-solve is 4-9% of an action, and 2-4 piece signatures cover a
     whole run.
   - It found and fixed a silently wrong `foreach` over handle arrays
     (ir-core) and an O(N^2) buffer pick (be-bc).
   - Two gaps stay open (§4 there).
3. **K3**: one gated context per cone (uses G1a).
   **Done 2026-12-01 as per-signature caching; K3 itself deferred**
   (`long-scenario-bench.md` §5):
   - What is the same for every solve of a piece signature (the blob
     tuple, what gates each constraint, the pin and write-back plans) is
     computed once, in be-bc. Output is byte-identical.
   - 18.9k-31k actions/s on pyvm (was 9k-24k); five of seven exports
     reach 20k.
   - K3's gain is bounded by compile time, which is 2-4 compiles a run on
     the long-scenario bench and 1-7% of the run on the inference benches.
     It waits for a model that churns liveness patterns, or for the C
     engine to run activations.
4. **K1 + K2**: commit slicing on variable-level cones.
   **Done 2026-12-01 (uncommitted); the slicing is opt-in**
   (`ActivationTable.slicing`, `bench_bc.py --slicing`; owner ruling,
   2026-12-01: off until every engine slices alike). In be-bc `interp/activation.py`
   (`Activation._slice`, `_solve_slice`; spec: be-bc
   `docs/spec/activation.md`, "The slice"). Tests:
   `tests/unit/integration/test_bc_commit_slicing.py`.

   *Lowering was O(variables × constraints) per cone.* Each constraint's
   blob declared every variable of its cone, and ir-core's `_owner_of`
   scanned every node per slot. A cone of N handles took 13.5 s to lower
   at N = 1000. Now:
   - a constraint's blob declares only the variables it reads;
   - `_owner_of` bisects.

   Lowering at N = 1000 is 1.1 s, and every run's output is byte-identical.
   The `.zbc` images are smaller, so `release_zbc_sha256.json` moves.

   *K1 at run time, at variable level.*
   - A traversal solves its slice: its own variables, plus every
     constraint in force that reads one, extended through free variables
     only.
   - A pinned value is an input and stops the walk.
   - A node the slice reaches comes whole, so the solution still serves
     that node's own solve (K8). Without that, `io_pair` lost all 1000 of
     its reuses.
   - Pins and in-force tests are asked only for what the slice reaches.
   - A node's last slice is memoized, and it is re-checked rather than
     re-walked.
   - An unsat slice falls back to the whole cone for the error and for
     inference.

   This gives K2's run-time half: a node's unshared fields are in no
   other node's slice unless a free path reaches them. K2's static half
   (ir-core cones by variable, and the cut report with them) is not done.
   The cut report still describes node-level cones, which overstates
   them.

   Results (pyvm, one seed, `run` stage):

   | model (N = 2000) | before | after | why |
   |---|---|---|---|
   | hub: N children each `!= h` | 3.67 s, O(N²) | 0.12 s | after the root commits `h`, each child's slice is 2 variables |
   | results chain: `a[i+1].x` within 10 of `a[i].y`, set by an exec | 24 s, O(N²), no reuse | 0.26 s | each slice is 5 variables |
   | ordered chain: `a[i+1].x > a[i].x` | O(N²) | O(N²) | the slice is the uncommitted tail, all free: K4's case |

   Long-scenario bench, A/B with slicing off and on (NQ = 2500, QD = 8,
   two runs each, every run checked):

   | export | off | on |
   |---|---|---|
   | `io_queued` | 22.6k | 22.3k |
   | `io_pair` | 23.9k | 23.4k |
   | `io_window` | 20.3k | 22.8k |
   | `io_sq` | 19.1k | 18.6k |
   | `io_ready` | 18.8k | 23.4k |

   - A small cone pays 1-3% for the walk. A cone of inferred state writers
     (`io_ready`) or of eight commands (`io_window`) gains 12-25%.
   - Values move from those of the whole-cone solve on the same seed,
     wherever a slice is smaller than its cone. That is why slicing is
     opt-in: a `.zbc` image keeps no constraint IR, so pyvm reading an
     image, and the C engine, still solve whole cones. A sliced in-memory
     run would then differ from them on the same seed, and seven equality
     tests (image vs memory, C engine vs pyvm) hold them alike.
   - **Next, to turn it on by default:** dv-solve composes a slice from
     the image's per-constraint blobs, renumbering their variables (a
     mapped `add_constraint`, in Python and C). The in-memory slice is
     then built the same way, so the three engines agree; the C engine
     also needs the walk.
   - Off (the default), every run is byte-identical to before step 4.
   - The whole cone is still solved for:
     - buffer picks and address claims;
     - runs with bounds;
     - stream inference;
     - cones that read a list;
     - tables read from an image. The image keeps no constraint IR, so a
       slice cannot be built from it.
5. **Lookahead calibration** for the inexact cuts of §3, and either make
   them exact (K1 + K4) or report them.
   **Done 2026-12-01: calibrated, and reported (not yet exact).**
   - **Calibrated tests** (`tests/unit/integration/test_cut_calibration.py`,
     40 seeds each):
     - Resource locks are exact. Two tests pass, and both fail on some seed
       without lookahead:
       - a later claim constrains an earlier claim's `instance_id`;
       - a later sharer constrains the resource's attribute.
       Parallel footprints already had a calibrated test
       (`test_bc_resources.py`).
     - A state written then read (`w; r;`) and a buffer produced then picked
       (`p; c;`), each where the reader constrains the value, fail on every
       seed. They are strict xfails, so whichever is made exact flips its
       test.
   - **Reported, statically.**
     - `pssc cuts` lists each inexact cut at the consumer's constraint, with
       the producers that may run first and whether inference can stand in.
       The data comes from ir-core `cut_report.inexact_cuts`.
     - A constraint from the flow object's own type does not count, since
       the producer's output holds it too. ir-core tags those constraints
       `cause="object"`.
     - The producers come from the activity's structure (`_Order`):
       statement order, loops, and parallel/schedule blocks. A reader of the
       initial object is not listed.
     - Tests: `tests/unit/test_cuts.py`; docs: `docs/cli.md`.
   - **Reported, at run time.** An unsat state read whose conflict needs
     the pinned value, or a pick that fails, names the traversal that chose
     the object, with "an inexact cut" (be-bc `activation.py`
     `_state_cut_hint`, `_pick_cut_hint`).
   - **Census** (280 corpus, bench and probe exports):
     - 11 exports take such a cut: 53 state reads and 2 picks.
     - All but one can infer a producer instead. The exception is
       `tests/perf` `jobs_rw`, whose `read_a` constrains `off < d.len`.
     - The NVMe bench's `io_ready` has one: `ready_cmd_a` reads `c.mps`.
       It does no harm there, because `enable_a` ensures `post.ready` and
       nothing constrains `mps`.
   - **To make them exact (next; it needs the owner's call):**
     - Add a flow tie, `consumer.in == producer.out` leaf by leaf, as a
       `bind` is. Keep it in force only while the producer is uncommitted
       and is the latest producer that may run before the consumer, with
       a fallback to today's solve when inference must step in.
     - That merges each writer with its reader. A state sequence then
       becomes a chain: with K1 a committed state still cuts it, but the
       uncommitted tail is O(N) like any chain, so it waits for K4 (step 6).
     - A pick with several candidate producers needs a disjunction over
       them (a selector, as `$pool` is).
6. **K4** for hubs, then chains. It also makes step 5's two inexact cuts
   exact (owner ruling, 2026-12-01): add the flow ties described there,
   with K4 summarising the state chains they create.

   **6a. Flow ties: done 2026-12-01 (uncommitted).**
   - ir-core `xf/pss_lower/flow_order.py` (`FlowOrder`) says from the
     activity which producer an input surely reads. The cut report and the
     tree builder both ask it, so they agree. It also fixes a step-5
     overstatement: one `select`'s branches no longer count as running
     before each other.
   - The tree (`TreeBuilder._ties`) adds a constraint of the new kind
     `ScopeConstraintKind.FLOW` (`cause="flow-tie"`, image kind 5) where a
     constraint needing lookahead reads the input:
     - a state input or `prev` is tied leaf by leaf to the latest writer.
       That writer surely runs before it, and no other writer may run in
       between. A loop around both is fine, since each iteration resets
       them;
     - a picked buffer is tied to every producer that may run before it,
       each surely once. With several producers, a `$src` selector picks
       which; it stays free, so a later producer is held to the pick's
       constraints only when no earlier one's object will do;
     - inferred nodes are never tied. Leaves an exec computes (non-rand)
       are not tied: that cut is granted (K7).
   - A type constraint over `prev` now counts as needing lookahead (it is
     no longer `cause="object"`): it ties the object to the one before it.
   - be-bc: a tie is in force until its reader is solved (the reader is
     its owner). If a solve with ties in force has no solution, they are
     dropped until their readers are solved (`Activation._untie`) and the
     solve is made again as before the ties. The reader may then infer a
     producer, so a tie never makes a run fail that ran before.
   - The C engine keeps kind 5 off, as it keeps INFER off (owner,
     2026-12-01: work on the C engine only where a performance target
     needs it). On a tied model it runs the producer without lookahead,
     as before. The C-vs-pyvm sweep skips models with a tie
     (`act_sweep._ties`).
   - Tests: `test_cut_calibration.py` is now calibrated (state, a picked
     buffer, two producers and a selector, a chain of three `prev`
     writers), with a strict xfail for a producer in a `select` branch;
     `test_cuts.py` (ties, and what stays listed).
   - Census (280 exports): of the 55 inexact cuts step 5 listed, one is
     left: `tests/perf` `jobs_rw`, whose producers run in a loop. 114 tie
     constraints in 8 exports. Two release images change
     (`flow.buffer.infer.data.001`, `flow.state.prev.001`, the two corpus
     models with a tie); the snapshot is retaken.
   - Cost: `io_ready` (3 ties) runs at the same speed with ties as without
     (13.3k actions/s both, NQ = 2500). A tie merges a writer with its
     reader, so a written-out sequence of state writers becomes one chain
     cone: 9N nodes in place of 9 for `state_seq_N`.

   **Chains, measured** (N `step` writers `o.v == i.v + d`, then a reader
   needing `i.v == N`; pyvm, s/run):

   | N | no ties | ties | ties + slicing |
   |---|---|---|---|
   | 100 | 2.5, fails every seed | 0.18 | 0.03 |
   | 200 | 2.5, fails every seed | 0.73 | 0.10 |
   | 400 | | | 0.43 |

   Without ties every run fails (inference cannot meet the reader). With
   them every run passes, but the cost is O(N²) with or without slicing:
   every writer's slice is the uncommitted tail, all free. This is the
   ordered-chain case of step 4, and the one K4 is for.

   **6b. Slicing on by default in pyvm: done 2026-12-01 (uncommitted).**
   Owner ruling, 2026-12-01: enable it in pyvm first, and align the C
   engine with pyvm once the C engine is finished; the aim now is to scope
   the potential performance.
   - `ActivationTable.slicing` is True by default; `bench_bc.py
     --no-slicing` turns it off.
   - A table read from an image keeps no constraint IR, so it still
     solves whole cones, as the C engine does. A test comparing either with
     an in-memory run turns slicing off for that run
     (`act_sweep.whole_cones`), and the C sweep compares C with a
     whole-cone rerun of pyvm. So the C guard still holds, against pyvm's
     whole-cone mode.
   - Of the suite, only those comparisons needed it: six tests. The corpus
     verdicts are unchanged (2769 passed).
   - Long-scenario bench, pyvm, NQ = 2500, QD = 8, two seeds each, every
     run checked; actions/s:

     | export | `--no-slicing` | default (sliced) |
     |---|---|---|
     | `io_queued` | 22.5k | 22.0k |
     | `io_pair` | 24.0k | 23.5k |
     | `io_window` | 20.4k | 22.5k |
     | `io_sq` | 19.0k | 18.5k |
     | `io_ready` | 13.2k | 22.6k |

     Every export is now above 18k actions/s; the cost of the walk on a
     small cone stays 2-3%.

   **6c. Where a chain's time goes, and K4.** Profiled: the state chain
   above at N = 300, slicing on, makes 302 solves of which 2 are solved
   and 300 take the cone's last solution (K8). Of 0.65 s, 0.56 s is
   `_slice`, the walk that finds each traversal's slice: O(remaining
   chain) per traversal, hence O(N²). The solver is not the cost; the
   walk is, and without it the run would take about 0.09 s.
   - *Cheaper than K4 here, done (owner, 2026-12-01):* the last solution
     serves without walking when nothing since it was found can have
     changed what the walk would find (be-bc `Activation._fast`,
     `docs/spec/activation.md`):
     - no constraint has come into force and no variable has become free
       again: an epoch bumped on entering a block, resetting a node that
       held something, and untying, plus the inferred nodes running, the
       planned steps and the untied ties, compared as sets;
     - every value it pinned or chose that is pinned now is still the
       object's: each write to the object (ST_FIELD, the SOLVE write-back,
       a pool copy, a pick, an address, a uid) is queued, and before the
       next solve one that differs from the solution drops it; a node
       committed other than from it drops it too;
     - the node's own pins (its state input, a loop index) match, asked
       directly, and so does each component attribute the solution read.

     Then the node's slice is a part of the solution's, pinned to its
     values, so the walk would reuse it too. Cones with a resource's busy
     word or attribute, or a list, still walk. `ActivationTable.check_fast`
     (or `ZSP_BC_CHECK_FAST=1`) walks as well and requires the same
     answer; the unit suite passes under it. Calibrated: with the write
     check off, a hub whose `post_solve` changes a value the solution had
     pinned gives a member a wrong value (`test_bc_fast_reuse.py`).
     Building the per-node state references scanned the whole cone; it
     now reads the node's own variables.

     The state chain (seconds per run, slicing on):

     | N | 6b | 6c |
     |---|---|---|
     | 100 | 0.03 | 0.01 |
     | 200 | 0.10 | 0.02 |
     | 400 | 0.43 | 0.10 |
     | 800 | – | 0.27 |

     At N = 800, 0.18 s of 0.31 s is the first step's solve, of a slice
     that is the whole chain; the other 800 traversals take about 0.08 s
     together.

     On the long-scenario bench (NQ = 2500, two seeds, every checker
     PASS) the fast path neither gains nor costs: its slices are small,
     and the same build with its hooks patched out (write queue, flush,
     fast path) runs within 1% of it on every export. The state-reference
     fix does gain: `io_window` 22.5k -> 28.4k actions/s. Measured on
     another day than 6b's table, `io_ready` and `io_sq` read 21.2k and
     17.7k with and without the hooks alike.
   - *K4 summaries* are still what makes the FIRST solve of a chain O(1),
     and what helps a chain whose links an exec recomputes (no reuse).
     They are:
     - *Chains.* A summary of the tail, computed backwards at lowering: the
       values each tie's producer may output from which the rest of the
       chain can still be met. It is a table over the tie's leaves where
       their domain is small, by dv-solve enumeration, step by step, so
       O(N·|D|) solves at lowering. It is exact only where the tail is
       static: every node surely runs, and no constraint reads a value an
       exec computes. Elsewhere, keep the tail.
     - *Hubs.* A child whose constraints over the hub hold for every hub
       value (`b[i].x != h`) is dropped from the hub's solve: decided at
       lowering by enumeration over the hub's domain.
     - Both act on the slice: a summary stands in for the variables the walk
       would cross.

   **6d. A long chain end to end, before K4 (2026-12-01, uncommitted).**
   Measured the state chain of 6a-6c (N `step` writers, then a reader)
   from source to a finished run, to see what K4 would buy. The first
   solve was not where the time went:

   | N | lower, before | lower, after | warm run, before | warm run, after | of it, the one solve |
   |---|---|---|---|---|---|
   | 200 | 5.5 s | 0.95 s | | 0.01 s | |
   | 400 | 25 s | 2.3 s | 0.030 s | 0.023 s | 4 ms |
   | 800 | 148 s | 5.4 s | 0.093 s | 0.054 s | 14 ms |
   | 1600 | > 10 min | 11.8 s | 0.29 s | 0.14 s | 56 ms |
   | 3200 | | 24.6 s | 1.44 s | 0.42 s | 237 ms |

   (A run's first seed also builds per-table state, about 0.1-0.5 s at
   these sizes; "warm" is the second seed. Lowering is `_lower` of
   `test_activity_bc_runs.py`: parse, ast2ir, scenario pass, bc.)

   - *Lowering was cubic, from 6a.* `FlowOrder.latest` asked, for each
     reader, every candidate writer against every other (O(N^3)), and each
     question re-walked the site chains. Now the chains, scope ancestry
     and loop flags are memoized, two single-site nodes in one block are
     answered from the block's kind and the sites' order (an exact fast
     path: checked against the general walk on every question the flow
     tests ask, 3237 of them, with no disagreement), and the successor
     check goes latest first. It is still O(writers) per reader, so
     O(N^2) with a small constant: 1.2 s of the 11.8 s at N = 1600.
   - *Lowering, quadratic elsewhere:* be-bc `ActivationTable.__init__`
     built `scope_sites`, `subtree_sites` and `subtree_scopes` as one scan
     of all sites (scopes) per scope (node), now one pass adding each to
     its holders'; `_problem` listed the cone's arrays per constraint, and
     `_blob` summed a prefix per constraint. ir-core memoizes `_slots`,
     `mentions_prev` and `_reads_prev`, asked per node of a type
     (constant factors).
   - *The run, quadratic from 6c:* `_fast` sorted the witness's
     constraints on every traversal (0.86 s of 1.64 s at N = 3200); it is
     sorted once per witness.
   - *dv-solve's variable selection was O(N) per decision* above 64
     variables, a scan for the smallest domain, so every solve of N
     variables was O(N^2), a hub's included (a star of N members: 22 ms
     at N = 3200). It now keeps the undecided variables in a heap in the
     scan's order (`dvs_search.c` `_select_unassigned`; dv-solve
     `docs/site/internals/architecture.md`): the star takes 1.4 ms. Not
     with `fair_pick`, a solve order, guarded groups or a learnt (VSIDS)
     order, which scan as before. `DVS_MRV_HEAP=2` makes both and counts
     disagreements: none over dv-solve's unit suite (10879 decisions) and
     the chain; `test_mrv_heap.py` holds it, calibrated (a wrong tie order
     fails it).

   **What K4 would remove now.** The one solve of the chain is the only
   term left that grows faster than N: 237 ms of 0.42 s at N = 3200, x4
   per doubling. It is propagation, not search: each decision moves the
   bounds of every step after it, in a chain pinned at both ends. A tail
   summary removes it, but the plan's form (a table over the tie's leaves
   by enumeration) does not apply to this chain: its tie is a `bit[16]`.
   An interval summary would, exactly only where the tail's projection is
   an interval (here: sums of ranges), which needs an exactness analysis of
   the constraints of the tail. Hubs no longer need K4: with slicing, the
   fast path and the heap, a hub of 3200 members solves in 1.4 ms once,
   and its members take that solution.
7. G1b-G1d and G4 (scenario shapes) on top. Inference pieces are then
   bounded by K6.
   **G1b-G1d done 2026-12-01** (dv-solve `growing-problems-plan.md`):
   templates and instances in C, demands and Stage A growth in
   `dv_solve/arrange.py`. What to grow comes from grow literals decided
   first, not from a failed-assumption core (scenario-shapes §4.3, "As
   built"). K6 holds: on `bench/arrange_tree.py` the instances are
   (W + 1) × d, and W = 8, d = 20 solves in 12 ms. Sharing a producer
   between demands is correct but times out, so it is off (§7 question 1
   stands: within a piece, but offering committed objects only).
   **G4a done** (ir-core `xf/pss_lower/shapes.py`): a shape per inferable
   action type and instance, projected onto its ports, and the static
   filter as a least fixpoint with no depth cap; it agrees with the
   planner on every corpus inference case (`test_shape_table.py`).
   **G4b done 2026-12-02, Stage A, behind a switch**
   (`PSSToScenarioPass(shapes=True)`, `ZSP_SHAPES=1`, both gone in G4d; scenario-shapes
   §5.2a). An arrangement per consumer solve (per piece: my choice for
   scenario-shapes §9 question 2, which the owner has not ruled on),
   offering pool objects only, with no sharing. Same
   verdicts on the corpus with it on and off. `bench/infer_buffer/` at
   W = 8, d = 20 runs in 19-351 ms, where the hidden tree fails at d = 3.
   **G4c done 2026-12-02, Stage A** (scenario-shapes §5.2c): streams
   through shapes, lifting two stream limits; with it, growth by level,
   the shortest chain first up to 4 levels (owner ruling on §9 question
   8; §5.2b). **G4d done 2026-12-02** (§5.2d): shapes are the only
   way a buffer producer or stream partner is inferred; the hidden tree
   stays for state chains (owner ruling); images carry shapes since
   G7 (§5.2e). `pssc cuts` shows a consumer fed by shapes as an
   "inference" merge ("N inferable shapes, at any depth").
8. Widen `prop_id` and the decision-level cap.
