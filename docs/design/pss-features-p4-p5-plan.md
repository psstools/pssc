# PSS 3.1 features, P4 and P5: implementation plan

Status: in progress since 2026-12-03; see the Status table.

This plan carries out phases P4 (activities and constraints) and P5 (coverage
on bc) of `docs/design/pss-features-plan.md`. It follows
`pss-features-p1-p3-plan.md`, which is finished; its rules hold here, with
the changes noted under Rules.

Each step names the rows it moves, where to look, the approach and the test.
The rows, their IDs and the probe that produced each Notes cell are in
`docs/design/pss-features-work/[a-i]-*.md`. The probes were not kept, so a
step re-creates its probe from the row's Notes as its first test.

The code pointers come from a search of the code, made 2026-12-03. Nobody has
yet fixed anything at these places. Line numbers drift, so treat each pointer
as a place to start and check it before changing anything.

**Order.** Do step 0, then 5a, then P4 (4a-4z), then the rest of P5 (5b-5z).
5a comes first because the sample point is a correctness defect (owner,
2026-12-03): **an action's covergroups are sampled after its body runs**.

## Status

Update this table as each step finishes. Put a date and a short result in the
step's row. A fresh session continues from the first row that is not `done`.

| Step | Rows | Status |
|---|---|---|
| 0 baseline housekeeping | -- | done 2026-12-03: "What remains" in pss-features-plan.md set from assemble.py (bc 54 `no`, 45 `partial`, 95 `untested`, 171 `refused`); status-log entries for the P3 close and for this plan |
| 5a sample when the action completes | COV-SMP.1, COV-CMB.6 | done 2026-12-03, calibrated (test_cov_sample_point.py: atomic body, `return` in body, compound via `c.z` all sampled 0 before the fix). `with_cov_sample` appends the marker at the end of the coroutine; a `return` in `exec body` lowers the sample before its `RET` (`CoroCtx.cov_sample`). Both rows `yes`. docs/coverage.rst rewritten (line 316 is the SV class target, which samples in `post_solve`; left). Release .zbc regenerated (7 cov models). Checks: integration 1453, be-bc 653, rt-eng test_engine_cov 3, test_sv_api 5, compliance+matrix+native `-k cov` 127 + 14 xfail |
| 4a `replicate` in `parallel`/`schedule`, labels | ACT-REP.6, ACT-X.13, ACT-REP.5, ACT-REP.4 | done 2026-12-03. ACT-REP.6, ACT-X.13 `yes`, calibrated (test_replicate_branches.py: all 7 failed with "replicate directly inside parallel expands into branches; that is P1"). IRC `_expand_select_replicates` now also expands a constant-count replicate in `parallel`/`schedule` into one branch per copy (`_replicate_copies`); the check is gone; a non-constant count or `R[]:` there stays refused, located. Checks: integration 1458, be-bc 653, ir-core 263. Then ACT-REP.5, ACT-REP.4 `yes`, calibrated by probe (statement label refused at A2I; `R[]` in parallel refused; `repeat (2) { P p; p; }` failed "traversal of handle 'p' does not name a lowered action"): IR `ActivityReplicate.stmt_label` (`L.R[i].h`); `_replicate_copies` makes copy i the labeled block `R[i]` in parallel/schedule/select; A2I `_symbol_scope_at` steps into a loop's body. `L:` without `R[]` in parallel/schedule stays refused, located. Tests: test_replicate_labels.py (11). Checks: integration 1469, be-bc 653, ir-core 263. |
| 4b multi-dimensional arrays (3.1) | ACT-HARR.4, COMP.5 | 2026-12-03: 4b1 done: handle arrays `A a[3][2]` run on bc (element, row, whole, computed index); ACT-HARR.4 yes. Tests: test_handle_arrays_nd.py (13). Checks: integration 1482, be-bc 653, ir-core 263. 4b2 done: component arrays `codec_c codecs[3][2]` on bc (comp ==, fields, functions, nested loops); COMP.5 bc yes, op-model no. Layout keyed row-major (ir-core comp_tree `CompLayout.dims`), be-bc `_comp_element_nd`, `_comp_array` takes rows. Tests: test_comp_arrays_nd.py (10). Checks: integration 1492, be-bc 653, ir-core 263. |
| 4c several activities, activity data fields | ACT-DECL.2, ACT-INH.1, ACT-DECL.6 | 2026-12-03 4c1: several activities (and `extend`) merge into one `schedule` in ast2ir `_body_activity`; ACT-DECL.2, ACT-INH.1 yes (test_multi_activity.py, 10). 4c2: an action-body `action` data field is a rand field solved with its action, its one traversal runs nothing (Ex 59); a second / in-loop traversal and a block-declared field are refused, located; ACT-DECL.6 partial (test_activity_data_field.py, 8). |
| 4d structured constraints in `with` and activity constraints | ACT-TRAV.5, CS.9, CS.10, CS.21 | 2026-12-03 4d1: `if`/`if-else`/`else if` and `foreach` run in `with` blocks and activity constraints: ast2ir `_guarded_exprs` makes each kept constraint `guard -> e`, `_foreach_expr` a `foreach` call that ir-core `expr_to_constraints` unrolls per element. ACT-TRAV.5, CS.9, CS.10 yes (test_with_structured_constraints.py, 11). `soft`/`dist` under `if` there refused, located (4e). CS.21 (`forall` over a type in a `with`) still refused: 4d2. Checks: integration 1521, be-bc 653, ir-core 263. 2026-12-03 4d2: `forall (it: A)` / `forall (it: A in h)` in a `with` block cover the traversed action: ast2ir passes the traversed type (`ctx.inline_type`) and `_forall_type_handles` roots the handles at `TypeExprRefTraversed`. CS.21 yes (test_bc_forall.py, 3 replace the refusal). Checks: integration 1523, be-bc 653, ir-core 263. |
| 4e soft and dist under conditions | CS.46, CS.54, CS.53, X.3 | 2026-12-03 4e1: `soft` under `if`/`else`/implication/unrolled `foreach` runs in type constraints, `with` blocks and activity constraints: ir-core `_stmt_to_constraints` lifts it out of the `if` as `soft (!c \|\| e)` (`_lift_softs`, `_guard_soft`), ranked by place; an unrolled `foreach` passes `soft` on, so the later element wins; ast2ir `_guarded_exprs` emits `soft(!guard \|\| e)`. CS.46 yes (test_bc_soft_priority.py 7, test_with_conditional_soft.py 6). `dist` under `if`/`foreach` still refused, located (4e2, with CS.53 and X.3 pins). Checks: integration 1534, be-bc 653, ir-core 263. 2026-12-03 4e2: CS.53 (a soft beats a `dist`) and X.3 (`default` beats a soft) pinned yes (test_bc_soft_priority.py, 2 tests). `dist` under `if`/implication (CS.54) stays refused: dv-solve's guarded dist (`add_dist_ex`) is honoured only by its handle solve; the compiled-context solve that bc uses for most problems ignores it silently. Supporting it needs bc to route such problems to the handle (model, image and C engine) or a dv-solve fix. Checks: integration 1536, ir-core 263. |
| 4f soft over a flow binding | CS.45, X.4 | 2026-12-03 partial: a consumer's soft over its input no longer fails the run (was `ScopeUnsatError` in every form: dv-solve answers unsat when a pinned slot conflicts with a soft and a checkpoint follows the pin; be-bc `SolveCache.solve` takes the plain search for a context with softs, `ctx.pssc_soft`). A soft over a flow input ranks below every other (ir-core action_tree `_constraints` key group 0; constraints.py `collect_solve_problem` ranks other softs from `_INPUT_SOFT_SPAN`), so the producer's wins in `do P; do C;` and with `bind`. Not for an inferred producer (`do C;`): see "4f remaining" at the end. CS.45, X.4 partial (test_bc_soft_flow.py 7 + 1 xfail). Release .zbc regenerated (4 soft_priority models move with the rank offset; ~540 others had already moved before this step). Checks: integration 1543, be-bc 653, ir-core 263. |
| 4g `forall` | CS.20, CS.22 | 2026-12-03: a `forall (it: A)` covers a `do A` in the scope's own activity (ast2ir `_forall_type_handles` hands such traversals to the caller, which adds the body to their inline constraints with `it` = the traversed action). Nested `do A` (sub-action, `in h`, `with`) stays a located error. CS.20 partial, CS.22 yes (buffer, state, resource through handles). test_bc_forall.py 15. Fixed test_cuts.py's refused-construct example (`repeat { A a; a; }` runs since 4c2; now `A a; a; a;`). Checks: full tests/unit (3 ranges + dbg_daemon) and integration 1548. |
| 4h generic constraints in activities | GC.13, GC.14, RZ.16, X.13, GC.11 | 2026-12-03 (4h1): `d1;` naming a zero-parameter generic or `dynamic` constraint is an activity constraint at that point (ast2ir `_generic_constraint_stmt`). In a `select`, a branch whose own constraints cannot hold over later traversals is pruned (be-bc activation `_unsat_blocked`), and the action tree adds "one branch's constraints hold" before the select as lookahead (ir-core `_select_lookahead`). GC.13, GC.14, RZ.16, X.13 yes. test_activity_generic_constraints.py 7 (calibrated with `select-no-prune`, `no-lookahead`). Integration 1555, be-bc 653. 2026-12-03 (4h2): recursion gated by a non-random expression is unrolled at elaboration (ast2ir `_instantiate_generic`: arguments substituted, if/implication gates folded by `_fold_constant_gates`); a recursion that does not end within 64 levels, or a random argument at the gate, is refused. GC.11 yes. test_generic_constraints.py +5 (calibrated by disabling the fold). Integration 1560. |
| 4i scheduling constraints | SC.6, SC.7, SC.4, X.24 | 2026-12-03: a target never traversed is dropped, and a constraint left with at most one traversed target holds vacuously (ir-core `traversed_names`, `live_target`); a `sequence` target inside an `if`/`select`/`match`/sequence-block member orders that whole member (`_branch_names`). SC.7, SC.4 (trace: both members spawned in one fork before either body), X.24 yes. SC.6 stays refused with a clearer message; design "Scheduling constraints across compound actions" below. test_sched_constraints.py 15 (SC.7 tests calibrated: 11 fail with the change disabled); test_activity_ir_registry.py: two vacuous constraints now lower. Integration 1575, be-bc 653. |
| 4j struct, flow and resource exec blocks | EXEC-KIND.2b, RZ.22, ST-RAND.5, DT-STRUCT.9, EXEC-KIND.5b, EXEC-ORD.3 | 2026-12-03 (4j1, solve execs): a struct attribute's and an output flow object's pre_solve/post_solve run in the action's block, top-down in field order, each in its own scope (ir-core lower.py `solve_exec_stmts`, `_solve_exec_stmts`); `randomize` runs its struct targets' blocks around the solve (be-bc procedural.py `_randomize_solve_execs`; Ex 150 order exact). Note: the LRM orders post_solve top-down too, not bottom-up. Resource objects' blocks refused, located. DT-STRUCT.9, ST-RAND.5 yes; RZ.22, EXEC-KIND.2b partial. test_struct_exec_blocks.py 12 (all failed before). Integration+matrix struct/refusals 2091, be-bc 653. 2026-12-03 (4j2, run_start/run_end): kept refused; the message now names the object's kind (action, buffer/stream/state/resource object, struct), says why (it runs before the first / after the last exec body of the whole scenario, LRM 22.1, and bc solves as it traverses) and points to the component's block (ast2ir `_body_exec`). EXEC-KIND.5b, EXEC-ORD.3 stay refused; design at the end of this plan. test_run_start_end.py 12 (11 failed before). Integration 1599 pass, matrix refusals 384. |
| 4k binds | FLOW.11, POOL.9, POOL.8, ACT-BIND.4 | 2026-12-03 4k1: POOL.8 open range runs (pools.py `_OPEN`); inferred producers in array elements fixed. FLOW.11, POOL.9, ACT-BIND.4 open (since closed). 2026-12-03 4k2a: per-element pool binds parsed and in the pool table (`pool_of(elem=k)`); lowering refuses them, located; flow-object reference arrays crash on bc (4k2b). 2026-12-03 4k2b1: flow-object arrays lowered per element; buffer output arrays and one-element input arrays run on bc; state arrays on one pool stay refused (9.3.4); a buffer input array of 2+ refused, located (4k2b2). 2026-12-03 4k2c: element binds used by the lowering (`_ref_pools(elem=)`); LRM Ex 116 runs; state arrays checked per element (two elements on one pool refused); POOL.9, FLOW.12 yes. 2026-12-03 4k2b2a: an action picks several buffer objects (`input b_s x[2]`, two inputs): be-bc `_combos` tries distinct objects first, then shared, 256 at most; the `_pick` refusal dropped; an `==` tie on such a node refused; the C engine refuses it at load (`ZBC_HALT_PICKS`). FLOW.10 yes. 2026-12-03 4k2b2b: a producer is inferred per element of a buffer input array (ir-core shapes: one shape port per element `x[i]`); a second producer for another element of the same node (be-bc shape_infer arranges once per node and input). 2026-12-03 4k3: an activity bind names one element of a flow-object array (`a.x[1]`, `p.o[2]`): constraints `_aggregate_compare` falls back to the index path; action_tree `_leaf_ref` binds the element ref, so the others still pick or infer. FLOW.11 yes; a whole-array bind stays refused. 2026-12-03 4k4: a compound's input passed on to its child (`bind i c.i`) no longer counts as bound in action_tree `_binds`, so its context picks, infers or binds it (it was read free before). ACT-BIND.4 yes. |
| 4l `instance ref` (3.1) | COMP.22, COMP.23 | 2026-12-03: an action runs in a component its context reaches through an `instance ref` field, and pool binds follow the referenced instance (LRM 3.1 9.1.5.3 examples). pssc ast2ir keeps the qualifier as field pragma `pss_instance`; ir-core comp_tree `instance_refs`/`ref_contexts` read ref targets from top-level `init_down`/`init_up` assignments; action_tree `_candidates` adds them (`_ref_candidates`; negative offsets, py/image/C run them). Refused, located: a target set under control flow, a ref back to its holder (9.1.5.3 b), refs that differ between the context's instances. Plain `ref`, null refs and `instance list<ref>` are not contexts; a 2-ref cycle is not refused. COMP.22, COMP.23 yes, COMP.25 partial. test_instance_ref_context.py 13. Integration 1678, be-bc 653, doc tests 2 baselines. |
| 4m override, extension, dispatch | ACT.9, EXT.8, OVR.6, INH.9 | 4m1 2026-12-03: a handle traversal of an override action with several candidate types dispatches: pssc action_override.py `_VirtualDispatch` turns `h;` into a `select` over hidden handles `h__<action>` (weighted by instances), and retypes `h` itself to one candidate; a reference to `h` outside its traversals, a handle array, a labeled `do` or a `comp ==` steer is refused. ACT.9 stays partial. test_bc_override.py +3 (32). Integration 1678, be-bc 653. 4m2 2026-12-03: an `extend` written in a component body runs (Ex 251 on bc); pssparser applies the 17.3 rule to it (target must be the component's own type) and reports Ex 250's illegal line, a package's type or another component's at the `extend` (PSS005). pssc ast2ir `_body_extend`/`_body_extend_enum`. EXT.8 and EXT.12 yes. test_bc_nested_extend.py 7 (calibrated); pssparser 9350 pass. 4m3 2026-12-03: an override reaches a struct field inside a struct (OVR.6): pssc action_override.py `build_struct` gives the containing struct a per-use copy `<W>__ovr<N>` with the field retyped (bases too); `instance w.s with S3` paths walk struct fields. OVR.6 yes. test_bc_override.py 35 (refusal test replaced by 4 run tests, calibrated). Integration 1678, be-bc 653. 4m4 2026-12-03: `comp.foo()` dispatches at run time on the instance's type (INH.9, Ex 241): ir-core comp_tree.py gives a component type whose functions are overridden a hidden `$type` slot (`tags_at`), set by `$comp_init` at construction; be-bc procedural.py `_type_dispatch` branches on it. INH.9 yes. test_bc_comp_dispatch.py: refusal test replaced by 3 run tests (calibrated). Integration 1680, be-bc 653. Row closed. |
| 4n joins: test the join | ACT-JOIN.4, ACT-JOIN.5, ACT-JOIN.6 | 2026-12-03: test_bc_join_semantics.py (23, calibrated) checks where the next statement starts for `join_none`, `join_first(0/1/2)` on `parallel` and `schedule`, on pyvm, image and C. Fixed: a satisfied `join_first` cancelled the branches still running (be-bc vm.py `_complete`, rt-eng zbc_interp.c halt); they now run on until the containing sequential block's closing join (LRM 11.3.6 d). C: a completed child leaves the parent's `children[]`; a completing parent detaches live children. be-bc/rt-eng cancel tests rewritten. ACT-JOIN.4/5/6 yes. Integration 1703, be-bc 653, rt-eng 373 (+ baselines), native session 100. |
| 4o slices and collections | CS.26, EX-CON.7, ACT-CF.7, ACT-INIT.3, ACT-INH.5 | 2026-12-03 (4o1: CS.26, EX-CON.7): test_bc_slice_bounds.py (12, calibrated): `unique arr[lo..hi]` and `v in arr[lo..hi]` with random bounds expand to per-element constraints guarded by the index (IRC `constraints.py:_slice_guarded`), on pyvm, image and C; an empty constant slice makes `unique` vacuous and `in` false. 2026-12-03 (4o2: ACT-CF.7): a foreach over a set runs in insertion order (BC `_lower_foreach_coll`, IRC `list_elem_domain` takes a set), on pyvm; image and C refuse it as for a list; a set with an index is refused, located; a map stays refused, located (use a list of its keys: keys and values as solve inputs is new interp and C work). 4o3 2026-12-03: nested initializers pinned; label paths from the action's constraints and `super.L` run. |
| 4p inference combinations | INF.5, X.14, X.15, X.24 | done 2026-12-03: calibrated (`pssc run` of the corpus stream model failed: "stream input 'i' of 'pss_top::receive': its action is traversed nowhere"). Chose to keep every action exported: a root's stream end with no partner is a located FlowProblem (ir-core `action_tree._stream_pairing`), refused at the entry's first solve, now also for a root in no cone (be-bc `Activation.refuse_problems`, `ops_orch._op_solve_node`). X.24 was already yes. Test: test_bc_stream_infer_cli.py (sequence, schedule, parallel, replicate; buffer in schedule; root refusal) |
| 4z P4 close | -- | done 2026-12-04: unit (2962 + 214 + 119 + 205 + 5 pass; fails only the two known doc-reference baselines, not ours), compliance (2769 pass, 20 skip, 395 xfail), matrix (2885 pass, 125 xfail), integration (1742 pass, 4 skip, 7 xfail), golden and located (50), be-bc (653). The release `.zbc` snapshot moved for 4 models with component overrides or virtual component calls (4m4a's run-time dispatch) and is regenerated. Re-survey: every cited test of the 57 IDs in rows 4a-4p exists (checked by script from the Evidence columns) and passed in the runs above; two INF.5/X.15 cites named tests since renamed by the cut-points work and are corrected. Assembled counts on bc: 39 `no`, 39 `partial`, 86 `untested`, 152 `refused`. `SURVEYED` in assemble.py stays at d34d561 until the owner's next commit |
| 5b flow and resource object covergroups | COV-SMP.2, COV-SMP.3, COV-COL.3, COV-CMB.12 | 5b1 done 2026-12-04, calibrated (the buffer model was refused at the covergroup's line before): flow object covergroups sampled in the producer's end-of-action sample, re-rooted on the output (be-bc `_flow_covergroups`; arrays per element; inferred producers too); refusal kept for resources. COV-SMP.2 `yes`. 5b2 done 2026-12-04, calibrated (refused before): a locked or shared resource's covergroups are sampled when each claimer starts, after its solve (be-bc `claim_covergroups`); once per claim, not once per instance as LRM 18.6 Table 23 says (no per-instance run-time flag); refusal lifted. COV-SMP.3 `partial`. 5b3 done 2026-12-04, calibrated (collected per producer output before): with `per_instance = true` a flow or resource object's covergroup is collected per pool (`pss_top.b1_p.cs`, Ex 184), chosen by the producer's or claimer's component instance (ir-core records each output/claim's pool path; be-bc one COVG per pool, pyvm redirects the sample); bc infers one `P_a` in Ex 184, so 1 sample, not the LRM's 10. COV-COL.3, COV-CMB.12 `yes`. Open: C engine and SV VM image collect per type |
| 5c struct covergroups in every context | COV-SMP.5 | done 2026-12-04, calibrated (a non-`rand` struct field reported no covergroup before): be-bc `_struct_covergroups` takes every struct field, `rand` or not, skipping flow/resource refs and flow-object types (left to `_flow_covergroups`); an action's non-rand struct samples at completion (an `exec body` value is seen), a struct in a flow object with its producer, in a resource with each claimer. COV-SMP.5 `yes`. Test: test_cov_flow_objects.py `test_non_rand_struct_is_sampled_with_its_context`; test_pssunit_cov_ucis.py updated (`fixed` now sampled); docs/coverage.rst struct paragraph rewritten |
| 5d per-instance collection | COV-OPT.5, COV-COL.2, COV-CMB.3, COV-CMB.4, COV-COL.1 | 5d1 done 2026-12-04, calibrated (Ex 185 was refused at the option's line before): refusal lifted in A2I `_cov_options`; be-bc `per_instance_covgs` adds one COVG per named tree node (`entry.a1.cg`, `type` = the per-type one, `at` = root/node/per-type id) and the pyvm `COV_SAMPLE` redirects by the frame's node. Chosen over passing the node path in `COV_SAMPLE`: the sample, trace and binner formats stay as they were. A `do` traversal stays per type (LRM 18.7.2, not the anonymous site's own path). UCIS files an instance under its type's component. COV-OPT.5, COV-COL.2, COV-CMB.3/4 `yes`. 5d2 done 2026-12-04, calibrated (the report had no type totals before): `pssc cov report` adds `types`, each covergroup type with instances graded over its own collection and its instances' (Ex 185 `A::cg` 14; `cg_t` = `A::cx` + `A::cy`); a separate view, not folded into `A::cg`, because Ex 185 places the 10 `do A` samples alone in the per-type collection; `.cdb` carries `pssunit.type` for every typed instance. COV-COL.1 `yes`. Open: C engine and SV VM image collect per type |
| 5e options | COV-OPT.3, COV-OPT.4, COV-OPT.6, COV-OPT.7, COV-OPT.10 | 5e1 done 2026-12-04, calibrated (dropped before): `option.name` reaches the report as the instance's `options.name` (be-bc `covg_doc`), keyed still by its unique path; `pssc cov report` prints it with the path and its JSON gives `label`; the `.cdb` keeps it (`pssunit.label`). COV-OPT.6 `yes`. 5e2 done 2026-12-04, calibrated (last value won before): an option set twice in one covergroup, coverpoint, cross or `with` is a located error (ast2ir `_cov_options`); a `with` over the type's setting still overrides. COV-OPT.10 `yes`. 5e3 done 2026-12-04 (tests only; the behaviour was there): one test pins point `weight` in the score (0 drops a point), covergroup and coverpoint `auto_bin_max`, and `comment` on covergroup, coverpoint and cross. COV-OPT.3/4/7 `yes`. |
| 5f warnings: overlap and value resolution | COV-OPT.8, COV-BIN.18, COV-BIN.17, COV-BIN.15 | 5f1 done 2026-12-04, calibrated (the option was dropped before): `detect_overlap` reaches the IR coverpoint (`CoverpointDef.detect_overlap`, set or inherited from the covergroup); be-bc `covg_doc` warns (`CoverageWarning`, a Python warning located `file:line:`, as `ClaimEscapeWarning`) for each pair of overlapping `bins`, at the later one. COV-OPT.8 `yes`. 5f2 done 2026-12-04, calibrated: a bin value outside the coverpoint's type warns (`CoverageWarning`, one per element, located); a singleton is left out, a range is cut to the domain (Ex 180 as the LRM says); a bin left empty is marked `empty` and matches nothing. COV-BIN.17/18 `yes`. 5f3 done 2026-12-04, calibrated: a `bins` bin with no values left (outside the type, or all ignore/illegal values) is left out of the report, score and crosses (be-bc `_Point._drop_empty`); all-empty declared bins get no automatic bins. COV-BIN.15 `yes`. 5f4 done 2026-12-04, calibrated (a warm daemon printed none, and in-process ones came as raw Python warnings): the runner keeps the lowering's coverage warnings with the image (`runner._Image.warnings`) and prints them each run as `file:line: warning: ...` on stderr, in `pssc test` (also through the daemon, which reuses the image) and `pssc run`. Row closed. |
| 5g bins and crosses | COV-X.6, COV-CP.5, COV-BIN.4 | 5g1 done 2026-12-04, tests only (already worked), calibrated (dropping crosses from be-bc `illegal_hits` fails it): a hit on a cross's `illegal_bins x = <cross> with (...)` fails `pssc test`, with or without `--cov`, as `t.pss:<line>: illegal bin 'bad_x' of cross <cg>.x hit N time(s)` (`test_illegal_cross_bin_hit_fails_the_test`). 5g2 done 2026-12-04, calibrated: pssparser's builder (`mkCovergroupCoverpoint`) reports an unlabeled coverpoint whose target is not a reference as PSS050 at the expression, `coverpoint on expression 'a+1' requires a label (15.3.1)` (pssparser `test_coverpoint_label.py`; pssc `test_unlabeled_expression_coverpoint_is_a_located_error`). 5g3 done 2026-12-04, calibrated: pssparser `ExprOpenRangeValue` gains `single` (set from the `..`; ast/expr.yaml, AstBuilderInt, TaskCopyAst); ast2ir `_translate_coverpoint_bins` reads it, so `bins hi = [12..]` runs to the type's top and 13 hits it (`test_open_range_bins_run_to_the_type_bounds`). COV-BIN.4 yes; `SILENT` in assemble.py empty. |
| 5z P5 close | -- | done 2026-12-04: unit (3664 + 214 + 119 + 205 + 5 pass; fails only the two known doc-reference baselines and the stale `test_ir_types` typedef-in-component case, all pre-existing), integration 1750 + 4 skip + 7 xfail, compliance 2769 + 20 skip + 395 xfail, tests/progseq 4182 + 126 xfail (11 non-matrix fails, all pre-existing, failing on HEAD too), be-bc 653. Re-survey of 5a-5g: 24 IDs, 40 cited tests present. `docs/coverage.rst` adds flow/resource object sampling and the unlabeled-expression error; f-coverage.md gaps list current, two `supported` statuses normalised to `yes`. assemble.py: "Silently wrong today" is None.; bc 861 yes, 37 partial, 144 refused, 33 no, 81 untested. |

## Rules

Every rule of `pss-features-p1-p3-plan.md` § Rules applies: git, pyvm only
(the C engine gets at most a guard that refuses at load), files that are
not ours, logs, Python, a row moves with its evidence, matrix xfails, owner
rulings and the tests to run. The changes and additions:

- **Calibration applies to every step.** A test that shows a behaviour
  change must fail on today's code. Write it, see it fail, then fix. Record
  the failure in the step's status cell in one line.
  - A step that only adds tests (4n, the `untested` rows) records instead
    what a deliberate fault made fail, as 1-i and 5a do.
- **Fix, or refuse with a location.** The target for each row is `yes`. If a
  row turns out to be more than a step (it needs the planner, a new opcode
  or a new IR form), do the following:
  - keep or add a located refusal, with a test;
  - mark the row `refused`;
  - write the missing design in a short section at the end of this file;
  - put `partial: <what is left>` in the step's status cell, and go on.
- **Do not leave a wrong reason.** Several refusals today give the wrong
  reason, for example "not instantiated" for an `instance ref`. Any refusal
  that stays must say what is actually unsupported.
- **pssparser.** It is in `packages/pssparser`, and changes to it are in
  scope for 5g. An AST schema change (`ast/*.yaml`) needs a rebuild from
  scratch: remove the build directory, then re-run cmake and make (AGENTS.md,
  § Changing the AST). Run pssparser's own suite after the change. If the
  rebuild cannot be made to work, mark the row
  `blocked: needs pssparser AST change` and go on.
- **Corpus.** Never edit a corpus model. Write a new test that a corpus case
  cannot distinguish in pssc's own tests.
- **Rulings that stay.** R13 (component writes from target code), integers
  wider than 64 bits and target templates are outside this plan.

Abbreviations: **IRC** = `packages/zuspec-ir-core/src/zuspec/ir/core/xf/pss_lower`,
**BC** = `packages/zuspec-be-bc/src/zuspec/be/bc`, **A2I** = `src/pssc/ast2ir.py`,
**SOLV** = `packages/zuspec-solver/src/zuspec/solver/translate/walk.py`,
**MX** = `tests/progseq/matrix`.

## 0. Baseline housekeeping

- In `pss-features-plan.md`:
  - Replace the "What remains" counts with today's assembled counts. On bc:
    54 `no`, 45 `partial`, 95 `untested`.
  - Add a status-log entry for the P3 close.
  - Add one for this plan.
- Read `docs/design/pss-features-assessment.md`. It is the snapshot this
  plan was made from.

## 5a. Sample an action's covergroups when it completes (COV-SMP.1, COV-CMB.6)

Owner, 2026-12-03: coverage must be sampled **after the body runs**. LRM
15.6/16: an action's covergroup is sampled when the action completes, which
is after `exec body` for an atomic action and after the activity for a
compound one.

- **Today:** BC `lower/coverage.py:with_cov_sample` (about line 99) puts the
  `cov_sample` marker after the last `post_solve`, else after the solve.
  `driver.py:622` applies it. `orchestration.py` lowers the marker through
  `lower_cov_sample` to `COV_SAMPLE`.
- **Do:** put the marker at the end of the coroutine body, after `exec body`
  and after an activity that is lowered inline (`ScInvoke`, `ScSpawn` and
  `ScJoin`).
  - A `return` in `exec body` emits a bare `RET` (`lower/procedural.py`, about
    line 5423) and would skip the sample. Make every exit sample exactly once,
    either by branching to a common epilogue or by sampling in the frame's
    completion. `_with_body_check` (`driver.py`, about line 336) already
    inserts after the last body, so follow its pattern.
  - Struct covergroups sampled with the action (5c) move with it.
  - An action that does not complete (an error, an unfinished entry) is not
    sampled.
- **Check every host:**
  - The SV bench writes `cov` records from the same `COV_SAMPLE`, so it
    follows automatically. Confirm it with `test_sim_tb.py -k cov`, or
    whichever sim test covers coverage.
  - The native C engine needs no change beyond running the same image. If its
    test differs, mark it `native_xfail`.
- **Docs:** rewrite `docs/coverage.rst` at about lines 202-205 (and 316, if
  that line describes the same runtime) to say "when the action completes,
  after its body and activity".
- **Tests:** pin both cases, each failing on today's code:
  - an atomic action whose `exec body` assigns the covered field;
  - a compound action whose child's body sets a field that the parent's
    covergroup reads through a handle, or whose activity changes a field of
    the parent.

  Also add a `return` in the body before the end. The sample count stays one
  per traversal.

  `test_covergroup_native.py::test_covergroup_sampled_after_post_solve_on_bc`
  asserts `solve < sample`, which still holds; rename it to say "after the
  body". Corpus `cov.action_cg_post_solve.001` must still pass, because its
  body does not write `y`.

## P4. Activities and constraints

**4a. `replicate` in `parallel`/`schedule`, and labels** (ACT-REP.6, ACT-X.13, ACT-REP.5, ACT-REP.4)
- **Where:**
  - IRC `lower.py:_check_no_replicate_branches` (about line 794) refuses it.
  - `_expand_select_replicates` (about line 214) and `_replicate_branches`
    (about line 241) already expand a replicate in a `select`.
  - A2I `_translate_activity_stmt` (about line 3186): `ActivityReplicate.label`
    holds only the `R[]` iteration label.
  - `R[1].x` from outside fails in SOLV `_expr` with ExprAttribute, because
    the resolver in IRC `action_tree.py` never maps `label[i].field`.
- **Do:**
  - Generalise the select expansion to `ActivityParallel.stmts` and
    `ActivitySchedule.stmts`: a constant-count replicate becomes N branches.
    Then drop the check.
  - Add a statement-label field beside the iteration label.
  - Resolve `R[i]` to the i-th expanded node.
  - A non-constant count in `parallel` stays refused, located.
- **Test:**
  - The LRM 11.6 examples: `parallel { replicate (3) A; }` gives 3 concurrent
    branches (check the overlap in the trace, not only the count).
  - `L: replicate` is reachable by `L`.
  - A `with` on `R[1].x` holds over 20 seeds.

**4b. Multi-dimensional handle and component arrays** (ACT-HARR.4, COMP.5; 3.1)
- **Where:**
  - A2I `_translate_handle_traversal_at` (about line 3484) refuses more than
    one subscript (about line 3503).
  - IRC `comp_tree.py:CompLayouts._build` (about lines 308-329) and
    `channel_leaves` handle only one `DataTypeArray` level.
- **Do:**
  - Lay out nested arrays row-major, with keys `f[i][j]`.
  - Traverse an element (`a[1][0]`) or a sub-array (`a[1]`, all of its
    elements).
  - Make component arrays nested in the same way: traversal candidates, binds
    and `comp` dispatch.
- **Test:** Ex 49 (`codecs[3][2]`). An `A a[3][2]` with element and sub-array
  traversals, checked against the trace.

**4c. Several activities, and activity data fields** (ACT-DECL.2, ACT-INH.1, ACT-DECL.6)
- **Where:**
  - A2I `_body_activity` (about line 2337) refuses a second activity.
  - IRC `lower.py:_check_field_decl` (about line 1019) refuses an `action`
    data field.
- **Do:**
  - Combine an action's activities, including any from `extend`, into one
    implied `schedule` (LRM 11.2, Ex 117).
  - For an activity data field (`action bit[4] n; n;`), traversing it
    randomizes the field in the parent's cone. It has no node of its own. Read
    LRM 11.3.4 first.
- **Test:**
  - Ex 117: both activities run, under schedule semantics.
  - A data-field traversal is randomized again on each traversal (several
    values over seeds) and obeys its constraints.
  - Pin the extension-only case that runs today.

**4d. Structured constraints in `with` and activity constraints** (ACT-TRAV.5, CS.9, CS.10, CS.21)
- **Where:** A2I `_constraint_exprs` (about line 3653, the refusal at about
  line 3680) and `_inline_constraint_exprs`. These carry a `List[Expr]`. The
  `forall` refusal in a `with` is at A2I about line 4927.
- **Do:** carry constraint statements (`if`/`else`, `foreach`, `forall`) into
  inline `with` blocks and activity `constraint` statements. The simplest
  route is the IR the type-level blocks already use. Resolve paths as
  `TypeExprRefTraversed`, not `self` (LRM 13.1.4).
- **Test:** for each of `if`, `if-else`, `foreach` and `forall` in a `with`,
  the constraint holds over 20 seeds, and its untaken branch is free.

**4e. Soft and dist under conditions** (CS.46, CS.54, CS.53, X.3)
- **Where:**
  - IRC `constraints.py:_stmt_to_constraints` (about line 357),
    `refuse_soft_dist` and `expr_to_constraints`.
  - SOLV `_add_soft` (about lines 1081-1098) and `_soft_priority` (about line
    285).
- **Do:**
  - Treat `if c { soft e }` as `soft (c -> e)`. A `foreach` unrolls to one
    soft per element, ranked in iteration order (LRM 13.1.12), with the later
    element winning.
  - Treat a `dist` under `if` or an implication the same way (13.1.11).
- **Test:**
  - Every priority case in the LRM examples for 13.1.12.
  - `dist` under `if`, distribution checked over 200 seeds.
  - Pin CS.53 (`dist` ranks below soft) and X.3 (`default` discards a
    conflicting soft).

**4f. Soft over a flow binding** (CS.45, X.4)
- **Where:** BC `interp/activation.py:solve`. The candidate loop is at about
  lines 2140-2165 and the "no object output ... satisfies" error is at about
  line 2180. The candidate's slots are pinned, so the input's soft acts as
  hard.
- **Do:** pick a candidate with the input's soft constraints relaxable. A
  candidate that violates only soft constraints is acceptable. Rank them by
  LRM 13.1.12: the output's soft (the producer, which solves earlier) wins
  over the input's.
- **Test:** the probe from CS.45, run over seeds.

**4g. `forall`** (CS.20, CS.22)
- **Where:** A2I `walk` inside the forall translation (about line 4909; the
  anonymous traversal is refused at about line 4923), `_forall_type_handles`
  and `_forall_collection_from_type`.
- **Do:** include anonymous traversals (LRM 13.1.9). Add tests over
  flow-object, resource-object and state-object types.
- **Test:** a `forall` reaches a `do A` and a handle `A a` alike, and a
  buffer `forall` constrains every produced object.

**4h. Generic constraints in activities** (GC.13, GC.14, RZ.16, X.13, GC.11)
- **Where:**
  - A2I tags generic constraints (`_is_generic_constraint`) and filters them.
  - Today an activity statement `d1;` is lowered as a traversal and fails with
    "does not name a lowered action" (IRC `lower.py:_traversal_target`, BC
    `lower/orchestration.py`).
  - Recursion: A2I `_report_recursion` (about line 4459).
- **Do:**
  - Recognise a statement that names a generic constraint (or a deprecated
    `dynamic constraint`) and turn it into an activity constraint at that
    point. In a `select` branch, it applies only when that branch is taken
    (Ex 185).
  - Unroll legal recursion that is gated by a non-random expression (Ex 140),
    up to a bound. Beyond the bound, refuse with a location.
- **Test:**
  - Ex 185 over seeds: each branch's constraint holds when that branch is
    taken.
  - RZ.16's lookahead, calibrated with `lookahead=False` as the activation
    rules require.
  - Ex 140.

**4i. Scheduling constraints** (SC.6, SC.7, SC.4, X.24)
- **Where:** IRC `action_tree.py:schedule_order` (about line 460). It accepts
  only a one-segment path naming a member of the same schedule, and refuses
  anything else (about line 482).
- **Do:**
  - SC.7: a handle that is never traversed, or sits in a branch not taken,
    satisfies its constraint vacuously. This should be small; do it first.
  - SC.6 (Ex 169): relate sub-actions of compound members, and members of
    different blocks. This needs ordering across the tree. Write the design
    first, as a section at the end of this file. If it needs the planner
    (`xf/plan`), implement it only if the design is under a step's size.
    Otherwise refuse with an accurate message.
- **Test:**
  - SC.7's probe.
  - SC.4: members start together. Check start events in the trace.
  - Ex 169, or its refusal.
  - X.24: inference combined with a scheduling constraint.

**4j. Exec blocks of structs, flow objects and resources** (EXEC-KIND.2b, RZ.22, ST-RAND.5, DT-STRUCT.9, EXEC-KIND.5b, EXEC-ORD.3)
- **Where:**
  - IRC `constraints.py:_struct_sites` (about line 290) refuses solve execs.
  - A2I `_EXEC_FUNCS` (about line 1959) allows `run_start`/`run_end` on
    components only.
- **Do:**
  - Run a struct's or flow/resource object's `pre_solve` and `post_solve`
    from the owner's solve, in the order of LRM 13.4/Ex 178:
    - pre_solve top-down;
    - post_solve bottom-up;
    - nested structs in field order;
    - `randomize s` runs the blocks of `s`.
  - `run_start`/`run_end` in actions and objects run in scheduling order
    (LRM 22.1, EXEC-ORD.3). If that needs the planner, refuse it with an
    accurate message and record the design.
- **Test:** Ex 178's printed order, and a `post_solve` in a buffer type that
  reads the solved values.

**4k. Binds** (FLOW.11, POOL.9, POOL.8, ACT-BIND.4)
- **Where:**
  - IRC `action_tree.py:_binds` (about line 1831) requires exactly two refs.
  - A2I `_bind_target_paths` (about line 2881) refuses a reference range,
    including the open range `mem[1..]`.
  - The pool rules are in IRC `pools.py`; do not fold binding anywhere else.
- **Do:**
  - Bind one element of a flow-object array in an activity (Ex 67).
  - Explicitly bind to one element of a reference array (Ex 133).
  - Make the open range run to the array's end (Ex 131).
- **Test:** each example. Also ACT-BIND.4's compound-input-to-child-input
  direction.
- **4k2 design (POOL.9, FLOW.12; Ex 116):** three parts.
  - 4k2a (done): A2I keeps a constant index on the pool path
    (`_bind_pool_path`: `['gfx[0]', 'power_state_var']`) and records
    `a.gfx_state[0]` per element (`_bind_target_paths`). IRC `pools.py`
    `pool_of(inst, action, field, elem=k)` takes element binds; without
    `elem` they are not seen, and `elem_bound()` says one exists.
    `action_tree._ref_pools` refuses such a field (located) until 4k2c.
  - 4k2b: a flow-object reference array runs at all. Today `input b_s
    x[2]` (buffer) dies with KeyError `'0.v'` and a state array with
    KeyError `'v'`, even on one pool and not refused (the STATE_ARRAY
    check of `flow_checks.py` is not reached on this path). The leaves of
    `x` are named per element; `_state`/`_pick` key `by_name` by the
    whole field's leaf names. Lower each element as its own reference:
    a state element reads the pool's current object (on one pool every
    element reads the same object: legal, so drop the STATE_ARRAY
    refusal for inputs); a buffer element is its own pick or bind.
    Done (4k2b1, 2026-12-03): `action_tree._ref_elems` splits the
    leaves per element (as `_claims` does), and `_state`/`_pick`/the
    buffer outputs take the element's ref (`x[0]`) and type. The
    STATE_ARRAY refusal stays, for inputs too: LRM 9.3.4 says "each
    object reference must be bound to a different state pool". 4k2b2a (done):
    a node takes every pick, searched together (be-bc
    `Activation._combos`). Open (4k2b2b): an element's producer is not inferred (shapes have no port for an
    array field: `_shape_nodes` `me.port(f.name)`).
  - 4k2c: the per-element pass asks `pool_of(..., elem=k)` in
    `_ref_pools` and in the other `pool_of` callers (`flow_checks.py`,
    `icl.py`, `infer.py`, `shapes.py`) when `elem_bound()`; drop the
    `_ref_pools` refusal. Test Ex 116 end to end in
    `tests/unit/integration/test_bind_forms.py` (replace
    `test_a_per_element_bind_of_a_reference_array_is_refused_located`).

**4l. `instance ref`** (COMP.22, COMP.23; 3.1)
- **Where:** IRC `action_tree.py:_candidates` (about line 1090) gives "not
  instantiated in the subtree" for Ex 53. Candidates come from `comp_tree.py`
  (`candidates`, `dispatch`).
- **Do:** read LRM 9.1.5 first.
  - A traversal through an `instance ref` field takes the referenced instance
    as its context.
  - A static pool bind does not reach through the reference (Ex 54).
- **Test:** Ex 53 and Ex 54 (the bind is not applied), on the trace.

**4m. Override, extension and dispatch** (ACT.9, EXT.8, OVR.6, INH.9)
- **Where:**
  - `src/pssc/action_override.py:_refuse` (about line 653) refuses a handle
    whose override action has more than one candidate type.
  - (done, 4m3) `_check_struct` refused a struct field inside a struct.
  - A2I's body-element table refuses `extend` in a component (about line
    2105).
  - (done, 4m4) BC `lower/procedural.py:_one_override` refused dispatch
    between base and derived instances.
- **Do:**
  - Dispatch on the instance the traversal lands on: a candidate set by
    component type, chosen when the context is fixed.
  - Allow a nested `extend` in a component, and diagnose the illegal Ex 250
    case.
  - Override a struct field nested in a struct.
  - Dispatch `comp.foo()` at run time on the instance's type.
- **Test:** Ex 61 with two candidate types, Ex 250 and 251, a nested struct
  override, and Ex 241 with base and derived instances.

**4n. Joins: test the join** (ACT-JOIN.4, ACT-JOIN.5, ACT-JOIN.6)
- **Where:** these are already lowered (BC `lower/parallel.py`; runtime in
  `interp/ops_orch.py:_op_join`). Only the tests are weak.
- **Do:** write tests that check the join semantics:
  - `join_none`: the next statement starts before the branches finish.
  - `join_first(N)`: the next statement starts after N branches finish, and
    the rest keep running.
  - `schedule join_*`: likewise.

  Use `wait_time` delays, or interleavings visible in the trace. Calibrate by
  breaking `_op_join` on purpose. If a test fails, fix it.

**4o. Slices, collections, initializers and `super.` paths** (CS.26, EX-CON.7, ACT-CF.7, ACT-INIT.3, ACT-INH.5)
- **Where:**
  - IRC `constraints.py:_unique_elements` (about line 430) refuses random
    bounds and the empty slice.
  - BC `lower/control.py:_lower_foreach_coll` (about line 86) refuses a set or
    a map.
- **Do:**
  - Random bounds: expand to guarded per-element constraints over the whole
    array, `(lo <= i && i <= hi) -> ...`.
  - An empty slice holds vacuously.
  - Activity `foreach` over a set or map iterates by position, with a key list
    for a map.
  - ACT-INIT.3: test the nested struct path at run time.
  - ACT-INH.5: `super.L.a.x` paths.
- **Test:** each row's form over seeds.

**4p. Inference combinations** (INF.5, X.14, X.15, X.24)
- **Where:** `pssc test`/`pssc run` lower with every action exported
  (`src/pssc/testing/bc_session.py`, IRC `lower.py:_auto_exports`). An action
  exported alone has no stream partner context.
- **Do:** make stream inference work for every export, or skip auto-exporting
  actions that only serve as stream partners. Report which one you chose.
- **Test:**
  - INF.5 and X.15 through `pssc run`, with every form (`schedule`,
    `parallel`, `replicate`).
  - X.14: a buffer consumer in a `schedule`.

**4z. Close P4.** Run the full suites as 3z did: unit, compliance, matrix,
golden, integration, the located features and be-bc. Then:
- re-run `assemble.py`;
- update the status logs in `pss-features-plan.md`;
- check that every cited test of the P4 rows exists and passes.

## P5. Coverage on bc

**5b. Flow and resource object covergroups** (COV-SMP.2, COV-SMP.3, COV-COL.3, COV-CMB.12)
- **Where:**
  - A2I `_flow_covergroup_refused` (about line 2241).
  - BC `lower/coverage.py:_struct_covergroups` already re-roots a struct's
    covergroups into the action's sample.
- **Do:** sample in bytecode, so every host sees it.
  - A flow object's covergroup is sampled in its producer's end-of-action
    sample (from 5a), re-rooted on the output ref.
  - A resource object's covergroup is sampled before the first action that
    references it (find the clause in LRM 16 and cite it in the row). Use the
    claimer's solve point.
  - Collect per pool (COV-CMB.12). Name each instance by its pool path in the
    `covg_id`.
  - Lift the refusal.
- **Test:** Ex 212, a resource covergroup, and two pools of one type
  collected apart.

**5c. Struct covergroups in every context** (COV-SMP.5)
- **Where:** `lower/coverage.py:_struct_covergroups` skips non-`rand` fields
  (about line 54).
- **Do:** follow LRM 19.1/16.
  - Sample a non-`rand` struct field with its action.
  - Sample a struct inside a flow or resource object with that object (5b).
- **Test:** each context.

**5d. Per-instance collection** (COV-OPT.5, COV-COL.2, COV-CMB.3, COV-CMB.4, COV-COL.1)
- **Where:**
  - A2I `_cov_options` (about line 8526) refuses `per_instance = true`.
  - BC `lower/coverage.py:covg_id` keys one COVG per declaration site.
  - The binner (`cov/covergroup.py:bin_samples`) and `ucis.py` name the
    instances.
- **Do:** with `per_instance = true`, collect one instance per action-tree
  path (`entry.a1.cg`, Ex 213), keeping the type rollup.
  - Either give `COV_SAMPLE` the frame's node path, or make one COVG per tree
    node.
  - Choose the cheaper and record why.
  - A `do` traversal has its own path, the anonymous site's.
  - COV-COL.1: the type rollup is summed by pssc's report, not left to the
    reader.
- **Test:** Ex 213, a cross under `per_instance`, and the UCIS output names.

**5e. Options** (COV-OPT.6, COV-OPT.10)
- **Where:**
  - A2I `_COV_OPTIONS` and `_cov_options`. A duplicate is overwritten at about
    line 8533.
  - BC `lower/coverage.py:covg_doc` drops `name`.
- **Do:**
  - `option.name` names the instance in reports and UCIS.
  - Setting one option twice is a located error (LRM 15.7).
- **Test:** both, with the error's line.

**5f. Warnings: overlap and value resolution** (COV-OPT.8, COV-BIN.18, COV-BIN.17, COV-BIN.15)
- **Where:**
  - pssc has no warning channel: ast2ir has only `add_error`, while
    `src/pssc/diag.py:marker(..., severity=...)` exists.
  - The binner's `_ranges` clamps only open ends (`cov/covergroup.py`, about
    line 142).
  - The constant fold is in `lower/coverage.py:_const`/`_fold`.
- **Do:**
  - Add located warnings to the compile: a context `warn`, reported by the
    CLI and in `CompileError.markers`-style output without failing the
    compile. Check how pssparser's warnings reach the user and match that.
  - Warn on overlapping bins when `detect_overlap` is set (LRM 15.5.4).
  - Value resolution (LRM 15.5.6, Ex 208): cast bin bounds to the coverpoint's
    type, drop out-of-range parts, and warn.
  - Exclude empty bins from coverage, and test that.
- **Test:** Ex 208's warnings and hits, an overlap warning, and an empty bin.

**5g. Bins and crosses** (COV-X.6, COV-CP.5, COV-BIN.4)
- **COV-X.6:** pin that a hit on an `illegal_bins` cross bin fails the run,
  with the bin named.
- **COV-CP.5:** an unlabeled expression coverpoint is an error. pssparser
  loses the shape: `AstBuilderInt.cpp:mkCovergroupCoverpoint` (about line
  1220) names it by its text. Diagnose it in pssparser, in the builder or as a
  semantic check, with a location and a pssparser test.
- **COV-BIN.4** (the last silently-wrong row):
  - Add `single: bool` to `ExprOpenRangeValue` in `packages/pssparser/ast/
    expr.yaml` (about line 720). `ExprDomainOpenRangeValue` already has one.
  - Set it in `AstBuilderInt.cpp` (about lines 1186-1203) from the presence
    of `..`.
  - Read it at A2I about line 8668.
  - Rebuild pssparser from scratch (Rules), then remove the entry from
    `SILENT` in `assemble.py`.
  - Test: `bins hi = [12..]` is hit by 13.

**5z. Close P5.** Run the full suites, update `docs/coverage.rst` to describe
what is now supported, re-run `assemble.py`, and update the status logs.
After this the "Silently wrong" section should be empty.

## Designs written during the work

(Steps that turn out larger than a step record their design here.)

## 4f remaining: an inferred producer's soft

In `do C;` (C has `input B i; soft i.v == 9`; the inferred producer P has
`output B o; soft o.v == 7`), shape inference solves the consumer first,
without P's softs, then fits a producer to the object it chose; the result
is 9, not 7. The ranks are already right (the tree gives P's soft the higher
rank). To fix it, the consumer's solve must see the inferred producer's softs
over the object's slots: add the softs of the arrangement's producer shape
(be-bc interp/shape_infer.py `shape_template` now drops them) to the
consumer's problem, with their ranks, or solve the hidden producer node first.
The test is `test_an_inferred_producers_soft_wins` (strict xfail).

## Scheduling constraints across compound actions (SC.6, design)

LRM 16.2.2's example relates sub-actions of two compound members of one
`schedule`: `constraint sequence {sf1.a, sf2.b}` and
`constraint parallel {sf1.b, sf2.b, sf2.d}`, where each `my_sub_flow` runs
`a` then `schedule { b; c; d; }`. v0 refuses it, located, and refuses a
constraint over members of different blocks the same way.

**Why it is more than a step.** Today a scheduling constraint becomes an
order between whole members of one schedule (xf/plan `plan_schedule`), and
each member is one coroutine. Here the order is between statements inside
two different coroutines, each running the same compiled `my_sub_flow`
body. Doing it needs:

1. **Per-instance sync points.** `sf2`'s activity must wait before `b`
   until `sf1.a` has ended, and `sf1.b`, `sf2.b`, `sf2.d` must start
   together. `my_sub_flow`'s code is shared by `sf1` and `sf2`, so the wait
   cannot be compiled into it: the parent must pass, per traversal, a table
   of (statement anchor -> barrier) that the child's statements check on
   entry and signal on exit. That is a new op pair (`ScWait`/`ScSignal` on a
   barrier id from the parent's frame) in be-bc, the C engine and the SV VM.
2. **Planning across the tree.** The parent's plan must check the edges
   against each sub-flow's own order (`sf1.a` before `sf1.b` is fixed by
   `my_sub_flow`'s sequence): the union of the sub-activities' orders and
   the constraint edges must be acyclic, and every `parallel` set must be
   reachable at one instant. That is xf/plan over the flattened tree of
   statements, not over members.
3. **Inference and flow.** Inferred producers inside a sub-flow join the
   same graph, so the cut-point planner must see the constraint edges.

**Size.** (1) alone touches three back ends; (2) is a new planner over
flattened activities. Several steps; left refused until a user needs it.


## run_start/run_end of actions and objects (EXEC-KIND.5b, EXEC-ORD.3, design)

LRM 22.1: an action's or a flow/resource object's (or struct's)
`exec run_start` "is to be executed before any body block of the scenario is
invoked", and `run_end` "after all body blocks of the scenario are
completed"; Table 26 calls them global test exec blocks, restricted to
pre-generation flow. v0 refuses them, located, with that reason.

**Why it is more than a step.** Running them needs every action and object
of the scenario known and solved before the first body runs. bc solves each
action when its traversal is reached (the activity interleaves solve and
run), so at the first body it cannot know which later actions exist, nor
their attribute values. Doing it needs:

1. **A pre-generated scenario.** Solve the whole tree first (the
   cut-point planner's shapes give the structure; `select`, `repeat` counts
   and inferred actions must all be fixed up front), keep each instance's
   solved frame, then run.
2. **Order.** Run each instance's run_start in scheduling order (LRM leaves
   the order between objects to scheduling: an object's after its producer's
   action), then the bodies, then run_end in the same order; components'
   blocks wrap all of it (EXEC-KIND.5).
3. **Back ends.** be-bc, the C engine and the SV VM each need the
   pre-generated mode; today all three are generate-as-you-go.

**Size.** (1) changes the run model for every test; left refused until a
user needs it. The root action alone could run its blocks around its
activity cheaply, but that subset would mislead: a sub-action's would still
be refused, and the same type is root in one test and a sub-action in the
next.
