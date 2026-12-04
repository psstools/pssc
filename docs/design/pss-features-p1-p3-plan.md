# PSS 3.1 features, P1 to P3: implementation plan

Status: ready to hand off, 2026-12-02. No step has started.

This plan carries out phases P1, P2 and P3 of `docs/design/pss-features-plan.md`.
Each step names the rows it moves, where in the code to look, the approach and
the test. The rows are listed in `docs/design/pss-features-work/[a-i]-*.md`,
and their IDs come from there. Each row's Notes say what the survey's probe
showed. The probes were not kept, so a step re-creates its probe from the
Notes as its first test.

The code pointers come from a search, not from fixing the code. Treat them as
places to start, and check each one before changing anything.

## Status

Update this table as each step finishes: put a date and a short result in its
row. A fresh session continues from the first row that is not `done`.

| Step | Rows | Status |
|---|---|---|
| 1a unique slice | CS.25, EX-IN.12 | done 2026-12-02: calibrated (seed 1 gave 2 2 1 0); constant slice expanded in ir-core `_unique_elements`; random bounds/empty slice refused with loc (CS.26 refused, P4). Tests: test_bc_unique.py |
| 1b struct literal `==` in constraints | EX-CON.11, EX-CTX.3 | done 2026-12-02: calibrated (literal: unlocated ExprStructLiteral error; `c.s == {.a=3}`: dropped); ir-core `constraints.py:_literal_compare` (either side, `!=`, nested, `default`). Tests: test_bc_struct_compare.py |
| 1c named constraint shadowing | CS.6, INH.7 | done 2026-12-02: calibrated (struct d_s unsat: both `ca` applied); ir-core `layout.py:struct_functions` shadows by name. Test: test_bc_constraint_shadow.py |
| 1d label paths into named sub-activities | ACT-NAME.3 | done 2026-12-02: calibrated (parent `b1.my_seq.a.x == 7` ignored; `L.a.x` in a `with` unlocated ExprAttribute); ir-core `action_tree.py` exports label paths; also fixed be-bc `activation.py` dropping a `with` on a compound action. Test: test_bc_label_paths.py |
| 1e input equality is object identity | INF.10 | done 2026-12-02: calibrated (Ex 191 in `parallel`: two load_data every seed); ir-core `action_tree.py` `tree.same_objects` from `==` of whole picks; be-bc `activation.py` hoists the tied producer and the partner picks its object; images carry ties (zbc_act flags bit 1). `!=` of handles still on values. Test: test_bc_same_object.py |
| 1f `replicate` in `select` | ACT-REP.7, ACT-X.14 | done 2026-12-02: calibrated (`select { replicate (i : 3) ...; do B; }`: one branch ran A 0 A 1 A 2); ir-core `lower.py` `_expand_select_replicates` expands the IR select in place before the action tree and lowering (copies deep-copied, index substituted); non-constant count and label arrays refused with loc. Test: test_bc_select_replicate.py |
| 1g activity `match` picks at random | ACT-CF.16 | done 2026-12-02: calibrated (`s == 5` vs `[0..5]`/`[5..9]`: A on all 40 seeds); be-bc `lower/control.py` `_lower_match_random`: all predicates up front, with 2+ hits one `urandom_range(0, hits-1)` draw picks the k-th (same on C; determinism.md §3). Constant disjoint choices keep the old if-chain (`_may_overlap`), so release .zbc hashes are unchanged. Test: test_bc_match_random.py |
| 1h traverse-once rule | ACT-TRAV.12 | done 2026-12-02: calibrated (`a; a;` lowered and ran twice); ir-core `action_tree.py` `stmt()` refuses a second traversal of a handle in the same scope and iteration, located, whether or not it has a `with`; a nested block and repeat iterations still reset it. tests/compliance: 0 fail. Tests: test_scope_solve.py (2 cases); two integration tests that traversed a handle twice moved to a second handle / a nested block |
| 1i fine-grained join scope | ACT-JOIN.7 | done 2026-12-02: calibrated (`sequence { parallel join_none { do A; do B; } } do C;` ran `C A B`, labeled or not, and in a `repeat` body); ir-core lowering `_seq_body` ends a sequential block (and loop bodies, the activity) that starts an un-joined branch with a join (`ScJoin`), found also in `if`/`match`/`select` arms; that join waits for all running branches, so an enclosing block's un-joined branch is joined early (only with blocking branches). Same on C. Test: test_bc_join_scope.py |
| 1j string default | DT-STR.1 | done 2026-12-02: calibrated (`string hs;` beside `string w = "zz";` printed `[zz][zz]`); be-bc `lower/context.py` `Lowerer.__init__` seeds `strings` with `""` at id 0. Release .zbc hashes moved (every model's string ids shift by one; snapshot rewritten). Same on C. Test: test_bc_string_default.py |
| 1k shift by width or more | EX-SHIFT.4 | done 2026-12-02: calibrated (a 64-bit `1 << 64` gave 1, `x << 200` was `x << 8`: the count was taken mod 64, at every width); pyvm `interp/ops_proc.py` and C `zbc_interp.c` `SHL`/`SHR` give 0 for an (unsigned) count of 64 or more; be-bc `lower/procedural.py` signed `>>` is now `(x >> n) | (~(~0 >> n) & sign)`, so 64 or more leaves the sign bits. Release .zbc of 3 corpus models with signed `>>` moved (snapshot rewritten). MX strict pyvm xfail removed. Test: test_bc_shift_width.py |
| 1l procedural `match` common type | ST-MATCH.9 | done 2026-12-02: calibrated (`match (x + y)` over `bit[2]` with `int` choices took `def` for 2 + 2, want `four`: the subject was evaluated at its own width); be-bc `lower/procedural.py` `_lower_match` merges the subject's type with every numeric choice (`_pattern_values`), as `in` does, and evaluates the subject at that type; unchanged when nothing widens (release .zbc unmoved). MX strict pyvm xfail removed. Test: test_m_match.py |
| 1m `sub=true` handles | DT-ADDR.2s, DT-ADDR.3s | done 2026-12-02: calibrated (bc added the offset when `sub` was true: chain gave 0x1014, want 0x100c); be-bc `lower/procedural.py` new `_offset_handle`, used by both `make_handle_from_handle` and `_handle_from_claim`: a literal `sub` folds to SUB/ADD, a run-time one moves by `off - 2*sub*off`. Both MX strict pyvm xfails in test_m_library.py removed ("chain of handles", "memory primitives of every width"). Test: test_bc_addr_claim.py `test_sub_true_subtracts_the_offset` |
| 1n import `output`/`inout` | FN-IMPORT.4 | done 2026-12-02: calibrated (host's tuple answer rejected: the IMPORT expected one value). ir-core `ScImportDecl.out_at` (from `param_dirs`); be-bc `lower/procedural.py` new `_import_outs`: `n_res` = result + outputs, read back with `LD_RES` and stored to the arguments; image `imports` lists `out_at` and `ret_types`. No ABI change (struct-result path); host-abi.md "Output arguments". Test: test_bc_import_out.py (py + C) |
| 1o collections by handle | DT-LIST.14, FN-PARAM.2a | done 2026-12-02: calibrated (callee's push lost). be-bc `lower/procedural.py` new `_coll_arg`: an argument naming a collection passes its handle; `_inline` stores the parameter back to it as the body ends, `_call_recursive`/`_called_form` hand it back with `LD_RES` when `_may_write`; a borrowed parameter is not freed; a literal or result argument is freed by the caller. An element argument (`f(ll[0])`) is a copy stored back (a whole replacement would free it twice). The status cell of `test_collections_as_function_parameters_and_results` (F6.10c, pinned by value) and `test_nested_collections` (`grow`) changed to 20.3.2. Test: test_bc_lists.py::test_a_collection_parameter_is_the_callers (py; the C engine has no heap) |
| 1p polymorphic `comp.f()`, non-virtual statics | INH.9, FN-VIRT.5, INH.10 | done 2026-12-02: calibrated (probe ran `base_c::foo`; inherited `g` printed 101). be-bc `lower/procedural.py`: `init_proc_state` gives `comp` the type of the one instance of the action's component type (`_ref_frame`), so `comp.foo()` reaches its override; with instances of several types that reach different `foo`s, `_one_override` refuses with the call's location (bc lowers the action once; no instruction reads the instance's type). `_lookup_function`: a static found through the instance resolves again through `_body_owner`, the type declaring the body. INH.9 partial, INH.10/FN-VIRT.5/FN-DECL.2 yes; pyvm xfail removed. Test: test_bc_comp_dispatch.py |
| 1q op-model-py type override | OVR.5 | done 2026-12-02: calibrated (the probe wrote 0x11 for 0x22 on op-model-c, -cpp, -py and -sv, not only py; pyvm and native were right). pssc `action_override.py` `_CompOverrides._retyped` swapped `type_qname` but left the field's `datatype`, the base `DataTypeComponent` the generators read; it now takes the with-type's (also an array's element). Release .zbc unchanged (two new models added). Test: test_m_components.py, two override cases on all six targets |
| 1r coverage defects | COV-BIN.4, COV-BIN.6, COV-X.5, COV-CP.6 | done except BIN.4 blocked: needs pssparser AST change. 2026-12-02: BIN.6, CP.6 and X.5 done, calibrated (probe: `fixed[4]` spread 10 values; `bit[2]` over x = 13 binned as 13). be-bc `cov/covergroup.py` `_Point._array` keeps duplicates for a sized array (b.2); pssc `ast2ir.py` `_translate_covergroup` sets `CoverpointDef.data_type`, be-bc `lower/coverage.py` `lower_cov_sample` converts the sample to it (`assign_convert`). X.5: be-bc `Binner._selected` maps each user cross bin to the products whose bins hold a value tuple its `with` is true of; overlapped auto products dropped; over 2^20 tuples is a CovError. BIN.4: `[v]` and `[v..]` build the same `ExprOpenRangeValue`, and expressions carry no location, so it cannot even be refused). Test: test_bc_cov_defects.py |
| 1s coverage refusals | COV-SMP.2, COV-SMP.3, COV-COL.2 | done 2026-12-02, calibrated: pssc `ast2ir.py` `_flow_covergroup_refused` (inline and instance covergroups in buffer/stream/state/resource) and `_cov_options` (`per_instance = true`) give located errors; corpus cov.options.001 now sets `option.comment` instead (release_zbc rewritten). Test: test_bc_cov_defects.py |
| 1t accepted-and-ignored checks | ACT-CF.12, DT-LIST.13a, RZ.4, RZ.23 | done: ACT-CF.12 and DT-LIST.13a done 2026-12-02, calibrated (pssc `ast2ir.py`: one-branch `select`; `_list_size_refused`). RZ.4 done 2026-12-02, calibrated (zuspec-solver `walk.py` `_list_elems`: an unconditional `l[k]` adds `l.size() > k`; be-bc `extern.py` `_list_oob` names the list and line). RZ.23 done 2026-12-02, calibrated (be-bc driver `_with_body_check`: the constraints re-solved with every field pinned after a body that assigns one). Test: test_bc_accepted_ignored.py |
| 1z P1 close: suites, survey section empty | -- | done 2026-12-02: the silent section holds only COV-BIN.4, blocked (pssparser gives `[v]` and `[v..]` one AST shape, with no location). Suites: unit, integration, compliance, matrix (2753 pass, 227 xfail), golden, be-bc, zuspec-solver, op_model pass. Fixed on the way: matrix diagnostics patterns take `file:line:col:`; golden version normalisation takes `(unknown version)`; op-model-c refuses `set_executor` by name (was "no function named"); the action-level target-template body is lowered, so the matrix expects only the four component refusals; pyvm/native `executor()` with no executor is a strict xfail (bc infers a default executor, owner ruling 2026-11-26). Left, failing at HEAD before this batch: 11 tests in `tests/progseq` outside the matrix (IR kind registry rows, if-chain and offset-match lowering, op-model order counts) |
| 2a locate every failure | EX-CON.3/7/9, COMP.14, ACT-REP.4, LIB-FP.2, CS.47, EX-TQS.5, TPL.6, INH.16, FN-TT.1p, ST-SUPER.1c, FN-DECL.7, ACT-HARR.3, COV-X.3 | done 2026-12-02: 2a1 (7 constraint rows), 2a2 (EX-TQS.5, TPL.6, INH.16, FN-TT.1p, ST-SUPER.1c: a field initializer and a struct's base type take the declaration's location), 2a3 FN-DECL.7 (ast2ir `_check_declared_only_calls`: a call through a base-typed instance of a function the type only declares is refused at the call), 2a4 ACT-HARR.3 (`_check_handle_array_travs`: `a_arr;` refused, names the `foreach` workaround) and COV-X.3 (a cross naming a non-coverpoint refused at the cross). Matrix E33 xfail removed; tests: tests/unit/test_located_features.py |
| 2b unsized resource pool | POOL.2 | done 2026-12-02: ir-core `pools.py` `PoolInst.resource` (set from the pool type's `flow_kind`); `size` is 1 when a resource pool has no size. Calibrated (failed at lower). Test: test_bc_resources.py::test_an_unsized_resource_pool_has_one_instance |
| 2c whole handle-array traversal | ACT-HARR.3, ACT-HARR.5 | done 2026-12-02, calibrated: pssc `ast2ir.py` `_check_handle_array_travs` expands `a_arr;` to one traversal per element in its block (sequence, parallel, schedule); in `select` each element is a branch with the branch's guard and weight. A `with`, initializer or label on the whole array is refused, located. Tests: test_bc_activity_loops.py (`whole_handle_array`), test_located_features.py |
| 2d activity `foreach` over collections | ACT-CF.7 | partial 2026-12-02, calibrated: be-bc `lower/control.py` `_lower_foreach_coll` runs a foreach over a list as a counted loop of its run-time size (iterator = `lst[index]`, from ast2ir). Set and map refused, located: the `with` folded into the traversed action's solve reads `s[i]`/`m[k]` by position, so set/map need the iterator bound as a loop local before action_tree folds the `with` (2d2 dropped 2026-12-03: needs ast2ir + ir-core + be-bc changes; refusal stays). Tests: test_bc_activity_loops.py (`foreach_over_a_list`), test_located_features.py (ACT-CF.7-set/-map) |
| 2e cross on a variable | COV-X.3 | done 2026-12-03, calibrated: ast2ir `_translate_covergroup` adds an implicit coverpoint (automatic bins) for each crossed name that is not a declared coverpoint; an unknown name stays a located `unknown identifier`. Tests: test_bc_cov_defects.py (`cross_on_variables`), test_located_features.py RUNS COV-X.3 |
| 2f `super;` in component init blocks | ST-SUPER.1c, INH.13 | done 2026-12-03, calibrated: ir-core `comp_tree.py` `CompLayouts.exec_parts` splits a block at each top-level `super;` into parts, the base's parts between, each run as its own block, so a base's `return;` ends its part only; be-bc `lower_comp_tree` lowers `return;` in a component tree block as a branch to its end (it was refused). A block holding `super;` with a `return;`, or with a local declared before the `super;`, is refused, located. Matrix pyvm/native xfail removed. Tests: test_m_components.py "super; in init blocks", test_located_features.py (RUNS ST-SUPER.1c, REFUSED ST-SUPER.1c-return/-local) |
| 2g `**` and slice membership in constraints | EX-CON.3, EX-CON.7 | done 2026-12-03, calibrated (both refused before): zuspec-solver `walk.py` `_binary` expands `x ** k` with a constant k (0-64) to products, a rand exponent refused, located; ir-core `constraints.py` `resolve_refs` turns `v in arr[lo..hi]` with constant bounds into membership in the slice's element slots (via `_unique_elements`), random bounds refused, located. Tests: tests/unit/integration/test_bc_con_exp_slice.py (6), test_located_features.py (RUNS EX-CON.3/.7, REFUSED EX-CON.3-var/.7-rand), solver test_power_with_a_rand_exponent_rejected |
| 2h type-qualified static call | FN-DECL.2q | done 2026-12-03, calibrated (refused before): ast2ir `_translate_expr_ref_static_rooted` falls back to `_static_function_at` (linker resolution; walks the type's bases); `_register_type_static_calls` files the component function in `ctx.functions` as `<type>::<name>`. Runs on bc (pyvm, native), Py, SV; C/C++ refuse it as a package-scope function, located. Tests: test_m_functions.py "a static function called by its type's name" and "... through its base type", test_ir_functions.py |
| 2z P2 close | -- | done 2026-12-03: unit (4871 + 164 + 333 + 206 + 22 pass; fails only the two known doc-reference baselines, not ours), compliance (2769 pass, 395 xfail), matrix (2769 pass, 217 xfail), integration (1433 pass, 6 xfail), golden (23), be-bc (653). The release `.zbc` snapshot is regenerated: one new model (2h's type-qualified call) and three intended changes (2f `super;` and 2h's base-type static call now lower; a call to a function only the derived type defines is now refused, as the matrix expects). rt-eng: the 3 known test_events fails and `test_both_variants_expose_the_same_methods` (`py_new`), failing since 1z |
| 3a bit and part select | EX-SEL.1, .2, .4, .5, .6, .7; EX-ASSIGN.9 | done 2026-12-03, calibrated (48 strict pyvm xfails flipped): pssc `targets/bit_select.lower` rewrites each decided select to `ExprPartSelect` before bc lowering; be-bc `lower/procedural.py` `_select_read` (shift + mask) and `_select_write` (read-modify-write), through array elements, fields, register values and constants. Runs on pyvm and native. Two xfails that hid behind the select one now carry their own defects: grid `int[8] ** bit[16]` (g80: bf8, want f8) and test_m_struct "default values: an enum's first item" (0x6, want 0x12). Integration 1433 pass |
| 3b derived struct as its base | DT-STRUCT.5, EX-ASSIGN.11, FN-PARAM.4, ST-ASSIGN.4d | done 2026-12-03, calibrated (4 strict pyvm/native xfails flipped): be-bc `_struct_value` moves the base's leaves when the source type derives from the target (`StructT.bases`, from the IR `super` chain in `value_type`); the layout puts base fields first, so they are a prefix. `_name_struct_fields` gives an action's struct attributes their declared type. A struct whose first fields merely match is still refused on bc; the front end does not refuse it, and Py/SV accept it (follow-up). Tests: test_bc_struct_values.py (3 new). Integration 1436 pass |
| 3c struct and array results | FN-DECL.4, FN-DECL.4a, DT-TYPEDEF.2, DT-ARR.18 | done 2026-12-03, calibrated (3 strict pyvm/native xfails flipped: test_m_struct "a struct returned by a function", "typedefs of a struct and an array"; test_m_registers "register values an operation takes and returns"). The calls themselves already returned leaf by leaf, inlined and CALL alike; the refusal was `entry_functions=["*"]` making every function a host entry. be-bc `_entry_refusal` (lower/procedural.py): `*` skips a function the host ABI cannot call (struct or collection result, collection parameter); naming one still refuses. Tests: test_bc_struct_values.py (recursive struct return, typedef array return). Indexing a call result (`f()[i]`) stays refused on bc (follow-up). Matrix 2829 pass, 157 xfail; integration 1438; be-bc 653 |
| 3d aggregate `?:` arms | EX-COND.3, EX-AGG.7, EX-COND.7 | done 2026-12-03, calibrated (2 strict pyvm/native xfails flipped: test_m_struct "a conditional of struct values"). be-bc `_struct_cond` (lower/procedural.py, from `_struct_value`): BRZ on the condition, copy the chosen arm into a temporary; each arm takes the wanted type, so struct and array literals are arms too. EX-AGG.7 runs on bc (integration test_bc_struct_values.py); its matrix case stays xfail on all six, since the matrix runs pyvm behind op-model-c's gate, which refuses it located. EX-COND.7 blocked: `ref T` locals are refused by the front end (DT-REF.1), located. Matrix 2831 pass, 155 xfail; integration 1442; be-bc 653 |
| 3e constant `pure` calls | EX-CEXP.2, DT-INT.3 | done 2026-12-03, calibrated (strict xfail on all six flipped: test_m_ints "an integer width from a pure function call"). One evaluator: ast2ir's `_eval_const_ir` (not `_OffsetEval`), which every width, array size, `static const` and enum value already folds with; it takes a `call` (`_pure_call`) that runs a package- or global-scope `pure` function's body over constants (`_fold_pure_body`: locals, assignment, `if`, `while`, `return`, nested pure calls; step-capped). A function not translated yet is translated for the fold, its errors dropped (the CONST pass records every scope function by name). pssparser `TaskCheckOperands::isConstExpr`: a `static const` counts as constant only if its initializer does, so `bit[W]` with `W = k::sq(3) - 4` is no longer PSS138 "width -1". Tests: test_ir_types.py (3 rows, a static const, a non-pure refusal). Open: a call as an `array<T, N>` size argument is pssparser PSS042. Matrix 2837 pass, 149 xfail; integration 1442; be-bc 653; pssparser 9349 |
| 3f domain-typed fields | DT-INT.5, DT-ENUM.9 | done 2026-12-03, calibrated (strict pyvm xfails flipped: test_m_ints "a domain-typed field", test_m_bool_enum_cast "an enum domain on a field"; they failed on pyvm and native with "entry 'pss_top::_range_0': no such function"). Cause: ast2ir `_flush_range_constraints` put a `_range_N` constraint function on the component, which bc then looked for as an entry. A component is never randomized, so ast2ir's component translation now drops a field's domain constraint (`_pssc_domain_in`) and keeps only its default (`_domain_default`, the domain's first value, already in place). Actions and structs still flush the constraint, so a rand field solves inside its domain (new test_bc_interaction_patterns test; it passed before the fix too). `BC_DOMAIN` removed. Matrix 2841 pass, 145 xfail; integration 1443; be-bc 653 |
| 3g calls through component and channel arrays | EX-IN.10, EX-IDX.6, FN-CALL.5, INH.8, FN-VIRT.1, FN-VIRT.3, LIB-CHAN.8b | done 2026-12-03, calibrated (8 strict pyvm/native xfails flipped; `BC_CALL_TARGET` removed). Channel arrays and struct channels: ir-core `comp_tree.py` `channel_leaves` lays out `ch[i].$...` and a struct buffer leaf by leaf; be-bc `_channel`/`_chan_put`/`_chan_take` take a constant index and `_dyn_index` dispatches a run-time one. `size()` of a component or channel array is a constant (`_array_method`); `x in comps` compares instance numbers, constant when both sides are static, dispatched per element for a run-time index (`_comp_in`). Virtual dispatch in a loop already reached the override; the case failed on `super.f()`, which bc did not resolve: `_super_function` takes `f` from the nearest base of the type declaring the calling code and inlines it on the same instance. Matrix 2849 pass, 137 xfail; integration 1443; be-bc 653 |
| 3h collections | COL.3, COL.5, DT-REF.7, DT-ARR.10-13, DT-STR.10 | done 2026-12-03 (full suites: matrix 2855 pass, 137 xfail; integration 1448; be-bc 653). 3h4 done 2026-12-03, calibrated (refusal "lists of compref are not supported by bc yet"): be-bc lower/types.py `from_datatype` admits a compref element; lower/procedural.py `_ref_var` takes an element of a collection of references, so a member access through it is dispatched like a named `ref`; `_holds_refs` refuses a component's collection of references where the frame's instance is not static (`_ref_rebase`); test_bc_lists.py `test_list_of_component_references`, `test_component_list_of_references_in_many_instances`. 3h3 done 2026-12-03, calibrated (refusal "maps of list are not supported by bc yet"): be-bc lower/types.py `from_datatype` admits a collection map key; lower/procedural.py `_index_of` keeps an owned key via `_elem_value` and looks one up via `_probe_value` (a literal key is a temporary, freed after `_list_get`), map literals key through `_elem_value`; test_bc_lists.py `test_map_keyed_by_a_list`; integration 1446, matrix unchanged, be-bc 653. 3h2 done 2026-12-03, calibrated (refusal "lists of struct are not supported by bc yet"): be-bc lower/types.py `from_datatype` admits a list/set element or map value of a struct with scalar leaves; lower/procedural.py `_ROW`, `_row_value`, `_row_place` (an element place whose leaf n is cell n of the nested list, "row" locations in `_load_loc`/`_store_loc`), `_probe_value` (a temporary row for `in`/lookups); test_bc_lists.py `test_collections_of_structs`; integration 1445, matrix unchanged, be-bc 653. 3h1 done 2026-12-03, calibrated (probe: "call .join(): its target is not a function ... bc can resolve"): be-bc `_array_to_coll` (lower/procedural.py, from `_array_method`) copies a data array into a new list for `to_list`, `to_set`, `join` and `str_from_chars` (low 8 bits of each element); test_bc_lists.py `test_array_conversions`. The matrix cases stay as they are: pyvm runs behind op-model-c's gate, which refuses them. Float `sum()` (DT-ARR.10): op-model `targets/array_methods.py` sums a float array as float64, and be-bc `_array_method` with FARITH; new matrix case test_m_float "sum of a float array" (failed on all six first). Matrix 2855 pass, 137 xfail; integration 1444; be-bc 653 |
| 3i strings | DT-STR.15, DT-STR.2, LIB-MSG.2, LIB-MSG.4j | done. 3i1 LIB-MSG.4j done 2026-12-03, calibrated (strict xfail on all six flipped: test_m_library "message: %p of a chandle"; `M1` removed): `%p` prints `0x` and the chandle in hex on bc (interp/fmt.py), the C engine (zbc_fmt.c), op-model Py, C, C++ and SV (a padded `%p` is refused on C/C++/SV, located). 3i2 LIB-MSG.2 done 2026-12-03, calibrated (test_bc_fileio format tests failed with "call to unknown function 'format'"): `format()` returns `print()`'s text as a heap string on the Python VM (BUILTIN_FORMAT); the C engine refuses it as the heap. 3i3 DT-STR.15 done 2026-12-03, calibrated (pssparser test_misc_lrm_checks `rand string` case failed with PSS142): the front end takes `rand string`; bc refuses the field, located, until DT-STR.2. 3i4 DT-STR.2 refused, located (test_located_features DT-STR.2): solving a string domain needs a string table through the solve problem, image and VM writeback, more than this plan item; op-model targets never solve, and SV now declares a string member of an unpacked struct (test_m_strings "a rand string field of a struct", calibrated: SV raised "unsupported SV struct member type DataTypeString"). |
| 3j declarations | DT-TYPEDEF.4, FN-SOLVE.4, TPL.5, TPL.9 | done 2026-12-03 (TPL.5 for generic actions, and TPL.9, refused located). Matrix 2885 pass, 125 xfail; integration 1450; located 27; compliance 2769. 3j1 DT-TYPEDEF.4 done 2026-12-03, calibrated (test_m_refusals "a typedef in a component" was refused on all six; the first fix, by bare name, printed `c 0 c` where `2c 0 c` was wanted): ast2ir `_body_typedef` takes a typedef in a component, action or struct body; it is registered as `<scope>::<name>` and by its declaration (`ctx.scoped_typedefs`), which `_translate_type_identifier` follows from a use's link, never by bare name. New matrix case test_m_ints "a typedef in a component and in a struct"; test_type_body_registry TypedefDeclaration now expects the type. Matrix 2867 pass, 131 xfail; integration 1450; compliance 2769; 3j2 FN-SOLVE.4 done 2026-12-03, calibrated (strict xfail W60 on all six: the call was refused as a solve function in target code): `validate_calls.receiver_solve` reads solve-ness from the sub-component's own declaration of the function, in the gate and in `body_walker.expr_call`; new refusal case test_m_components "a derived type's solve function called from a target function"; 3j3 TPL.5 done 2026-12-03 for structs, calibrated (new test_m_struct case "a template struct field typed by a type parameter" failed on all six: the field stayed an unresolved `T`): ast2ir binds a type parameter to a built-in argument (`_translate_type_identifier`) and names the specialization by it (`_builtin_type_arg_name`: `box_s<bit[4]>` is `box_s_bit4`). Generic actions refused at the declaration (`_translate_action`, located rows TPL.5-action, TPL.9-action); 3j4 TPL.9 refused: actions as above, a value-only template component's body reading `W` is refused located (TPL.9-component) |
| 3z P3 close | -- | done 2026-12-03: unit (2907 + 214 + 116 + 205 + 5 pass; fails only the two known doc-reference baselines, not ours), compliance (2769 pass, 395 xfail), matrix (2885 pass, 125 xfail), integration (1450 pass, 4 skip, 6 xfail), located (27), golden (23), be-bc (653), the pssparser files the rows cite (1954). One regression found and fixed: since 3a, `bit_select.lower` rewrote a select inside a constraint into `ExprPartSelect`, which the solver does not read, so `pssc build --api` of a model with `src[1:0] == 0` in a constraint failed ("unsupported constraint expression ExprPartSelect"; test_build_exports, test_pssvm_py, test_pssvm_plusargs, test_sv_api); constraint functions are now left to the solver, which types the subscript itself. The release `.zbc` snapshot is regenerated (the new 3c-3j matrix models). Re-survey: every cited test of the 98 IDs in rows 1a-3j exists (checked by script from the Evidence columns) and passed in the runs above; COV-BIN.4 cites none (blocked, 1r). `SURVEYED` in assemble.py stays at d34d561 until the owner's next commit |

## Rules

- **Git.** Never commit or push. Leave the changes in the working tree.
- **pyvm only.** Implement every step in pyvm, be-bc's Python interpreter,
  and its host layers. Do not port a step to the C engine (zuspec-rt-eng) and
  do not add C-engine tests (owner, 2026-12-02): the C engine will be built
  out later, with pyvm as the reference. If a change gives the image
  something the C engine would misread, the only C work allowed is a guard
  that refuses the image at load. Where a test runs the C engine, mark the
  new case as expected to fail on it (`native_xfail`) and do not fix it.
- **Files that are not ours.** Don't touch: `docs/index.rst`, the
  `Portable_Test_Stimulus_Standard_v3.1.*` copies, `bench/infer_power/lcg_sweep/`,
  `docs/research/`, `docs/design/trfold-design.md`,
  `docs/design/psslift-design.md`, `examples/op_model/tests/.pssunit/` and
  dv-solve's `build-check/`.
- **Logs.** Build and test output goes to a log file in the scratchpad. Report
  pass or fail and `tail`.
- **Python.** Use `packages/python/bin/python -m pytest ...` from the repo root.
  `direnv exec .` is the alternative.
- **A row moves with its evidence.** The step that fixes a row edits that
  row in its area file, in the same change. It sets the status word, cites the
  test as `path::name`, and rewrites the Notes, leaving nothing that describes
  the old defect.
  - Run `python docs/design/pss-features-work/assemble.py` afterwards. It
    fails if a "Silently wrong" entry names a row that no longer exists.
  - When a row's last silent defect is fixed, remove its entry from `SILENT`
    in `assemble.py`.
- **Calibration.** Each P1 test must fail on today's code. Write the test, see
  it fail, then fix. Record the failure in the step's status cell, one line.
- **Fix or refuse.** If a P1 row cannot be fixed inside its step, refuse it
  with a location: `diag.Refusal` or a `LoweringError` that carries the node's
  `loc`. Test the refusal and mark the row `refused`. Its implementation
  moves to the phase that `pss-features-plan.md` gives it, and the status
  cell says so.
- **Matrix xfails.** A strict pyvm xfail in `tests/progseq/matrix/` (the
  `BC_*` strings in `_matrix.py`, applied at the foot of each `test_m_*.py`)
  turns into an XPASS failure when the fix lands. Remove the marker. When a
  `BC_*` string has no users left, remove the string too.
- **Pinned behaviour that the LRM contradicts** (step 1o) is changed
  deliberately: rewrite the pinning test and say so in the status cell.
- **Owner rulings.** Never change a decision recorded as an owner or user
  ruling in AGENTS.md or a design note. Integers over 64 bits and
  component-field writes from target code are outside this plan. If a step
  turns out to need a ruling, stop that step, mark it `blocked: <question>`,
  and go on to the next one.
- **pssparser.** It is in `packages/pssparser`. A change to its AST schema
  (`ast/`) needs the environment rebuilt from scratch (see AGENTS.md). If a
  step needs one (1r's open range may), do the rest of the step, refuse the
  part that needs the AST change with a location, and mark it
  `blocked: needs pssparser AST change`.

### Tests to run

| When | What |
|---|---|
| Each step | the step's own tests, plus the area's existing tests (the files its rows already cite) |
| End of each phase (1z, 2z, 3z) | `tests/unit` (about 25 min), `tests/compliance`, `tests/progseq/matrix`, `tests/progseq -k golden`, and be-bc's `packages/zuspec-be-bc/tests` |

- Two `tests/unit` failures are known, and both come from untracked notes that
  are not ours: `test_doc_references.py::test_every_doc_reference_resolves[docs/research/...]`
  and `::test_the_archived_notes_say_they_are_archived`.
- A step that touches dv-solve also runs dv-solve's suite. It has two known
  failures: `test_e2e.py::...test_implication_constraint[native]` and
  `test_stack_recursion.py::test_every_recursion_is_bounded`.

Abbreviations: **IRC** = `packages/zuspec-ir-core/src/zuspec/ir/core/xf/pss_lower`,
**BC** = `packages/zuspec-be-bc/src/zuspec/be/bc`, **A2I** = `src/pssc/ast2ir.py`,
**SOLV** = `packages/zuspec-solver/src/zuspec/solver/translate/walk.py`,
**MX** = `tests/progseq/matrix`.

## P1. Results that are wrong with no diagnostic

**1a. `unique arr[a..b]` is not enforced** (CS.25, EX-IN.12; 3.1 new)
- **Where:** IRC `constraints.py:_stmt_to_constraints` and `_unique_elements`;
  SOLV `_add_unique` and `_item_vid`. A slice probably reaches the solver as
  one item.
- **Do:** expand a constant slice to its element slots, as a whole array is.
  Random bounds (CS.26) and the empty slice are P4; refuse random bounds with
  a location for now.
- **Test:** `rand array<bit[2],4> arr; constraint { unique arr[0..2]; }` over
  seeds 1-20: elements 0-2 are distinct every time, and element 3 is free.

**1b. A struct literal in a constraint `==`** (EX-CON.11, EX-CTX.3; Ex 33, 36)
- **Where:** IRC `constraints.py:_aggregate_compare` handles two references
  only. Its None falls through to SOLV `_expr` "unsupported constraint
  expression".
- **Do:** when one side is a struct literal, type it from the other side and
  compare leaf by leaf. Fields the literal does not name are not
  constrained. This covers both `s == {.a = 2}` and the
  `op.s == {.a = 3}` that is dropped today.
- **Test:** both forms, plus `!=`.

**1c. A named constraint shadows its base's** (CS.6 Ex 141, INH.7)
- **Where:** IRC `layout.py:struct_functions` returns the whole base chain
  with no override by name. It is used by `constraints.py:_struct_sites`.
  Action-level `type_constraints` already replaces a base block by name.
  Use the same rule.
- **Test:** INH.7's struct (`ca { a == 3; }`, derived `ca { a == 5; }`) gives
  5 and is satisfiable. Ex 141 as CS.6 describes it.

**1d. Label paths into named sub-activities** (ACT-NAME.3)
- **Where:** the action tree (IRC `action_tree.py`) resolves handle paths in
  cone constraints. Label paths (`b1.my_seq.a.x`, `L.a.x` in a `with`) are
  dropped, or fail with ExprAttribute.
- **Do:** resolve a label path to the node, as a handle path is resolved.
  If a form cannot be resolved, refuse it with a location; it is never
  dropped. This step also unblocks ACT-REP.4 and ACT-INH.5, which stay in P4.
- **Test:** the LRM 11.8 example shape, with the constraint holding over
  20 seeds.

**1e. An equality between two inputs is one object** (INF.10)
- **Where:** be-bc `interp/shape_infer.py` (`_arrange`, `_arrange_k`,
  `_arrange_in`) and dv-solve `arrange.py` (`Arrangement.demand`). Each
  demand gets its own supplier, and nothing relates two inputs.
- **Do:** if `gd1.src == gd2.src` is between two input references of one
  consumer cone, the inputs must share one supplier. One way is to merge
  their demands before arranging. Read dv-solve
  `docs/design/scenario-shapes-design.md` §5 first.
- **If this needs a design change in dv-solve:** refuse it with a location,
  and mark the step `blocked` with the question.
- **Test:** one producer, and both consumers see the same object (its id is
  in the plan log).

**1f. `replicate` directly in a `select`** (ACT-REP.7, ACT-X.14)
- **Where:** A2I `ActivitySelect` and `ActivityReplicate`; IRC `lower.py`
  replicate branch and `_check_no_replicate_branches`, which covers only
  parallel and schedule.
- **Do:** expand a constant-count replicate inside a select into N branches,
  each with the replicate's weight. If the count is not constant, refuse it
  with a location. The parallel and schedule cases (ACT-REP.6) stay in P4.
- **Test:** the select's branch count, and over seeds each copy is chosen
  alone.

**1g. Activity `match` with several matching choices** (ACT-CF.16; 11.4.6 d)
- **Where:** BC `lower/control.py:lower_match`. Its docstring says this is
  not done.
- **Do:** collect the matching choices and draw one with `select_choice`
  from the frame seed, as `select` does (be-bc `docs/spec/determinism.md`).
  Update that spec if it lists `match`.
- **Test:** `s == 5` against `[0..5]` and `[5..9]`: both arms are taken
  across seeds, and one seed reproduces its choice.

**1h. Traverse once** (ACT-TRAV.12)
- **Where:** IRC `action_tree.py` `stmt()`, `ActivityTraversal` branch. It
  refuses a re-traversal only with `inline_constraints or comp_expr`.
- **Do:** refuse a second traversal of one handle in a
  sequential/parallel/schedule scope, located, whatever it carries.
  `repeat` and `foreach` bodies are separate scopes: check their iterations
  as the code does today.
- **Test:** `a; a;` is refused; `repeat (2) { a; }` still runs. Then run
  `tests/compliance`: any corpus model that relied on this is a
  disagreement for the LRM to settle, not something to accept.

**1i. The scope of a fine-grained join** (ACT-JOIN.7)
- **Where:** `parallel join_*` lowering, BC `lower/parallel.py` `lower_par`,
  and where the action tree ends a join's scope.
- **Do:** the scope of a branch that is not joined ends at the containing
  sequential block, labeled or not.
- **Test:** the probe in ACT-JOIN.7's Notes: an unlabeled one-statement
  `sequence { parallel join_none ... }` followed by a statement.

**1j. An uninitialized string reads a literal** (DT-STR.1)
- **Where:** BC `lower/context.py:Lowerer.__init__` (`self.strings = []`)
  and `intern_string`. `model.py:StringTable` reserves id 0 for `""`, and
  the lowerer should too.
- **Do:** seed the lowerer's table with `""` at id 0.
  - The `.zbc` hashes in `release_zbc_sha256.json` will move. The release
    test explains how to update them.
  - Check the C engine loads the image: run `packages/zuspec-be-bc/tests`.
- **Test:** an action `string s;` with no initializer prints `""`, in a
  model that has other literals.

**1k. Shift by the width or more** (EX-SHIFT.4)
- **Where:** BC `interp/ops_proc.py`, `Op.SHL`/`Op.SHR`, which use `b & 63`.
- **Do:** a count of 64 or more gives 0, or all sign bits for an arithmetic
  right shift. Check how the op knows the signedness.
- **Test:** flip the strict pyvm xfail in MX that EX-SHIFT.4 cites.

**1l. Procedural `match` compares at the common type** (ST-MATCH.9)
- **Where:** BC `lower/procedural.py:_match_cmp`, `_pattern_pred` and
  `_lower_match`. They merge the subject with each pattern separately.
- **Do:** compute one common type over the subject and all the choices
  (LRM 20.7.10), then compare at it.
- **Test:** the matrix case ST-MATCH.9 cites (`MX/test_m_match.py`); remove
  its xfail.

**1m. `sub=true` on `make_handle_from_claim`/`_from_handle`** (DT-ADDR.2s, DT-ADDR.3s; 3.1 new)
- **Where:** BC `lower/procedural.py`, the `make_handle_from_handle` branch
  and `_handle_from_claim`. Both ignore the third argument.
- **Do:** subtract when `sub` is true. A constant `sub` folds; a run-time
  `sub` selects between the two results.
- **Test:** Ex 347, and the matrix case the row cites (MEM-C9 uses `sub`; its
  pyvm xfail may flip with this).

**1n. An import's `output`/`inout` parameters** (FN-IMPORT.4)
- **Where:** A2I `_signature_metadata` records `param_dirs`. BC
  `lower/procedural.py:_import_call` and `emit_import` never read it.
- **Do:** after the import returns, write the host's values back to the
  `output`/`inout` arguments.
  - The host ABI (be-bc `docs/spec/host-abi.md`) must carry them back.
    Check whether the reply already has room for them before adding
    anything.
  - The ABI is one version (owner rule): extend it compatibly. Do not add
    an opt-in v2.
- **Test:** a Python host import that writes an `output int` and doubles an
  `inout int`. Then update the SV runtime if the reply's shape changes, and
  run `tests/unit/test_sim_tb.py`.

**1o. Collections by handle** (DT-LIST.14, FN-PARAM.2a; LRM 20.3.2)
- **Where:** BC `lower/procedural.py:_call_recursive` and `_inline`, which
  call `_list_value` (a `HEAP_COPY`).
- **Do:** pass the collection's handle; the callee sees and changes the
  caller's collection. A function's own collection local, returned to its
  caller, keeps its copy semantics.
- **Test:** rewrite `tests/unit/integration/test_bc_lists.py::test_collections_as_function_parameters_and_results`
  to the LRM's semantics, and say so in the status cell. Arrays as well as
  lists (FN-PARAM.2a, DT-ARR.18).

**1p. Which function a call reaches** (INH.9 Ex 241, FN-VIRT.5, INH.10)
- **Where:** BC `lower/procedural.py:_callee` and `_lookup_function`. The
  search found that it resolves through the instance's type, yet INH.9's
  probe ran the base function.
  - Re-create the probe first, and find where the base type wins. It may be
    the coroutine being lowered once per action type, not per candidate
    instance type.
  - Statics are the opposite case: an inherited body must call the static
    of the type that declares the body (FN-VIRT.5, INH.10), not the static
    that shadows it. See `comp_inherit.py` (`from_base`).
- **Test:** Ex 241 traces `der_c::foo`. Remove the strict pyvm xfail of the
  static case.

**1q. op-model-py ignores a component type override** (OVR.5)
- **Where:** `targets/py/`, where it chooses the class to instantiate for a
  sub-component. C applies the override, so compare with it.
- **Test:** the row's probe on op-model-py, and the trace is the same as C's.

**1r. Coverage defects** (COV-BIN.4, COV-BIN.6, COV-X.5, COV-CP.6)
- **Open range `[v..]`:** A2I `_translate_coverpoint_bins` reads it as `[v]`,
  because the parser gives both the same shape. The parser has to say which
  form it read.
  - If pssparser's AST lacks a field for it, see the pssparser rule above:
    refuse `[v..]` with a location until it does.
  - A closed `[v]` must keep working.
- **Sized array bins:** check `bins q[3] = [0..6]` and
  `fixed[4] = [1..10, 1, 5, 7]` against LRM 16.3 b.2, in BC
  `cov/covergroup.py:_Point._array`. Duplicates are kept.
- **Cross `with`:** BC `cov/covergroup.py:Binner.sample` evaluates the
  select on sampled values. It must range over the coverpoints' bins (Ex 210).
- **Coverpoint data type:** A2I never sets ir-core
  `coverage.py:CoverpointDef.data_type`. Set it, and convert the sample to
  that type in BC `lower/coverage.py:lower_cov_sample` (`bit[2]` of a
  `bit[4]` gives 4 auto bins).
- **Tests:** one per defect, each using its LRM example, in
  `tests/unit/integration/` next to the existing coverage tests.

**1s. Coverage refusals** (COV-SMP.2, COV-SMP.3, COV-COL.2)
- **Do:** refuse these with a location until P5 implements them:
  - a covergroup in a buffer, stream, state or resource object (where A2I
    or be-bc `action_covergroups` collects covergroups)
  - `option.per_instance = true`
- **Test:** both refusals, and that a covergroup without `per_instance`
  still bins.

**1t. Rules that are accepted and run a wrong scenario** (ACT-CF.12, DT-LIST.13a, RZ.4, RZ.23)

Refuse each one, located:
- a `select` with one branch, at link or ast2ir. Look for pssparser's grammar
  check first.
- a constraint on a list's `size()` outside a `foreach` (LRM 7.9.2)
- a constraint on a list element that does not exist when the list is
  randomized, as a run-time error at the solve
- a body that assigns non-rand fields against the constraints, checked
  after the body (LRM 13.1.4)

Each gets a negative test. If the check belongs in pssparser, put it there.

**1z. Close P1**
- Run every suite in the "Tests to run" table.
- The "Silently wrong today" section of `docs/pss-features.md` is empty
  (`SILENT` in `assemble.py`), apart from rows marked `refused` and handed to
  P5.
- Update the status log in `pss-features-plan.md`.

## P2. Every failure located; small legal gaps

**2a. Every failure is located.** Each row below fails today with no
location, or crashes:
- EX-TQS.5, TPL.6, EX-CON.3, EX-CON.7, EX-CON.9, COMP.14, INH.16, ACT-REP.4,
  CS.47, LIB-FP.2, FN-DECL.7, FN-TT.1p, ST-SUPER.1c
- crashes: ACT-HARR.3 and COV-X.3

Steps:
1. Add `tests/unit/test_located_features.py`. It holds one small model per
   row, from the row's Notes, and requires every error line to match
   `_matrix.LOCATED`, or the model to run.
2. Make each error located, where the error is raised (SOLV `_expr`/`_binary`
   take the constraint's `loc`).
3. Rows that 2b to 2h implement move from "located error" to "runs" in the
   same test.

**2b. A resource pool with no size has one instance** (POOL.2)
- **Where:** IRC `action_tree.py` `_claim` raises when `PoolInst.size` (from
  `pools.py`, `decl.capacity`) is None.
- **Do:** None means 1 for a resource pool (LRM 12.4). Put the default in
  `pools.py`, so every reader sees the same value.

**2c. Traversing a whole handle array** (ACT-HARR.3, ACT-HARR.5)
- **Where:** IRC `action_tree.py:_pick_elements` rewrites indexed handles
  only. Find the `KeyError (0,'a_arr')` first.
- **Do:** `a_arr;` in a sequence, parallel, schedule or select expands to
  its elements per LRM Table 24. A `with` or initializer on a whole-array
  traversal is refused (ACT-HARR.5).

**2d. Activity `foreach` over a list, map or set** (ACT-CF.7)
- **Where:** BC `lower/control.py:lower_loop` refuses when `_array_len` is
  None.
- **Do:** iterate the collection's run-time size, as procedural `foreach`
  does. If its size is decided at solve time, check that cones still see
  the bound.

**2e. A cross naming a variable** (COV-X.3; Ex 198, 209)
- **Where:** A2I `_translate_covergroup` adds no implicit coverpoint; BC
  `cov/covergroup.py:Binner.__init__` raises `KeyError`.
- **Do:** add an implicit coverpoint for each crossed name that is not a
  declared coverpoint (LRM 16.4).

**2f. `super;` in component `init_down`/`init_up`** (ST-SUPER.1c, INH.13)
- **Where:** BC `lower/procedural.py:_lower_stmt` has no `StmtSuper` case.
- **Do:** run the base's init block of that kind, in the way action bodies
  do (`EntryPoint.supers`; `comp_inherit.py` gives op-model private
  copies). Remove the strict pyvm xfail.

**2g. `**` and slice membership in constraints** (EX-CON.3, EX-CON.7; 3.1 new)
- **Where:** SOLV `_binary` folds `**` only when both sides are constant;
  SOLV `_ranges` accepts no slice.
- **Do:**
  - **`**`:** a constant exponent expands to products. Otherwise refuse it,
    located.
  - **`v in arr[a..b]`:** constant bounds expand to the slice's elements.
    Random bounds are P4.

**2h. Type-qualified static call** (FN-DECL.2q)
- **Where:** A2I `_translate_expr_ref_static_rooted` resolves only generic
  constraints and package functions.
- **Do:** resolve `comp_t::sf()` to the component type's static function
  through the linker's resolution. Never look it up by name.

**2z. Close P2.** Run the full suites, update the status logs, and re-run
`assemble.py`.

## P3. Expressions, data types and calls on bc

Most of these rows already have strict pyvm xfails in MX (the `BC_*` strings).
Fixing a row flips its xfail; remove the marker in the same change.

**3a. Bit and part select** (EX-SEL.1, .2, .4, .5, .6, .7; EX-ASSIGN.9; `BC_SELECT`)
- **Where:** BC `lower/procedural.py:_resolve_name` raises "an array element
  is not supported by bc here" when `_place` is None, including for a select
  of a scalar.
- **Decide:** which reading of a subscript is a select comes from pssc
  `targets/bit_select.py`, on `ExprTypes`. Do not decide it a second time in
  bc. If bc cannot see that decision, carry it on the IR node from ast2ir.
- **Read:** a shift and a mask, unsigned and zero-extended into a wider
  context (EX-SEL.7).
- **Write:** read-modify-write, including compound assignment (EX-SEL.4).
- **Paths:** `a[i].f[7:0]` (EX-SEL.6), and a select of a named constant
  (EX-SEL.5).
- **Tests:** the MX cases and `test_m_grid.py`'s select column.

**3b. A derived struct as its base** (DT-STRUCT.5, EX-ASSIGN.11, FN-PARAM.4, ST-ASSIGN.4d)
- **Where:** BC `lower/procedural.py:_struct_value` requires identical leaves.
- **Do:** when the source type derives from the target type, move the base's
  leaves only. Base fields come first in the layout (IRC `layout.py`), so
  this is a prefix. Check that the layout actually guarantees this.

**3c. Struct and array results** (FN-DECL.4, FN-DECL.4a, DT-TYPEDEF.2, DT-ARR.18; `BC_STRUCT_RET`)
- **Where:** BC `_exec_handle_call`, `_call_dispatch`, and `_call` into
  `_struct_value`. Find the line that refuses the plain case.
- **Do:** return a struct or array into a caller-provided place, leaf by
  leaf, as parameters already do. An inlined call and a `CALL` must agree.

**3d. Aggregate `?:` arms** (EX-COND.3, EX-AGG.7, EX-COND.7)
- **Do:** lower `c ? s1 : s2` with struct, array or literal arms as a branch
  that moves each arm into the target place. Reference arms (EX-COND.7) pick
  a handle.
- **Note:** EX-AGG.7 is refused with a location by every target, yet its
  matrix case expects it to run. Implement it on pyvm; the case stays an
  xfail on the other targets.

**3e. `pure` calls with constant arguments** (EX-CEXP.2, DT-INT.3; I18)
- **Do:** fold a call of a `pure` function with constant arguments where a
  constant expression is needed: a width, an array size, a `static const`.
  Evaluate it with the same evaluator the register offsets use
  (`progseq_model._OffsetEval`), or with ir-core's, whichever already folds
  in ast2ir.
- **If two evaluators would be needed:** choose one and say which in the
  status cell.

**3f. Domain-typed fields** (DT-INT.5, DT-ENUM.9; `BC_DOMAIN`)
- **Where:** the error is "a domain-typed field needs entry
  pss_top::_range_0". Find who creates `_range_*` for locals and not for
  fields.
- **Do:** a field's default value is its domain's first value, and a rand
  field solves inside the domain.

**3g. Calls through component and channel arrays, and virtual dispatch** (EX-IN.10, EX-IDX.6, FN-CALL.5, INH.8, FN-VIRT.1, FN-VIRT.3, LIB-CHAN.8b; `BC_CALL_TARGET`)
- **Where:** BC `_callee` and `_no_callee`, `_call_dispatch` and `_dispatch`.
- **Do:** follow AGENTS.md ("A component-array element with a run-time
  index is a dispatch, one copy of the access per element"); extend that to
  calls.
  - **Virtual dispatch inside a loop or an override:** per candidate
    instance type.
  - **`in` a component array:** compare instance ids.

**3h. Collections** (COL.3, COL.5, DT-REF.7, DT-ARR.10-13, DT-STR.10)
- **Lists, maps and sets of structs:** COL.5.
- **Nested collections:** COL.3, including a map keyed by a list.
- **Collections of references:** `list<ref C>`, DT-REF.7.
- **Array methods:** `to_list`, `to_set`, `join` and `str_from_chars` on
  arrays, and float `sum()` (DT-ARR.10-13, DT-STR.10).
- **Tests:** one per form, next to `tests/unit/integration/test_bc_lists.py`.

**3i. Strings** (DT-STR.15, DT-STR.2, LIB-MSG.2, LIB-MSG.4j)
- **`rand string`:** pssparser PSS142 rejects it, contrary to LRM 7.1 and
  Ex 9, so fix the check in pssparser. Then solve a random string with a
  domain (`string in ["a", "b"]`, DT-STR.2). If a string with no domain needs
  a solver design, refuse it with a location and say so.
- **`format(fmt, ...)`:** returns a string (LIB-MSG.2), using `message`'s
  formatter.
- **`%p` of a chandle:** prints `0x…` (LIB-MSG.4j).

**3j. Declarations** (DT-TYPEDEF.4, FN-SOLVE.4, TPL.5, TPL.9)
- **Typedef in a component or struct:** DT-TYPEDEF.4; ast2ir refuses it
  today.
- **Solve-ness per component:** FN-SOLVE.4, Ex 297. Classify it per
  component, never by short name across the model, in `validate_calls`
  (`solve_ops`) and wherever bc classifies it.
- **Generic action or struct field typed by a parameter:** TPL.5.
- **A value parameter read in a template body:** TPL.9.

**3z. Close P3**
- Run the full suites, and update the status logs.
- Re-survey the P1-P3 rows: re-run each row's cited test.
- Move `SURVEYED` in `assemble.py` to the commit the user next makes.
  Leave it until then, and say so.
