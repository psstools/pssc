# Full PSS on bc: phased implementation, test and documentation plan

Tracking file. Started 2026-11-20. Nothing here is implemented yet.

This turns the review documents into work that can be done and checked off:
- `full-pss-on-bc-roadmap.md`: strategy, architecture, roadmap R0–R8, decisions S1–S10;
- `activity-flow-resource-bc-design.md`: activity P2–P8 (planner, inference, OTF);
- `pss-checking-design.md`: checking in PSS, K1–K7;
- `bench-failure-attribution.md`: attribution for SV checkers, A1–A6;
- `bc-debugger-plan.md`: the DAP debugger, P0–P11;
- `pss-as-test-language-vision.md`: why all of this is worth doing.

Those documents say *what* and *why*. This one says *in what order, how each item
is tested, what gets documented, and where it stands*. Where they disagree, the
design document wins and this plan is corrected.

**How to use this file**
- A fresh session reads §0 (status) first, then the current phase.
- Tick an item only when its test exists and passes. Its docs must be written
  too. Record the date and the change in §0's log.
- A design decision found while implementing goes into the owning design
  document, not here. This file links to it.
- Never commit or push from a session working this plan unless told to in
  that message.

---

## 0. Status

Milestones are the unit of tracking. Work them one at a time in dependency
order (§4 graph). A milestone is reached when every item in it meets §3's
definition of done (tests, docs, S1/S2 rows); its log line gives the gate
evidence (test counts, log paths).

| Milestone | Items | Delivers | State |
|---|---|---|---|
| M0a | F0.4, F0.5 | LRM sweep (`scripts/lrm_sweep.py`, `docs/pss-feature-support.md`, the "?" cells in §1); corpus test list | reached 2026-11-20 |
| M0b | F0.2, F0.3 | dv-solve gap report; cost of the Python engine under Verilator | reached 2026-11-20 |
| M0c | F0.1 | open decisions (roadmap S1, S3–S10; checking C1–C5; attribution §9; debugger D1–D9) with recommendations; **stop for the owner's rulings** | reached 2026-11-20 |
| M1a | F1.1–F1.5 | layering test, be-bc run API + Platform, ports onto it, `pssc run`, `zuspec-bc run` | done 2026-11-20 |
| M1b | F1.6–F1.9 | image sections ENTRY/LAYOUT/REGMAP/META (shared with debugger P1) | done 2026-11-20 |
| M1c | F1.10–F1.13 | move fake, coverage, trace/replay/sanitizers, SV runtime into be-bc (suite and `.cdb` unchanged; moves land alone) | done 2026-11-20 |
| M1d | F1.14–F1.17 | bc lowering registry, run_start/run_end, target-template refusals, spec catch-up | done 2026-11-20 |
| M1e | F1.18–F1.21 | pssvm_tb, lane S1 (corpus in Verilator), lane S2 trace diff | done 2026-11-20 |
| M2a | F2.1–F2.5 | action entries in simulation, seeds, exported actions, coverage from sim | done 2026-11-20 |
| M2b | F2.6–F2.8 | stimulus ids, attribution A1/A2 | done (F2.6–F2.8) |
| M2c | F2.9–F2.10 | WB DMA scenario on fake, PSS mock, Python model, RTL | done 2026-11-20 |
| M3a | F3.1–F3.5 | soft, dist (PSS has no solve-before or randc) | done 2026-11-20 |
| M3b | F3.6–F3.10 | unique/forall, procedural randomize, unsat by source, stability, solve trace | done 2026-11-21; **M3 gate reached 2026-11-21** (randomization corpus tests, M3c) |
| M4a | F4.1–F4.7 | functional coverage R2a + WB DMA covergroup (the roadmap's first vertical slice) | done 2026-11-21 |
| M4b | F4.8–F4.11 | coverage R2b, `pssc cov` | **reached** 2026-11-21 |
| M5a | F5.1–F5.4 | Host ABI request model (one ABI): concurrent import-interface requests, SV processes, executors | done 2026-11-22 (executor-claim resources, LRM Ex 294, moved to F8.6) |
| M5b | F5.5–F5.7 | host events, returned action object, time units | done 2026-11-22 |
| M5c | F5.8–F5.11 | observation ports, provenance, re-check, attribution A3 | not started |
| M6a | F6.1–F6.5 | arrays, constraint foreach, strings, structs across calls, import arity | done 2026-11-23 (run-time strings, F6.3b, done with M6c) |
| M6b | F6.6–F6.8, F6.11–F6.13 | float, chandle, ref, file I/O, literals, import class | done 2026-11-22 (refs to actions/flow/resources with M8/M9; `file_read*` with F6.3b) |
| M6c | F6.9–F6.10 | heap spec, then list/map/set | done 2026-11-23 (C engine refuses the heap until M14; activity constraints over lists in an image wait for dv-solve constraint/rand modes) |
| M7a | F7.1–F7.3 | address-space design note, MEMMAP, claim allocation | done 2026-11-23 (transparent claims by constraints, contiguous first-fit; C engine refuses claims until M14; S1/S2 with F7.6; shared modes refused) |
| M7b | F7.4–F7.7 | handles, packed structs, memory in sim, ownership from claims | done 2026-11-23 (WB DMA claimed buffers on fake, mock, model and the bench's tlm/wb/rtl; C engine refuses claims until M14; claim trace records moved to M10) |
| M8a | F8.1 | static elaboration (activity P2) | done 2026-11-23 (ir-core PoolTable, IclTable, SamplePoints, ConeTable, FlowChecks; manifest and SV target read the same table; no global plan mode or cone cuts yet) |
| M8b | F8.2 | planner v0 (activity P3) | done 2026-11-23 (join_select/join_branch, buffer/state/lock-ordered schedule, `constraint sequence|parallel` over schedule members, in the activity or the action body, and explicit stream partners run on bc; C engine refuses join_select/join_branch until M14; `--plan-out` plan files validate against the corpus schema; corpus UC1, 2, 6–10, schedule and scheduling constraints pass on bc and bc-sim; docs `docs/activities-bc.rst`, be-bc `docs/spec/plan.md`. F8.5 (explicit-stream corpus test, UC5) and the join_select/join_branch corpus tests need checker P2 and close with M8c; M8b5b moved to M9) |
| M8c | F8.3 | corpus checker P2/P3 | done 2026-11-23 (matcher for free-order parallel/schedule/select/join, flow/resource binding, inference justification, solver-synthesized legal traces + 100% mutation and cheat kill, plan adjudication `check --plan`; corpus `act/join_select`, `act/join_branch`, `flow/stream_pair` pass on bc; deferred extras in the log) |
| M8d | F8.4–F8.10 | activity while/foreach, streams, claim arrays, scheduling constraints, override, timing fuzz in sim, reduction | done 2026-11-24 (F8.4–F8.10: activity foreach/repeat-while, run-time handle index, resource arrays and attributes, Ex 294, override, timing fuzz in S1 with S2 clean, `pssc test --reduce`; C engine still refuses join_select/join_branch and address claims in sim until M14). **M8 reached** |
| M9a | F9.1–F9.3 | inference, enumeration oracle, kill matrix | done 2026-11-24 (buffer, state and stream producers inferred on bc, chains up to 8 deep / 32 candidates, located limit error; `atomic` excludes inference, a lock that cannot be granted skips a candidate, run-time `select` pruning; chronological retry over precomputed candidates (owner ruling, no unsat cores); enumeration oracle sound and reachable; all 8 injected faults killed. C engine infers nothing until M14; docs `docs/activities-bc.rst` "Inference", be-bc `docs/spec/plan.md` "Inference") |
| M9b | F9.4–F9.6 | prev/uid, inference in sim, be-py harvest | done 2026-11-24 (`prev`/`uid` on bc, LRM Ex 170 runs; inferred actions named in sim traces, debugger and attribution; WB DMA source fills inferred; be-py flow/resource models harvested into the corpus, be-py kept frozen) |
| M10a | F10.1–F10.3 | reactive checks, mock as reference model, checker calibration | not started |
| M10b | F10.4–F10.8 | debugger in sim, caused-by frames, A4, A6, the checking demo as a test | not started |
| M11 | F11 | monitors and cover statements | not started |
| M12a | F12.1–F12.2 | server mode, dv-flow tasks | not started |
| M12b | F12.3–F12.6 | commercial-sim smoke, cocotb spike, seed-sweep triage, sim perf budgets | not started |
| M13 | F13 | OTF/live: only when a live platform needs it | when needed |
| M14 | F14 | C engine, after M9b | after M9b |

**Log** (newest first)

- 2026-12-02: psslift-setup requests pssvm-global-keyword and pssvm-traverse-seed done (not milestone work). `pssvm_pkg.sv` `pssvm_plusargs::global` renamed `global_opt` (`global` is an SV keyword; xezim parses the package clean). Repeated traversals on one engine get distinct, reproducible seeds: the first action call keeps the root seed, the n-th after it `fork_seed(root, n)` (be-bc pyvm SV shim, pssc `pssvm.load` py and C engines); `+pssvm.traverse_seed=root` keeps the old behaviour (`docs/runtime-options.rst`). Tests: `tests/unit/test_traverse_seed.py` (7, incl. Verilator `repeat(5) vm.traverse`). Not changed: the C engine's SV face has no `traverse`, and `pssvm_dpi_call_start` still seeds every entry call with the root seed (vm_cmp alignment with pyvm).

- 2026-11-24: **M9 reached** (M9-audit; activity design P4 gate). Corpus bc + bc-sim with enumeration oracle and kill matrix 2402 pass + 175 xfail (xfails: C engine, M14); UC3 (flow.buffer.infer.data/.chain, flow.pool.two_pools, flow.inherited_claims), UC5 (flow.stream.infer), UC12 (flow.atomic.no_infer_inside, resource.prevents_inference), flow.state.infer_writer and neg.flow.infer_limit pass on bc; enumeration oracle 5 pass (flow.par.infer.enum: 2 structures unreached by design); kill matrix 10 pass (8 faults); nogoods by owner ruling (chronological retry); S1 on the inference corpus on pyvm in the bench (`test_sim_tb.py -k infer`); prev/uid pass, Ex 170 fixed in zuspec-solver (`x in {a-1, a, a+1}`, OR consequents with ranges). User docs: pssc `docs/activities-bc.rst` "Inference", be-bc `docs/spec/plan.md` "Inference".
- 2026-11-24: F9.6 done (M9b2): be-py's flow and resource models (pssc integration tests driving `ScenarioRunner`) harvested into the corpus: `resource/share_pool`, `neg/lock_share_overlap`, `flow/inherited_claims`, `flow/buffer_bind_choice`, `flow/bind_nested`, all judged by the checker and passing on bc (inherited_claims xfail on the C engine until M14). Two tool fixes found on the way (ir-core): a parallel that locks n of a pool and also shares it needs n+1 instances (refused at lowering, was a solve failure); base-action constraints apply when a derived action's producer is inferred (`type_constraints` walks the base chain). Owner ruling: be-py stays frozen, not retired.
- 2026-11-24: F9.5 done (M9b1): inferred actions carry `inferred_for` (the stimulus id they feed) in the sim trace's action start, the bench's in-flight list, debugger thread names and the attribution line. WB DMA (S3): `src/pss-env/wb_dma_infer_xfer.pss` scenario `par_xfer_infer_a` has each channel's source-fill action inferred (cells `*-par_xfer_infer-vm`, `+PARXFER_INFER`). Found and fixed on bc: a consumer whose component has several instances got no inferred producer (ir-core action_tree `_infer_nodes` pins the consumer's instance per producer; be-bc `_infer_next` tries each instance's producers and runs the chosen one in that instance). Open: a pool in a parent with consumers in two sub-instances raises KeyError in ir-core pools.py `_ancestors` (follow-up).
- 2026-11-24: F9.3 done (M9a9): fault-injection kill matrix. be-bc `interp/faults.py` holds eight deliberate scheduling faults (ignore-lock, skip-buffer-wait, drop-stream-partner, stale-prev, select-no-prune, atomic-infer, race-state, no-lookahead), each one guarded site; pssc `tests/compliance/expected/fault_kill.toml` names the corpus tests that kill each, and `test_fault_kill.py` proves every fault is killed (and the killer passes unfaulted). New corpus test `flow.state.par_rw.001` kills race-state; extra-infer dropped (LRM Figure 5 allows it). Docs: be-bc `docs/faults.md`. Found: bc lets a state reader run while a yielding writer of the pool is still running (LRM 13.3.1); fix is M9a9d.
- 2026-11-24: M9a4a: an inferred producer's own buffer inputs get inferred producers in turn (ir-core action_tree `_infer_nodes` walks the planner's candidate tree, `InferCand.needs`, within its depth and size limits); bc solves the chain with the consumer and runs it innermost first. Corpus flow.buffer.infer.chain passes on bc (C engine: M14).
- 2026-11-24: M9a3: a consumer whose buffer input no produced object fits gets an inferred producer (UC3). Each candidate is a hidden node in the consumer's cone (ir-core action_tree: sites, INFER constraints off until it runs; serialized in the ACT section). be-bc `Activation.solve` probe-solves candidates in seeded order with the consumer, runs the first that fits as a blocking child at its site, then re-solves the consumer; a later consumer reuses the object. Runs from a saved image on pyvm too. Corpus flow.buffer.infer.data and flow.pool.two_pools pass on bc; the C engine (sim lane) still expects them to fail until M14.
- 2026-11-24: M9a2: ir-core `xf/pss_lower/infer.py` `InferPlanner` lists, per buffer input, the actions that may be inferred to feed it (pool producers, theirs in turn; explicit first; at most 8 deep and 32 per demand; an action already on the chain is skipped), recorded on `ScBufferPick.infer` (not in ACT images until bc uses it, M9a3). An input no finite chain can feed is a located compile error (FlowProblem `infer`, PssRuleError) at the traversal: corpus neg.flow.infer_limit passes on bc. Nogoods: chronological retry over the candidates (no dv-solve unsat cores).
- 2026-11-24: M9 started. M9a1: seven inference tests in pss-corpus (flow.buffer.infer.data/chain, flow.stream.infer, flow.state.infer_writer, flow.atomic.no_infer_inside, flow.pool.two_pools, neg.flow.infer_limit); checker judges atomic blocks, inferred stream consumers and state `initial`; expected-fail on bc and bc-sim (pssc tests/compliance/expected/bc.toml). Inference mechanism decided by the owner: possible producers are precomputed at compile time and bc picks among a small candidate set.
- 2026-11-24: **M8 reached** (M8d gate audit; F8.9 ticked). Activity design P3 gate: corpus UC1, 2, 6–10 and the M8d activity cases on bc and bc-sim 257 pass + 20 xfail (all C engine in sim: `act/join_select`, `act/join_branch`, `mem/claim_disjoint`, until M14); UC16 timing fuzz: `PSSC_SIM_FUZZ=1,2,3` corpus activity set in S1 90 pass + 20 same xfail, each with the standalone S2 trace; pssc + be-bc `test_sim_tb.py` 19 pass (par fuzz, pyvm and C); plan projections `test_plan_out.py` 4 pass; checker self-tests 767 pass; be-bc 585 pass; WB DMA `uvm.tests-vm` 38/38 with `par_xfer_fz1..3` (2026-11-23). Deferred, not gate items: checker P3c extras (log, M8c), run-time select pruning (M9).
- 2026-11-24: F8.10 done (M8d5): `pssc test --reduce` shrinks a failing test to the actions whose effects make it fail (others planned, no effects, same seed; ddmin; an interaction line when no single action fails alone); result in `.pssunit/reduce/<test-id>.json`, replayed by `--drop`. Docs: `docs/test-command.rst`, `docs/cli-reference.rst`. pssc integration 1118 pass + 4 skip + 4 xfail.
- 2026-11-23: **M8c reached** (gate audit). F8.3 done: corpus checker self-tests 746 pass (`packages/pss-corpus/checker`, `PYTHONPATH=src python -m pytest tests`), including `test_models.py::test_every_mutant_fails` (every mutant of every synthesized corpus trace fails), `test_cheats.py` (the 6 design cheats each fail by the intended rule) and `test_plan.py` (wrong plans are PLAN_FAIL): 100% kill. pssc corpus on bc + bc-sim 166 pass + 20 xfail (`-k "join or stream or flow or resource or overcommit or schedule"`). Deferred, not in M8c: resource exclusion between `schedule` members (yield ladders, activity design §4.9); no resource exclusion checked for inferred actions' claims; only `flow/stream_pair` writes flow-object `refs` (other corpus models use hand constraints, so the cheats run on inline models); plan `control` entries and `chk` records are not compared against the plan; join_select/join_branch refused by the C engine until M14.
- 2026-11-23: M8c8: corpus `act/join_select`, `act/join_branch`, `flow/stream_pair` (first corpus model written with flow-object `refs`) pass on bc (8 seeds); bc-sim: stream_pair passes, the two joins are expected FAIL (C engine refuses subset JOIN until M14; `tests/compliance/expected/bc-sim.toml`); op-model lanes refuse all three at compile time. F8.5 ticked.
- 2026-11-23: **M8b reached** (third gate audit). F8.7: a scheduling constraint written in the action body, before or after the activity, joins the activity's statements (pssc ast2ir `_body_sched_constraint`; held until `_body_activity` when written first; with no activity a located error). LRM probe `sched_constraint.pss` now runs (docs/pss-feature-support.md); `docs/activities-bc.rst` updated. Body `constraint sequence {b, a}` runs B before A on py and C engines (`pssc test`, 4 seeds; reverse order fails). Evidence: corpus bc + bc-sim 130 pass (`-k "flow or resource or overcommit or schedule"`, rerun at this audit); pssc integration 1112 + 4 skip + 4 xfail (registry row ActivitySchedulingConstraint now lowered). F8.2, F8.7 ticked; F8.5 open until M8c's stream_pair corpus test.
- 2026-11-23: M8b7: corpus tests for flow objects and resources (UC1, 2, 6-10), all passing on bc (8 seeds each): `flow/buffer_bind`, `flow/buffer_implicit`, `flow/state_basic` (the checker asserts the consumer's values equal the producer's), `resource/lock_pool`, `resource/comp_pool` (a sub-component's pool), `resource/rand_attr`, and `neg/lock_overcommit` (three parallel locks on a pool of two: a located compile error, LRM 13.3.4 "illegal to have any scheduling dependencies between sub-activities in a parallel"). To make that an error, not "unsupported": ir-core `validate.PssRuleError` (subclass of UnsupportedConstructError), raised by `FlowProblem.error()` for PARALLEL problems; the pssc-bc corpus adapter maps it to compile_error. op-model-py/sv fail the 7 like every activity test (no scheduler). Suites: corpus on bc 1054, be-bc 585, ir-core 244 + 3 skip, integration 1109 + 4 skip + 4 xfail.
- 2026-11-23: M8b second gate audit: **not reached**. Met since the first: corpus `flow/*`, `resource/*`, `neg/lock_overcommit` (UC1, 2, 6–10) and `act/schedule_ordered`, `act/sched_constraint` pass on bc and bc-sim (130 pass, `-k "flow or resource or overcommit or schedule"`); pssc user doc `docs/activities-bc.rst` (schedule order, joins, streams, scheduling constraints, dead select branches, `--plan-out`, C-engine table) and be-bc spec `docs/spec/plan.md` (hooks-first lowering, JOIN+SUBSET, `pss-plan` 1.0); `docs/pss_to_sv.rst` known gap on join modifiers corrected. Open for F8.7: a scheduling constraint written in the action body (`scripts/lrm_probes/sched_constraint.pss`, LRM Syntax 68) is refused by ast2ir ("a scheduling constraint in action ... is not supported yet"). Decision: the corpus tests for join_select/join_branch (F8.2) and explicit streams (F8.5, UC5) need free-order checking (checker P2) and close with M8c; they do not hold the M8b gate. F8.2 ticked; F8.5 stays open until its corpus test passes in M8c; F8.7 after the action-body form.
- 2026-11-23: M8b gate audit: **not reached**. Met: every M8 probe behaves (t_buf, t_buf_impl, t_state, t_lock, t_lockarr, t_rattr, t_sched, t_sched_buf, t_schedc, t_select_join, t_stream, t_join, t_foreach, t_harr, t_while pass on py with `--plan-out`; t_lock3, t_abstract, t_override are located refusals); be-bc 585, pssc integration 1109 + 4 skip + 4 xfail. Missing for §3: corpus compliance tests for UC1, 2, 5 (explicit streams), 6–10, `schedule` with flow, `join_select`/`join_branch` and scheduling constraints (pss-corpus/compliance has none; only curated/language-ref/flow_basic.pss); the pssc user doc "Activities on bc"; the be-bc spec page for what planner v0 lowers to. By the owner's hooks-first answer, F8.2's D2 opcodes, state tickets and `PLAN` image section move to M13/M14 (plan.json is the plan record); M8b5b (run-time select pruning) moved to M9. F8.2, F8.5, F8.7 stay unticked until the corpus tests land.
- 2026-11-23: F8.2 part (M8b4b): stream partners in a component instantiated more than once (each instance its own pool) run on bc: action_tree.py `_same_pool` constrains partners to component instances whose pools match (LRM 13.2 c); refs group by the set of pools they reach. Corpus flow_basic.pss runs (feature table 26 of 46). Suites: ir-core 244 + 3 skip, integration 1096 + 4 skip + 4 xfail, be-bc 580, rt-eng 354 (+13 known).
- 2026-11-23: F8.2 part (M8b4): stream partners run on bc. ir-core action_tree.py `_streams`: a stream output and input of one pool and type that are branches of one `parallel` or `schedule` pair up in walk order (or as a `bind` names them); each leaf of one equals the other's (one object, LRM 13.2 c). In a `schedule`, plan.py `Footprint.stream_out/in` make partners start together (refused when otherwise tied). Refused: a partner that is not a direct branch of the same block, unequal counts (inference, M9), a ref reaching different pools per component instance. py and C engines agree.
- 2026-11-23: F8.2 part (M8b2a): a `schedule` whose members exchange buffers or state runs on bc. ir-core `xf/plan.py` (`plan_schedule`: member footprints by flow-object type; buffer producer before consumer, state writers serialized; groups' linear extensions, capped at 24) and pss_lower `_schedule_plan`/`_lower_planned` (each interacting group lowers to a seeded select over its legal orders; no new VM ops, so the C engine runs it too). Resource locks in a schedule are still refused (M8b2b). Tests: ir-core `tests/xf/test_plan.py`, pssc `test_activity_bc_runs.py -k schedule`. Suites: be-bc 580, ir-core 235 + 3 skip, rt-eng 354 (+13 known test_events), pssc integration 1076 + 4 skip + 4 xfail.
- 2026-11-23: F8.2 part (M8b2b): `schedule` members that lock the same resource type (lock vs lock or share) take turns, in either order by seed, instead of being refused; sharers stay parallel. Always serializing is legal (LRM 13.3.5); running lockers together when the pool has room is later work. ir-core `xf/plan.py` `Footprint.res_lock/res_share`; footprints now computed once in pss_lower `action_tree.schedule_footprints` (used by `_schedule_plan` and the action-tree walker, which puts each tied group in a SEQUENCE scope so activation treats its members as ordered). Tests: ir-core `test_plan.py` (+2), pssc `test_activity_bc_runs.py` lock cases; `pssc test` lock probe passes on py and C engines. Suites: be-bc 580, ir-core 237 + 3 skip, rt-eng 354 (+13 known), pssc integration 1080 + 4 skip + 4 xfail.
- 2026-11-23: F8.2 part (M8b3): scheduling constraints (LRM 16.2) over members of one `schedule`, written in it or elsewhere in the activity: `sequence {a, b, ...}` orders them (edges in `plan_schedule`, so they form one group); `parallel {a, b}` holds when they run alone, and is refused when footprints or a sequence tie them (16.2 e) or one of them sits in a group (may wait; v0). Refused for now: targets that are sub-actions (`sf1.a`), in different blocks, or traversed twice. ir-core `plan_schedule(fps, before, together)`, `ParallelError`; pss_lower `action_tree.plan_of_schedule`/`schedule_order` shared by lowering and the walker. Tests: ir-core `test_plan.py` (+5), pssc `test_activity_bc_runs.py` M8b3 block (8). Probe (sequence {b, a}) runs B then A on py and C engines. Suites: be-bc 580, ir-core 242 + 3 skip, rt-eng 354 (+13 known), pssc integration 1087 + 4 skip + 4 xfail.
- 2026-11-23: F8.2 part: `join_select(n)` and `join_branch(L...)` run on bc. ir-core `ScPar.join_branches` (labels or traversed handles to branch indices; an unknown label is refused, LRM 13.3.6 a.1); be-bc JOIN with `INSTR_F_SUBSET` (select: n branches chosen from the frame seed; branch: a mask); unjoined branches run on. C engine refuses JOIN+SUBSET at image check. Tests: be-bc `interp/test_parallel.py`, rt-eng `test_engine_join_subset.py`, pssc `test_activity_bc_runs.py`, registry `test_activity_ir_registry.py`. Suites: be-bc 580, ir-core 227, rt-eng 354 (+13 known test_events), pssc integration 1069 (after the registry update).
- 2026-11-23: **M8a reached** (F8.1, static elaboration). ir-core `xf/pss_lower`: `PoolTable` (every LRM 12.3 rule a–g, array paths, extensions, exact type), `IclTable` (per pool, which actions produce and consume into it), `SamplePoints` (run-time values read by later decisions, value-only vs structural), `ConeTable` (static constraint cone per traversal; telemetry `sizes()`), `FlowChecks` (impossible flow/resource models refused with a location before any solve: at lowering for an explicit export, at the entry's first solve for `pssc test` auto-exports). `--emit-manifest` lists pools, bindings and inference candidates; the SV target picks a claim's pool from the same table (sweep: 18 models' SV byte-identical, explicit `bind` to a second same-type pool now honoured). §3 audit against the activity design §9.2: `test_pool_binding.py`, `test_component_bind.py`, `test_icl_tables.py`, `test_sample_points.py`, `test_cone_static.py`, `test_manifest_pools.py`, `test_flow_refusals.py`, `test_sv_pool_table.py` (148 pass with the resource tests); ir-core suite 227; full pssc unit run: only the known baselines fail. Corpus: no new language behaviour (sweeps of 146 compliance models: 0 crash, 0 flow problems, 0 sample points); no corpus case for a refused impossible model yet. C engine: nothing new to refuse (images do not carry flow problems; the solver still reports them there). Docs: `docs/op-model-manifest.md` pools section, `docs/pss_to_sv.rst` pool binding note, AGENTS.md "Static elaboration is ir-core's". Perf: no solve/step loop change. Deferred: global plan mode (`SamplePoints.global_plan_problems()` is API only), cone cuts (D18), cone-break justifications (with D18), flow problems in images.
- 2026-11-23: **M7b reached** (F7.4–F7.7), so **M7 is done** (M7a + M7b). Gate: WB DMA transfers with PSS-claimed buffers pass on all four platforms: register fake and PSS mock (`tests/pss` `par_xfer_claimed_{fake,mock}_a`, `-m fake`), the Python model (`par_xfer_claimed_model_a`, `-m model`; `WbDmaModel` serves `mem_poke`/`mem_peek` for the bench's two RAMs and is the overlap sanitizer: it fails a buffer that overlaps one another copy of the run read or wrote; calibrated: buffers forced to the RAM bases fail), and the UVM bench's tlm, wb and rtl images in pyvm (`uvm.tests-vm` 29: `par_xfer_claim`, `desc_claim`, `par_xfer_corrupt`). Overlap is also checked by `test_corpus_claim_calibrated.py`. §3 audit: unit tests `test_bc_addr_claim.py` (handles, pre_body, get_tag, escape), `test_bc_packed.py`, `test_bc_addr_owner.py`, `test_sim_tb.py` (window, back door, claims in sim == standalone); corpus mem/handle_*, addr_abs, get_tag, sizeof_s, packed_rw, packed_rw_fixed (S1), handle_escape; C engine refuses claims up front (bc-sim xfails); refusals located (shared modes, non-constant regions, claim in a struct, op-model pre_body). Docs: be-bc `memory.md`, `docs/writing-tests.rst` "Memory: address spaces and claims", `docs/simulation.rst`, feature page regenerated (23 of 46 run: `regs_and_mem`, `packed_struct` now run). Full pssc unit run: only the known baselines fail. F7.7c (claim records in the trace) moved to M10.
- 2026-11-23: **M7a reached** (F7.1–F7.3). §3 audit: unit tests pssc `test_bc_addr_claim.py` (binding, constant regions, disjoint in one action, parallel branches and several traversals, permanent and live ledger, contiguous first-fit, runs from an image, C-engine refusal), be-bc `-k memmap`, calibration `test_corpus_claim_calibrated.py` (overlap check off fails); corpus `mem/claim_region`, `mem/claim_disjoint` pass on bc; bc-sim refused up front by the C engine (`act_claims_addrs`, `expected/bc-sim.toml`) until M14; op-model refuses rand. Refusals with a location: claim in a struct, shared allocation modes, non-constant region. S1/S2 deferred to F7.6 (memory in simulation, M7b): the corpus runs on pyvm (bc lane), as for the heap. Whole compliance: 116 known op-model fails, no new; perf `tests/perf` 6 pass. Docs: `address-space-bc-design.md`, be-bc `memory.md` "Claims and allocation", `docs/writing-tests.rst`, `docs/simulation.rst`, `docs/pss-feature-support.md`, AGENTS.md.
- 2026-11-23: F7.1 reviewed: `address-space-bc-design.md` (owner: disjointness by constraints, a memory-allocation propagator maybe later; contiguous/opaque spaces in M7a via a first-fit run-time allocator; handle escape later; SHARED/OVERLAP refused).
- 2026-11-23: **M6a and M6c reached** (F6.1–F6.5, F6.9–F6.10). §3 audit: unit tests in be-bc (`interp/test_heap.py`, debug stub `read_heap`), zuspec-solver (`translate/test_input_arrays.py`, `test_rand_arrays.py`), dv-solve (`test_handle_python.py`) and pssc (`test_bc_lists.py`, `test_bc_heap_refuse.py`, `test_bc_strings_rt.py`, `test_bc_fileio.py`, `test_bc_strings.py`, `test_debug_variables.py`); corpus `types/array_index`, `types/array_oob` (added now: the F6 list named them), `types/list_methods`, `types/map_set`, `types/string_methods`, `types/struct_*`, `constraint/foreach_array`, `constraint/unique_array`, `constraint/list_rand` (16 seeds, the list calibration) pass on bc; S1/S2 on the C engine for every non-heap case; heap cases are refused up front by the C engine until M14 (`expected/bc-sim.toml`; `constraint/list_rand` now builds an image, so its entry is the heap refusal), and run in simulation on pyvm with the standalone trace (`test_sim_tb.py` heap_collections). Structs, strings, 3+ argument imports cross into SV via `test_sim_tb.py`/`test_pssvm_shim.py` (the corpus has no host). Perf `tests/perf` 6 pass. Docs: be-bc heap.md, value-abi.md, host-abi.md, docs/simulation.rst. Deferred: activity constraints over lists from an image (F6.10f4b, refused with a location) until dv-solve constraint_mode/rand_mode. op-model targets report `types/array_oob` without a line (known fail, not bc).
- 2026-11-22: **M6b reached** (F6.6–F6.8, F6.11–F6.13). §3 audit: unit tests (`test_float_ir.py`, `test_bc_float_import.py`, `test_bc_chandle.py`, `test_bc_comp_ref.py`, `test_bc_fileio.py`, `test_bc_int_pow.py`; py and C engine) and matrix rows (`test_m_float.py`, `test_m_library.py`, `test_m_refusals.py`, `test_m_strings.py`, `test_m_struct.py`); corpus `types/float_ops`, `types/ref_fields`, `types/triple_quoted`, `proc/exp_operator` pass on bc and bc-sim (S1, S2 = bc_sim trace diff); `types/chandle_pass` not written: the corpus has no host to round-trip through, so the chandle S1 test is `test_sim_tb.py` (`host_open`/`host_h`, pyvm and DPI native), as F6.7 asks; file I/O S1 likewise (`test_sim_tb.py` post_solve `file_write`). Integer `**` on bc was missing (the corpus `proc/exp_operator` test found it): now a square-and-multiply loop (be-bc value-abi.md). Refusals: `ref` to actions/flow/resources and op-model `ref` located (F6.8a); import class located (F6.13); `file_read*` located. C engine runs every M6b feature (no up-front refusal needed). Docs: be-bc value-abi.md §1.1, host-abi.md (chandles, floats, `file` builtins), docs/simulation.rst, feature page rows.
- 2026-11-22: **M5b reached** (F5.5–F5.7). §3 audit: unit tests in be-bc (545) and pssc (`test_bc_host_events.py`, `test_bc_obj_field.py`, `test_bc_time_exp.py`; py shim and C engine); S1 in Verilator (`test_sim_tb.py` bench put, solved fields, a timed wait under timescales 1ns/1ps and 1us/1ns, pyvm and C); no corpus or S2 rows: nothing here is written in PSS (a host feeds a channel; no PSS statement emits `WAIT TIME`); refusals: a notify for an id with no EVENT row is `PSSVM_E_ARGS`, a put on a full channel ends the call in ERROR, an unknown field name is an error; docs: be-bc docs/spec/host-abi.md ("Image sections for hosts", "Notify"), docs/simulation.rst (bench-fed channels, `obj_field` in `done`, `time_exp` and `wait_time`), AGENTS.md "Hosts find channels by path and time in image ticks"; the C engine supports all three; perf `pytest -m perf tests/perf` 6 pass. Gate: full unit run 4387 pass + 13 skip + 4 xfail + 2 known baselines; tests/compliance/expected/bc.toml and bc-sim.toml empty; WB DMA 14/14 on vm and native, `vm_cmp.sh` PASS.
- 2026-11-22: F5.7 done: IDENT `time_exp` (one tick = 10^time_exp s, default -12); C/py/SV `time_exp()`; SV `pssvm_platform.wait_time` converts ticks with it. A 250-tick wait at time_exp -9 lasts 250 ns in Verilator under package timescales 1ns/1ps and 1us/1ns, on both engines (`test_sim_tb.py -k wait_time`). PSS has no time statement: only hand-built IR waits today.
- 2026-11-22: **M5a reached** (F5.1–F5.4). §3 audit: unit tests in be-bc (ABI conformance over a scripted host, F5.1c/F5.2a) and pssc (`test_bc_exec_ids.py`, `test_sim_tb.py` routing); corpus `exec/claim_*`, `exec/group_hybrid` pass on bc, in Verilator (S1) and in the S2 trace diff; refusals carry locations (two executor claims, no matching group, dynamic `set_executor`); docs: be-bc docs/spec/host-abi.md, docs/simulation.rst executor routing, AGENTS.md "Every host request carries its executor", feature matrix `executor_claim.pss` = run; the C engine supports executors (one request outstanding); perf `pytest -m perf tests/perf` 6 pass. Gate: M4 gate 1977 pass + 1 skip, tests/compliance/expected/bc.toml and bc-sim.toml empty; WB DMA 14/14 on vm and native, `vm_cmp.sh` PASS (two channels overlap on RTL, per-executor order unchanged).
- 2026-11-22: F5.4 done: executor ids on requests (py, C, SV engines), groups filled by `add_executor`, claims assigned from the nearest matching group by trait, `executor()` on bc and the op-model targets, SV `pssvm_platform_if::access` routes each executor's accesses to its own agent (docs/simulation.rst). Resource objects as executor claims (Ex 294) need rand resource attributes, which bc refuses ("only instance_id is supported on bc yet"): moved to F8.6. Evidence: M4 gate (bc + bc_sim + native_session) 1977 pass + 1 skip, bc.toml/bc-sim.toml empty.
- 2026-11-21: F5.1b: owner accepted the host ABI revision 2 (no host abort on cancellation: PSS has none; the C engine moves now with one request outstanding per call, parallel at M14). Merged into be-bc `docs/spec/host-abi.md` (version 2: import interface + APIs, `REQS`/`pssvm_take`/`pssvm_complete(h, req_id, ...)`, `pssvm_set_time`, API/EXEC/EVENT sections, conformance list); `host-abi-v2.md` deleted. Engines still implement version 1 until F5.2/F5.2b.
- 2026-11-21: **M4b reached** (F4.8–F4.11). Covergroup types with parameters, options (at_least/weight/goal grade the report), illegal bins failing at their source line, struct covergroups and explicit `sample()` run on bc, in simulation and on the C engine; the SV target emits covergroups from the same IR. F4.11: `pssc cov gaps --kind cgbin` (also from a merged `.cdb`) and pssunit `check_covered("<covergroup>.<point>.<bin>")` (or a unique `::`-suffix; rewritten like `check_reg`, decided from the session's binned samples; Python VM only, other engines a clear error). Docs: writing-tests.rst check table, coverage.rst. Evidence: M4 gate (bc + bc_sim + native_session) 1953 pass + 1 skip, bc.toml/bc-sim.toml empty; cov_ucis + devenv_cov + cli_reference + doc_references + pssunit imports/rewrite/pkg_copy + doc_examples 871 pass + 1 known baseline (archived banner); unit `-k "pssunit or release or rewrite or gen_py or gen_sv or c_engine or native"` 643 pass + 6 skip.
- 2026-11-21: F4.10 done: the SV target emits covergroups built from the same IR model as bc (it emitted none before), sampled in `post_solve` / struct `post_randomize`; docs/coverage.rst notes it. Evidence: M4 gate set 2004 pass + 1 skip; integration 866; sv unit tests pass. Unchecked: compile in a simulator with covergroup support.
- 2026-11-21: F4.9 done: struct covergroups (inline or type instances) are sampled at the sample point of each action with a `rand` field of the struct (nested too); one instance per field path (`pss_top::A::s.cg`), typed by the cg type or `S::cg` (be-bc lower/coverage.py `_struct_covergroups`). cov/struct_cg_sample out of bc.toml and bc-sim.toml (both lists empty). Explicit `sample()` does not exist in PSS. Evidence: gate 2002 pass + 1 skip; integration + cov_ucis 882; be-bc 523.
- 2026-11-21: **M4a reached** (F4.1–F4.7). Corpus coverage cases cov/action_cg_post_solve, bins_forms and cross pass on bc, in Verilator (S1, samples identical to standalone by S2) and on the C engine; cov/struct_cg_sample stays xfail until F4.9 (M4b). One `.cdb` from a seed sweep mixing simulation traces and standalone runs (test_pssunit_cov_ucis `test_sim_and_standalone_runs_merge_in_one_cdb`). WB DMA slice: covergroup `cfg_cg` over the channel configuration on fake, PSS mock, Python model and the UVM bench (tlm/wb/rtl), merged by examples/fw_wb_dma_uvm/cov_merge.py into 36 samples. Docs: be-bc docs/spec/coverage.md (new; sample point, `COV_SAMPLE`, `COVG` document, binning), zbc-format.md `COVG`, pssc docs/coverage.rst "Functional coverage". Fix: be-bc pssvm_dpi_shim `Engine.trace` line-buffered (Verilator `$finish` lost the trace tail). Evidence: bc + bc_sim + native_session + release_zbc + devenv_cov + cov_ucis + covergroup_native 1932 pass, 1 skip, 16 xfail; doc examples 36; sim_tb + pssvm_shim 24; be-bc 521; bench `dfm run tests` 14/14, uvm.tests-vm 20/20.
- 2026-11-21: F4.3 done: inline action covergroups reach the IR whole: each coverpoint's bins (`BinDef`: values and `ExprRange`s with either bound open, `b[]`/`b[N]` arrays, `with (...)` filters in which the coverpoint name stands for the candidate value, `default`, `ignore_bins`/`illegal_bins`), coverpoint and cross `iff`, cross select bins (`CrossBinDef.select`), and source locations. Known gap: pssparser gives `[v..]` and `[v]` one shape, so an upper-open range bin reads as a single value. Options stay for F4.8. Evidence: tests/unit/integration/test_covergroup_native.py (+5, incl. the three pss-corpus cov cases), registry row Covergroup checks bins; pssc `-k "cov or sv"` 805 pass + 4 skip; ir-core 227 + 3 skip; be-py 22; bc compliance 870 + 32 xfail.
- 2026-11-21: F4.4 done: an action samples its inline covergroups once its values are final (after `post_solve`, else after its solve, before its body) with the new op `COV_SAMPLE` (0x4F); images carry a `COVG` section describing every covergroup's coverpoints, bins (values, ranges, arrays, `with`), crosses and select bins as JSON; a bin or expression bc cannot describe is a lowering error. The py VM records samples; binning is F4.5. The C engine refuses `COV_SAMPLE` before running (audited gap, M14). Gaps: enum-valued bins, `in`/ranges inside `with`/select. Evidence: tests/unit/integration/test_covergroup_native.py `test_covergroup_sampled_after_post_solve_on_bc` (corpus cov/action_cg_post_solve samples y = 3, 4, 13), be-bc tests/unit/lower/test_cov_doc.py (+4; suite 506), rt-eng tests/test_engine_cov.py (347 + 13 known test_events), pssc `-k "cov or sv"` 806 + 4 skip, release snapshot +4 cov images (no existing image changed), bc compliance + native session 970 + 32 xfail.
- 2026-11-21: F4.2 done: the corpus checker reads a coverage export (CF-cov): `expect.coverage` lists `{covergroup, samples | coverpoint+bin+hits | cross+bins+hits}` (hits exact or `[lo, hi]`, summed over instances); adapters write `coverage.json` (`pss-corpus/coverage/1.0`). New corpus cases cov/action_cg_post_solve (y set in post_solve pins the sampling point), cov/bins_forms, cov/cross, cov/struct_cg_sample (struct on randomize; M4b). bc runs the first three's traces correctly but writes no export yet; all four are listed in tests/compliance/expected/bc.toml and bc-sim.toml until F4.3-F4.5 / F4.9 (M4 gate: lists empty again). Explicit `sample()`, `iff`, options and illegal bins are left for F4.8/F4.9. Evidence: checker self-tests 468 pass + 1 known ratio fail (95/127 synthesizable); bc + bc-sim + native session 1841 pass + 1 skip + 64 xfail.
- 2026-11-21: F4.1 done: ir-core `coverage.CovergroupDef` is pure data (coverpoint `target`/`iff` and bin values are IR expressions; `BinKind` bins/ignore/illegal; array bins; `CrossDef.coverpoints` names; `CrossBinDef.select`; `CovergroupParam`; `instance_name` set for an inline covergroup, `parent` = enclosing type). `PssCoverGroup`/`PssCoverPoint`/`PssCoverCross` are removed; ast2ir builds `CovergroupDef`. The callable records of the Python-native covergroup runtime moved to zuspec-be-py `coverage/defs.py`. The SV target now samples a labeled coverpoint's field (`cp_x: coverpoint x`, was `coverpoint cp_x`). Evidence: ir-core tests 227 pass + 3 skip (tests/test_coverage_ir.py checks no field holds a callable); pssc `-k "cov or sv"` 800 pass + 4 skip; zuspec-dataclasses tests/coverage 31 + 5 skip; be-py 22.
- 2026-11-21: **M3 reached** (gate M3c): the F3 randomization tests from pss-corpus PLAN.md §11.2 are written and pass on bc, in simulation (S1) and in the S2 diff: constraint/soft_priority_decl, soft_priority_with, soft_priority_extension, soft_priority_activity, forall_actions, super_field, dist_weights, dist_ranges; proc/randomize_with, randomize_unsat. CF-err added to the corpus checker (an expected run-time/solve error must name its source line; bc and bc-sim write it). dist_weights/dist_ranges check value legality now; their weight proportions wait on the checker's distribution stage (CF-dist). unique_array waits for M6 (arrays refused on bc). Evidence: test_compliance_bc + test_compliance_bc_sim + test_native_session 1841 pass + 1 skip; tests/compliance/expected/bc.toml and bc-sim.toml empty; S2 = bc_sim trace_diff (sim trace and every event == standalone C run) all pass, so solved values are identical in and out of simulation. F3 docs exist: be-bc docs/spec/solve.md, docs/randomization.rst.
- 2026-11-21: F3.10 done, **M3b reached**: the C engine raises the Python VM's `solve` events, and soft/dist in a `with` or activity constraint now solve the same on C (dv-solve `add_constraint` keeps an added problem's softs, ranked with the rest, and constant-weight dists; a dist with expressions is refused with -7 `DVS_COMPILE_ADD_UNSUPPORTED`; checkpoint/restore drop both; dv-solve tests/unit/test_add_soft_dist.py). Evidence: test_bc_solve_trace.py 14 pass (C == Python incl. two ranked softs and two `with` dists); integration 848 + 4 skip + 4 xfail; rt-eng 346 + 13 known; native session 100 + 1 skip; dv-solve unit 1170 pass + 4 environmental baselines (Verilator guide x2, cadical header x2), ctest 48/48. M3 gate open: the F3 tests in pss-corpus PLAN.md §11.2 are not written yet (M3c).
- 2026-11-21: F3.9a+b done (opt-in): `seed_mode="keyed"` forks each traversal's seed from its parent's origin and a key from the child's name and position, so adding an unrelated action leaves existing values unchanged. Python VM (be-bc `RunOpts.seed_mode`) and C engine (`pssvm_load` option `seed_mode=keyed`; pssc `native.run_test(seed_mode=)`) give identical keyed values; images carry an optional SEEDKEY section (kind 30). Evidence: `tests/unit/integration/test_bc_seed_stability.py` 23 pass (C keyed == Python keyed, 9 cases); integration 834 + 4 skip + 4 xfail; rt-eng 346 + 13 known test_events; native session 100 + 1 skip; be-bc 500. Open: default stays `stream` (F3.9c, owner); the simulation (DPI) lane has no seed_mode yet.
- 2026-11-21: F3.9c+d done (owner ok): keyed seeds are the default on both engines (be-bc `RunOpts.seed_mode`, pssc `native.run_test`; C `pssvm_load` keys when the image has SEEDKEY, `seed_mode=stream` for the old positional seeds; raw `zbc_host_t.seed_keyed` became `seed_stream`, 0 = keyed). Simulation: `+pss_seed_mode=stream` on the DPI lane; sim values == standalone under the default (test_sim_tb). Cost: no measurable difference stream vs keyed on either engine up to 400 distinct action types per frame, 200k traversals (C frame key lookup is a linear scan per distinct child type; revisit if a frame ever has thousands). No golden changed. Evidence: integration 836 + 4 skip + 4 xfail; unit (non-integration) 3455 + 2 known baselines; rt-eng 346 + 13 known; be-bc 500; op_model py/c 21 each; WB DMA native 14/14.
- 2026-11-21: F3.8 done: an unsatisfiable solve names the conflicting constraints by file and line ("; conflicting constraints: a.pss:5, a.pss:9"), for an action's own constraints, `randomize ... with`, traversal `with` items and constraints across actions, on the Python VM and the C engine. The core is a deletion filter over the problem's source (be-bc `interp/unsat_core.py`); the C engine's error JSON names the failing solve (`"solve"`, or `"act"`/`"cone"`/`"enabled"`) and its `"pins"`, and pssc `testing/native.py` `explain_unsat` maps that back to the source.
- 2026-11-21: F3.7c done: the C engine runs procedural `randomize` with the Python VM's values (`SOLVE_PIN`/`SOLVE_GET` in zuspec-rt-eng; a procedural problem is flagged `ZBC_SOLVE_PROCEDURAL` in the image and its pairs list the kept variables). F3.7 is complete.
- 2026-11-21: F3.7b2 done: an action's type constraints may read its non-rand fields (for example a limit set in `pre_solve`); each is pinned from the action object (`zbc_solve.n_input`), on the Python VM and the C engine.
- 2026-11-21: F3.7b done: a `with` block may read locals, loop indexes, function parameters, action and component fields (each read value is pinned into the solve with `SOLVE_PIN`, 0x4D); `randomize s` keeps a struct's non-rand fields and its type constraints read them. Open: an action's own type constraints reading its non-rand fields (F3.7b2).
- 2026-11-21: F3.7a done: `randomize x with {...}` of locals, struct locals, action fields and locals in functions runs on the Python VM (new `SOLVE_GET` opcode); op-model targets refuse it as "`randomize` is not lowered to <language>".
- 2026-11-21: F3.6 done: `unique` takes path operands and works in `with` and activity constraints (F3.6a); `forall (it: A)` / `forall (it: A in h)` over action and struct handles expands per handle in ast2ir (F3.6b). Arrays stay refused, located, until M6.
- 2026-11-20: F3.2a done: top-level `soft` solves on bc with a rank (ir-core `ConstraintSoft.rank`; zuspec-solver maps rank to dv-solve priority -- the old mapping let the EARLIER soft win). Rule as for `default` (13.1.11 d): later > earlier, derived/extension > base, action > its struct; a hard constraint always wins; `soft` under `if` still refused by line. Fixed on the way: an unnamed constraint block in a derived type was auto-named `_c_0` like its base's and so overrode it (ast2ir now names it `_c_<type>_<n>`). Checks: test_bc_soft_priority.py 9 (calibrated); integration 737; ir-core 226; be-bc 500; zuspec-solver 64; compliance bc 642, bc.toml empty; rest of unit 3444 + 2 known baselines.
- 2026-11-20: F3.2b done: `soft e` in a `with` or activity constraint is carried as an expression (ast2ir), becomes `ConstraintSoft` (ir-core), and ranks with > activity > type at the same node (action_tree); the SV target emits `soft e`. zuspec-solver: dv-solve priority is absolute from the rank (cone solves are compiled apart). be-bc: dv-solve `add_constraint` keeps only an added blob's HARD constraints, so a cone solve with a soft or dist in force is now one whole-problem blob (`ActivationTable.blob`); an image-loaded cone still composes per constraint (gap until dv-solve adds softs/dists in `add_constraint`). Checks: test_bc_with_soft.py 6 (calibrated: 4 fail with ranks reversed); integration 743; ir-core 226; be-bc 500; zuspec-solver 64; compliance bc 642, bc.toml empty; SV unit 451+1.
- 2026-11-20: F3.3 done: `dist` solves on bc from a type's constraint block, a `with` and an activity constraint (ast2ir carries a with-dist as a `dist(...)` call; ir-core `ConstraintDist`; SV emits `x dist {...}`). F3.5 dropped: PSS has no `randc`. **M3a reached.**
- 2026-11-20: F2.10d done, **M2c reached**: tutorial `docs/first-scenario-in-simulation.md` ("Your first scenario in simulation") takes `wb_dma_c::par_xfer_a` through the register fake, the PSS mock, the Python model, the UVM bench (tlm, wb, rtl), `trace_cmp.py` and a bench error's attribution; its PSS/Python blocks are quoted verbatim from the example and checked by `test_doc_examples`, which also runs the fake+mock and model columns (`test_the_tutorial_scenario_passes`). Gate: S1 643 pass; `uvm.tests-vm` 20/20 and `uvm.tests-native` 14/14; `trace_cmp.py tlm wb rtl` six columns the same; doc examples 36 pass.
- 2026-11-20: F2.9 + F2.10 done: the two-channel parallel copy `wb_dma_c::par_xfer_a` runs on the register fake, a PSS mock, a Python DMA model (`WbDmaModel`) and the UVM bench (tlm, wb, rtl); `trace_cmp.py tlm wb rtl` finds the same per-channel register accesses in all six columns (fake 19, mock 21, model 19, tlm/wb/rtl 23 accesses; extra accesses are status polls). Checks: fake+mock and model columns 10 seeds each pass; S1/S2 `test_compliance_bc_sim.py` 643 pass. M2c gate still open: a bench error in the WB DMA run must name its action (UVM catcher in the real bench), and the tutorial page "Your first scenario in simulation".
- 2026-11-20: F2.10c: a `uvm_error` in the WB DMA bench names its action. `wb_dma_par_xfer_err_test` installs `pssvm_uvm_pkg::pssvm_report_catcher` (now compiled into the bench by `pssvm_gen.py`), raises one error on channel 1's CSR write tagged `pss#<stim_id>`, and pyvm's shim logs `PSSVM: uvm error PARXFER_ERR: action wb_dma_ch_c::transfer_single_a pss#par_xfer_a#0.#2#0 (tag,temporal)` on tlm, wb and rtl. `uvm.tests-vm` 20/20, `uvm.tests-native` 14/14. Gate still open: the tutorial page.
- 2026-11-20: F1.21 done, **M1e reached**: images load at run time, so one bench build serves every test. The S1 adapter stamps its build (`obj/bench.key`, sha256 of Verilator, arguments, SV sources; the engine library path is already keyed by its C sources) and reuses it while the stamp holds; `test_one_build_serves_every_test` runs two different images through one simv, then asserts a second `build` returns in < 1 s with simv's mtime unchanged. Gate: S1 643 pass (642 cases + the reuse test, ~19 s); pssc sim_tb + doc refs + layering 751; be-bc test_sim_tb 2. Docs: `docs/simulation.rst` generic bench paragraph.
- 2026-11-20: F2.1 done: action entries by short or qualified name on the C and Python hosts in the bench; images read from a `.zbc` name their solver variables (`$<id>`) so pyvm solves them; `sv-pssvm-path --lib` links dv-solve. Checks: pssc sim_tb + pssvm_shim 19; S1 + native session + release snapshot 744 + 1 skip; be-bc 496; rt-eng 346 + 13 known test_events fails.
- 2026-11-20: F2.2 done: `+pss_seed=<n>` seeds the C and Python engines in simulation and is recorded in the trace header on both; the same seed picks the same values in the bench and in be-bc `run.run`; `run.resolve_entry` takes qualified action names. Checks: pssc sim_tb + pssvm_shim 19; S1 + native session + release snapshot 744 + 1 skip; be-bc 496; rt-eng 346 + 13 known test_events fails; doc references 738.
- 2026-11-20: F2.3 done (b2): `pssc sv-entries IMAGE [-o F] [--package N]` writes an SV package with a task per action entry (typed inputs from the export's parameters, signed sign-extended; be-bc `sv_entries.py`); a tb top calls `pss_top_X(ctxt, mode, ok)` on the C engine and pyvm (test_sim_tb `_check_entries`). Docs: cli.md, cli-reference.rst, simulation.rst. Checks: sim_tb + export args + cli 45; doc tests 895 + 4 skip; be-bc 498.
- 2026-11-20: F2.4a done: coverage from a simulation is rebuilt from its traces (both engines record each statement's scope/path): be-bc `cov.coverage.from_traces`, `pssc cov from-trace TRACE|DIR [--image x.zbc] -o sim.cdb` (a test per trace); `pssc cov merge` sums it with a standalone run's. Checks: sim_tb (both engines) + cov + doc + cli 921 + 4 skip; be-bc 499; unit 4136 + 13 skip + 4 xfail + baseline ir_walk. F2.4b (register coverage from traces) open.
- 2026-11-20: F2.4b done (F2.4 ticked): `from_traces` with a model counts each traced `access` with a `reg_id` as that register's read/write + field bins (RC/W1C `cleared` stays 0: not in a trace). Checks: sim_tb `_check_reg_cov` (both engines, `t_regc` on a reg_group_c at 0x300); be-bc cov `test_from_traces_registers`.
- 2026-11-20: F2.5 done, **M2a reached**: `run_start`/`run_end` run once per simulation run (shared tree across action calls; reserved entry `$run_end`, called by `pssvm_tb`; no-op on the C engine). Checks: test_sim_tb 3; be-bc 500; rt-eng 346 + 13 known; unit 4137 + 1 baseline; S1 643. Docs: simulation.rst, be-bc spec host-abi/components.
- 2026-11-20: F2.7 + F2.8 done, **M2b reached**: bench reports (`pssvm_report`, `pssvm_bench_fail`, UVM catcher) reach the Python engine as `bench` events and fail the test; each access/import request carries `stim_id` (SV `pssvm_req.stim_id`, `pssvm_platform_if.stim_id`); a report is blamed on the run it names (`keys.stim` or a `pss#<id>` message token) before the newest in flight (`suspects` with evidence tag/temporal). Gate: Verilator `test_sim_bench_fail_names_the_action` and `..._names_the_tagged_action` (parallel actions); shim + stim_ids + sim_tb 38 pass; be-bc 500; unit 4147 pass (2 known baselines). C engine: no ids (M14); catcher lint-only.
- 2026-11-20: F2.6 done: stimulus ids on the Python engine (`Frame.stim`), in `INVOKE` detail and the new debug event `action` (start/end by stim, `EV_ACTION` = bit 12, in `EV_ALL`); `VM.in_flight()`. C engine has none yet (doc). Checks: test_bc_stim_ids 6; be-bc 500; unit 4143 + baseline test_ir_walk + 1 unrelated (new untracked docs/design/pss-mock-executor.md lacks the archive banner).
- 2026-11-20: F2.3b1 done: the C engine takes exported-action arguments (pinned in the solve, standalone and from the simulator). Bench tb `+pssvm_args` lint fix (longint cast); sim-channel tests skip the sim's message() lines before the JSON. Checks: sim_tb + shim + S1 + native session + release + export args + doc refs 1510 + 1 skip; be-bc 496; rt-eng 346 + 13 known; unit 4134 + 13 skip + 4 xfail + baseline ir_walk (+ sim_channel 22, dbg_daemon 4). F2.3b2 (generated SV entry tasks) open.
- 2026-11-20: F2.3a done: exported actions with parameters are image entries with typed `params`; arguments pin those fields in the solve on the Python engine (be-bc `run.run` `RunOpts.args`, shim `call_start`, bench `+pssvm_args=`), also for an image reloaded from bytes; the C engine refuses action arguments with an error. F2.3b (C engine pinning, generated SV entry signatures) open. Checks: pssc sim_tb + pssvm_shim 19; S1 + native session + release 744 + 1 skip; test_export_action_args 6; doc refs; be-bc 496; rt-eng 346 + 13 known.
- 2026-11-20: F1.20 done: the bench writes a binary trace when `+pssvm_opts` has `trace=<file>` (rt-eng `pssvm_dpi.c` `trace_to`: file sink, `trace_mask=`, header `image`). Lane S1 records `sim.pstrace` per run; `pssc_bc_sim.trace_diff` reruns the image standalone on the same C engine library (seed, verbosity, imports answered 0, as the bench) and requires `trace.steps.diff` None and every record equal (time stamps aside). Standalone is the C engine, not pyvm: pyvm's traces carry events the C engine does not raise. The corpus has no register accesses, so the step diff is empty and the record compare (messages, calls) is the real check; it is sensitive (602 runs differ under another seed). Gate: S1 642 pass (~19 s); sim_tb + pssvm_shim + native session + zuspec-bc CLI + layering 136 pass, 1 skip; be-bc test_sim_tb 2; rt-eng 346 (13 known `test_events`).
- 2026-11-20: F1.19 done: lane S1 (`tests/compliance/adapters/pssc_bc_sim.py`, `test_compliance_bc_sim.py`, `expected/bc-sim.toml` empty) runs every corpus case in be-bc's generic bench in Verilator on the C engine over DPI-C, one build for the run. Action roots run through `+pssvm_entry[=name]` (`+pssvm_opts=seed=..,verbosity=..`); rt-eng `pssvm_call_start` now gives an action entry a zeroed object of its own (activation size, else the ENTRY obj layout; freed by `pssvm_call_end`), which the randomizing cases needed; `message()` text is queued in `pssvm_dpi.c` and drained by `pssvm_ctxt` to `PSSVM-OUT: msg` lines. Docs: `docs/simulation.rst` "The generic bench". Gate: S1 642 pass (~19 s); bc compliance + zuspec-bc CLI + sim_tb + pssvm_shim + layering + native session 778 pass, 1 skip; be-bc test_sim_tb 2; rt-eng 346 pass (13 known `test_events` failures).
- 2026-11-20: MILESTONE M1d REACHED. F1.14: ir-core `pss_lower` lists every exec kind as lowered or refused (`LOWERED_EXEC_KINDS`/`REFUSED_EXEC_KINDS`, `_check_exec_kinds`); an unlisted or unrunnable kind is a located refusal. F1.15: component `exec run_start`/`run_end` lower to the tree's `$run_start`/`$run_end` coroutines, run top-down before and bottom-up after a root action on the Python engine (COMP flag `ZBC_COMP_F_RUN_HOOKS`); the C engine refuses such an image (`ZBC_ERR_COMP_INIT`) rather than skip them. F1.16: target-template exec blocks, `header` and `declaration` are refused with their line (ast2ir). F1.17: be-bc spec pages match the code: `activation.md` documents the `ACT` section's records and what the C engine refuses; `host-abi.md` lists the request's `has_ret`/`bound`, the calls it lacked (`pssvm_meta`, `pssvm_bind`, `pssvm_set_events`, `pssvm_set_host`, `pssvm_call_status`, `pssvm_image`, `pssvm_stub_*`) and drops the unimplemented `PSSVM_R_AT_CALL`; `zbc-format.md` gives the COMP flag bits and the run hooks; `components.md` documents `RUN_HOOKS`. Gate: `tests/unit/integration/test_bc_exec_kinds.py` + `test_release_zbc.py` + `test_layering.py` 37 pass; be-bc 494; `test_doc_references.py` 735; rt-eng `test_engine_safety.py` 14.
- 2026-11-20: MILESTONE M1b REACHED. F1.9 done: the C engine refuses, before anything runs, an image with an opcode it has no case for (`zbc_engine.c` `op_known` in `zbc_image_check`: `UNSUPPORTED_OP`, `halted_op` = the opcode; PAR included, which neither engine runs), and skips section kinds it does not know (rt-eng `tests/test_engine_safety.py`: unknown opcode 0xEE refused before an IMPORT reaches the host; an extra section kind 0x7F00 still runs). Gate: rt-eng 345 pass (13 known `test_events` failures); pssc native session + integration 797 pass, 5 skip, 4 xfail.
- 2026-11-20: F1.10 done: the platform base (sparse memory), `reg_names`, the register fake and the field-kind reader (`reg_semantics`) live in be-bc `zuspec.be.bc.platform` (`base`, `fake`, `reg_semantics`); pssc's `testing/fake.py` and `testing/reg_semantics.py` are re-exports, and `vm.Platform` / `hooks.reg_names` import the be-bc ones. be-bc `tests/unit/platform/test_fake.py` (7) drives the fake without pssc. Gate: be-bc 475 pass; pssc unit 4099 pass, 13 skip, 4 xfail + the 1 baseline `test_ir_walk` failure; daemon + doc refs 741.
- 2026-11-20: F1.11 done: the coverage collector (`Coverage`, `point_id`, the bin helpers) and the UCIS writer live in be-bc `zuspec.be.bc.cov` (`coverage`, `ucis`; covsight is the optional extra `cov`, imported only by `ucis`). pssc's `testing/coverage.py` keeps the front-end parts (`boundary`, `envelope_ops`, `_point_spec`) and re-exports the rest; `testing/cov_ucis.py` is a re-export. The writer code moved verbatim, so the `.cdb` files are unchanged. be-bc `tests/unit/cov/test_coverage.py` (5) uses hand-written reports and checks no pssc import. Gate: targeted pssc coverage tests 195 pass, 1 skip; be-bc 480; pssc unit 4099 pass, 13 skip, 4 xfail + the baseline `test_ir_walk` failure; daemon + doc refs 741.
- 2026-11-20: F1.12 done: the trace writer (`TraceWriter`, `session_sink`, `trace_path`, `decode_access`), the replay steps (`steps`, `same_step`, `load_trace`, `trace_for`, `recorded_seed`), `ReplayPlatform` and the sanitizers live in be-bc `zuspec.be.bc.trace` (`writer`, `steps`, `replay`, `sanitizers`). New `trace.diff(a, b)`: the first step (bus access or user import, read data included; no time, so timing-independent) where two traces differ, or None. Which imports are the test's own is a `user_import` predicate the caller passes; pssc's `testing/replay.py` passes its pssunit_pkg rule and keeps `ReplayPlatform` as a thin subclass. pssc keeps `TRACE_DIR` and `sanitizers.allows` (annotations); `bc_session.decode_access` forwards lazily. be-bc `tests/unit/trace/test_trace_replay.py` (7): writer, user-import filter, diff of equal and known-different pairs, replay, latches, no pssc import. Gate: targeted pssc trace/replay/sanitizer tests 205 + 119 pass; be-bc 487; pssc unit 4099 pass, 13 skip, 4 xfail + the baseline `test_ir_walk` failure; daemon + doc refs 741.
- 2026-11-20: F1.13a done: the SV runtime (`pssvm_pkg.sv`, `pssvm_hif_pkg.sv`, `pssvm_hif_api_pkg.sv`) is be-bc package data in `zuspec/be/bc/share/sv`, found by `zuspec.be.bc.share.sv_dir()`; `pssc sv-pssvm-path` (and `--file`) print that directory, and pssc no longer ships `share/sv/pssvm`. The Python host (`pssvm_dpi_shim.py`) is still pssc's (F1.13b). Gate: sim/shim/doc tests 787 pass; be-bc 488; pssc unit 4096 pass (the doc-reference check had one case per file under `src/`; three SV files left), 13 skip, 4 xfail + the baseline `test_ir_walk` failure; daemon 4.
- 2026-11-20: F1.13b1 done: the simulation's Python host is be-bc's `zuspec/be/bc/share/py/pssvm_dpi_shim.py` (`Engine` over the host ABI, imports no pssc; `make_api(engine_cls)` builds the pyhdl-if `PssvmEngine`; `zuspec.be.bc.share.py_dir()`). pssc's shim is a subclass (`pssc build --image` images, `testing.vm.Session`, pssunit_pkg imports and checks, daemon `serve`/reload); traces use be-bc `trace.writer`. Still open (F1.13b2): a be-bc session so the generic `Engine` loads and runs a `.zbc` alone. Gate: sim/shim tests 98 pass; be-bc 492 (+4 `test_sim_host.py`); pssc unit 4096 pass + baseline; daemon 4; bench `dfm run tests` 14/14.
- 2026-11-20: F1.13b2 done; **M1c reached**. be-bc `zuspec.be.bc.session` holds the generic `Session` (construct, instance, entry, call, reload, bind) and `Instance`; pssc `testing.bc_session.Session` subclasses it (native engine, ledger checks via `_setup_vm`, `run_test`). be-bc's `Engine` loads any `.zbc` (`run.load`; its function ENTRY records are the tests) onto that session with be-bc's base platform or register fake (`platform` "fake"), and traces through a small events sink. Gate: be-bc 494 (+2 `test_sim_host.py`: a `.zbc` runs an access and a function with pssc never imported; a trace); sim/shim tests 98; pssc unit 4096 + baseline `test_ir_walk`; daemon 4; integration 697 pass, 4 skip, 4 xfail; bench `dfm run tests` 14/14, 0 image build errors.
- 2026-11-20: F1.8 done: `pssc build` images carry checks and hooks as the `pssc.registers` META JSON only (`build_cmd._checks_hooks` rebuilds `CheckTable`/`Hook` in `read`); the `pssc.pyvm` pickle no longer carries checks, hooks, or what the image's sections hold (`obj_layouts`, `components`, `registers`, `import_names`, `api_hash`, `generation`: `_SERIALIZED`); `pssc.registers` drops `registers` (REGMAP has it). Still pickled: solve problems, selects, messages, strings, activations, imports' signatures, `allows`, per-coroutine debug fields. Gate: pssunit + integration + release + reg access + image + hooks + pssvm shim + doc refs 1567 pass.
- 2026-11-20: F1.7b done: `REGMAP` section (kind 29, one `zbc_regmap` {doc: JSON `{reg-id: register}`}, codegen/debug profiles, written only when `ZbcModel.registers` is set; pssc sets it for debug images, so release images and the release snapshot are unchanged); `ZbcModel.registers` is now a model field read back by `_parse_regmap`, so a debug image read from bytes gives the fake, coverage and debugger the same register map. Gate: be-bc 468 (`tests/unit/format/test_regmap_section.py` 4); pssc `test_bc_reg_access.py` round trip; integration + release + native session + bc path + fake + DAP + doc refs 1583 pass.
- 2026-11-20: F1.7a done: `LAYOUT` section (kind 28, one `zbc_layout` {root, slots JSON `[[name, descriptor], ...]`, insts JSON `[[path, type], ...]`}, codegen/debug profiles); lowering fills `CompTable.slot_types` (driver `_comp_table`); `_parse_comp` names slots and instances from it (was `$c<slot>`). F1.7 split: F1.7b = `REGMAP`. Gate: be-bc 462 (`tests/unit/format/test_layout_section.py` 4); release snapshot rewritten; pssc integration + release + native session + bc path + run CLIs 824 pass; unit 4101 + baseline.
- 2026-11-20: F1.6 done: `zbc_entry` gains `qname` (an action's qualified type) and `obj` (JSON action-object layout `[[name, descriptor], ...]` in slot order, `"rand": true` on rand fields) in two reserved words (still 32 bytes); `EntryPoint.qname`/`obj`; lowering fills them; a model read from an image rebuilds `obj_layouts` from them. `zbc_format.h` regenerated; be-bc `docs/spec/zbc-format.md`; release snapshot rewritten (111 images with action fields change only in ENTRY + strings). Gate: be-bc 456 (`tests/unit/format/test_entry_section.py` 6, `test_regen.py`); pssc integration + release + native session + bc path + run CLIs pass; doc refs 737.
- 2026-11-20: F1.2a done: `zuspec.be.bc.run` (`run`, `load`, `resolve_entry`, `Platform`/`SimplePlatform`, `RunOpts`, `RunResult` + `cobj`/`verdict`/`error`); a `VMError` is a verdict (`ok`/`solve_fail`/`runtime_error`/`unfinished`), `check()` raises it; `oracle.run_model` = `run(...).check()`. Spec: be-bc `docs/spec/run-api.md`. Gate: be-bc 443 pass (9 new); pssc integration + layering 708 pass, 4 skip, 4 xfail. F1.2 split: F1.2b = events, time, observe, trace/coverage.
- 2026-11-20: F1.3 done: be-bc `run_on(vm, entry, seed, opts)` (a host-built VM) and `RunOpts.host_abi`/`on_root`; pssc `bc_session.run` and `Session.run_entry` run through `run_on` over the host ABI (their copied setup/teardown/unfinished glue and `_call_root` deleted; pssc keeps the ledger and `test.start`/`test.end`), the bc compliance adapter and `scripts/bench_bc.py` through `run`. The compliance adapter still reports every image failure (solve failures too) as `runtime_error`, as before. Gate: be-bc 444; pssc integration + layering + bc path 735 pass, 5 skip, 4 xfail; compliance bc 644; unit 4086 pass, 13 skip, 4 xfail + baseline test_ir_walk; op_model py 21.
- 2026-11-20: M1a reached. F1.2b done: a `Platform` may have `wait_time(host, delay)`, `wait_event(host)`, `on_notify`, `irq_entry` (any of them runs each entry over `HostCall`; `run_sync` takes `wait_time`/`wait_event`) and `observe(event)` (a tee of the debug events in its `watch`, default `EV_PLATFORM`); `RunResult.debug_events` and, with `RunOpts.coverage`, `RunResult.coverage` (statement and branch-arm hits by pssc's point IDs); `run_on(..., platform)`. Spec: be-bc `docs/spec/run-api.md`. Gate: be-bc 454 (`test_run.py` 15, `test_cli.py` 5); pssc integration + layering + bc path + `pssc run` + `zuspec-bc run` 739 pass, 5 skip, 4 xfail; unit 4097 pass, 13 skip, 4 xfail + baseline test_ir_walk.
- 2026-11-20: F1.5 done: `zuspec-bc run IMAGE [--entry E] [--seed N] [--arg V]... [--verbosity V] [--platform py:<module>[:<attr>]]` (be-bc `zuspec/be/bc/cli.py`, `python -m zuspec.be.bc`, `[project.scripts] zuspec-bc`); prints the image's output and `PASS|FAIL <entry> seed=N`; exit 0/1/2/3. Spec: be-bc `docs/spec/run-api.md` "Command line". Gate: `tests/compliance/test_zuspec_bc_cli.py` (5 corpus images run under `python -I`, pssc absent, logs equal the adapter's) + layering 17 pass; be-bc 449 (`tests/unit/test_cli.py` 5).
- 2026-11-20: F1.4 done: `pssc run SOURCES --root C::A [--seed N] [--platform fake|py:...|replay:...] [--no-debug]` (`pssc/testing/run_cmd.py`): `pssc test`'s image and `vm.Session` run (be-bc `run_on`), its platforms; prints the action's output and `PASS|FAIL C::A seed=N`; exit 0/1/2/3. `docs/cli.md` section, `docs/cli-reference.rst` regenerated, `tests/unit/test_cli_run.py` (8). Gate: unit 4096 pass, 13 skip, 4 xfail + baseline test_ir_walk.
- 2026-11-20: F1.1 done: `tests/unit/test_layering.py` (pssc; scans every `packages/zuspec-*/src`) and be-bc `tests/unit/test_layering.py` find no `pssc` import (AST: import, from-import, `import_module`/`__import__`); AGENTS.md states the rule.
- 2026-11-20: M0c reached. F0.1 done: the owner ruled on every open decision; each is recorded as "Ruled 2026-11-20" beside its question (roadmap S1, S3–S10; checking C1–C5; attribution §9; debugger D1–D9; gap report `randc`, `dist` on a rand variable; F6.13 import class: located refusal). Priorities set (§4 "Owner's priorities"): the bc interpreter in simulation first, PSS stimulus features before checking; the SV and standalone-C outputs wait.
- 2026-11-20: M0b reached. F0.3 done: WB DMA bench under Verilator, pyvm costs ~0.18 s start-up per simulation and 120–135 µs of VM time per bus request (≈0.26 ms wall over the generated model); the bench makes no solves or observations under pyvm, so per solve was measured standalone (120–280 µs of run; budget row `tests/perf/test_bc_scaling.py::test_time_per_solve`, 1 ms). Observation cost still open (C5). Numbers in `pss-checking-design.md` C5 and roadmap S10.
- 2026-11-20: F0.2 done: `dv-solve-gap-report.md` measured through `dv_solve` Python: soft priority (0 holds; ties keep the later one, as PSS), `dist` within 0.5% over 20 000 solves, `set_var_order`, `all_different`, `solve_n` (samples, not enumeration) work; `randc` does not cycle by itself (caller uses `exclude_value`). Solve ≈ 30 µs fresh, 2.4 µs reused.
- 2026-11-20: M0a reached. F0.5 done: `packages/pss-corpus/PLAN.md` §11 lists 7 checker features (CF-dist, CF-cov, CF-P2, CF-res, CF-mem, CF-mon, CF-err) and the executable-tier tests per phase F1–F11. Gate: `PYTHONPATH=./src python -m pytest tests/unit/test_lrm_sweep.py tests/unit/test_doc_references.py -q -p no:cacheprovider` 737 pass; sweep 16 of 45 run end to end.
- 2026-11-20: F0.4 done: `scripts/lrm_sweep.py` sweeps 24 corpus examples (lrm31, language-ref, pss31) and 21 construct probes (`scripts/lrm_probes/`); 16 of 45 run end to end; §1 "?" cells filled; `tests/unit/test_lrm_sweep.py` 4 pass.
- 2026-11-20: milestones M0a–M14 replace the long milestones M1–M6 of §4.
- 2026-11-20: plan written. Waiting on review of the decisions in F0.

---

## 1. What "all PSS features" means: the feature ledger

The ledger is the LRM's own syntax list (PSS 3.1 draft, Syntax 1–165) grouped
into feature areas. Each area has one row here; F0.4 expands it into a
generated, per-construct matrix (`docs/pss-feature-support.md`). The matrix is
what "done" is measured against.

State as of 2026-11-20, from `full-pss-on-bc-roadmap.md` §2.2 and the
construct inventory; the "?" cells were settled by the F0.4 sweep
(`scripts/lrm_sweep.py`, `docs/pss-feature-support.md`, 2026-11-20). A probe
that "runs" went through the whole pipeline without an error; nothing checks
its output yet.

| Area | LRM syntax | State on bc today | Phase |
|---|---|---|---|
| Lexical, literals (numeric, string, triple-quoted, aggregate, map, struct) | 1–7 | numeric and string done; aggregates partly; triple-quoted literals translate, `message()` with a non-literal format refused at lower | F6 |
| Integer, bool, enum | 8, 9, 11 | done (`in` domains on declarations run) | — |
| Floating point and float library | 10, 120–124 | refused by ast2ir ("floating point ... not supported") | F6 |
| Strings | 12, 24 | interned; `==`/`!=` only | F6 |
| chandle | 13 | fields and locals declare and run; no value passing checked | F6 |
| Structs | 14 | done (leaf slots); not across `CALL`/`IMPORT` | F6 |
| Collections: array, list, map, set | 15 | refused | F6 |
| Reference types | 16 | refused by ast2ir (`ref T` field) | F6 |
| typedef, cast | 17, 18 | done | — |
| Annotations, `code_doc` | 19, 20, 125, 126 | in IR; no execution meaning | n/a (verify no drop) |
| Expressions, `?:`, `in`, string slice | 21–24 | done except collections and slices | F6 |
| Components: declaration, instances, `comp` ref qualifier, `mutable`, pure | 25–27 | instances and `comp` choice done; `comp.<field>` writes and `mutable` fields run | F8 |
| Actions: atomic, compound, abstract, override | 28 | done; abstract runs; `override` (type and instance) refused by ast2ir | F8 |
| Flow objects: buffer, state | 29, 31, 32 | done (no `prev`/`uid`) | F9 (P4b) |
| Flow objects: stream | 30 | explicit partners (one `parallel`/`schedule`, or `bind`) run; inferred partners and multi-pool refused | F8, F9 |
| Resources: lock, share | 33, 34 | done (≤64 instances); attributes and claim arrays refused | F8 |
| Template types | 35–38 | specialized by ast2ir (no template-only sweep case yet: the pss31 example stops at a target-template exec) | F6 |
| Activity: traversal, sequence, parallel, atomic, repeat, if, match, replicate, symbol, bind | 39–42, 45–47, 50–54 | done | — |
| Activity: `schedule` | 43 | partial (refused when members interact) | F8 |
| Activity: join specs | 44 | ALL/NONE/FIRST; SELECT/BRANCH refused | F8 |
| Activity: `foreach`, `select` with feasibility | 48, 49 | `foreach` refused; `select` not filtered | F8 |
| Pools, static bind | 55, 56 | done | — |
| Constraints: expression, implication, conditional, `default` | 57–61, 65 | done | — |
| Constraints: `foreach`, `forall`, `unique` | 62–64 | `foreach` deferred; `unique` over scalars done; `unique` over one array and `forall` refused (array flattening) | F3, F6 |
| Constraints: `soft`, `dist` | 66, 67 | refused | F3 |
| Scheduling constraints | 68 | refused by ast2ir | F8 |
| Covergroups, coverpoints, bins, crosses | 69–73 | IR only | F4 |
| Cover statements and monitors | 74–84 | parsed; refused by ast2ir | F11 |
| Type extension, override, packages, import | 85–88 | extension done, except `extend` inside a component (refused); `override` refused | F8 |
| `compile if`/`has`/`assert` | 89–91 | done (front end) | — |
| Exec blocks, all kinds | 92, 98 | done except `run_start`/`run_end` (silently dropped) | F1 |
| Target-template exec and functions | 99 | absent | refuse with location (F1) |
| Functions: native, import, export, qualifiers | 93–96 | done; import ≤2 args at orchestration level | F6 |
| Import class | 97 | declaration accepted, unused (no call path) | F6 (refuse or support) |
| Procedural statements | 100–110, 112 | done | — |
| Procedural `randomize` | 111 | absent | F3 |
| Export action | 113 | in the op-model targets; not an SV-runtime entry | F2 |
| Messages, string formatting, file I/O, errors, `urandom` | 114–119 | messages done; file open/close/exists/write done (F6.11b–d; reads wait for run-time strings); `urandom`/`urandom_range` done on both engines (F6.11e) | F6 |
| Executors, executor groups, claims, query, `set_executor` | 127–132 | static `set_executor`; an `executor_claim_s` field declares and runs, with no claim semantics; groups unchecked | F5 |
| Channels | 133 | done (blocking ops spin) | F5 (host events) |
| Address spaces, regions, claims, handles | 134–153 | transparent and contiguous spaces; exclusive claims placed at solve time (first-fit), handles, `addr_value*`, `get_tag`; shared modes refused; C engine refuses claims (M14) | F7 |
| `packed_s`, `sizeof_s`, memory primitives | 145, 146, 154–159 | done on bc: `sizeof_s`, packed read/write little and big endian, nested, bool/enum fields; byte-exact on the simulated bus (S1) | F7 |
| Registers, register groups | 160–165 | done (op model, pssunit); the language-ref regs example stops at lower on `**` | F6 (`**`) |

Gaps the F0.4 sweep found outside the cells above (16 of 45 models run end
to end; the LRM column of the generated page names the section):

- An attribute expression in a constraint (`super.<field>`, `ex036`/`ex284`)
  fails at lower: "unsupported constraint expression ExprAttribute" (F3).
- `prev`/`uid` on a state flow object is not reachable (`ex170`) (F9).
- A package function called before its declaration fails at lower (`ex262`):
  "call to unknown function" (F6).
- `import function` declared inside a component is refused by ast2ir (`ex289`
  component-static); the reactive-control-flow example runs past 30 s (F5).
- `extend` of a component inside a package (`ex247`) is refused by ast2ir (F8).
- A stream reference in a sub-component action fails at lower (`flow_basic`) (F8).
- Covergroup instances in actions, cover statements and monitors are refused by
  ast2ir (F4, F11); target-template exec blocks are refused (F1); an
  annotation on an activity statement is "not translated" (`pss31/annotations`).

**Rule:** an area is finished when every construct in it is either
supported on bc with tests, or refused with a location and a reason in the
matrix. Silence is never an option (roadmap P4).

---

## 2. Integration focus: simulation from the start

Simulation is not a phase at the end. A feature is not finished until it runs
in simulation. Three standing lanes carry that rule.

**Lane S1: the corpus in simulation.**
- The corpus's executable tier is run with pyvm hosted in Verilator, through
  the SV runtime and a generic bench (`pssvm_tb`):
  - a memory model on a bus;
  - a register file;
  - an IRQ and event source;
  - an observation feed;
  - the corpus's L0-tap/L0-protocol output channel.
- New adapter: `tests/compliance/adapters/pssc_bc_sim.py`.
- New test: `tests/compliance/test_compliance_bc_sim.py`, marker `sim`, with a
  strict `expected/bc-sim.toml`.
- The verdict comes from the corpus checker, as for every other adapter.

**Lane S2: standalone/simulation differential.**
- For every S1 test, the run trace (`trace-schema.md`) recorded standalone and
  the one recorded in simulation must agree on everything that does not
  depend on timing:
  - each thread's events in order;
  - each executor's bus accesses in order;
  - solved values;
  - coverage samples.
- This turns "it runs in simulation" into a checked claim. It is the main
  integration invariant of the plan.
- The comparison tool (`zuspec.be.bc.trace.diff`) is built in F1 and used
  everywhere after.

**Lane S3: the WB DMA bench.**
- `examples/fw_wb_dma_uvm` grows scenario tests phase by phase.
- The same `test_a` runs on:
  - the register fake;
  - a PSS mock of the DMA;
  - a Python DMA model;
  - Verilator RTL.
- Per-executor bus traces must match across all four, and coverage is merged.
- This is where checking (F5/F10) and attribution are demonstrated.

Each phase gate below includes its S1/S2/S3 rows. A phase that adds a
construct adds the corpus tests for it, and those tests run in all three
lanes from day one. A test that can't yet run in simulation goes in
`expected/bc-sim.toml` with the defect that blocks it.

---

## 3. Cross-cutting rules for every work item

**Definition of done:**
1. **Implementation:** in the owning package (homes below). Zuspec packages
   never import pssc.
2. **Tests:**
   - unit tests in the owning package;
   - corpus tests for language-visible behaviour (authored in `pss-corpus`,
     judged by its checker);
   - S1 and S2 rows;
   - a calibration test for any semantic property: it must fail with the
     feature switched off (roadmap P7).
3. **Refusals:** anything not supported is refused with a location. A
   registry test covers the new node kinds.
4. **Docs:**
   - the be-bc spec page for engine semantics;
   - the pssc user doc for anything a user writes or runs;
   - the feature matrix row;
   - AGENTS.md for any new invariant a future change could break.
5. **C engine:** it refuses the new op or section before running anything,
   and a test shows it (until F14).
6. **Perf:** if the item touches the solve or step loop, the `tests/perf`
   budget is rerun and recorded.

**Homes:**

| Concern | Package |
|---|---|
| PSS syntax, linking, typing, ast2ir, pssunit, CLI front ends | pssc, pssparser |
| PSS lowering, elaboration, planner | zuspec-ir-core `xf/pss_lower`, `xf/plan` |
| Image format, lowering to bc, pyvm, run API, platforms, coverage service, trace, SV runtime | zuspec-be-bc |
| Solving | dv-solve (features), zuspec-solver (IR to dv-solve translation) |
| Coverage database | covsight |
| C engine, DPI host | zuspec-rt-eng |
| Language tests and the checker | pss-corpus |

**Docs that already exist and are checked:**
- `tests/unit/test_doc_references.py`: every new design note goes on its
  allow-list.
- `tests/unit/test_doc_examples.py`: user-guide code blocks are quoted from
  sources that run.

New user docs follow the same pattern.

**Test commands** (output to a log file, report pass/fail):
```
PYTHONPATH=src packages/python/bin/python -m pytest tests/unit > unit.log 2>&1
PYTHONPATH=src packages/python/bin/python -m pytest tests/compliance > corpus.log 2>&1
PYTHONPATH=src packages/python/bin/python -m pytest -m sim tests/compliance > sim.log 2>&1
```
The be-bc, ir-core and dv-solve suites run from their own packages.

---

## F0. Decisions, spikes and the feature ledger

**Goal:** settle what blocks design choices, and measure what we would
otherwise guess.

| ID | Item | Output | Done |
|---|---|---|---|
| F0.1 | Review decisions: roadmap S1, S3–S10; checking C1–C5; attribution §9; debugger D1–D9 | the decisions recorded in each design document | [x] |
| F0.2 | dv-solve capability spike: run each item of roadmap §4.10 through dv-solve directly (soft ranks matching PSS priority, dist over rand, `seq_pick`, `randc`, array sizes, contradiction cores, enumeration) | `docs/design/dv-solve-gap-report.md`: what exists, what to add (dv-solve work items with owners) | [x] |
| F0.3 | Simulation cost spike: pyvm under Verilator via pyhdl-if on the WB DMA bench; time per request, per solve and per observation (C5) | numbers in `pss-checking-design.md` §7 and roadmap S10; a `tests/perf` budget row | [x] |
| F0.4 | LRM example sweep: run every LRM example and Syntax-box construct through parse → ast2ir → lower → run; record the stage reached | `scripts/lrm_sweep.py`; `docs/pss-feature-support.md` generated from it; the "?" cells of §1 filled | [x] |
| F0.5 | Corpus authoring plan: the list of new corpus tests per phase (randomization statistics, coverage outcomes, L4 flow and resource, inference, monitors), with checker features each one needs | `packages/pss-corpus/PLAN.md` section | [x] |

**Gate:** F0.1 decisions recorded; F0.2 and F0.3 reports in the repo; the
feature matrix generated with no "?".

**Docs:** the three reports above; §1 of this file updated.

---

## F1. Foundations and the simulation lane

Roadmap R0, plus bringing up the simulation lane on what runs today
(exported functions). Moving code out of pssc changes no behaviour, and lands
as its own changes.

### F1a. Layering and the run API

| ID | Item | Test | Done |
|---|---|---|---|
| F1.1 | Layering test: no `zuspec.*` module imports `pssc` | be-bc and pssc tests scan imports | [x] |
| F1.2a | be-bc `run` API: `run(image, entry, platform, seed, opts) -> RunResult` (result, component object, verdict); `Platform` with memory and imports; setup/teardown/bindings/args; `oracle.run_model` delegates to it | be-bc `tests/unit/test_run.py` on hand-built images; pssc integration suite unchanged | [x] |
| F1.2b | `Platform` events, time and observation (`notify`, `wait_time`, observe tee) driven through `HostCall`; trace and coverage in `RunResult` | unit tests on hand-built images; the pssc suite result is unchanged | [x] |
| F1.3 | Port `pssc test`, the compliance adapter and `scripts/bench_bc.py` onto it; delete the copied run glue | full pssc suite, corpus, perf: unchanged | [x] |
| F1.4 | `pssc run --root C::A --seed N [--platform ...]` front end | CLI tests; `docs/cli.md` | [x] |
| F1.5 | `zuspec-bc run image.zbc --entry ... --platform ...` | runs a compliance image with pssc absent from `sys.path` | [x] |

### F1b. The self-describing image (shared with debugger P1)

| ID | Item | Test | Done |
|---|---|---|---|
| F1.6 | `ENTRY` extended (kind, qualified name, parameters, action object layout) | format round trip; the C header generated from `spec.py` | [x] |
| F1.7a | `LAYOUT` section (component slot names and types, instance paths and types) | round trip; a model read from an image names component fields | [x] |
| F1.7b | `REGMAP` section | round trip; the fake and the debugger read it instead of the IR | [x] |
| F1.8 | `META:<ns>`; pssc's checks and hooks move into `META:pssc` | pssunit suite unchanged | [x] |
| F1.9 | rt-eng ignores unknown sections and refuses unknown ops up front | rt-eng test | [x] |

### F1c. Moving execution code out of pssc

| ID | Item | Test | Done |
|---|---|---|---|
| F1.10 | Register fake and field semantics → be-bc `platform` | the fake's tests move with it | [x] |
| F1.11 | Coverage service, sinks, UCIS writer → be-bc `cov` | `.cdb` byte-identical before and after on the existing tests | [x] |
| F1.12 | Trace writer, replay, sanitizers → be-bc `trace`; `trace.diff` (lane S2's comparator, timing-independent projection) | diff tests, including a known-different pair | [[x] |
| F1.13 | SV runtime (`pssvm_pkg`) and the Python host → be-bc `share/sv` (S4); the host rewritten on the run API, with no `pssc.testing` import; pssc's `sv-pssvm-path` points there | existing sim tests pass | [x] |

### F1d. No silent drops and run_start/run_end

| ID | Item | Test | Done |
|---|---|---|---|
| F1.14 | bc lowering registry: every IR element lowered or refused with a location | registry test fails on an unlisted kind | [x] |
| F1.15 | `run_start`/`run_end` run around the root activation | corpus test (new); a calibration that fails if they are dropped | [x] |
| F1.16 | Target-template exec blocks and functions, `header`/`declaration`: located refusal on bc | refusal tests | [x] |
| F1.17 | Spec catch-up: `activation.md` (`ACT`), `host-abi.md` (current v1 exactly) | doc review | [x] |

### F1e. The simulation lane, on what runs today

| ID | Item | Test | Done |
|---|---|---|---|
| F1.18 | `pssvm_tb`: a generic SV bench (memory, register file, IRQ source, observation feed stub, output channel) under be-bc `share/sv/tb` | builds under Verilator; a self-test | [x] |
| F1.19 | Lane S1 adapter `pssc_bc_sim.py` and `test_compliance_bc_sim.py` (marker `sim`), running function entries; `expected/bc-sim.toml` lists everything that needs action entries | strict expected list | [x] (action roots run too: bench `+pssvm_entry`, C `pssvm_call_start` gives an action entry its own object; `message()` text drained over DPI to `PSSVM-OUT: msg`; all 642 cases pass, bc-sim.toml empty) |
| F1.20 | Lane S2: the S1 runs record a trace; `trace.diff` against standalone | diff clean on every passing S1 test | [x] (`+pssvm_opts=..,trace=<file>` in rt-eng `pssvm_dpi.c`; compared with a standalone C-engine run: `trace.steps.diff` plus every record; 642 clean) |
| F1.21 | One Verilator build per bench, reused across tests (images loaded at run time, the "no recompile" property) | a timing assertion: a second test does not rebuild | [x] (the S1 bench build is stamped with a hash of the Verilator binary, its arguments and the SV sources (`pssc_bc_sim.bench_key`); `test_one_build_serves_every_test` runs two different images through one simv and asserts asking for the bench again takes < 1 s and leaves simv untouched; the full lane: one ~5 s build, 642 runs in ~19 s) |

**Gate:**
- the pssc suite, corpus and perf are unchanged;
- the layering test passes;
- `zuspec-bc run` works without pssc;
- lane S1 runs the function-entry corpus tests in Verilator, with S2 clean.

**Docs:**
- be-bc: `docs/spec/run-api.md` (new), `platform.md` (new), `zbc-format.md`
  sections, `host-abi.md`;
- pssc: `docs/cli.md` (`pssc run`), `docs/simulation.rst` (the SV runtime's new
  home, the bench);
- AGENTS.md: the layering rule; "a feature runs in lane S1".

---

## F2. Actions in simulation: the first vertical slice

Roadmap R6a, plus attribution A1/A2. The milestone is the roadmap's slice
(R0+R2a+R6a), except that coverage arrives in F4. The slice's scenario runs
here without the covergroup, and F4 adds it.

| ID | Item | Test | Done |
|---|---|---|---|
| F2.1 | Action entries in the SV facade, runner and Python host (`call_start_obj`) | S1: the `act/*` and `comp/*` corpus tests leave `bc-sim.toml` | [x] (`bc-sim.toml` lists nothing: every corpus action root passes in S1 on the C engine. `+pssvm_entry=<name>` takes a function or an action, short or qualified (`pss_top::T`), on both hosts: the C engine's `find_entry`, be-bc's Python host `call_start` (an action runs on its own object, as the C engine's `call_start_obj`); pssc's Python host loads plain `.zbc` images and prints `message()` lines; `pssc sv-pssvm-path --lib` links dv-solve when installed. `tests/unit/test_sim_tb.py` runs `pss_top::T` (two randomized `do A`) on both benches) |
| F2.2 | Seeds from plusargs (`+pss_seed`), recorded in the trace header | same seed, same trace, in and out of simulation (S2) | [x] (`+pss_seed=<n>` in both SV facades: the C engine takes it as `seed=` (wins over `+pssvm_opts`), the Python engine as `set_seed` (session seed, tree rebuilt); the C `trace=` header gets an integer `seed` (`zbc_ev_header_int`), the Python trace already had it, and the bench traces a `+pssvm_entry` run with `+pssvm_trace=DIR`. `tests/unit/test_sim_tb.py` `_check_seeds`: same seed same values and header seed on both benches, another seed differs, and be-bc `run.run` with that seed picks the same values) |
| F2.3 | Exported actions (`export action`, Syntax 113) become image entries, with typed parameters from SV | corpus test; generated SV entry signatures | [x] (a done: `export A(bit[8] mode);` gives A's entry typed `params` (rand fields only, else a lowering error); a caller's values pin those fields in the solve on the Python engine (`run.RunOpts.args`, SV `+pssvm_args=` / `ctxt.call` args), in memory and from a reloaded image; b1 done: the C engine pins them too (dv-solve `pin_var`; `zbc_solver_run_pinned`). b2 done: `pssc sv-entries x.zbc` (be-bc `sv_entries.emit`) writes a package with a task per action entry, `pss_top_X(ctxt, 8'd5, ok)`, run on both engines in test_sim_tb) |
| F2.4 | Trace and code/register coverage written from the simulator | `.cdb` from simulation merges with standalone | [x] |
| F2.5 | `run_start`/`run_end` once per simulation run | S1 | [x] (a simulation is one run: action calls share the session's tree (be-bc `VM.root_frame(cobj=, hooks=)`), `run_start` runs before the first action, the reserved entry `$run_end` runs `run_end` once (no-op without hooks or before any action; a no-op call on the C engine, which still refuses hooks); `pssvm_tb` calls it after its entry; `tests/unit/test_sim_tb.py` checks the shim and pyvm in Verilator) |
| F2.6 | Stable stimulus ids (node path plus `#n`) in the trace and on requests | unit test; ids stable across seeds when the structure is the same | [x] (Python engine: `Frame.stim` (`root#k`, `<root>.<node path>#n`), in the `INVOKE` detail and in a debug event `action` `{stim, type, phase}` (`EV_ACTION`, in `EV_ALL`, so `.pstrace` has it); `VM.in_flight()` lists live action runs for F2.7; on requests: F2.8. C engine: none yet (M14), documented in be-bc trace-schema.md; `tests/unit/test_bc_stim_ids.py`) |
| F2.7 | Attribution A1: report catcher, `pssvm_bench_fail`, `pssvm_report`, `EV_BENCH` with an in-flight snapshot, the verdict rule | sim test: an injected `uvm_error` attributed to the in-flight action | [x] (Verilator test `test_sim_bench_fail_names_the_action` uses `pssvm_bench_fail`; the UVM catcher is lint-checked only) |
| F2.8 | Attribution A2: `stim_id` on requests and in `pssvm_platform_if`; `pss#id` token parsing; temporal ranking | sim test with two overlapping actions | [x] (`Request.stim_id` / `pssvm_req.stim_id` / `pssvm_platform_if.stim_id`; `VM.bench_report` ranks `suspects` (tag, then in flight newest first), tag from `keys.stim` or a `pss#<id>` message token (`vm.stim_tag`); Verilator test `test_sim_bench_fail_names_the_tagged_action` (parallel l1/l2, blamed on l1). UVM catcher passes the message, so tokens work there too (lint-only). C engine: no ids (M14)) |
| F2.9 | WB DMA scenario: channel-configuration actions with rand fields, a compound `parallel` over channels | lane S3 on fake, PSS mock and RTL (the Python model is F2.10) | [x] (`wb_dma_c::par_xfer_a` in `examples/fw_wb_dma_uvm/src/pss`; `tests/pss`: register fake (`par_xfer_fake_a`, tag `fake`) and PSS mock `wb_dma_mock_c` (`par_xfer_mock_a`); UVM test `par_xfer` (`tests/uvm/tests/wb_dma_par_xfer_{seq,test}.svh`) passes on tlm, wb and rtl; `trace_cmp.py tlm wb rtl` compares per-channel register traces) |
| F2.10 | Python design-model platform: a Python WB DMA model behind the `Platform` protocol | lane S3: the fourth column | [x] (`tests/pss/wb_dma_model.py` `WbDmaModel`: registers, copy on CH_EN, DONE; `--platform py:wb_dma_model:WbDmaModel -m model`; pssc takes a `py:` platform with `base()` as the platform double; `trace_cmp.py` model column) |

**Gate:**
- lane S1 runs every currently-passing corpus test in simulation; S2 is clean;
- the WB DMA scenario passes on all four platforms with matching
  per-executor traces;
- a bench error in the WB DMA run names the action that provoked it.

**Docs:**
- `docs/simulation.rst`: running actions, seeds, reading the trace,
  attribution reports;
- be-bc `host-abi.md`: action entries, `stim_id`;
- a new tutorial page, "Your first scenario in simulation" (WB DMA), whose
  code blocks are quoted from the example and checked by `test_doc_examples`;
- `examples/fw_wb_dma_uvm/README.md`.

---

## F3. Randomization

Roadmap R1. dv-solve items come from F0.2's gap report and land in dv-solve
first, with dv-solve tests.

| ID | Item | Test | Done |
|---|---|---|---|
| F3.1 | ast2ir: `soft`, `dist`, `solve…before` into IR (remove the `untranslated` records for them) | IR-shape tests; constraint registry updated. Done: ir-core `StmtSoft`/`StmtDist` (items are `DistWeight`); the solver lowering refuses both by line until F3.2/F3.3; PSS has no `solve…before` (the grammar's `solve` is an exec kind only) | [x] |
| F3.2 | Soft priority (LRM ordering by declaration, extension, `with`, activity constraints) mapped to dv-solve ranks; dv-solve gains an explicit rank if needed | corpus tests over each priority source; calibrated: fails with ranks flattened. F3.2a done (type, struct, derived, extension: `ConstraintSoft.rank`, dv-solve priority by rank; later > earlier, derived > base, action > its struct); F3.2b done (`soft` in a `with` / activity constraint; at one node with > activity > type) | [x] |
| F3.3 | `dist` into the blob; dist over rand variables decided against the LRM, then supported or refused | statistical corpus tests (chi-square with fixed seeds and a stated false-failure rate); calibrated against uniform Done: type blocks, `with` and activity constraints (`:=`, `:/`, ranges); dist under `if` in a `with` refused; dist reading a rand variable deferred (§4) | [x] |
| F3.4 | `solve…before` to dv-solve `seq_pick` | dropped: PSS 3.1 has no `solve…before` (found in F3.1) | [-] |
| F3.5 | `randc` with a solver handle per object | dropped: PSS has no `randc` (`randc bit[4] v;` is a syntax error, PSS028) and the owner deferred it (§4) | [-] |
| F3.6 | `unique`, `forall` constraints (if F0.4 finds them missing) | corpus tests. F3.6a done: `unique` with path operands (`s.x`, `a1.val`), in `with` and activity constraints (`StmtUnique.items`; `test_bc_unique.py`). F3.6b done: `forall (it: A)` expands in ast2ir to one copy of its body per handle of A or a subtype under the scope, sub-action handles included; `forall (it: A in h)` per handle under `h` (`test_bc_forall.py`). Refused with a located error, never dropped: an anonymous `do A` the forall would reach, a type forall inside `with`, and array forms (`forall (e: arr)`), which wait for M6 (`unique {arr}` and constraint `foreach`: F6.2) | [x] |
| F3.7 | Procedural `randomize x with {…}` (Syntax 111): new IR statement; `SOLVE` on a frame-relative base | corpus tests in `exec` and functions; unsat is a located run-time error. F3.7a done (Python VM): ast2ir emits `StmtRandomize` (several targets as an `ExprTuple`); be-bc builds one solve problem per statement from the targets' scalar leaves, a struct target's type constraints and the `with` block (its `soft`s outrank the type's), runs `SOLVE` and reads each value with `SOLVE_GET` (0x4E) into ordinary stores; unsat is a run-time error located at the `randomize` line (`test_bc_randomize.py`). F3.7b done: values the `with` block reads (locals, loop indexes, parameters, action and component fields) and a struct target's non-rand fields become solver inputs, pinned by `SOLVE_PIN` (0x4D) before `SOLVE`. F3.7b2 done: an action's type constraints read its non-rand fields (pinned from the object). F3.7c done: the C engine runs it too (`ZBC_SOLVE_PROCEDURAL`; `test_bc_randomize.py` `test_c_engine_matches`) | [x] |
| F3.8 | Unsat reported by source: dv-solve contradiction core mapped back to PSS constraint locations | test: an unsat cone names both constraints' lines | [x] |
| F3.9 | Random stability: adding an unrelated action leaves an existing traversal's values unchanged (within activity D9's limits) | stability test | [x] |
| F3.10 | Soft-drop and solve explanation in the trace (`EV_SOLVE` lists dropped softs) | trace test; feeds the debugger's "explained randomization" | [x] |

**Gate:**
- the new randomization corpus tests pass in all three lanes;
- S2 shows identical solved values in and out of simulation;
- `expected/bc.toml` stays empty.

**Docs:**
- be-bc `docs/spec/solve.md` (new): the solve service, soft ranks, the dist
  rule, randc state, the seed tree;
- pssc user doc "Randomization on bc" (supported forms, how to read an unsat
  report);
- dv-solve docs for each feature added there.

---

## F4. Functional coverage

Roadmap R2a and R2b, design in roadmap §4.6.

| ID | Item | Test | Done |
|---|---|---|---|
| F4.1 | ir-core `CovergroupDef` made pure data (expressions, no Python callables); retire `PssCoverGroup` | ir-core tests; the SV target still builds | [x] |
| F4.2 | Corpus tests that pin the sampling points (action covergroup after `post_solve`; struct on randomize; explicit `sample()`); the checker reads a coverage export | the corpus checker's self-tests | [x] |
| F4.3 | R2a: ast2ir for inline action covergroups: coverpoints, automatic and explicit value bins, crosses | IR-shape tests; registry rows. Done: ast2ir `_translate_coverpoint_bins` (value, range, open range, `b[]`/`b[N]`, `with`, default, ignore/illegal), coverpoint and cross `iff`, cross select bins; ir-core `BinDef.with_expr`. `[v..]` reads as `[v]` (the parser gives both one shape). Options are F4.8 | [x] |
| F4.4 | R2a: lowering emits a sample function per covergroup type; `COV_SAMPLE` op; `COVG` section | be-bc unit tests; C engine refuses `COV_SAMPLE`. Done: be-bc lower/coverage.py samples an action's inline covergroups after `post_solve` (else after its solve) with `COV_SAMPLE` (0x4F); the `COVG` section (codegen/debug profiles) holds each covergroup's bins and crosses as JSON; the py VM records samples (`RunResult.cov_samples`); the C engine refuses the op up front. A called sample function is F4.8 (covergroup types with parameters) | [x] |
| F4.5 | R2a: the binning service in be-bc `cov`; UCIS covergroups in covsight next to code and register coverage | one `.cdb` holds all three kinds for one run; calibrated: sampling switched off fails. Done: be-bc `cov/covergroup.py` binner; covergroups in the UCIS `.cdb` (tests/unit/test_pssunit_cov_ucis.py `test_one_run_holds_covergroups_code_and_registers`) | [x] |
| F4.6 | R2a in simulation: coverage written from the simulator and merged with standalone | S1, S2 (samples identical), S3. Done: each sample is a `cov` trace record (both engines); the host bins a simulator's `.pstrace` (be-bc `samples_from_trace`, `bin_samples`) and merges it with standalone runs' covergroups into one `.cdb`; S3 goes with F4.7 | [x] |
| F4.7 | WB DMA slice gets its covergroup over the channel configuration (completes the roadmap's first milestone) | S3: merged coverage across the four platforms. Done: `transfer_single_a` covergroup `cfg_cg`; enum coverpoints get a bin per enumerator; the bench writes `cov` trace records (`+pssvm_trace=DIR`); examples/fw_wb_dma_uvm/cov_merge.py merges fake/mock 12 + model 6 + simulation 18 = 36 samples | [x] |
| F4.8 | R2b: covergroup types and instances, `iff`, ignore/illegal bins, ranges, `default`, options (`weight`, `goal`, `at_least`, `per_instance`) | corpus tests per form; illegal bin hit is a located run-time error | [x] |
| F4.9 | R2b: struct covergroups and explicit `sample()` | corpus tests. Done: cov/struct_cg_sample passes on bc and in simulation; each rand struct field (nested too) samples its struct's covergroups at the action's sample point. PSS has no `sample()` method (no grammar; `cg.sample()` is a located unknown-identifier error) | [x] |
| F4.10 | R2b: the SV target onto the same IR model | SV golden snapshots reviewed. Done: sv lower_coverage.py builds one SV covergroup per instance from the IR CovergroupDef (bins, ignore/illegal, iff, crosses, options, type instances); sampled at the end of `post_solve` (action) or in `post_randomize` (struct). No snapshot held a covergroup (before, the SV target emitted none). Not compiled by a covergroup-capable simulator | [x] |
| F4.11 | pssunit `check_covered("cg.cp.bin")`; `pssc cov merge` across seeds and platforms; `pssc cov gaps` | pssc tests. Done: `pssc cov gaps --kind cgbin` lists covergroup bins below `at_least` from a JSON report or merged `.cdb`; pssunit `check_covered(bin)` (full ID or unique `::`-suffix; Python VM) fails with the hits so far | [x] |

**Gate:**
- corpus coverage tests pass in all three lanes;
- one `.cdb` from a seed sweep that mixes standalone and simulation runs;
- the first milestone (WB DMA slice with coverage, four platforms) is done.

**Docs:**
- be-bc `docs/spec/coverage.md` (new): sample points, `COV_SAMPLE`, the
  `COVG` format, the service interface;
- pssc user doc "Functional coverage" (writing covergroups, reading `pssc cov`
  output, merging simulation and standalone);
- covsight notes for the new covergroup kinds.

---

## F5. Host ABI v2: concurrency, executors, events, observation

Roadmap R6b, plus checking K1, K2, K4 and attribution A3. This is the phase
that makes PSS scenarios behave like real stimulus in a bench.

| ID | Item | Test | Done |
|---|---|---|---|
| F5.1 | ABI version 2 spec first (one ABI, no version-1 mode): import interface serving APIs, thread id per request, several outstanding requests, out-of-order completion, executor id, host events, the returned action object, time units in the image; no host abort on cancellation | spec review (done: be-bc docs/spec/host-abi.md); ABI conformance tests over a scripted host | [x] |
| F5.2 | pyvm: concurrent outstanding requests from `parallel` branches | unit test: two branches' accesses overlap on a scripted host; calibrated against v1 serialization | [x] (pyvm; C engine on ABI 2 with one request outstanding) |
| F5.3 | SV runtime: one SV thread per outstanding request; routing by executor id to agents or sequencers | WB DMA: two channels' bus traffic overlaps in the waveform; S2 per-executor order unchanged | [x] (`par_xfer` on RTL: pyvm overlaps the channels, per-channel order same as the C engine; `vm_cmp.sh`) |
| F5.4 | Executors in full (Syntax 127–132): executor groups, executor claims and queries, the executor id carried on requests | corpus tests; routing test in S3 | [x] (resource objects as executor claims, LRM 24.6.2.4 Ex 294, moved to F8.6) |
| F5.5 | Host events: named event handles in the image; IRQ becomes one kind; `CHAN` notify implemented; PSS waits through a blocking import or a channel | S1 test with an event from the bench; standalone with an event from a mock | [x] |
| F5.6 | Returned action object: the bench reads solved values after `call_start_obj` | sim test | [x] |
| F5.7 | Time units: stated in the image, converted by the host | test across two timescales | [x] (`test_sim_tb.py` `wait_time`: 1ns/1ps and 1us/1ns, C and Python engines) |
| F5.8 | Checking K1: observation ports (C1 decision), `OBSERVE` section, `pssvm_observe`, generated SV functions plus a `uvm_subscriber`; standalone posting from mocks | S3: the WB DMA monitor feeds a PSS port; standalone the mock feeds the same port | [ ] |
| F5.9 | Checking K2: channel items carry the putter's stimulus id and `src_ref`; "caused by" in check failures and reports | test: a failing `check_eq` names the stimulus action | [ ] |
| F5.10 | Checking K4: observations in the replay transcript; `pssc test --recheck TRANSCRIPT` | re-check reproduces a simulation failure with no simulator; an edited checker is re-checked without re-simulating | [ ] |
| F5.11 | Attribution A3: ownership ledger from the trace; `@bench_key` and `@addr_region` | sim test: a scoreboard error keyed by channel is attributed to the action owning that channel | [ ] |

**Gate:**
- WB DMA runs channels concurrently on RTL, with matching per-executor
  traces against the fake and the Python model;
- a PSS checker fed by the bench's monitor catches an injected RTL fault and
  names the stimulus;
- the failure reproduces by re-check on a laptop.

**Docs:**
- be-bc `host-abi.md` v2, including the compatibility rules;
- `docs/spec/observe.md` (new);
- pssc "Checking in PSS" user guide: observation ports, expectations,
  `check_*`, re-check;
- `docs/simulation.rst`: hooking a UVM monitor, executor routing.

---

## F6. Data types and the value ABI

Roadmap R3, and the areas F0.4 marks open (floats, chandle, references, file
I/O). The heap is specified before it is built.

| ID | Item | Test | Done |
|---|---|---|---|
| F6.1 | Fixed-size data arrays with a run-time index (`LD/ST_FIELD_IX`, bounds checked); array methods (`size`, `sum`, `in`) | corpus `types.*`; an out-of-bounds index is a located error | [x] corpus `types/array_index`, `types/array_oob` |
| F6.2 | Constraint `foreach` and random array sizes through dv-solve arrays | corpus tests; distribution of sizes. F6.2a done: constraint `foreach` over fixed-size arrays is unrolled per element in ir-core (`constraint.foreach_array`). F6.2c done: `unique {arr}` (alone or with scalars) expands to the element slots (`constraint.unique_array`). Random sizes dropped: PSS has none (LRM 3.0 16.4.2: a rand `list` has its elements solved, but its size "is not randomized, and may not be constrained"; arrays are fixed-size). Rand lists go with the heap types (F6.9) | [x] |
| F6.3 | Strings: ordering, concatenation, formatting, slices, methods; strings passed to imports (string-table index plus a host lookup) | corpus tests; S1: a string reaches an SV import | [x] incl. run-time strings and string results (F6.3b) |
| F6.4 | Struct parameters and results across `CALL` and `IMPORT` (by slot range, `value-abi.md`) | corpus tests; S1: a struct crosses into SV (DPI marshalling generated) | [x] |
| F6.5 | Import arity: remove the 2-argument orchestration limit; retire pssc's `check_rewrite` workaround | corpus tests; pssunit suite | [x] |
| F6.6 | Floating point and the float library (Syntax 10, 120–124) | corpus tests; S2 bit-identical | [x] |
| F6.7 | chandle (opaque host handle, passed through imports) | S1 test with an SV `chandle` | [x] |
| F6.8 | Reference types (Syntax 16) | corpus tests | [x] components (locals, fields, casts, refs anywhere in the tree); refs to actions, flow and resource objects with M8/M9 |
| F6.9 | Heap spec in be-bc (per-run arena, handles in slots, size and iteration ops); C engine refusal | spec review | [x] be-bc `heap.md` |
| F6.10 | `list`, `map`, `set` on the heap, procedural and in constraints (dv-solve: `size()`, `in`, uniqueness) | corpus tests; calibrated randomization of lists | [x] procedural, fields, functions, nested, constraints (`in`, `size()`, rand lists, foreach); images carry list solves except activity-constraint cones (refused, located; need dv-solve modes) |
| F6.11 | File I/O and error-reporting library (Syntax 114–119), with file operations as host services so they work in simulation | S1 tests | [x] engine-served builtins (print, file_open/close/exists/write, urandom, error/fatal text); `file_read`, `file_read_lines`, `file_write_lines` with run-time strings (F6.3) |
| F6.12 | Aggregate and triple-quoted literals in full | corpus tests | [x] |
| F6.13 | Import class (Syntax 97): support or a located refusal (F0.1 decision) | test either way. Done: declaring one is allowed; using it as a type (component or action field) is refused, located at its declaration (`'C' is an 'import class' ... not supported`; ast2ir `_check_refs_resolve`, `ctx.import_classes`); a package-scope instance is refused by the parser. Matrix `an import class` passes (was xfail I16) | [x] **Ruled 2026-11-20: refuse with a located error.** |

**Gate:** corpus `types.*` and `proc.*` additions pass in all three lanes;
rt-eng refuses the heap ops up front.

**Docs:**
- be-bc `value-abi.md` (structs, strings, chandles across the ABI);
- `memory.md` / `heap.md` (new);
- `host-abi.md` (string and struct marshalling);
- the generated SV DPI declarations documented in `docs/simulation.rst`.

---

## F7. Memory: address spaces, claims, allocation

The LRM's address-space model (Syntax 134–159). This is central to simulation:
DMA descriptors and buffers live in memory the bench models, and claims are
what keep concurrent actions from colliding.

| ID | Item | Test | Done |
|---|---|---|---|
| F7.1 | Design note `docs/design/address-space-bc-design.md`: contiguous and transparent spaces; regions; claims as rand objects allocated by the solver (dv-solve over address ranges, non-overlap for concurrent claims, alignment, `allocation` modes) or by an allocator service; what the bench's memory model needs to know | review | [x] |
| F7.2 | Address spaces and regions elaborated (static, in ir-core), and a `MEMMAP` image section | table tests | [x] constant regions; non-constant refused |
| F7.3 | Claims allocated at solve time; non-overlap across actions that may run concurrently; claim sharing between overlapping actions (21.11) | corpus tests; calibrated: overlap check switched off fails | [x] exclusive only (shared modes refused); contiguous spaces by a first-fit allocator; live/permanent ledger in images |
| F7.4 | Handles: `make_handle_from_claim`/`_from_handle`, `addr_value*`, `get_tag` for non-transparent spaces | corpus tests | [x] transparent and contiguous handles, `addr_value_abs`/`_solve` in pre_body, `get_tag`; a handle stored in a flow object keeps its claim to the end of the test (warned); corpus mem/handle_*, addr_abs, get_tag |
| F7.5 | `packed_s`, `sizeof_s`, packed-struct read and write (Syntax 145, 146, 158) | corpus tests; S1 bus trace byte-exact | [x] corpus mem/sizeof_s, packed_rw (bc), packed_rw_fixed (S1 in Verilator) |
| F7.6 | Memory in simulation: the bench's memory model sized and mapped from `MEMMAP`; backdoor preload and readback as host services | S3: WB DMA descriptors placed by claims, verified by RTL transfers || [x] generic bench window check, `mem_poke`/`mem_peek` back door, WB DMA RAMs as regions; buffers and descriptors claimed (descriptors written and read back; the bench RTL has no external descriptors) |
| F7.7 | Ownership ledger (A3) reads claims, so a memory-corruption check attributes to the action that owns the region | sim test | [x] bench report naming an address blamed on the claim's action (`test_bc_addr_owner.py`); WB DMA case `par_xfer_corrupt` on tlm/wb/rtl; trace records for offline attribution moved to M10 |

**Gate:** WB DMA transfers whose buffers are claimed in PSS pass on all four
platforms; concurrent transfers never overlap (checked by a sanitizer).

**Docs:** be-bc `memory.md` (allocation); pssc "Memory and buffers"
user guide (docs/writing-tests.rst "Memory: address spaces and claims").

---

## F8. Activities completeness (planner v0)

Roadmap R4, which is activity P2, P3 and P3c. The work items, tests and gates
are in `activity-flow-resource-bc-design.md` §8–§10. This plan adds only the
simulation rows and the remaining component and action features.

| ID | Item | Test | Done |
|---|---|---|---|
| F8.1 | Activity P2: static elaboration (pool-binding table, ICL tables, sample points, static cones) | per the activity design §9.2 | [x] |
| F8.2 | Activity P3: planner v0 (no inference); ordered `schedule`; join specs SELECT/BRANCH; feasibility-filtered `select`; state tickets; the D2 primitives as opcodes; `PLAN` section | UC1, 2, 6–10 on the corpus | [x] (state tickets, D2 opcodes, `PLAN` section moved to M13/M14 by hooks-first) |
| F8.3 | Activity P3c: the corpus checker's P2/P3 (matcher, witness SMT, plan adjudication, cheat mutations) | checker self-tests; 100% mutation kill | [x] (746 self-tests; every corpus mutant, the 6 cheats and the plan mutations fail) |
| F8.4 | Activity `while`, `foreach`; handle arrays with a run-time index | corpus tests | [x] (corpus `act/foreach`, `act/repeat_while`, `act/traverse_handle_index` pass on bc and bc-sim; PSS 3.0 has `repeat ... while` only, no activity `while`) |
| F8.5 | Streams: `RDV` pairing by the planner (explicit; inferred partners are F9) | UC5 (explicit part) | [x] (corpus `flow/stream_pair` passes on bc and bc-sim) |
| F8.6 | Resource attributes and claim arrays (the claim table generalized from a 64-bit mask); with them, resources derived from `executor_claim_s` assign the claiming action's executor (LRM 24.6.2.4, Ex 294; from F5.4) | UC9; Ex 294 in the corpus | [x] (corpus `resource/lock_array`, `exec/resource_claim` (Ex 294), `resource/rand_attr` pass on bc and bc-sim) |
| F8.7 | Scheduling constraints (Syntax 68) | corpus tests | [x] |
| F8.8 | `override` (type and instance), abstract actions, `comp` ref instance qualifier, `mutable` (if F0.4 finds them missing) | corpus tests | [x] (corpus `comp/override_type`, `comp/override_inst` pass on bc and bc-sim) |
| F8.9 | Timing independence in simulation: the UC16 timing fuzz rerun with real simulator timing (random bus latencies in `pssvm_tb`) | S1 under randomized latency; S2 clean | [x] (be-bc `pssvm_tb` randomizes bus latency and import delays from a seed; `PSSC_SIM_FUZZ=1,2,3` reruns the corpus activity cases in S1 with the same S2 trace as standalone; `test_sim_tb.py` `_check_par_fuzz` (timed parallel imports, pyvm and C); WB DMA `par_xfer_fz1..3` under `+wb_dma_fuzz`) |
| F8.10 | Attribution A5: delta-debugging reduction over the plan in server mode | a planted fault reduced to a minimal scenario | [x] (`pssc test --reduce` (py engine): ddmin over the plan's stim ids, dropped actions still planned with no effects, same seed; a planted 4-action fault reduces to the 2 that fail together, reported as an interaction; `--drop FILE|IDS` replays it; tests/unit/integration/test_reduce.py, test_drop.py. Runs in the CLI, not server mode (that is F12.1)) |

**Gate:** the activity design's P3 gate, plus the UC tests in lane S1 under
randomized bus latency.

**Docs:**
- be-bc `docs/spec/plan.md` (new): the `PLAN` format, the primitives;
- pssc user doc "Activities on bc" (scheduling semantics, what is planned,
  what is arbitrated).

---

## F9. Inference

Roadmap R5, which is activity P4 and P4b.

| ID | Item | Test | Done |
|---|---|---|---|
| F9.1 | Buffer, state and stream inference; chains; depth limits (D5); `atomic` exclusion; nogoods from dv-solve contradiction cores. Owner: chronological retry over precomputed candidates instead of cores | UC3, 5, 12 | [x] |
| F9.2 | The enumeration oracle on the tiny-model suite (dv-solve enumeration and counting) | soundness and reachability green (one structure unreached by design: one buffer feeding two concurrent reads, `UNREACHED` in test_enum_oracle.py) | [x] |
| F9.3 | Fault-injection kill matrix | every fault killed | [x] |
| F9.4 | `prev` and `uid`, fixed at source in pssparser (P4b) | `flow.state.prev.001`, Ex 170 (curated lrm31/ex170_prev_sequencing.pss runs on bc since zuspec-solver translates `in {exprs}` and an OR with a range in an implication) | [x] |
| F9.5 | Inferred actions in simulation: the trace names inferred nodes; the debugger and attribution show them as such | S1 on the inference corpus; S3: WB DMA setup actions inferred from a transfer | [x] |
| F9.6 | Harvest be-py's flow and resource models into the corpus; then decide on retiring the frozen runtimes (S9). Ruled 2026-11-24: be-py stays frozen (not retired, no API kept supported); `src/pssc/runtime.py` and the be-py integration tests stay as they are | corpus | [x] |

By design (M9a8c): bc infers a producer inside its consumer's branch, when
the consumer is solved, so two concurrent consumers never share one
inferred producer (legal, LRM 14.4: one write before the `parallel`). Sharing
would need one branch to wait on an action inferred in another; the oracle
lists these structures as unreached (pssc tests/compliance/test_enum_oracle.py
`UNREACHED`).

**Gate:** the activity design's P4 gate, plus lane S1 on the inference
corpus.

**Docs:** be-bc `plan.md` (inference); pssc user doc "Inference" (what gets
inferred, the limits, reading why something was inferred).

---

## F10. Checking in PSS, attribution and debug in simulation

Checking K3, K5, K6; attribution A4 and A6; the debugger's simulation phase.
This needs the DAP adapter (`bc-debugger-plan.md` P2), which runs on its own
track and is tracked in that file.

| ID | Item | Test | Done |
|---|---|---|---|
| F10.1 | Checking K3: `@on_observe` reactive checks; scoreboard actions run beside the scenario | WB DMA's copy check ported from `wb_dma_scoreboard` | [ ] |
| F10.2 | Checking K6: the mock as reference model in simulation (generalizes the hif shim's shadow fake) | S3: mock prediction against RTL | [ ] |
| F10.3 | Checker calibration in pssunit: checkers tested against a correct mock and faulty mocks (dropped write, wrong address) | mutation kill table for the WB DMA checkers | [ ] |
| F10.4 | Debugger P10 (simulation): the DAP adapter attached to pyvm under the simulator, with the simulation held by `dbg_wait` | sim-attached DAP test | [ ] |
| F10.5 | Checking K5: "caused by" frames; stop on a failed check; waveform cursor link | DAP test: a stop on `check_eq` shows the stimulus frame | [ ] |
| F10.6 | Attribution A4: "Bench failures" exception stop; `--focus` | DAP test | [ ] |
| F10.7 | Attribution A6: fault localization (Ochiai) over UCIS across a regression | test on a seeded regression with a planted fault | [ ] |
| F10.8 | The checking demo end to end (`pss-checking-design.md` §6): injected channel-2 bug → stop at the PSS check with `xfer#5` as cause → the same stop from replay → checker fix verified by re-check | scripted demo test (sim marker) | [ ] |

**Gate:** the demo in F10.8 runs as a test.

**Docs:**
- pssc "Debugging scenarios in simulation" (VS Code setup, stops, replay,
  re-check);
- "Checking in PSS" completed;
- `docs/simulation.rst`: attribution reports.

---

## F11. Monitors and cover statements

Checking K7; LRM Syntax 74–84.

| ID | Item | Test | Done |
|---|---|---|---|
| F11.1 | ast2ir: `monitor` declarations, monitor activities (sequence, concat, eventually, overlap, select, schedule), monitor constraints, `cover` statements | IR-shape tests; registry rows | [ ] |
| F11.2 | Design note: monitor matching on bc, over the stream of executed actions and observed transactions (a runtime service, as coverage is) | review | [ ] |
| F11.3 | Monitor matching service; `cover` results into UCIS | corpus tests (new: monitor outcomes); calibrated | [ ] |
| F11.4 | Monitors over observations (K1 ports) in simulation | S3: a behavioural cover over observed DMA transfers | [ ] |
| F11.5 | `require` (C2 decision: pssc extension, or not) | tests if accepted | [ ] |

**Gate:** monitor corpus tests in all three lanes; behavioural coverage of the
DUT in the WB DMA `.cdb`.

**Docs:** be-bc `docs/spec/monitor.md` (new); pssc "Monitors and behavioural
coverage".

---

## F12. Simulation breadth and regression flow

Roadmap R6c, plus the iteration features from the vision paper (§2) that make
simulation use productive.

| ID | Item | Test | Done |
|---|---|---|---|
| F12.1 | Server mode: boot the simulator once, then run many tests and seeds against one elaborated bench (a checkpoint after reset where the simulator supports one) | throughput measured against one process per test | [ ] |
| F12.2 | dv-flow tasks: build bench, run scenario, sweep seeds, merge coverage (`src/pssc/dvflow/flow.yaml` and be-bc's own) | flow tests | [ ] |
| F12.3 | One commercial simulator smoke run (SV runtime and DPI host) | manual, recorded in this file | [ ] |
| F12.4 | cocotb host spike (S6): pyvm platform requests as cocotb coroutines; no DPI | the WB DMA slice under cocotb + Verilator | [ ] |
| F12.5 | Seed sweeps with failure triage: each failure gets a replay line, attribution and a reduced scenario | regression test on a planted fault | [ ] |
| F12.6 | Performance in simulation: budgets for requests per second and solves per second under the simulator; solve-cache hit rates (S10) | `tests/perf` sim rows | [ ] |

**Gate:** a WB DMA seed sweep in server mode, merged coverage, triaged
failures; a commercial simulator smoke run recorded.

**Docs:** "Running regressions" user guide; dv-flow task reference.

---

## F13. OTF and live arbitration

Activity P5, P5b and P6. Built when a live platform needs it (a real-silicon
or emulation target, or a bench whose responses decide structure). The work
items and gates are in the activity design. This plan adds only one row: a
cross-mode test in lane S1 (same seed, global vs OTF, same verdict).

| ID | Item | Done |
|---|---|---|
| F13.1 | Activity P5 (OTF, planned arbitration) | [ ] |
| F13.2 | Activity P5b (hoisting in sv-pure) | [ ] |
| F13.3 | Activity P6 (live arbitration) | [ ] |
| F13.4 | Cross-mode test in lane S1 | [ ] |

---

## F14. C engine alignment

Roadmap R8 and activity P8; debugger P3/P4 on C.

| ID | Item | Test | Done |
|---|---|---|---|
| F14.1 | A conformance suite over both engines: every be-bc spec test parametrized by engine | pyvm green; rt-eng green or refusing up front | [ ] |
| F14.2 | Port order: activations, component ops, flow and resource primitives, `COV_SAMPLE`, soft/dist blobs, ABI v2, heap last; the planner stays a host service | the differential grows per step | [ ] |
| F14.3 | rt-eng as an alternative engine in simulation (the DPI host) | lanes S1/S2 parametrized by engine | [ ] |
| F14.4 | rt-eng differential against pyvm on the corpus and the L4 suite | gate | [ ] |

**Docs:** rt-eng conformance status page; `docs/simulation.rst`, choosing an
engine.

---

## 4. Order and parallel tracks

```
F0 ─► F1 ─► F2 ─┬─► F3 ─► F6 ─► F7 ──────────────┐
                ├─► F4 ───────────────► F11      ├─► F12
                ├─► F5 ─────► F10 ◄── debugger P2 │
                └─► F8 ─► F9 ─────────────────────┴─► F13 ─► F14
```

- F3, F4, F5 and F8 can run in parallel after F2; they touch different
  layers (solve, coverage, ABI, planner).
- F6 waits for F3 (constraint `foreach` and collections in constraints need
  the solve plumbing).
- F7 waits for F6's value ABI and F3's solve work.
- F10 waits for F5 (observation, provenance) and the debugger's P2 adapter.
- F11 waits for F4 (coverage database) and F5 (observation ports).
- F12 can start any time after F2 for server mode and dv-flow, and closes
  after F10.
- The debugger plan (`bc-debugger-plan.md`) runs as its own track. Its P1 is
  F1b here; do it once.

**Owner's priorities (2026-11-20).**
- The bc interpreter running in a simulation comes first. Other outputs (the
  generated-SV path, standalone C) wait; the old `sv` scenario path and be-py's
  `ScenarioRunner` are frozen, to be revived later (S9).
- PSS stimulus-generation features come before checking. Where the graph
  allows a choice, take M3, M6, M7, M8, M9 (and M4 coverage) before M5's
  observation work, M10 and M11. M5's concurrency and events stay early where
  stimulus needs them; observation ports (C1), monitors (C2) and the checking
  items wait.
- `randc` (not in PSS) and `dist` reading a rand variable are deferred.

**Milestones:** tracked in §0's table (M0a–M14), not here. They follow the
graph above: M0 → M1 → M2, then M3/M4/M5/M8 in parallel, M6 after M3, M7
after M6, M9 after M8, M10 after M5, M11 after M4 and M5, M12 closes after
M10, M14 after M9b.

---

## 5. Risks tracked here

| Risk | Watch | Mitigation |
|---|---|---|
| pyvm too slow under a simulator | F0.3 numbers; F12.6 budgets | solve-cache reuse, server mode, F14 |
| dv-solve features late | F0.2 report; each dv-solve item scheduled one phase ahead | a spike in F0; a located refusal rather than a workaround |
| Planner (F8/F9) schedule | the activity design's own gates | milestones M1a–M5c do not wait on it |
| Lane S1 flakiness from simulator timing | S2 diffs that differ only by timing | the trace projection is timing-independent by construction; fuzz the latencies in F8.9 on purpose |
| Corpus authoring is the bottleneck | F0.5 list per phase | tests written at the start of each phase, before implementation |
| Code moves in F1 break pssc | the suite and the `.cdb` stay byte-identical | moves land alone, with nothing else in the same change |
