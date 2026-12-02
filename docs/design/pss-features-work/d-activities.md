# D. Activities (LRM clause 11)

Area file for `docs/pss-features.md`; conventions in `PLAN.md`. Checked
against PSS 3.1 final (`Portable_Test_Stimulus_Standard_v3.1.md`, clause 11,
lines ~6624-8600). The corpus index still carries some 3.0-draft clause
numbers (e.g. join specs as 13.3.6, scheduling constraints as 13.3.7); the
LRM column below uses 3.1 numbers.

**op-model:** every row is `n/a`. Activities are outside the operation-model
profile, and an action with an activity is not an op-model entry: it is
refused when exported (`tests/progseq/test_op_model_entry.py::test_an_action_with_an_activity_is_refused`;
the corpus reports every `act.*` test UNSUPPORTED on op-model-py and
op-model-sv for that reason).

**bc in SV:** `yes` only where a corpus test's bc-sim verdict is PASS or a
`tests/unit/test_sim_tb.py` case runs the construct. The bc-sim lane runs
the image on the native C engine under SV, so a bc-sim FAIL is that
engine's gap, quoted from the corpus expected list. Every other row is
`untested`: the image is the same, but no SV run checks it.

"probe" in Notes means a one-off `bc_session` run made while writing this
page (2026-12-01). It is not a test, and it is recorded only to explain a
`no` or `untested`.

## 11.1-11.2 Activity declarations and statements

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-DECL.1 | `activity { ... }` in a compound action, statements run sequentially by default | 11.1, 11.2, 11.3 | yes | n/a | `L0.seq.bodies.001`; `tests/unit/integration/test_activity_bc_runs.py::test_p0_trace_probe` |  |
| ACT-DECL.2 | More than one `activity` in one action (run as one implied `schedule`) | 11.1 | refused | n/a | `tests/unit/integration/test_type_body_semantics.py::test_a_second_activity_is_refused_not_a_replacement` | Located ast2ir error ("a second activity ... is not supported yet"). It used to replace the first one silently. |
| ACT-DECL.3 | A compound action with its own `exec body` | 9.2.1 a, 11.3.1 | refused | n/a | `tests/unit/test_bc_activity_inherit.py::test_a_compound_action_with_an_exec_body_is_refused`; `tests/unit/test_bc_activity_inherit.py::test_an_activity_over_an_inherited_body_is_refused` | Included here because it decides which actions may carry an activity. |
| ACT-DECL.4 | Every parsed activity node is translated or refused with a location (no silent drops) | 11.2.1 | yes | n/a | `tests/unit/integration/test_activity_registry.py::test_no_activity_fallthrough`; `tests/unit/integration/test_activity_ir_registry.py::test_every_activity_ir_node_lowers_or_is_refused` | A guard on the implementation, not a language feature. Monitor activities (clause 16) are excluded from the registry. |
| ACT-DECL.5 | Action handle declared inside an activity block (`A a; a;`) | 11.2.1, 11.8.2 | yes | n/a | `tests/unit/integration/test_activity_symbols.py::test_each_expansion_has_its_own_labels_and_handles`; `tests/unit/integration/test_activity_shape.py::test_block_handle_declaration_is_a_declaration` |  |
| ACT-DECL.6 | Data field declared in an activity (`action bit[4] n; n;`) | 11.2.1, 11.3.1 a (Ex 173) | refused | n/a | `tests/unit/integration/test_activity_names.py::test_the_pass_refuses_an_activity_data_field_until_p1_4` | Traversing an action-body field with the `action` modifier is also refused with a location ("does not name a lowered action", probe), but no test pins that form. |
| ACT-DECL.7 | Annotation on an activity statement (`@a_s {...} do A;`) | 11.2.1, 7.13 | untested | n/a | — | Probe: accepted, and the statement runs. No test reads the annotation from an activity statement. |

## 11.3.1 Action traversal

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-TRAV.1 | Handle traversal (`a;`) runs the handle's type | 11.3.1 | yes | n/a | `act.traverse.handle.001`; `act.traverse.handle_multi.001`; `tests/unit/integration/test_activity_bc_runs.py::test_handle_traversal_runs_its_type` |  |
| ACT-TRAV.2 | Anonymous type traversal (`do T;`, `do pkg::T;`) | 11.3.1 | yes | n/a | `act.traverse.qualified.001`; `tests/unit/integration/test_activity_bc_runs.py::test_qualified_type_traversal` |  |
| ACT-TRAV.3 | Labeled type traversal (`l1: do A;`) acts as a handle | 11.3.1.1 c, 11.8 | yes | n/a | `tests/unit/integration/test_activity_symbols.py::test_a_labeled_traversal_is_a_name_in_its_block` |  |
| ACT-TRAV.4 | Inline `with` constraints on a traversal, resolved in the traversed action first, `this.` reaching the parent | 11.3.1, 13.1.4 | yes | n/a | `act.with.001`; `act.with.order.001`; `tests/unit/integration/test_scope_solve.py::test_with_constrains_its_traversal_and_the_parent_looks_ahead`; `tests/unit/integration/test_activity_names.py::test_the_traversed_action_wins_a_name_both_declare` |  |
| ACT-TRAV.5 | `if`/`foreach` inside a `with` or an activity `constraint` | 11.3.1, 13.1 | refused | n/a | `tests/unit/integration/test_activity_silent_drops.py::test_s4_a_structured_constraint_where_an_expression_list_is_kept` | Located ast2ir error. Plain expression constraints work. |
| ACT-TRAV.6 | Traversal of an action declared in a sub-component; its component instance is chosen at random among candidates | 11.3.1.1 f, 9.1.5 | yes | n/a | `act.multi_comp.001`; `act.comp.random.001`; `tests/unit/integration/test_comp_choice.py::test_ex50_a_traversal_runs_in_any_of_three_instances` |  |
| ACT-TRAV.7 | `comp == this.comp.sub` in a `with` steers the instance | 11.3.1.1 f, 13.1.4 | yes | n/a | `act.comp.steer.001`; `tests/unit/integration/test_comp_choice.py::test_ex143_comp_steers_the_traversal_to_a_sub_instance` |  |
| ACT-TRAV.8 | An action outside the context component's subtree | 11.3.1.1 f (Ex 51) | refused | n/a | `tests/unit/integration/test_comp_choice.py::test_ex51_an_action_outside_the_context_subtree_is_refused`; `tests/unit/integration/test_activity_bc_runs.py::test_an_action_of_a_component_not_instantiated_is_rejected` |  |
| ACT-TRAV.9 | Traversal order: initializers, pre_solve, solve, post_solve, body, then the sub-activity | 11.3.1.1 b | yes | n/a | `act.compound.pre_post.001`; `tests/unit/integration/test_activity_bc_runs.py::test_compound_pre_post_solve_run`; `tests/unit/integration/test_activity_bc_runs.py::test_pre_solve_value_reaches_the_activity` |  |
| ACT-TRAV.10 | A handle is uninitialized until traversed: its fields are read only after the traversal, and constraints on a handle never traversed are vacuous | 11.3.1.1 a | yes | n/a | `tests/unit/integration/test_scope_solve.py::test_a_sub_action_attribute_is_read_after_its_traversal`; `tests/unit/integration/test_lookahead.py::test_a_handle_never_traversed_makes_its_constraints_vacuous`; `tests/unit/integration/test_activity_bc_runs.py::test_compound_solve_exec_may_not_read_a_sub_action` |  |
| ACT-TRAV.11 | Handles traversed in a scope are reset on each entry to it (loop iterations, blocks) | 11.3.1.1 b, 13.4.8 | yes | n/a | `act.solve.reset.001`; `tests/unit/integration/test_lookahead.py::test_ex180_a_loop_iteration_resets_its_handles`; `tests/unit/integration/test_action_tree.py::test_handle_reset_scopes` |  |
| ACT-TRAV.12 | A named handle may be traversed only once in a sequential/parallel/schedule scope | 11.3.1.1 c | partial | n/a | `tests/unit/integration/test_scope_solve.py::test_a_handle_traversed_again_in_its_scope_with_a_with_is_refused` | A second traversal is refused (located) only when it has a `with`. Probe: `a; a;` is accepted and runs `a` twice. |
| ACT-TRAV.13 | Traversal of an abstract action | 11.3.1, 9.2 | refused | n/a | `tests/unit/test_bc_activity_errors.py::test_do_of_an_abstract_action_is_a_located_error`; `tests/unit/test_bc_activity_errors.py::test_a_handle_of_an_abstract_action_is_a_located_error` |  |
| ACT-TRAV.14 | An action that traverses itself, directly or through others | 11.3.1 | refused | n/a | `tests/unit/integration/test_action_tree.py::test_an_action_that_traverses_itself_is_refused` | The error names the chain. |
| ACT-TRAV.15 | Traversal of an atomic action with no exec body still takes part in constraints | 11.3.1 | yes | n/a | `act.traverse.bodiless.001`; `tests/unit/integration/test_activity_bc_runs.py::test_bodiless_traversal_runs_nothing` |  |
| ACT-TRAV.16 | Traversal of a compound action (nested activities, lookahead into a compound not yet traversed) | 11.3.1.1 b ix | yes | n/a | `L0.nested.001`; `act.lookahead.sub.001`; `tests/unit/integration/test_lookahead.py::test_ex184_lookahead_reaches_into_an_untraversed_compound` |  |
| ACT-TRAV.17 | Unresolved traversal target | 11.3.1 | refused | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_unresolved_target_is_an_error`; `tests/unit/integration/test_activity_ir_registry.py::test_invoke_of_unknown_target_is_refused` | Before P0 such a traversal ran coroutine 0. |

### 11.3.1.2 Action attribute initialization (3.1 NEW)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-INIT.1 | **3.1 NEW** Inline non-rand attribute values on a traversal (`a {.x = 3}`, `do A {.x = 4}`) | 11.3.1.2 | yes | n/a | `tests/unit/integration/test_scope_solve.py::test_ex84_initializers_apply_declaration_first_then_traversal`; `tests/unit/integration/test_activity_names.py::test_a_type_traversal_carries_its_initializers` | Values reach pre_solve and body. A later traversal of the same type keeps its own initial values. |
| ACT-INIT.2 | Initializers on the handle declaration apply first, then the traversal's | 11.3.1.1 b i-ii | yes | n/a | `tests/unit/integration/test_scope_solve.py::test_ex84_initializers_apply_declaration_first_then_traversal`; `tests/unit/integration/test_activity_names.py::test_the_declarations_initializers_come_first`; `tests/unit/integration/test_activity_names.py::test_a_block_handles_initializers_come_first` |  |
| ACT-INIT.3 | Initializer to a nested path (`.s.f = 3`) and to a `ref` field (`.reg = comp.regs.csr`) | 11.3.1.2 | partial | n/a | `tests/unit/integration/test_bc_action_ref_fields.py::test_an_action_ref_field_is_set_by_its_traversal`; `tests/unit/integration/test_activity_names.py::test_a_traversal_carries_its_initializers` | The `ref` field form runs. The nested struct path is checked only in the IR. |
| ACT-INIT.4 | Rules b-f: an initializer may not mutate action attributes, may call only side-effect-free functions, and may initialize only pre_solve-visible fields | 11.3.1.2 b-f | untested | n/a | — | No test checks any of these rules. |

## 11.3.2 Action handle arrays (3.1 NEW: multi-dimensional)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-HARR.1 | Traversal of one element by a constant index (`a_arr[1];`) | 11.3.2 | yes | n/a | `act.traverse.handle.index.001`; `tests/unit/integration/test_activity_silent_drops.py::test_s1_an_array_element_traversal_runs_its_element_node` |  |
| ACT-HARR.2 | Traversal of an element by a computed or random index (`aa[i]`, `aa[2 - i]`, with a `with`) | 11.3.2 | yes | n/a | `act.traverse.handle.index.001`; `tests/unit/test_bc_activity_loops.py::test_a_computed_index_traverses_that_element`; `tests/unit/test_bc_activity_loops.py::test_a_picked_element_takes_a_with_on_the_index` | A loop that picks elements needs a constant count (`tests/unit/test_bc_activity_loops.py::test_a_loop_picking_elements_needs_a_constant_count`). Running past the end is refused (`tests/unit/test_bc_activity_loops.py::test_a_loop_past_the_end_of_a_handle_array_is_refused`). |
| ACT-HARR.3 | Traversal of a whole array (`a_arr;`) in sequence, parallel, schedule or select (Table 24) | 11.3.2, Table 24 | no | n/a | — | Probe: lowering crashes with `KeyError (0, 'a_arr')` in a sequence, a `parallel` and a `select`. Workaround: `foreach (h : a_arr) h;` (`tests/unit/test_bc_activity_loops.py::test_foreach_over_a_handle_array_traverses_each_element`). |
| ACT-HARR.4 | **3.1 NEW** Multi-dimensional handle arrays (`A a[3][2]`): traversal of an element or a sub-array | 11.3.2 (Ex 87) | no | n/a | — | Probe: ast2ir reports a located "traversal of 'a_arr' with 2 subscripts is not supported yet", but no test pins it. |
| ACT-HARR.5 | `with`/initializer on a whole-array traversal is illegal | 11.3.2 | untested | n/a | — | Whole-array traversal does not lower (ACT-HARR.3). |

## 11.3.3 Sequential block

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-SEQ.1 | `sequence { }` / `{ }`: each sub-activity completes before the next starts | 11.3.3 | yes | n/a | `L0.seq.bodies.001`; `act.compound.nested_labeled.001`; `tests/unit/integration/test_activity_bc_runs.py::test_handles_of_different_types_in_order` |  |

## 11.3.4 Parallel

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-PAR.1 | `parallel { }`: branches start together, run without further sync, and join all by default | 11.3.4 | yes | n/a | `tests/unit/integration/test_bc_yield.py::test_yield_interleaves_parallel_bodies`; `tests/unit/test_sim_tb.py::test_sim_tb_pyvm`; `tests/unit/integration/test_act_c_schedule.py::test_interleaved_traversals_run_in_the_same_order_on_c` | |

## 11.3.5 Schedule

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-SCHED.1 | `schedule { }`: the tool picks a legal order (flow and resource dependencies respected) | 11.3.5 | yes | n/a | `act.schedule.ordered.001`; `tests/unit/integration/test_activity_bc_runs.py::test_schedule_runs_producer_before_consumer`; `tests/unit/integration/test_activity_bc_runs.py::test_schedule_lockers_of_one_resource_take_turns`; `tests/unit/integration/test_activity_bc_runs.py::test_schedule_state_writers_take_turns_in_seeded_order` |  |
| ACT-SCHED.2 | A schedule with no legal order (buffer cycle) | 11.3.5 | refused | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_schedule_buffer_cycle_rejected` | Refused at lowering (`UnsupportedConstructError`). |
| ACT-SCHED.3 | Scheduling constraints (`constraint sequence {..}` / `parallel {..}`) in an activity or action body | 11.2.1, 13.x | yes | n/a | `act.schedule.constraint.001`; `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_orders_independent_labelled_members`; `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_in_action_body_orders_schedule`; `tests/unit/integration/test_activity_bc_runs.py::test_parallel_constraint_over_independent_members_runs_both` | Supported only over members of one `schedule`. Anything else is refused (`tests/unit/integration/test_activity_bc_runs.py::test_scheduling_constraint_outside_one_schedule_rejected`, `::test_sequence_constraint_against_flow_rejected`, `::test_parallel_constraint_over_tied_members_rejected`). Full rows belong to area e. |

## 11.3.6 Fine-grained scheduling (join specifications)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-JOIN.1 | `parallel join_branch(L, ...)` | 11.3.6 a | yes | n/a | `act.join_branch.001`; `tests/unit/integration/test_activity_bc_runs.py::test_parallel_join_branch_runs_and_continues_after_named_branch` | |
| ACT-JOIN.2 | `join_branch` label not a top-level branch / unknown | 11.3.6 a.1 | refused | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_join_branch_unknown_label_is_located_error`; `tests/unit/integration/test_activity_ir_registry.py::test_every_activity_ir_node_lowers_or_is_refused` | The registry row `ActivityParallel[BRANCH-unknown]` covers a label nested below the top level. |
| ACT-JOIN.3 | `parallel join_select(N)` | 11.3.6 b | yes | n/a | `act.join_select.001`; `tests/unit/integration/test_activity_bc_runs.py::test_parallel_join_select_runs` | `join_select(0)` == `join_none` is untested; a probe ran it. |
| ACT-JOIN.4 | `parallel join_none` | 11.3.6 c | partial | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_parallel_join_none_runs` | The test checks only that every branch runs (sorted trace), not that the next statement skips the join. |
| ACT-JOIN.5 | `parallel join_first(N)` | 11.3.6 d | partial | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_parallel_join_first_runs`; `tests/unit/integration/test_act_c_schedule.py::test_join_first_lets_a_started_branch_finish_on_c` | As ACT-JOIN.4: the tests check that the branches run and that a started branch finishes, not the first-N run-time join. |
| ACT-JOIN.6 | Join specs on `schedule` | 11.3.5, 11.3.6 | partial | n/a | `tests/unit/integration/test_activity_shape.py::test_schedule_join_read`; `tests/unit/integration/test_activity_bc_runs.py::test_schedule_join_first_over_interacting_members_rejected` | The IR keeps the spec. `join_first` over interacting members is refused. Probe: `schedule join_none` runs, but no test checks its behaviour. |
| ACT-JOIN.7 | A fine-grained block's scope ends at the containing sequential block (everything started there completes before the statement after that block) | 11.3.6 (closing rules) | no | n/a | — | Probe: with a labeled `L: sequence {...}` the rule holds. With an unlabeled single-statement `sequence { parallel join_none {...} }` or a `repeat` body, the statement after the block runs before the un-joined branch (`[3, 1]`). |

## 11.3.7 Atomic block

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-ATOM.1 | `atomic { }` runs its statements in order | 11.3.7 | yes | n/a | `act.atomic.body.001`; `tests/unit/integration/test_activity_shape.py::test_atomic_body_non_empty` |  |
| ACT-ATOM.2 | No inferred action inside an atomic set; one it needs is inferred before it (Ex 101) | 11.3.7 | yes | n/a | `flow.atomic.no_infer_inside.001`; `tests/unit/integration/test_infer_planner.py::test_no_action_is_inferred_inside_an_atomic_block`; `tests/unit/integration/test_infer_planner.py::test_an_action_an_atomic_block_needs_is_inferred_before_it` | |
| ACT-ATOM.3 | Atomic set vs resource scheduling (Ex 102): outside actions depend on the whole cluster | 11.3.7 | untested | n/a | — |  |

## 11.4 Activity control flow

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-CF.1 | `repeat (N)`, single-statement or block body | 11.4.1 | yes | n/a | `act.repeat.single_stmt.001`; `tests/unit/integration/test_activity_bc_runs.py::test_single_statement_loop_bodies_run` |  |
| ACT-CF.2 | `repeat (i : N)`: the index variable is read in a `with` and indexes parent arrays | 11.4.1 b | yes | n/a | `tests/unit/integration/test_bc_loop_index_with.py::test_repeat_index`; `tests/unit/test_bc_activity_loops.py::test_a_with_reads_the_loop_index`; `tests/unit/test_bc_activity_loops.py::test_a_with_subscripts_a_parent_array_by_the_index` | |
| ACT-CF.3 | `repeat` with a rand count, and a count of 0 | 11.4.1 b, d | untested | n/a | — | Probe: `rand bit[3] n in [2..3]; repeat (n)` runs. Zero-count is tested only for procedural `repeat` (`proc.repeat.zero.001`). |
| ACT-CF.4 | `repeat ... while (c);` runs its body before the first test | 11.4.2 | yes | n/a | `act.repeat.while.001`; `tests/unit/integration/test_activity_bc_runs.py::test_repeat_while_runs_body_first` |  |
| ACT-CF.5 | `foreach` over a fixed-size data array: iterator, index, or both | 11.4.3 | yes | n/a | `act.foreach.001`; `tests/unit/test_bc_activity_loops.py::test_foreach_iterator_and_index`; `tests/unit/test_bc_activity_loops.py::test_foreach_traverses_once_per_element` | |
| ACT-CF.6 | `foreach` over an action-handle array | 11.4.3 a | yes | n/a | `tests/unit/test_bc_activity_loops.py::test_foreach_over_a_handle_array_traverses_each_element`; `tests/unit/test_bc_activity_loops.py::test_elements_picked_by_a_loop_keep_their_constraints` |  |
| ACT-CF.7 | `foreach` over a list, map or set in an activity | 11.4.3 a, d.2-3 | no | n/a | — | Probe: lowering fails with an unlocated `LoweringError: foreach in an activity is supported over a fixed-size array only`. |
| ACT-CF.8 | `select` picks one branch | 11.4.4 a | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_select_with_no_feasible_branch_is_an_error`; `tests/unit/integration/test_activity_symbols.py::test_every_choice_of_the_selects_is_reached` |  |
| ACT-CF.9 | `select` guards `(cond)` | 11.4.4 b | yes | n/a | `act.select.guard.enum.001` |  |
| ACT-CF.10 | `select` weights `[w]` (missing weight = 1) | 11.4.4 d-e | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_weighted_select_is_random_not_a_rotation` | Missing-weight-is-1 is not checked separately. Weight over a handle-array branch depends on ACT-HARR.3 (no). |
| ACT-CF.11 | `select` never picks a branch the constraints, flow or resources make impossible; none feasible is an error | 11.4.4 c, f | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_select_skips_branch_whose_with_contradicts_the_action`; `tests/unit/integration/test_activity_bc_runs.py::test_select_skips_branch_a_committed_value_rules_out`; `tests/unit/integration/test_activity_bc_runs.py::test_select_skips_branch_whose_buffer_no_action_produces`; `tests/unit/integration/test_activity_bc_runs.py::test_select_with_no_branch_that_can_run_rejected` |  |
| ACT-CF.12 | `select` with fewer than two branches is illegal (grammar) | 11.4.4.1 | no | n/a | — | Probe: `select { do A; }` is accepted and runs `A`. |
| ACT-CF.13 | `if` / `if-else` (rand condition chosen for legal scheduling) | 11.4.5 | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_single_statement_loop_bodies_run`; `tests/unit/integration/test_scope_solve.py::test_ex84_initializers_apply_declaration_first_then_traversal`; `tests/unit/integration/test_scope_solve.py::test_an_activity_constraint_in_an_untaken_branch_is_not_in_force` |  |
| ACT-CF.14 | `match` with `[v]`, `[a, b]`, `[a..b]` and `default` choices | 11.4.6 | yes | n/a | `tests/unit/test_bc_activity_match.py::test_activity_match_runs_the_choice_the_subject_selects` |  |
| ACT-CF.15 | `match` with no match and no default is an error | 11.4.6 g | yes | n/a | `tests/unit/test_bc_activity_match.py::test_activity_match_with_no_match_and_no_default_is_an_error` | A run-time error. The solver does not steer the subject away from such a value. |
| ACT-CF.16 | `match` with several matching choices picks one at random | 11.4.6 d | no | n/a | — | Probe: with `s == 5` matching `[0..5]` and `[5..9]`, the first choice is taken on every iteration and seed. |

## 11.5 Replicate

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-REP.1 | `replicate (N)` in a sequential scope | 11.5.1 | yes | n/a | `act.replicate.001`; `tests/unit/integration/test_activity_bc_runs.py::test_replicate_runs_count_times` |  |
| ACT-REP.2 | `replicate (j : N)` with an index variable | 11.5.1 b | yes | n/a | `tests/unit/integration/test_bc_loop_index_with.py::test_unlabeled_replicate_index`; `tests/unit/integration/test_scope_solve.py::test_a_labeled_replicate_runs_each_iteration_on_its_own_node` |  |
| ACT-REP.3 | Labeled replicate `R[]:`: each expansion is its own node | 11.5.1 e | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_labeled_replicate_runs_each_iteration`; `tests/unit/integration/test_action_tree.py::test_the_pass_unrolls_a_labeled_replicate_onto_its_nodes` | Needs a constant count (`tests/unit/integration/test_action_tree.py::test_a_labeled_replicate_needs_a_constant_count`). |
| ACT-REP.4 | Reference into a label array from outside (`R[1].x`) | 11.5.1 e, 11.8.3 | no | n/a | — | Probe: an unlocated `LoweringError: unsupported constraint expression ExprAttribute`. |
| ACT-REP.5 | Statement label on a replicate (`L: replicate ...`) | 11.5.1, 11.8 | refused | n/a | `tests/unit/integration/test_activity_names.py::test_a_label_on_a_replicate_statement_is_refused` |  |
| ACT-REP.6 | `replicate` directly in `parallel`/`schedule` (expands into N branches) | 11.5.1 c | refused | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_replicate_directly_in_parallel_rejected` | Refused at lowering. This is the LRM's headline use of `replicate`. |
| ACT-REP.7 | `replicate` directly in a `select` (expands into N branches) | 11.5.1 c | no | n/a | — | Probe: treated as ONE branch that runs all N copies, so the scenario is wrong and nothing is reported. |
| ACT-REP.8 | Count known at solve time; a count set in a runtime exec block is illegal | 11.5.1 d | untested | n/a | — |  |

## 11.6 Extension and inheritance

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-INH.1 | `extend action` contributing an activity to an action that has one (implied `schedule`, Ex 117) | 11.6 | refused | n/a | `tests/unit/integration/test_type_body_semantics.py::test_a_second_activity_is_refused_not_a_replacement` | Probe: the `extend` form gets the same located refusal as the test's two-activities-in-one-body form. When the extension gives the only activity, it runs (probe), untested. |
| ACT-INH.2 | A derived action's activity shadows the base's; with none of its own, it runs the base's | 11.6 | yes | n/a | `tests/unit/test_bc_activity_inherit.py::test_a_derived_activity_shadows_the_bases`; `tests/unit/test_bc_activity_inherit.py::test_a_derived_action_with_no_activity_runs_its_bases`; `tests/unit/test_bc_activity_inherit.py::test_inherited_activity_reaches_two_levels` |  |
| ACT-INH.3 | `super;` in an activity runs the base's activity in place (also nested, and through an inherited activity) | 11.6 (Ex 119) | yes | n/a | `tests/unit/test_bc_activity_inherit.py::test_super_runs_the_base_activity_in_place`; `tests/unit/test_bc_activity_inherit.py::test_super_in_a_nested_block`; `tests/unit/test_bc_activity_inherit.py::test_super_reaches_an_inherited_activity` |  |
| ACT-INH.4 | `super;` with no base activity | 11.6 | refused | n/a | `tests/unit/test_bc_activity_inherit.py::test_super_with_no_base_is_an_error` |  |
| ACT-INH.5 | `super.`-prefixed activity paths into the base's named sub-activities | 11.6 | no | n/a | — | Hierarchical activity paths do not work (ACT-NAME.3). |

## 11.7 Symbols

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-SYM.1 | `symbol s { ... }` called as an activity node | 11.7 (Ex 120) | yes | n/a | `act.symbol.001`; `tests/unit/integration/test_activity_symbols.py::test_ex120_a_symbol_is_its_body_where_it_is_named` |  |
| ACT-SYM.2 | Symbol parameters: a handle, a value, an array element | 11.7 (Ex 121) | yes | n/a | `act.symbol.001`; `tests/unit/integration/test_activity_symbols.py::test_ex121_a_handle_parameter_traverses_its_argument`; `tests/unit/integration/test_activity_symbols.py::test_a_value_parameter_is_its_argument`; `tests/unit/integration/test_activity_symbols.py::test_an_array_element_argument_and_an_index_parameter` |  |
| ACT-SYM.3 | Nested symbols, an inherited symbol, a labeled call, a symbol in a sub-action's cone | 11.7 | yes | n/a | `tests/unit/integration/test_activity_symbols.py::test_symbols_nest_and_each_argument_is_the_callers`; `tests/unit/integration/test_activity_symbols.py::test_a_labeled_call_a_later_declaration_and_an_inherited_symbol`; `tests/unit/integration/test_activity_symbols.py::test_a_symbol_in_a_sub_action_is_in_its_parents_cone` |  |
| ACT-SYM.4 | Recursive symbol, a value passed for a handle parameter, `with` on a symbol call | 11.7 | refused | n/a | `tests/unit/integration/test_activity_symbols.py::test_refused_with_a_location` | Checked by pssparser at link time, with a location. |

## 11.8 Named sub-activities

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-NAME.1 | Labeled activity statements (`L1: sequence {...}`, `L: parallel`) | 11.8.1 | yes | n/a | `act.compound.nested_labeled.001`; `tests/unit/integration/test_activity_shape.py::test_scope_labels_kept`; `tests/unit/integration/test_activity_shape.py::test_labeled_body_block_is_kept_as_a_block` |  |
| ACT-NAME.2 | Label scoping: labels unique within the enclosing named sub-activity, and no clash with handle names (Ex 122, 123) | 11.8.2 | untested | n/a | — | Probe: pssparser reports both cases ("duplicate declaration of 'L2'", "... of 'a'") with a location, but no test covers labels. |
| ACT-NAME.3 | Hierarchical references through labels (`b1.my_seq.a.x` from the parent, `L.a.x` in the same activity, Ex 124) | 11.8.3 | no | n/a | — | Probe: `L.a.x` in a `with` fails with an unlocated `LoweringError` (ExprAttribute). Probe: the constraint `b1.my_seq.a.x == 7` in the parent is **silently ignored**, so the run gives random values. |

## 11.9-11.11 Binding

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-BIND.1 | `bind p.o c.i;` explicit flow-object bind in an activity | 11.9 | yes | n/a | `flow.buffer.bind.001`; `flow.buffer.bind.choice.001`; `tests/unit/integration/test_bc_flow_objects.py::test_a_bound_input_is_the_output` |  |
| ACT-BIND.2 | Bind operands that are not flow-object references | 11.9 | refused | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_bind_operands_must_be_references` |  |
| ACT-BIND.3 | Stream bind between sequential (not parallel) actions | 11.9, 14.x | refused | n/a | `tests/unit/integration/test_activity_bind.py::test_bc_refuses_a_stream_bind_in_sequence`; `tests/unit/integration/test_activity_bc_runs.py::test_stream_bind_in_sequence_rejected` |  |
| ACT-BIND.4 | Hierarchical flow-object bind (compound's output/input to a child's) | 11.10 | partial | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_compound_passes_its_childs_output_on` | Output side tested. Compound input to child input is untested. |
| ACT-BIND.5 | Hierarchical resource bind (`bind r s1.r;`, compound's claim delegated to a sub-action) | 11.11 | untested | n/a | — | Probe: accepted and runs (both children got one instance). A compound's lock held through its activity is tested (`tests/unit/integration/test_bc_resources.py::test_a_compound_holds_its_lock_through_its_activity`), but not the explicit bind. |

## 11.x Activity constraints

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-CON.1 | `constraint { ... }` inside an activity: in force in its block, lookahead from earlier traversals | 11.2.1, 13.1.9 | yes | n/a | `act.constraint.001`; `tests/unit/integration/test_scope_solve.py::test_an_activity_constraint_holds_in_its_block`; `tests/unit/integration/test_scope_solve.py::test_an_activity_constraint_in_an_untaken_branch_is_not_in_force` | Full solve semantics belong to area e. |

### Combinations

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT-X.1 | `parallel` x resource locks: branches take different instances, look ahead at constrained claims, and over-subscription is an error | 11.3.4, 15.2 | yes | n/a | `neg.lock.overcommit.001`; `resource.share.pool.001`; `tests/unit/integration/test_bc_resources.py::test_parallel_locks_take_different_instances`; `tests/unit/integration/test_bc_resources.py::test_parallel_over_subscription_is_an_error` |  |
| ACT-X.2 | `parallel` x lock/share of a one-instance pool | 11.3.4, 15.2 | yes | n/a | `neg.lock.share.overlap.001`; `tests/unit/integration/test_bc_resources.py::test_shares_may_overlap` |  |
| ACT-X.3 | `parallel` x resource arrays / loops in branches | 11.3.4, 15.4 | yes | n/a | `resource.lock.array.001`; `tests/unit/test_bc_resource_arrays.py::test_parallel_array_locks_take_four_distinct_instances`; `tests/unit/integration/test_bc_resources.py::test_loops_in_parallel_branches_lock_disjoint_instances` |  |
| ACT-X.4 | `select` x resources (a branch locking what a parallel sibling holds is skipped) | 11.4.4, 15.2 | yes | n/a | `resource.select.lock.enum.001`; `tests/unit/integration/test_activity_bc_runs.py::test_select_skips_branch_locking_what_a_parallel_sibling_holds`; `tests/unit/integration/test_infer_planner.py::test_a_select_and_lock_in_parallel_leaves_room_for_every_branch`; `tests/unit/test_bc_exec_resources.py::test_ex294_select_over_lock_and_share` | |
| ACT-X.5 | `select` x inference (a branch whose input can or cannot be inferred) | 11.4.4, 18.2 | yes | n/a | `flow.select.infer.enum.001`; `tests/unit/integration/test_infer_planner.py::test_a_select_branch_that_cannot_get_its_input_is_skipped`; `tests/unit/integration/test_infer_planner.py::test_a_select_branch_whose_input_can_be_inferred_is_kept` | |
| ACT-X.6 | `parallel` x inference (each concurrent consumer gets an inferred producer) | 11.3.4, 18.2 | yes | n/a | `flow.par.infer.enum.001` | |
| ACT-X.7 | `parallel` x state flow objects (a reader never sees a parallel writer's write early) | 11.3.4, 14.x | yes | n/a | `flow.state.par_rw.001`; `flow.state.par_rw.002` | |
| ACT-X.8 | `parallel` x stream flow objects (partners share one object and one instance) | 11.3.4, 14.x | yes | n/a | `flow.stream.pair.001`; `tests/unit/integration/test_activity_bc_runs.py::test_stream_partners_share_one_object`; `tests/unit/integration/test_activity_bc_runs.py::test_stream_partners_share_a_component_instance` |  |
| ACT-X.9 | `schedule` x flow objects (producer before consumer, consumer waits for every producer, unconsumed output) | 11.3.5, 14.x | yes | n/a | `act.schedule.ordered.001`; `tests/unit/integration/test_activity_bc_runs.py::test_schedule_consumer_waits_for_every_producer`; `tests/unit/integration/test_activity_bc_runs.py::test_schedule_with_unconsumed_output_runs` |  |
| ACT-X.10 | `schedule` x resources (lockers take turns, sharers both run) | 11.3.5, 15.2 | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_schedule_lockers_of_one_resource_take_turns`; `tests/unit/integration/test_activity_bc_runs.py::test_schedule_sharers_of_one_resource_both_run` |  |
| ACT-X.11 | `schedule` x join spec x flow (`join_first` over interacting members) | 11.3.5, 11.3.6 | refused | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_schedule_join_first_over_interacting_members_rejected` |  |
| ACT-X.12 | Join specs x `parallel` (subset joins) | 11.3.6 | yes | n/a | `act.join_branch.001`; `act.join_select.001` | See ACT-JOIN.1/3. |
| ACT-X.13 | `replicate` x `parallel`/`schedule` | 11.5.1, 11.3.4 | refused | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_replicate_directly_in_parallel_rejected` | Wrapping the replicate in a `sequence` inside the `parallel` makes it one branch, which is a different scenario. |
| ACT-X.14 | `replicate` x `select` | 11.5.1, 11.4.4 | no | n/a | — | See ACT-REP.7: silently one branch. |
| ACT-X.15 | Loop index x `with` x `parallel` branches / handles / parent constraints | 11.4.1, 13.1.4 | yes | n/a | `tests/unit/integration/test_bc_loop_index_with.py::test_in_parallel_branches`; `tests/unit/integration/test_bc_loop_index_with.py::test_with_a_handle_and_a_parent_constraint`; `tests/unit/integration/test_bc_loop_index_with.py::test_nested_loops` |  |
| ACT-X.16 | Atomic x inference | 11.3.7, 18.2 | yes | n/a | `flow.atomic.no_infer_inside.001` | See ACT-ATOM.2. |
| ACT-X.17 | Parallel branches x address claims (disjoint placement) | 11.3.4, 21.x | yes | n/a | `tests/unit/test_bc_addr_claim.py::test_claims_of_parallel_branches_are_disjoint`; `tests/unit/test_bc_addr_claim.py::test_contiguous_claims_of_parallel_branches_are_disjoint` |  |
| ACT-X.18 | `with` soft x activity-constraint soft x type soft (priority) | 11.3.1, 13.1.12 | yes | n/a | `constraint.soft_priority_activity.001`; `constraint.soft_priority_with.001`; `tests/unit/integration/test_bc_with_soft.py::test_a_with_soft_beats_an_activity_constraint_soft` |  |
| ACT-X.19 | Activity constraint x `dist` | 11.2.1, 13.1.11 | yes | n/a | `tests/unit/integration/test_bc_dist.py::test_a_dist_in_an_activity_constraint_weights_the_values` |  |
| ACT-X.20 | Lookahead across traversals, `with`, symbols and compounds | 11.3.1, 13.4.9-10 | yes | n/a | `act.lookahead.001`; `act.solve.order.001`; `tests/unit/integration/test_lookahead.py::test_without_lookahead_each_lookahead_test_fails_on_some_seed`; `tests/unit/integration/test_activity_symbols.py::test_without_lookahead_the_symbol_constraint_fails_on_some_seed` | Calibrated: each test fails with lookahead off. |
| ACT-X.21 | Parallel bodies x `yield` / timed imports | 11.3.4, 20.7.14 | yes | n/a | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip90_yield_in_a_function_two_parallel_bodies_call`; `tests/unit/test_sim_tb.py::test_sim_tb_pyvm` |  |

### Gaps

- **Whole-array traversal** (`a_arr;`, Table 24) crashes lowering with a
  `KeyError` in a sequence, a `parallel` and a `select` (ACT-HARR.3).
  `with`/initializer legality on it is therefore untested (ACT-HARR.5).
- **3.1 NEW multi-dimensional handle arrays** (11.3.2) are not supported.
  ast2ir refuses them with a location, but no test pins the refusal
  (ACT-HARR.4).
- **Hierarchical references through named sub-activities** (11.8.3) fail:
  `L.a.x` in a `with` raises an unlocated `LoweringError`, and a parent's
  constraint `b1.my_seq.a.x == 7` is silently ignored (ACT-NAME.3). Label
  arrays (`R[1].x`, ACT-REP.4) and `super.`-prefixed paths (ACT-INH.5) fail
  the same way.
- **`replicate` semantics**: refused directly under `parallel`/`schedule`
  (ACT-REP.6), and silently one branch under `select` (ACT-REP.7, ACT-X.14).
- **Activity `foreach` over list/map/set**: an unlocated `LoweringError`
  (ACT-CF.7).
- **`match` with several matching choices** always takes the first instead
  of a random one (ACT-CF.16).
- **Fine-grained scope bound**: un-joined branches are not waited for at an
  unlabeled one-statement `sequence` or a `repeat` body (ACT-JOIN.7).
  `join_none`/`join_first` behaviour (what the next statement waits for) is
  not asserted (ACT-JOIN.4/5). Join specs on `schedule` are lowered, but
  only a refusal is tested (ACT-JOIN.6).
- **Multiple activities / `extend action` adding an activity** (implied
  `schedule`, Ex 117) is refused (ACT-DECL.2, ACT-INH.1).
- **Traverse-once rule** enforced only when the second traversal has a
  `with`; `a; a;` runs twice (ACT-TRAV.12). `select` with one branch is
  accepted (ACT-CF.12).
- Untested: annotations on activity statements (ACT-DECL.7), initializer
  rules 11.3.1.2 b-f (ACT-INIT.4), atomic vs resources (ACT-ATOM.3), rand
  and zero `repeat` counts (ACT-CF.3), replicate count rules (ACT-REP.8),
  label scoping errors (ACT-NAME.2, front end catches them), hierarchical
  resource bind (ACT-BIND.5).
- `tests/patterns/*.pss` and `KNOWN_LIMITATIONS.md` concern the legacy SV
  lowering, not bc. They are not cited as evidence. Their note that
  pssparser cannot parse join specs is stale: the join-spec tests above
  parse them.
- `tests/unit/integration/test_pss_activity_rt.py` runs the be-py
  `ScenarioRunner`, not bc. It is not cited.
