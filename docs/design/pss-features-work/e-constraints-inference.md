# Area E: constraints, randomization and inference (LRM 13, 14)

Written 2026-12-01 against PSS 3.1 final (`Portable_Test_Stimulus_Standard_v3.1.md`)
and the `labs/cuts` checkout. Conventions: `PLAN.md` in this directory.

Column notes for this area:

- **bc** is `pssc test` / `pssc run` on pyvm. Most cited tests lower through
  `PSSToScenarioPass(exports=[root])` (the `_lower` harness in
  `test_activity_bc_runs.py`) and run on pyvm with the dv-solve backend; the
  corpus adapter lowers the same way. `pssc test`/`pssc run` lower with every
  action exported (`src/pssc/testing/bc_session.py`); stream inference runs
  there too (INF.5).
- **op-model**: the profile never solves. Every solve-time row is `n/a`. That
  includes op-model-sv, although its `target_cfg` publishes
  `HAVE_RUNTIME_SOLVER=true` (`src/pssc/targets/progseq_tgt.py`). Only the
  procedural `randomize` statement can appear in an op-model body, and all four
  targets refuse it with its line: `tests/progseq/matrix/test_m_refusals.py::randomize`
  (pattern `` `randomize` is not lowered to ``; `StmtRandomize` is `NotProduced`
  in `tests/progseq/test_emitter_kind_registry.py`). An action with rand
  attributes or an activity is not an op-model entry (the corpus op-model
  columns say `UNSUPPORTED ... export_action.py`).
- The `tests/unit/integration/test_pss_*_constraints_rt.py`, `test_inheritance_runtime.py`
  and `test_collection_constraints_rt.py` files run `load_pss` + the
  zuspec.dataclasses solver, not bc. They show that the front end translates the
  construct, but they are not evidence for the bc column and are not cited as such.
- The corpus `lrm` column uses the draft's clause numbers (16.x for constraints).
  The ids are cited as they are.

## 13.1 Algebraic constraints

### 13.1.1 Member constraints, 13.1.3 inheritance, 13.1.4 in-line `with`

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CS.1 | Unnamed fixed constraint (`constraint e;` / `constraint { ... }`) | 13.1.1 | yes | n/a | `tests/unit/integration/test_bc_boolean_antecedents.py::test_the_values_are_exactly_the_satisfying_ones`; `act.solve.order.001` | The boolean-antecedents test compares the set of solved values with the exact satisfying set over 300 seeds |
| CS.2 | Named fixed constraint block (`constraint c { ... }`) | 13.1.1 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_the_later_block_wins`; `tests/unit/integration/test_bc_unsat_core.py::test_type_constraints_name_both_lines_and_not_the_unrelated_one`; `constraint.soft_priority_decl.001` |  |
| CS.3 | Constraints on struct-type attributes, by path (`s.x`) | 13.1.1, 13.4.1 | yes | n/a | `tests/unit/integration/test_bc_unique.py::test_struct_fields_by_path`; `tests/unit/integration/test_bc_forall.py::test_struct_fields_of_the_type`; `constraint.foreach_array.001` |  |
| CS.4 | Constraints across sub-action handles (`a.val < b.val` in a compound) | 13.1.1, 13.4.7 | yes | n/a | `tests/unit/integration/test_lookahead.py::test_ex179_183_sub_action_values_hold_the_parent_constraint`; `act.solve.order.001` |  |
| CS.5 | Inherited constraints hold in a derived type; unnamed ones are added | 13.1.3 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_base_actions_constraints_hold_on_an_inferred_consumer`; `flow.inherited.claims.001` |  |
| CS.6 | A named constraint in a subtype shadows the base's of the same name (Ex 141) | 13.1.3 | yes | n/a | `tests/unit/integration/test_bc_constraint_shadow.py::test_a_named_struct_constraint_shadows_its_bases` | Ex 141 as structs: `size_align` is replaced, `corrupt_data_size` and the unnamed blocks of both types hold. Actions use the same rule (`constraints.py:type_constraints`) |
| CS.7 | `super.v` in a derived action's constraint | 13.1.3, 17.1 | yes | n/a | `constraint.super_field.001` |  |
| CS.8 | In-line `with` constraint on a traversal | 13.1.4 | yes | n/a | `tests/unit/integration/test_scope_solve.py::test_with_constrains_its_traversal_and_the_parent_looks_ahead`; `tests/unit/integration/test_scope_solve.py::test_a_with_holds_at_its_traversal_only`; `tests/unit/integration/test_scope_cone.py::test_with_ties_the_traversal_to_its_parent`; `act.lookahead.001` |  |
| CS.9 | `if` / `if-else` inside a `with` block | 13.1.4, 13.1.7 | yes | n/a | `tests/unit/integration/test_with_structured_constraints.py::test_if_in_a_with_holds_and_the_untaken_branch_is_free`; `tests/unit/integration/test_with_structured_constraints.py::test_if_else_in_a_with`; `tests/unit/integration/test_with_structured_constraints.py::test_else_if_chain_in_a_with`; `tests/unit/integration/test_with_structured_constraints.py::test_nested_if_and_implication_in_a_with` | Each constraint under an `if` becomes `guard -> e`; the untaken branch is free. `soft` under it solves (CS.46); `dist` under it: located error (`tests/unit/integration/test_ir_rand_forms.py::test_dist_under_if_in_a_with_block_is_still_an_error`) |
| CS.10 | `foreach` inside a `with` block | 13.1.4, 13.1.8 | yes | n/a | `tests/unit/integration/test_with_structured_constraints.py::test_foreach_in_a_with`; `tests/unit/integration/test_with_structured_constraints.py::test_foreach_with_an_element_name_and_an_if`; `tests/unit/integration/test_with_structured_constraints.py::test_foreach_under_if_in_a_with` | Fixed-size arrays unrolled per element (a copy whose `if` folds false is dropped); list path untested |

### 13.1.2 Generic constraints (3.1 NEW)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| GC.1 | A generic constraint is inert until it is referenced | 13.1.1, 13.1.2 | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_an_unreferenced_generic_constraint_is_inert`; `tests/unit/integration/test_generic_constraints.py::test_a_zero_parameter_constraint_is_generic_not_fixed` | |
| GC.2 | A reference from a fixed constraint applies the body, with arguments substituted | 13.1.2 | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_referencing_a_generic_constraint_applies_its_body`; `tests/unit/integration/test_generic_constraints.py::test_two_references_with_different_arguments_both_apply`; `tests/unit/integration/test_generic_constraints.py::test_a_generic_constraint_may_reference_another_one` |  |
| GC.3 | A reference as an operand (`\|\|`, `!`, implication consequent, `if` arm) | 13.1.2 | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_a_reference_is_an_operand_of_a_disjunction`; `tests/unit/integration/test_generic_constraints.py::test_a_reference_under_a_negation_inverts_its_body`; `tests/unit/integration/test_generic_constraints.py::test_a_reference_in_an_if_arm_applies_only_in_that_arm`; `tests/unit/integration/test_generic_constraints.py::test_a_reference_is_an_implication_consequent` |  |
| GC.4 | Value-yielding generic constraint (`constraint int f(int v) v + 1;`) used in an expression | 13.1.2 b | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_a_value_yielding_reference_contributes_its_expression`; `tests/unit/integration/test_generic_constraints.py::test_a_value_yielding_constraint_cannot_stand_alone` | The LRM `max` example (`test_the_lrm_max_example_substitutes_its_ternary`) is checked on the IR only. A probe solved it correctly on bc |
| GC.5 | `numeric` parameter type, one declaration used at two widths | 13.1.2 | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_one_numeric_declaration_serves_two_widths` |  |
| GC.6 | `const` parameter: a random argument is an error | 13.1.2 | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_a_random_actual_for_a_const_parameter_is_rejected`; `tests/unit/integration/test_generic_constraints.py::test_a_literal_actual_for_a_const_parameter_is_accepted` | Front-end check |
| GC.7 | Declared in a component or package (package scope is always static) | 13.1.2 | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_a_component_scope_generic_constraint_applies_to_its_action`; `tests/unit/integration/test_generic_constraints.py::test_a_package_scope_generic_constraint_applies_its_body`; `tests/unit/integration/test_generic_constraints.py::test_a_package_scope_value_constraint_applies_its_expression` |  |
| GC.8 | Inherited from a base type, and a derived declaration shadows it | 13.1.2 c, 13.1.3 | untested | n/a | `tests/unit/integration/test_generic_constraints.py::test_a_generic_constraint_is_inherited_from_a_base_type`; `tests/unit/integration/test_generic_constraints.py::test_a_derived_generic_constraint_shadows_the_base_declaration` | Both tests check the IR only. A bc probe of the shadowing case solved `x > 200` |
| GC.9 | A shadow with a different signature is an error | 13.1.2 c | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_shadowing_with_a_different_parameter_list_is_rejected`; `tests/unit/integration/test_generic_constraints.py::test_shadowing_a_value_constraint_with_another_return_type_is_rejected` | Front-end check |
| GC.10 | Recursion gated by a random expression, or ungated, is an error | 13.1.2 d | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_recursion_gated_by_a_random_expression_is_rejected`; `tests/unit/integration/test_generic_constraints.py::test_ungated_recursion_says_there_is_no_gate` | Front-end check |
| GC.11 | Legal recursion gated by a non-random expression (Ex 140) | 13.1.2 d | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_legal_recursion_is_unrolled`; `tests/unit/integration/test_generic_constraints.py::test_recursion_that_does_not_end_is_refused_at_the_bound` | Unrolled at elaboration: each level's arguments are substituted and its if/implication gate folded to the arm taken (ast2ir `_fold_constant_gates`). Recursion that does not end within 64 levels, or a random argument reaching the gate, is refused naming the constraint |
| GC.12 | `default` / `default disable` under a generic constraint is an error | 13.1.11 g | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_a_default_constraint_under_a_generic_is_rejected`; `tests/unit/integration/test_generic_constraints.py::test_a_default_disable_under_a_generic_is_rejected` | Front-end check |
| GC.13 | A generic constraint referenced as an activity statement (`select { d1; d2; }`, Ex 185) | 13.1.1, 13.4.11 | yes | n/a | `tests/unit/integration/test_activity_generic_constraints.py::test_a_zero_parameter_generic_constraint_statement_applies_its_body`; `tests/unit/integration/test_activity_generic_constraints.py::test_ex157_the_taken_branchs_constraint_holds` | `d1;` is an activity constraint at that point (ast2ir `_generic_constraint_stmt`); in a `select` only the taken branch's holds, and a branch whose constraints cannot hold is pruned. A parameterized one, or one with `with`/subscript, is a located error |
| GC.14 | Deprecated `dynamic constraint d { ... }` | 13.1.1 NOTE | yes | n/a | `tests/unit/integration/test_generic_constraints.py::test_a_dynamic_constraint_declaration_is_accepted`; `tests/unit/integration/test_activity_generic_constraints.py::test_a_dynamic_constraint_statement_applies_its_body` | Inert when unreferenced; traversed in an activity (`d;`) it applies its body, with the parser's deprecation warning |
| GC.15 | A generic constraint may not declare local variables | 13.1.2 a | untested | n/a | none | No test found |

### 13.1.5-13.1.8 Expression, implication, if-else, foreach constraints

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CS.11 | Logical expression constraints (`&&`, `\|\|`, `!`, relational) | 13.1.5 | yes | n/a | `tests/unit/integration/test_bc_boolean_antecedents.py::test_the_values_are_exactly_the_satisfying_ones`; `act.solve.order.001` | Expression forms themselves are area B (LRM 8) |
| CS.12 | Implication `a -> b` / `a -> { ... }` | 13.1.6 | yes | n/a | `tests/unit/integration/test_bc_boolean_antecedents.py::test_the_values_are_exactly_the_satisfying_ones` | Antecedents may be a bare bool, a negation or a conjunction. A negated conjunction as an antecedent is refused: `tests/unit/integration/test_bc_boolean_antecedents.py::test_a_negated_conjunction_as_antecedent_is_refused` |
| CS.13 | `if` / `if-else` constraint | 13.1.7 | yes | n/a | `tests/unit/integration/test_bc_boolean_antecedents.py::test_the_values_are_exactly_the_satisfying_ones` (the `if (!b) ... else ...` case); `constraint.unique_array.001` (an `if` inside `foreach`) | Inside `with`: CS.9 |
| CS.14 | `foreach` constraint over an array (index and value iterators, struct elements, rows) | 13.1.8 | yes | n/a | `tests/unit/integration/test_bc_data_arrays.py::test_constraint_foreach_is_unrolled_per_element`; `tests/unit/integration/test_bc_data_arrays.py::test_constraint_foreach_value_iterator_struct_elements_and_rows`; `constraint.foreach_array.001` |  |
| CS.15 | `foreach` constraint over a list (size from `pre_solve`) | 13.1.8, 13.4.2 | yes | n/a | `tests/unit/integration/test_bc_lists.py::test_rand_list_foreach_bounds_each_element`; `constraint.list_rand.001` | |

### 13.1.9 Forall constraints

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CS.16 | `forall (it: A)` over every handle of a type under the scope, sub-action handles included | 13.1.9 b.1 | yes | n/a | `tests/unit/integration/test_bc_forall.py::test_every_handle_of_the_type`; `tests/unit/integration/test_bc_forall.py::test_a_handle_inside_a_compound_sub_action`; `constraint.forall_actions.001` | The test is calibrated: with the expansion off, every positive case fails |
| CS.17 | `forall` matches subtypes | 13.1.9 | yes | n/a | `tests/unit/integration/test_bc_forall.py::test_a_subtype_handle` |  |
| CS.18 | `forall (it: A in h)` limited to a sub-tree | 13.1.9 c | yes | n/a | `tests/unit/integration/test_bc_forall.py::test_in_a_handle` |  |
| CS.19 | `forall` over struct fields of a type, and with a block body | 13.1.9 | yes | n/a | `tests/unit/integration/test_bc_forall.py::test_struct_fields_of_the_type`; `tests/unit/integration/test_bc_forall.py::test_a_block_body` |  |
| CS.20 | `forall` reaching anonymous traversals | 13.1.9 d | partial | n/a | `tests/unit/integration/test_bc_forall.py::test_an_anonymous_traversal_is_covered`; `tests/unit/integration/test_bc_forall.py::test_an_anonymous_traversal_in_a_loop_and_with_its_own_with`; `tests/unit/integration/test_bc_forall.py::test_an_anonymous_traversal_in_a_sub_action_is_refused` | A `do A` in the scope's own activity is covered (the body joins its `with`). One in a sub-action's activity, under `in h`, or in a `with` block: located error. Flow objects of a `do P` are not reached by `forall (b: buf_t)` |
| CS.21 | `forall` in a `with` block | 13.1.9 b.2 | yes | n/a | `tests/unit/integration/test_bc_forall.py::test_in_a_with_block_covers_the_traversed_action`; `tests/unit/integration/test_bc_forall.py::test_in_a_handle_traversal_with_block`; `tests/unit/integration/test_bc_forall.py::test_struct_fields_in_a_with_block` | Covers the handles and struct fields under the traversed action, `in h` too. A `with` on a `foreach` handle alias: located error |
| CS.22 | `forall` over flow, resource or state object types | 13.1.9 | yes | n/a | `tests/unit/integration/test_bc_forall.py::test_a_buffer_type`; `tests/unit/integration/test_bc_forall.py::test_a_state_type`; `tests/unit/integration/test_bc_forall.py::test_a_resource_type` | Through action handles (`P p;`); not through a `do P` (CS.20) |

### 13.1.10 Unique constraints (array slice: 3.1 NEW, with 8.5.9)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CS.23 | `unique { a, b, c }` over scalar fields, struct fields and a mix | 13.1.10 | yes | n/a | `tests/unit/integration/test_bc_unique.py::test_fields_of_the_type`; `tests/unit/integration/test_bc_unique.py::test_struct_fields_by_path`; `tests/unit/integration/test_bc_unique.py::test_a_field_and_a_struct_field` | Calibrated: a dropped `unique` repeats a value within the seeds |
| CS.24 | `unique` over a whole array, and an array with a scalar in one list | 13.1.10 | yes | n/a | `tests/unit/integration/test_bc_data_arrays.py::test_unique_array_makes_its_elements_distinct`; `tests/unit/integration/test_bc_data_arrays.py::test_unique_array_with_foreach_orders_a_permutation`; `constraint.unique_array.001` | `docs/randomization.rst` still says "arrays are not supported yet", which is stale |
| CS.25 | `unique arr[lo..hi]`: an array slice, constant bounds (3.1 NEW) | 13.1.10, 8.5.9 | yes | n/a | `tests/unit/integration/test_bc_unique.py::test_unique_over_a_constant_slice_holds_for_its_elements_only` | A constant slice is expanded to its element slots (ir-core `constraints.py:_unique_elements`), alone or in a `{...}` list; elements outside the slice stay free (seeds 1-20) |
| CS.26 | `unique` slice with random bounds, and an empty slice (vacuous) | 13.1.10 | yes | n/a | `tests/unit/integration/test_bc_slice_bounds.py::test_unique_over_a_slice_with_random_bounds`; `::test_unique_over_a_random_slice_and_a_scalar`; `::test_unique_over_an_empty_slice_holds`; `::test_the_c_engine_solves_the_same` | A slice with a random bound expands to pairwise `!=` constraints over the array, each guarded by both indices being in `lo..hi` (`constraints.py:_slice_guarded`). An empty constant slice holds vacuously. A random bound past the array's end only reaches the elements that exist. |
| CS.27 | `unique` in a `with` block, and across actions in an activity constraint | 13.1.10, 13.1.4 | yes | n/a | `tests/unit/integration/test_bc_unique.py::test_in_a_with_block`; `tests/unit/integration/test_bc_unique.py::test_across_actions_in_an_activity_constraint` |  |

### 13.1.11 Default value constraints

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CS.28 | `default x == c;` holds like an equality (a conflict is unsat) | 13.1.11 a | yes | n/a | `tests/unit/integration/test_bc_default_constraints.py::test_ex154_a_containing_context_overrides_and_disables`; `tests/unit/integration/test_bc_default_constraints.py::test_a_default_that_contradicts_a_constraint_is_unsat` | No corpus case |
| CS.29 | `default disable x;` | 13.1.11 b | yes | n/a | `tests/unit/integration/test_bc_default_constraints.py::test_a_parent_disables_its_childs_default`; `tests/unit/integration/test_bc_default_constraints.py::test_a_disabled_childs_default_does_not_reach_its_own_solve` |  |
| CS.30 | Precedence: containing context over contained, derived over base, later over earlier | 13.1.11 d | yes | n/a | `tests/unit/integration/test_bc_default_constraints.py::test_a_parent_default_overrides_its_childs`; `tests/unit/integration/test_bc_default_constraints.py::test_a_grandparent_wins_over_a_parent`; `tests/unit/integration/test_bc_default_constraints.py::test_a_derived_struct_overrides_its_base`; `tests/unit/integration/test_bc_default_constraints.py::test_a_later_statement_in_the_same_type_wins` |  |
| CS.31 | `default` / `default disable` on an aggregate applies to every scalar under it | 13.1.11 e | yes | n/a | `tests/unit/integration/test_bc_default_constraints.py::test_disabling_an_aggregate_disables_every_scalar_under_it` |  |
| CS.32 | `default` on a non-rand attribute is an error | 13.1.11 c | yes | n/a | `tests/unit/integration/test_bc_default_constraints.py::test_a_default_on_a_non_rand_attribute_is_refused` |  |
| CS.33 | `default` under a non-constant condition is an error | 13.1.11 f | yes | n/a | `tests/unit/integration/test_bc_default_constraints.py::test_a_default_under_a_condition_is_refused` |  |
| CS.34 | `default` on a flow-object attribute, per input/output reference | 13.1.11 h | untested | n/a | none | A probe with `default v == 5` in a buffer type gave 5 at producer and consumer. The per-reference rule (two references, contradicting defaults, so not the same object) is not tested |
| CS.35 | `default` on a resource-object attribute, per lock/share reference | 13.1.11 i | untested | n/a | none | A probe (`default r.instance_id == 2`) held. Per-reference rule not tested |

### 13.1.12 Soft constraints (3.1 NEW)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CS.36 | `soft e;` holds when nothing conflicts and is dropped by a conflicting hard constraint | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_a_soft_holds_when_nothing_conflicts`; `tests/unit/integration/test_bc_soft_priority.py::test_a_hard_constraint_drops_a_conflicting_soft`; `constraint.soft_priority_decl.001` |  |
| CS.37 | Only a conflicting soft is dropped; a lower soft that does not conflict still holds | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_a_lower_soft_still_holds_where_it_does_not_conflict`; `tests/unit/integration/test_bc_solve_trace.py::test_a_kept_soft_is_not_dropped` |  |
| CS.38 | A set of soft constraints alone never contradicts | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_unsat_core.py::test_soft_is_never_in_the_core` |  |
| CS.39 | Priority: later in the same scope wins | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_the_later_soft_in_a_block_wins`; `tests/unit/integration/test_bc_soft_priority.py::test_the_later_block_wins`; `tests/unit/integration/test_bc_solve_trace.py::test_the_lower_ranked_of_two_conflicting_softs_is_dropped`; `constraint.soft_priority_decl.001` |  |
| CS.40 | Priority: `with` is highest | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_with_soft.py::test_a_with_soft_beats_the_types_soft`; `tests/unit/integration/test_bc_with_soft.py::test_a_with_soft_beats_the_parents_type_soft`; `constraint.soft_priority_with.001` |  |
| CS.41 | Priority: containing scope over its sub-attributes | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_the_action_wins_over_its_struct_attributes_type` |  |
| CS.42 | Priority: among sub-attributes, the later-declared attribute wins (Ex 160 f1/f2/f3) | 13.1.12 | untested | n/a | none | A probe (`rand S1 f1; rand S2 f2; f1.x == f2.x;`, softs 10 and 20) gave 20, f2's value, as the rule says |
| CS.43 | Priority: a derived type over its base; an `extend` over the type it extends | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_a_derived_type_wins_over_its_base`; `tests/unit/integration/test_bc_soft_priority.py::test_an_extension_wins_over_the_type_it_extends`; `constraint.soft_priority_extension.001` |  |
| CS.44 | Priority: among several extensions, the later-applied one wins | 13.1.12 | untested | n/a | none | No test found |
| CS.45 | Priority: a flow-object output's soft over an input's soft | 13.1.12 | partial | n/a | `tests/unit/integration/test_bc_soft_flow.py::test_a_conflicting_input_soft_still_runs_and_the_producer_wins`; `tests/unit/integration/test_bc_soft_flow.py::test_an_agreeing_input_soft_is_kept`; `tests/unit/integration/test_bc_soft_flow.py::test_an_inferred_producer_runs` | A soft over an input is relaxable when the object is picked, and ranks below every other soft, so the producer's wins (`do P; do C;`, a `bind`). Not yet for an inferred producer (`do C;` alone): the consumer is solved first, without the producer's softs, so its soft wins (xfail `test_an_inferred_producers_soft_wins`) |
| CS.46 | `soft` under `if`, an implication or `foreach` | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_a_soft_under_a_taken_if_holds_and_the_else_soft_is_free`; `tests/unit/integration/test_bc_soft_priority.py::test_a_soft_under_an_implication_and_a_nested_if`; `tests/unit/integration/test_bc_soft_priority.py::test_a_conditional_soft_ranks_by_its_place_in_the_block`; `tests/unit/integration/test_bc_soft_priority.py::test_a_soft_in_a_foreach_ranks_the_later_element_higher`; `tests/unit/integration/test_with_conditional_soft.py::test_the_taken_branchs_soft_holds_in_a_with`; `tests/unit/integration/test_with_conditional_soft.py::test_a_soft_in_a_foreach_in_a_with_ranks_the_later_element_higher`; `tests/unit/integration/test_with_conditional_soft.py::test_a_conditional_soft_in_an_activity_constraint` | Lowered as the soft implication `soft (c -> e)` (`!c -> e` for the else), ranked by its place among the block's softs; an unrolled `foreach` gives one soft per element, the later winning. In type constraints, `with` blocks and activity constraints. A `foreach` over a list (kept for the solver) still refuses a soft in its body |
| CS.47 | Aggregate soft (`soft f1 == {.a=0, .b=0}`, Ex 162) | 13.1.12 | yes | n/a | `tests/unit/test_located_features.py::test_model_runs[CS.47]` | Runs on bc (since 1b's struct-literal compare). |
| CS.48 | Soft constraints in `forall` (priority as if expanded in line) | 13.1.12 | untested | n/a | none | No test found |
| CS.49 | Which softs were dropped, and why, is in the solve trace | tool | yes | n/a | `tests/unit/integration/test_bc_solve_trace.py::test_a_conflicting_soft_is_dropped_with_its_line` | `docs/randomization.rst` covers this (`pssc trace show --kind solve`) |

### 13.1.13 Distribution directive

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CS.50 | `dist x in [ ... ]`: values stay in the list without other constraints | 13.1.13 | yes | n/a | `tests/unit/integration/test_bc_dist.py::test_values_stay_in_the_dist_items`; `constraint.dist_weights.001` |  |
| CS.51 | `:=` weight per value of a range; `:/` weight shared across a range | 13.1.13 | yes | n/a | `tests/unit/integration/test_bc_dist.py::test_each_value_weight_repeats_across_the_range`; `tests/unit/integration/test_bc_dist.py::test_divided_weight_is_shared_across_the_range`; `tests/unit/integration/test_bc_dist.py::test_a_heavy_value_dominates`; `constraint.dist_ranges.001` |  |
| CS.52 | Hard constraints take priority over `dist` | 13.1.13 | yes | n/a | `tests/unit/integration/test_bc_dist.py::test_a_hard_constraint_still_holds`; `tests/unit/integration/test_bc_dist.py::test_a_type_constraint_bounds_a_with_dist` |  |
| CS.53 | `dist` ranks below every soft constraint | 13.1.13 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_a_dist_ranks_below_a_soft` | `dist x in [1 := 10, 2 := 10]; soft x == 5;` gives 5: a dist only biases the pick |
| CS.54 | `dist` under `if` / implication | 13.1.13 | refused | n/a | `tests/unit/integration/test_ir_rand_forms.py::test_the_solver_lowering_refuses_them_by_name`; `tests/unit/integration/test_constraint_stmt_registry.py::test_outside_a_constraint_block_a_conditional_dist_is_an_error`; `tests/unit/integration/test_bc_soft_priority.py::test_a_dist_under_a_condition_is_refused_by_line` | Refused, located. dv-solve has a guarded dist (`add_dist_ex`), but only its handle solve honours it; the compiled-context solve bc uses for most problems ignores it silently, even with a constant-true guard |
| CS.55 | Front end keeps items, ranges, weights and operator | 13.1.13 | yes | n/a | `tests/unit/integration/test_ir_rand_forms.py::test_dist_items_keep_value_range_weight_and_operator` |  |

## 13.2 Scheduling constraints

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| SC.1 | `constraint sequence {a, b}` orders members of one `schedule`, written in the schedule or beside it | 13.2 a | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_orders_state_writers`; `act.schedule.constraint.001` |  |
| SC.2 | Scheduling constraint written in the action body | 13.2 | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_in_action_body_orders_schedule`; `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_in_action_body_without_activity_rejected` |  |
| SC.3 | Relating labelled sub-activities | 13.2 | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_orders_independent_labelled_members` |  |
| SC.4 | `constraint parallel {a, b}` (synchronized start) | 13.2 b | yes | n/a | `tests/unit/integration/test_sched_constraints.py::test_parallel_constraint_members_start_together`; `tests/unit/integration/test_activity_bc_runs.py::test_parallel_constraint_over_independent_members_runs_both` | The trace shows both members spawned in one fork before either body runs. v0 gives this only to members that run alone (not tied by flow, resources or a sequence constraint); others are refused |
| SC.5 | A scheduling constraint that conflicts with flow or state ordering is an error | 13.2 e | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_against_flow_rejected`; `tests/unit/integration/test_activity_bc_runs.py::test_parallel_constraint_over_tied_members_rejected`; `tests/unit/integration/test_activity_bc_runs.py::test_parallel_constraint_with_waiting_member_rejected` |  |
| SC.6 | Relating sub-actions of compound members, or members of different blocks (Ex 169) | 13.2 | refused | n/a | `tests/unit/integration/test_sched_constraints.py::test_lrm_sub_flow_example_refused`; `tests/unit/integration/test_activity_bc_runs.py::test_scheduling_constraint_outside_one_schedule_rejected` | `... is not a member of the same schedule; relating sub-actions of compound members, or members of different blocks, needs their activities to synchronize with each other: not supported`, located. The LRM example itself gets it. Design: end of docs/design/pss-features-p4-p5-plan.md |
| SC.7 | A handle that is never traversed, or is in a branch not taken, holds vacuously | 13.2 d | yes | n/a | `tests/unit/integration/test_sched_constraints.py::test_untraversed_handle_holds_vacuously`; `tests/unit/integration/test_sched_constraints.py::test_constraint_with_one_traversed_target_holds_vacuously`; `tests/unit/integration/test_sched_constraints.py::test_handle_in_branch_orders_its_member` | A target never traversed is dropped (ir-core `traversed_names`). A `sequence` target in an `if`/`select`/`match`/sequence-block member orders that whole member; a `parallel` target there, or two targets in one member, is refused |
| SC.8 | Handles traversed in a loop may not be related (error) | 13.2 c | untested | n/a | none | A probe (`repeat (2) { a; }` related to `b`) errors, located, but with the SC.6 reason |

## 13.3 Sequencing constraints on state objects

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| SQ.1 | `prev` relates a state object to the previous state | 13.3 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_state_follows_from_its_prev`; `flow.state.prev.001` |  |
| SQ.2 | No value satisfies a `prev` constraint: error | 13.3 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_prev_constraint_no_value_satisfies_is_an_error` |  |
| SQ.3 | Built-in `initial`; a `prev` constraint holds vacuously for the initial state | 13.3 NOTE, 12.5 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_reader_sees_the_initial_object_then_the_last_output`; `tests/unit/integration/test_bc_flow_objects.py::test_the_initial_object_is_random_where_unconstrained`; `flow.state.prev.001` | Whether `prev` is vacuous on the initial object is shown only through the corpus trace |

## 13.4 Randomization process

### 13.4.1-13.4.5 What is randomized

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| RZ.1 | `rand` action attributes are solved at the start of the action, before its exec blocks (not `pre_solve`) | 13.4.1 b | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_compound_solve_exec_may_use_its_own_fields_and_flow_refs`; `act.solve.order.001`; `types.enum.rand.001` |  |
| RZ.2 | A struct's `rand` sub-fields are random only when the struct field is `rand` | 13.4.1 a | untested | n/a | none | A probe (`S s; rand S r;`) left `s.a` at 0 and varied `r.a` |
| RZ.3 | `rand` list: elements randomized, size not | 13.4.2 | yes | n/a | `tests/unit/integration/test_bc_lists.py::test_rand_list_foreach_bounds_each_element`; `tests/unit/integration/test_bc_lists.py::test_rand_list_empty_solves_nothing`; `constraint.list_rand.001` | |
| RZ.4 | A constraint on a list element that does not exist when the list is randomized is an error | 13.4.2 | yes | n/a | `tests/unit/integration/test_bc_accepted_ignored.py::test_list_element_past_the_end_fails_the_solve` | The solve fails with `a.lst[0] is out of bounds: a.lst has 0 elements (t.pss:9)` (zuspec-solver `_list_elems` adds `size() > k`; be-bc `_list_oob` names it). Only a constant index read outside `\|\|` and `?:` is checked; a model loaded from an image says "no values satisfy" without the name. |
| RZ.5 | Flow objects are randomized with their producer; consumers read the same values | 13.4.3 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_bound_input_is_the_output`; `tests/unit/integration/test_bc_flow_objects.py::test_a_value_the_producers_body_wrote_reaches_the_consumer`; `flow.buffer.bind.001` |  |
| RZ.6 | Resource objects: instance and attributes chosen to satisfy constraints | 13.4.4 | yes | n/a | `tests/unit/integration/test_bc_resources.py::test_instance_id_is_one_of_the_pools_instances`; `resource.rand_attr.001` | Resources are area C; listed here for the solve side |
| RZ.7 | Component assignment (`comp`) is randomized and constrained | 13.4.5, 9.1.5 | yes | n/a | `tests/unit/integration/test_comp_choice.py::test_ex50_a_traversal_runs_in_any_of_three_instances`; `tests/unit/integration/test_comp_choice.py::test_ex143_comp_steers_the_traversal_to_a_sub_instance`; `tests/unit/integration/test_bc_comp_attr_constraints.py::test_a_constraint_on_the_value_steers_the_instance`; `act.comp.random.001` |  |

### 13.4.6 Procedural randomization (`randomize`)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ST-RAND.1s | `randomize x;` / `randomize x with { ... }` on a scalar local in an exec block or a function | 13.4.6, 20.7.12 | yes | refused | `tests/unit/integration/test_bc_randomize.py::test_local_with_range`; `tests/unit/integration/test_bc_randomize.py::test_in_function`; `proc.randomize_with.001`; op-model: `tests/progseq/matrix/test_m_refusals.py::randomize` | op-model: all four targets refuse it with its line, op-model-sv included |
| ST-RAND.2 | Several targets solved together, with `with` | 13.4.6, Ex 177 | yes | refused | `tests/unit/integration/test_bc_randomize.py::test_multi_target`; op-model: `tests/progseq/matrix/test_m_refusals.py::randomize` |  |
| ST-RAND.3 | A target is random whether or not it is declared `rand`; an action field as a target | 13.4.6 | yes | refused | `tests/unit/integration/test_bc_randomize.py::test_action_field`; `tests/unit/integration/test_bc_randomize.py::test_local_without_with_varies` |  |
| ST-RAND.4 | Struct target: `rand` sub-fields random, others invariant, type constraints applied | 13.4.6, Ex 177 | yes | refused | `tests/unit/integration/test_bc_randomize.py::test_struct_local_keeps_type_constraint`; `tests/unit/integration/test_bc_randomize.py::test_struct_non_rand_field_is_kept_and_read` | op-model: `tests/progseq/matrix/test_m_refusals.py` case "randomize a struct after setting its non-rand fields" |
| ST-RAND.5 | Solve-time exec blocks of struct targets run during `randomize` (Ex 178 order) | 13.4.6.1 | yes | n/a | `tests/unit/integration/test_struct_exec_blocks.py::test_randomize_runs_its_struct_targets_blocks`, `tests/unit/integration/test_struct_exec_blocks.py::test_randomize_reads_what_pre_solve_sets` | The LRM's example (3.0 Ex 150, `randomize v1, v2`) prints its order exactly, the non-rand `f2` included; a value pre_solve sets bounds the solve. be-bc procedural.py `_randomize_solve_execs` |
| ST-RAND.6 | Struct randomization only on the solve platform (not from target exec blocks) | 13.4.6.1 | no | n/a | none | bc has no solve/target split for this. A probe of `randomize s;` on a struct in `exec body` ran and was not flagged |
| ST-RAND.7 | `with` reads locals, the loop index, parameters, action and component fields | 13.4.6, 20.7.12 | yes | refused | `tests/unit/integration/test_bc_randomize.py::test_with_reads_a_local`; `tests/unit/integration/test_bc_randomize.py::test_with_reads_the_loop_index`; `tests/unit/integration/test_bc_randomize.py::test_with_reads_a_function_parameter`; `tests/unit/integration/test_bc_randomize.py::test_with_reads_a_component_field`; op-model: `tests/progseq/matrix/test_m_refusals.py` case "randomize with a loop index" |  |
| ST-RAND.8 | Unsatisfiable `randomize` fails, located at the statement | 13.4 | yes | n/a | `tests/unit/integration/test_bc_randomize.py::test_unsat_names_the_randomize_line`; `tests/unit/integration/test_bc_unsat_core.py::test_randomize_with_items_are_named`; `proc.randomize_unsat.001` |  |
| ST-RAND.12 | `randomize` of a list | 13.4.2, 7.9.3.4 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_rand_list_procedural_randomize`; `constraint.list_rand.001` | |
| RZ.8 | Random stability: the same seed and model give the same values; a run's values do not shift when unrelated actions are added | 13.4.6.2 | yes | n/a | `tests/unit/integration/test_bc_seed_stability.py::test_keyed_values_unchanged`; `tests/unit/integration/test_bc_seed_stability.py::test_keyed_repeated_actions_differ`; `tests/unit/integration/test_bc_seed_stability.py::test_loaded_image_keeps_seed_keys` | Seeds are keyed by parent seed, action name and position. `+pssvm.seed_mode=stream` restores positional seeds |

### 13.4.7-13.4.11 Selection order, handles, lookahead

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| RZ.9 | Values chosen in activity order (Ex 179) | 13.4.7 | yes | n/a | `tests/unit/integration/test_lookahead.py::test_ex179_183_sub_action_values_hold_the_parent_constraint`; `tests/unit/integration/test_scope_cone.py::test_ex179_parent_constraints_tie_the_handles`; `act.solve.order.001` |  |
| RZ.10 | Handles are uninitialized on entry and reset on re-entry, e.g. each loop iteration (Ex 180) | 13.4.8 | yes | n/a | `tests/unit/integration/test_lookahead.py::test_ex180_a_loop_iteration_resets_its_handles`; `tests/unit/integration/test_scope_solve.py::test_a_sub_action_attribute_is_read_after_its_traversal` |  |
| RZ.11 | Constraints on a handle never traversed hold vacuously | 13.4.8 | yes | n/a | `tests/unit/integration/test_lookahead.py::test_a_handle_never_traversed_makes_its_constraints_vacuous` |  |
| RZ.12 | Reading a sub-action handle in a compound's `pre_solve`/`post_solve` is an error | 13.4.8, 13.4.12 | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_compound_solve_exec_may_not_read_a_sub_action` | Located |
| RZ.13 | Relationship lookahead: an earlier value leaves room for later constraints | 13.4.9 | yes | n/a | `tests/unit/integration/test_lookahead.py::test_parent_values_are_chosen_with_lookahead_into_the_activity`; `tests/unit/integration/test_lookahead.py::test_without_lookahead_each_lookahead_test_fails_on_some_seed`; `tests/compliance/test_corpus_lookahead_calibrated.py::test_a_tool_without_lookahead_fails_on_some_corpus_seed`; `act.lookahead.001` | Calibrated: with lookahead off, each test fails on some seed |
| RZ.14 | Lookahead into a compound sub-action not yet traversed (Ex 184) | 13.4.10 | yes | n/a | `tests/unit/integration/test_lookahead.py::test_ex184_lookahead_reaches_into_an_untraversed_compound`; `tests/unit/integration/test_scope_cone.py::test_ex184_the_cone_reaches_into_an_untraversed_compound`; `act.lookahead.sub.001` |  |
| RZ.15 | Activity constraints hold in their block; earlier traversals look ahead to them; an untaken branch's are not in force | 13.4.9, 11.x | yes | n/a | `tests/unit/integration/test_scope_solve.py::test_an_activity_constraint_holds_in_its_block`; `tests/unit/integration/test_scope_solve.py::test_an_activity_constraint_in_an_untaken_branch_is_not_in_force`; `act.constraint.001` |  |
| RZ.16 | Lookahead and generic constraints (Ex 185) | 13.4.11 | yes | n/a | `tests/unit/integration/test_activity_generic_constraints.py::test_values_before_a_select_leave_one_branch_legal` | Values chosen before a `select` leave one branch's constraints satisfiable (action tree adds the disjunction of the branches' constraints; calibrated with `no-lookahead`). Not added when a branch has no constraints or a soft/dist/unique/foreach |
| RZ.17 | Solve scope (cones): untied actions solve alone; `pssc cuts` reports the pieces | 13.4.9 (tool) | yes | n/a | `tests/unit/integration/test_scope_cone.py::test_a_node_nothing_ties_keeps_its_own_solve`; `tests/unit/test_cuts.py::test_untied_actions_are_solved_alone`; `tests/unit/test_cuts.py::test_an_inferred_producer_is_bounded_by_the_model` | An implementation detail of lookahead, not an LRM feature |
| RZ.18 | An unsatisfiable solve names the conflicting constraints by line | 13.1.12, 13.4 | yes | n/a | `tests/unit/integration/test_bc_unsat_core.py::test_type_constraints_name_both_lines_and_not_the_unrelated_one`; `tests/unit/integration/test_bc_unsat_core.py::test_traversal_with_items_are_named`; `tests/unit/integration/test_bc_unsat_core.py::test_handle_constraints_across_actions_are_named`; `tests/unit/integration/test_scope_solve.py::test_no_values_is_an_error_naming_the_traversal_and_constraints` | |

### 13.4.12-13.4.13 `pre_solve` / `post_solve`, body blocks

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| RZ.19 | A compound's `pre_solve` and `post_solve` run before its activity, in that order | 13.4.12 a | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_compound_pre_post_solve_run`; `act.compound.pre_post.001` |  |
| RZ.20 | `pre_solve` sets non-rand fields the solve reads | 13.4.12 | yes | n/a | `tests/unit/integration/test_bc_solve_inputs.py::test_pre_solve_sets_limit`; `tests/unit/integration/test_activity_bc_runs.py::test_pre_solve_value_reaches_the_activity`; `tests/unit/integration/test_bc_solve_inputs.py::test_inputs_survive_image_and_c_engine` |  |
| RZ.21 | Order between actions follows their scheduling | 13.4.12 b | untested | n/a | none | A probe gave T pre, T post, then a's pre/post, then b's, as the rule says |
| RZ.22 | `pre_solve`/`post_solve` of flow objects, resource objects and nested structs (order c, d, e) | 13.4.12 c-e | partial | n/a | `tests/unit/integration/test_struct_exec_blocks.py::test_a_buffers_post_solve_runs_once_with_its_producer`, `tests/unit/integration/test_struct_exec_blocks.py::test_struct_solve_execs_run_top_down`, `tests/unit/integration/test_struct_exec_blocks.py::test_a_resources_solve_exec_is_refused` | c, e yes: a flow object's blocks run once, with the action that outputs it (after its block, before the consumer's); nested structs top-down. d refused, located: a pool's resource is shared by its claimers, and its blocks would have to run before all of theirs |
| RZ.23 | A body that assigns non-rand fields is checked against the constraints afterwards (error on conflict) | 13.4.13 | yes | n/a | `tests/unit/integration/test_bc_accepted_ignored.py::test_body_that_breaks_a_constraint_fails` | `constraint y == x; exec body { y = x + 1; }` fails with `after the body of 'A': its constraints no longer hold; conflicting constraints: t.pss:7` (be-bc `_with_body_check` re-solves with every field pinned after the last `post_solve`/`body` block that assigns a constrained field). Not checked: assignments made inside called functions, and problems that read lists; a model loaded from an image gives no line. |

## 14 Inference

### 14.1 Implicit binding and action inferences

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| INF.1 | Implicit binding: an unbound input binds to a completed output of its pool | 14.1 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_an_unbound_input_picks_a_completed_output_of_its_pool`; `flow.buffer.implicit.001`; `flow.bind.nested.001` |  |
| INF.2 | No action is inferred when explicit or existing producers suffice | 14.1 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_no_writer_is_inferred_when_the_current_object_fits`; `tests/unit/integration/test_infer_planner.py::test_explicit_producers_come_first_and_are_not_expanded`; `tests/unit/integration/test_infer_planner.py::test_a_chain_stops_at_an_object_the_activity_produced` |  |
| INF.3 | Buffer producer inferred before its consumer | 14.1 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_bc_runs_an_inferred_producer_when_no_object_fits`; `flow.buffer.infer.data.001`; SV: `tests/unit/test_sim_tb.py::test_sim_inferred_actions_match_standalone_pyvm` | |
| INF.4 | State writer inferred when the current state does not fit | 14.1 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_state_input_no_object_satisfies_infers_a_writer`; `tests/unit/integration/test_infer_planner.py::test_bc_infers_a_state_writer_when_the_current_object_does_not_fit`; `flow.state.infer_writer.001`; SV: `tests/unit/test_sim_tb.py::test_sim_inferred_actions_match_standalone_pyvm` | |
| INF.5 | Stream partner inferred to run in parallel with an unbound stream end | 14.1 | yes | n/a | `tests/unit/integration/test_bc_stream_infer_cli.py::test_a_stream_partner_is_inferred_under_pssc_run`; `tests/unit/integration/test_infer_planner.py::test_bc_starts_an_inferred_stream_partner_with_its_producer`; `tests/unit/integration/test_infer_planner.py::test_a_stream_partner_is_a_shape_node_next_to_its_producer`; `flow.stream.infer.001`; SV: `tests/unit/test_sim_tb.py::test_sim_inferred_actions_match_standalone_pyvm` | The engine, the corpus adapter and `pssc run` pass. An action whose stream end has no partner, run as the root, is refused at its first solve, at its declaration (`tests/unit/integration/test_bc_stream_infer_cli.py::test_a_stream_end_with_no_partner_is_refused_as_root_at_its_reference`); the other actions still lower |
| INF.6 | Inference chains (transitive closure), to a limit | 14.1 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_bc_infers_a_chain_of_producers`; `tests/unit/integration/test_bc_infer_state_chain.py::test_a_chain_of_20_writers_is_inferred`; `flow.buffer.infer.chain.001` | |
| INF.7 | Inference limit exceeded, or producers that need each other: error | 14.1 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_producers_that_need_each_other_are_a_located_error`; `tests/unit/integration/test_infer_planner.py::test_a_chain_deeper_than_the_limit_is_an_error`; `neg.flow.infer_limit.001` |  |
| INF.8 | No valid completion: located error that says why | 14.1 | yes | n/a | `tests/unit/integration/test_infer_debug.py::test_a_producer_that_never_fits_names_both_sides`; `tests/unit/integration/test_infer_debug.py::test_a_chain_that_fails_two_levels_down_names_every_link`; `tests/unit/integration/test_infer_debug.py::test_an_unreachable_state_says_what_is_reachable_and_what_blocks`; `tests/unit/integration/test_bc_infer_state_chain.py::test_an_unreachable_target_is_reported` |  |
| INF.9 | A stream end that can never pair is an error | 14.1 | yes | n/a | `tests/unit/integration/test_flow_refusals.py::test_a_stream_input_with_no_producer_can_never_pair`; `tests/unit/integration/test_infer_planner.py::test_a_stream_with_no_possible_partner_is_a_located_error` |  |
| INF.10 | An equality between two inputs (`gd1.src == gd2.src`) means one object, so one producer is inferred (Ex 191) | 14.1 | yes | n/a | `tests/unit/integration/test_bc_same_object.py::test_equal_inputs_have_one_producer`; `tests/unit/integration/test_bc_same_object.py::test_equal_values_are_not_one_object` | One producer is hoisted before a `parallel` and both inputs pick its object, also from an image. Only `==` between whole picked inputs ties; `!=` of two inputs is still value inequality (Ex 192 c4) |

### 14.2 Object pools and action inferences

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| INF.11 | The consumer's pool binding decides which producer type is inferred | 14.2 | yes | n/a | `flow.pool.two_pools.001`; `tests/unit/integration/test_infer_planner.py::test_a_base_type_pool_offers_no_candidates_to_a_derived_input` | |
| INF.12 | The inferred producer runs in a component instance the consumer's pool reaches | 14.2, 13.4.5 | yes | n/a | `tests/unit/integration/test_bc_flow_objects.py::test_a_producer_is_inferred_in_the_consumers_instance`; `tests/unit/integration/test_bc_flow_objects.py::test_a_pick_with_no_candidate_infers_a_writer_in_its_lane` |  |

### 14.3 Data constraints and action inferences

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| INF.13 | A data constraint that no existing object satisfies causes an inference (Ex 195) | 14.3 | yes | n/a | `flow.buffer.infer.data.001`; `tests/unit/integration/test_infer_planner.py::test_bc_runs_an_inferred_producer_when_no_object_fits` | |
| INF.14 | The inferred action is solved together with its consumer (lookahead into inference) | 14.3, 13.4.9 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_an_inferred_candidate_is_a_hidden_node_solved_with_its_consumer`; `tests/unit/integration/test_infer_planner.py::test_a_state_writer_is_a_hidden_node_solved_with_its_reader` |  |
| INF.15 | A later read reuses an inferred object rather than inferring again | 14.1, 14.3 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_a_later_read_picks_the_inferred_object_instead_of_inferring_again` |  |

### Combinations

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| X.1 | soft x `with` x activity constraint x type (priority across all three) | 13.1.12, 13.1.4 | yes | n/a | `tests/unit/integration/test_bc_with_soft.py::test_a_with_soft_beats_an_activity_constraint_soft`; `tests/unit/integration/test_bc_with_soft.py::test_an_activity_constraint_soft_beats_the_types_soft`; `tests/unit/integration/test_bc_with_soft.py::test_a_hard_type_constraint_beats_a_with_soft`; `constraint.soft_priority_activity.001` |  |
| X.2 | soft x procedural `randomize ... with` | 13.1.12 (Ex 161) | yes | refused | `tests/unit/integration/test_bc_randomize.py::test_soft_in_with`; `tests/unit/integration/test_bc_solve_trace.py::test_a_procedural_randomize_is_explained` |  |
| X.3 | soft x `default` (an active default discards a conflicting soft) | 13.1.12 | yes | n/a | `tests/unit/integration/test_bc_soft_priority.py::test_a_default_discards_a_conflicting_soft` | `default x == 3; soft x == 9;` gives 3 |
| X.4 | soft x flow-object binding | 13.1.12 | partial | n/a | `tests/unit/integration/test_bc_soft_flow.py::test_a_conflicting_input_soft_still_runs_and_the_producer_wins` | See CS.45 |
| X.5 | `dist` x `with` / activity constraint | 13.1.13, 13.1.4 | yes | n/a | `tests/unit/integration/test_bc_dist.py::test_a_dist_in_a_with_block_weights_the_values`; `tests/unit/integration/test_bc_dist.py::test_a_dist_in_a_with_block_keeps_the_divided_weight`; `tests/unit/integration/test_bc_dist.py::test_a_dist_in_an_activity_constraint_weights_the_values` |  |
| X.6 | `unique` x `foreach` (a permutation) | 13.1.10, 13.1.8 | yes | n/a | `tests/unit/integration/test_bc_data_arrays.py::test_unique_array_with_foreach_orders_a_permutation`; `constraint.unique_array.001` |  |
| X.7 | `forall` x subtype x compound sub-action | 13.1.9 | yes | n/a | `tests/unit/integration/test_bc_forall.py::test_a_subtype_handle`; `tests/unit/integration/test_bc_forall.py::test_a_handle_inside_a_compound_sub_action` |  |
| X.8 | `default` x flow object x `bind` (contradicting defaults on two references) | 13.1.11 h | untested | n/a | none | See CS.34 |
| X.9 | lookahead x labelled `replicate` (each iteration its own node) | 13.4.9, 11.x | yes | n/a | `tests/unit/integration/test_scope_solve.py::test_a_labeled_replicate_runs_each_iteration_on_its_own_node` |  |
| X.10 | lookahead x loop (handles reset per iteration) x cone reuse | 13.4.8 | yes | n/a | `tests/unit/integration/test_lookahead.py::test_ex180_a_loop_iteration_resets_its_handles`; `tests/unit/integration/test_bc_cone_reuse.py::test_a_loop_iteration_does_not_repeat_the_last_ones_values`; `tests/unit/integration/test_bc_cone_reuse.py::test_the_values_do_not_depend_on_reuse_but_through_the_seed` |  |
| X.11 | lookahead x resource locks in `parallel` | 13.4.9, 13.4.4 | yes | n/a | `tests/unit/integration/test_bc_resources.py::test_parallel_locks_look_ahead_at_constrained_claims`; `tests/unit/integration/test_bc_resources.py::test_parallel_locks_look_ahead_past_several_free_branches` | |
| X.12 | lookahead x component choice (`comp` steered by `with`) | 13.4.5, 13.4.9 | yes | n/a | `tests/unit/integration/test_comp_choice.py::test_ex143_comp_steers_the_traversal_to_a_sub_instance`; `tests/unit/integration/test_bc_comp_attr_constraints.py::test_a_child_reads_the_instance_its_parent_chose` |  |
| X.13 | lookahead x generic constraint in an activity branch | 13.4.11 | yes | n/a | `tests/unit/integration/test_activity_generic_constraints.py::test_lookahead_through_sequence_branches_with_activity_constraints` | As RZ.16; branch constraints are found through plain `sequence` blocks |
| X.14 | inference x buffer x `schedule` | 14.1, 11.3.5 | yes | n/a | `tests/unit/integration/test_bc_stream_infer_cli.py::test_a_buffer_producer_is_inferred_in_a_schedule_under_pssc_run` | `schedule { do use; do use; }` infers producers; each consumer reads a value a producer wrote |
| X.15 | inference x stream x `schedule` / `parallel` / `replicate` | 14.1, 11.3.4-5 | yes | n/a | `tests/unit/integration/test_bc_stream_infer_cli.py::test_a_stream_partner_is_inferred_under_pssc_run`; `tests/unit/integration/test_infer_planner.py::test_an_inferred_stream_partner_runs_in_a_loop` (from memory and from a saved image) | Through `pssc run`, a partner is inferred and reads the producer's value in a sequence, `schedule`, `parallel` and `replicate (3)` |
| X.16 | inference x `select` (a branch whose input cannot be supplied is skipped) | 14.2, 11.3.6 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_a_select_branch_that_cannot_get_its_input_is_skipped`; `tests/unit/integration/test_infer_planner.py::test_a_select_branch_whose_input_can_be_inferred_is_kept`; `tests/unit/integration/test_infer_planner.py::test_a_select_none_of_whose_branches_can_run_names_them`; `flow.select.infer.enum.001` | |
| X.17 | inference x `parallel` (each consumer gets its own producer) | 14.1, 11.3.4 | yes | n/a | `flow.par.infer.enum.001`; `tests/unit/integration/test_bc_infer_state_chain.py::test_a_chain_in_a_parallel_locks_what_the_other_branch_does_not` | |
| X.18 | inference x `atomic` (nothing inferred inside; inferred before it) | 14.1, 11.3.7 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_no_action_is_inferred_inside_an_atomic_block`; `tests/unit/integration/test_infer_planner.py::test_an_action_an_atomic_block_needs_is_inferred_before_it`; `flow.atomic.no_infer_inside.001` | |
| X.19 | inference x resource locks (a producer whose lock cannot be granted is not inferred) | 14.1, 12 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_a_producer_whose_lock_cannot_be_granted_is_not_inferred`; `tests/unit/integration/test_infer_planner.py::test_a_select_and_lock_in_parallel_leaves_room_for_every_branch`; `resource.prevents_inference.001` | |
| X.20 | inference x `repeat` / `replicate` | 14.1, 11.4 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_a_later_read_picks_the_inferred_object_instead_of_inferring_again` (in `repeat (3)`) | `replicate` is untested. A probe inferred one producer for two consumers |
| X.21 | inference x inheritance (an abstract base's flow objects and constraints) | 14.1, 17.1 | yes | n/a | `flow.inherited.claims.001`; `tests/unit/integration/test_bc_flow_objects.py::test_a_base_actions_constraints_hold_on_an_inferred_consumer` | |
| X.22 | inference x saved image (`pssc build --image`) | 14.1 | yes | n/a | `tests/unit/integration/test_infer_planner.py::test_an_inferred_producer_runs_from_a_saved_image`; `tests/unit/integration/test_infer_planner.py::test_an_inferred_state_writer_runs_from_a_saved_image` |  |
| X.23 | inference x state `prev` (long writer chains planned) | 14.1, 13.3 | yes | n/a | `tests/unit/integration/test_bc_infer_state_chain.py::test_a_chain_of_8_writers_is_inferred`; `tests/unit/integration/test_infer_planner.py::test_a_state_chain_past_the_laid_out_levels_is_planned` |  |
| X.24 | inference x scheduling constraint | 14.1, 13.2 | yes | n/a | `tests/unit/integration/test_sched_constraints.py::test_inferred_producer_under_sequence_constraint` | An inferred producer still runs before its consumer under either order of a `sequence` constraint |
| X.25 | scheduling constraint x flow order (conflict is an error) | 13.2 e | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_sequence_constraint_against_flow_rejected` | Same as SC.5 |

### Gaps

- **Stream inference through the CLI (INF.5, X.15).** Closed (4p): `pssc test` and `pssc run`
  export every action; one whose stream end can have no partner (it is the root) now gets a
  located flow problem, refused when it runs, instead of stopping the model from lowering.
- **Soft constraints.** Soft under `if`, implication and `foreach` runs, ranked
  by place and iteration order (CS.46); `dist` there is refused (CS.54). A soft on a flow input yields to its producer's soft, except
  for an inferred producer, where the consumer's soft still wins (CS.45, X.4). Untested: sub-attribute declaration order
  (CS.42), order among several extensions (CS.44), soft in `forall` (CS.48).
  A soft yields to `default` (X.3) and wins over `dist` (CS.53).
- **Generic constraints (3.1 NEW).** A generic constraint used as an activity
  statement, in a `select` branch too, runs with lookahead (GC.13, GC.14,
  RZ.16, X.13). Legal non-random-gated recursion is
  unrolled, up to 64 levels (GC.11). Inheritance and shadowing are checked only on the IR (GC.8).
  The no-local-variables rule is untested (GC.15). No corpus case exists.
- **`unique` array slice (3.1 NEW).** Constant bounds work (CS.25); random
  bounds and the empty slice are refused with a location (CS.26). `docs/randomization.rst` still says unique over arrays is
  unsupported, which CS.24 contradicts.
- **`with` blocks.** `if`, `foreach` and `forall` over a type run (CS.9, CS.10,
  CS.21), and so does `soft` under an `if` (CS.46); `dist` under an `if` there
  is refused, located.
- **Scheduling constraints.** Relating sub-actions of compound members (Ex 169)
  is refused pending a planner (SC.6). An untraversed handle errors instead of
  holding vacuously (SC.7). The loop-handle error has the wrong reason (SC.8).
  The synchronized start of `constraint parallel` is not checked (SC.4).
- **Inference identity.** An equality between two input references is one
  object (INF.10); their inequality is still solved on values (Ex 192 c4).
- **Checks the LRM requires but bc does not make:** struct `randomize` from a target exec block (ST-RAND.6);
  constraints on an untraversed scheduling handle (SC.7).
- **Struct, flow-object and resource `pre_solve`/`post_solve`** are refused
  (RZ.22, ST-RAND.5), so the Ex 178 order and 13.4.12 c-e cannot be exercised.
- **Untested but working in probes:** rand
  sub-fields of a non-rand struct (RZ.2), `default` on flow and resource
  attributes (CS.34, CS.35), and `pre_solve` order between actions (RZ.21).
