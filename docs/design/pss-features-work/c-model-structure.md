# C. Model structure: components, actions, flow and resource objects, pools, inheritance, extension, overrides, packages, compile-time statements

LRM 3.1 clauses 9, 12, 17, 18, 19. Written 2026-12-01 against the tree at
`labs/cuts` (d34d561). Conventions are `PLAN.md`'s. Additions for this file:

- **Rule rows** (a model the LRM makes illegal): `yes` = pssc diagnoses it,
  located, and a test checks the diagnostic; `untested` = a probe (or the
  source) shows a located diagnostic but no test pins it; `no` = accepted
  silently, or an unlocated error.
- **Legal-feature rows** refused with a location but with no test pinning the
  refusal are `no`, with "located refusal, untested" in Notes (only a tested
  refusal earns `refused`).
- "probe" in Notes = a `pssc run --platform fake` (bc) or `pssc compile`
  (op-model) of a scratch model on 2026-12-01; a probe is never the evidence
  for a `yes`.
- Front-end checks are pssparser's (`packages/pssparser`, its own checkout
  under `packages/`); a front-end rule is `yes` on every column it applies to.
- **op-model**: activities, solving, flow objects, resources, pools and
  overrides of actions are outside the profile (`n/a`). Component structure,
  component functions, constants, packages and the compile-time statements
  are in it.

## 9 Modeling element types (built-in `uid`)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COMP.0 | Built-in `uid` (bit[32], unique) on actions and component instances | 9 | partial | n/a | `tests/unit/integration/test_bc_uid.py::test_each_action_has_its_own_uid`, `::test_an_action_traversed_again_gets_a_new_uid`, `::test_components_have_distinct_uids_of_their_own_range`, `::test_a_constraint_reads_a_sibling_uid`; `act.uid.001` | Actions and components tested; |

## 9.1 Components

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COMP.1 | Component declaration; sub-component instances, each with its own attributes | 9.1.1, 9.1.4 | yes | yes | `comp.instances.001`; `tests/unit/integration/test_component_tree.py::test_component_attributes_are_per_instance`, `::test_layout_one_object_each_instance_a_slot_range`; `tests/progseq/matrix/test_m_components.py::two instances of one type, each at the aperture its parent binds` | op-model-py/sv corpus PASS; matrix on all four. |
| COMP.2 | Component types as namespaces (`uart_c::write`, two components with same-named actions) | 9.1.3 | yes | yes | `tests/unit/integration/test_comp_choice.py::test_two_components_may_declare_actions_of_one_name`; `act.traverse.qualified.001`; `tests/progseq/matrix/test_m_names.py::static reference paths` | op-model: `sub_c::K` static path. |
| COMP.3 | Component declared in a package, instantiated and its action traversed as `P::C1::A` (Ex 48) | 9.1.3 | untested | untested | -- | Probe on bc runs `do P::C1::A`. |
| COMP.4 | One-dimensional component arrays: init, `foreach`, computed index, traversal context | 9.1.4 | yes | yes | `comp.array.001`; `tests/unit/integration/test_bc_comp_array.py::test_foreach_visits_every_element_in_order`, `::test_a_computed_index_reads_and_calls_the_element_it_selects`, `::test_an_index_out_of_bounds_is_a_run_time_error`; `tests/progseq/matrix/test_m_components.py::operations of a sub-component array` |  |
| COMP.5 | Multi-dimensional component arrays (`codec_c codecs[3][2]`, Ex 49) | 9.1.4 | yes | no | `tests/unit/integration/test_comp_arrays_nd.py::test_comp_names_one_element`; `tests/unit/integration/test_comp_arrays_nd.py::test_every_element_is_an_instance`; `tests/unit/integration/test_comp_arrays_nd.py::test_elements_are_reached_by_constant_and_loop_indices`; `tests/unit/integration/test_comp_arrays_nd.py::test_a_function_of_an_element_runs_in_that_instance` | Instances keyed row-major (`codecs[i][j]`); `comp ==`, field writes, function calls, nested `foreach`/`repeat` indices work. Refused: an out-of-range or extra subscript (`tests/unit/integration/test_comp_arrays_nd.py::test_bad_subscripts_are_refused`), a row as `comp` (`tests/unit/integration/test_comp_arrays_nd.py::test_a_row_is_not_an_instance_for_comp`). `codecs.size` in `exec init_down` is refused ("reference through ... (.size)"), as it is for a 1-D array. op-model-py refuses a call on `codecs[2][1]` ("no function named ..."); not retested. |
| COMP.6 | Component data fields are not `rand` | 9.1.4.1 a | untested | untested | -- | Rule. Probe: pssparser PSS026 "unexpected keyword 'rand' in component", located; no test found. |
| COMP.7 | A component type instantiated under its own subtree is illegal | 9.1.4.1 a | untested | untested | -- | Rule. Probe: located refusal from ir-core `comp_tree.py` ("instantiated under its own subtree ... 9.1.4.1 a"); no test. |
| COMP.8 | Root component: `pss_top` by default, or any user-chosen component | 9.1.4.1 b | yes | yes | `tests/unit/integration/test_bc_pss_top.py::test_pss_top_is_the_root_whatever_its_type`, `::test_a_component_named_pss_top_is_the_root_too`; `tests/unit/integration/test_comp_choice.py::test_a_non_root_action_runs_as_the_entry_in_its_instance`; `tests/progseq/test_op_model_inherit_native.py::test_python` (case `a derived root`) | op-model takes `--root`. |
| COMP.9 | Field initializers, then `init_down` top-down and `init_up` bottom-up (Ex 280/281) | 9.1.4.1 d | yes | C, Py, SV: yes; C++: refused | `comp.init.order.001`; `comp.init.solve_fn.001`; `tests/unit/integration/test_component_tree.py::test_ex281_init_down_top_down_then_init_up_bottom_up`, `::test_initial_values_then_init_blocks_override_them`; `tests/progseq/matrix/test_m_components.py::init_down and init_up: who writes last` | C++ refuses init blocks ("not lowered by 'op-model-cpp' yet", tested in the same case). |
| COMP.10 | Struct component attribute with field initializers, overridden per instance in `init_down` | 9.1.4.1 d | yes | yes | `comp.attr.struct.001` | op-model-py/sv corpus PASS. |
| COMP.11 | Component fields immutable after construction (no write from `post_solve` or target code) | 9.1.4.1 e, 9.1.6 | no | yes | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip85_a_body_writing_a_component_field_is_an_error` (strict xfail W44); `tests/progseq/matrix/test_m_components.py::a target function writing a component field` | Rule. bc lets `exec body` write a component field (pinned by the xfail); probe: a `post_solve` write of a non-mutable field is accepted too. op-model refuses target-code writes (R13). |
| COMP.12 | Actions read component attributes through `comp` (exec, constraints) | 9.1.4.1 e | yes | n/a | `comp.func.calls.001`; `tests/unit/integration/test_comp_choice.py::test_a_constraint_reading_a_component_attribute`; `tests/unit/integration/test_bc_comp_attr_constraints.py::test_the_value_read_is_the_chosen_instances` |  |
| COMP.13 | Static component members not reachable through `comp` | 9.1.4.1 f | yes | yes | `packages/pssparser/tests/python/linking/test_static_members.py::test_a_static_member_through_comp` | Rule; front end. |
| COMP.14 | A struct type nested in a component may not reference the component's non-static members | 9.1.4.1 g | refused | untested | `tests/unit/test_located_features.py::test_refusal_is_located[COMP.14]` | Rule. bc refuses the Ex 50 shape (`constraint g == f;`) at the constraint's line ("unsupported constraint expression ExprAttribute"); not yet named as the rule. |
| COMP.15 | Hierarchical path from the root (`pss_top.cfg.v`) | 9.1.4.1 h | yes | untested | `tests/unit/integration/test_bc_pss_top.py::test_in_an_action_of_one_instance_it_is_inlined_else_called_in_the_root`, `::test_pss_top_where_the_instance_is_not_known_is_refused`, `::test_a_name_the_root_lacks_is_refused_for_that_root` | op-model: the gate refuses `TypeExprRefRoot` (`tests/progseq/test_emitter_kind_registry.py` row only); no refusal test. |
| COMP.16 | `static const` members of a component, used qualified and unqualified | 9.1, 7.1 | yes | yes | `types.const.package.001`; `tests/progseq/matrix/test_m_names.py::static reference paths` |  |

### 9.1.5 Component references

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COMP.17 | Built-in `comp`: the action's context instance; a traversal lands on any candidate instance | 9.1.5 | yes | n/a | `act.comp.random.001`; `tests/unit/integration/test_comp_choice.py::test_ex50_a_traversal_runs_in_any_of_three_instances`, `::test_a_child_runs_relative_to_its_parents_chosen_instance` |  |
| COMP.18 | Steering the context with `comp == this.comp.x` (Ex 52) | 9.1.5, 13.1.4 | yes | n/a | `act.comp.steer.001`; `tests/unit/integration/test_comp_choice.py::test_ex143_comp_steers_the_traversal_to_a_sub_instance`, `::test_a_steer_to_an_instance_that_is_not_a_candidate_never_holds`; `tests/unit/integration/test_bc_comp_attr_constraints.py::test_a_constraint_on_the_value_steers_the_instance` | Probe: an action-level `constraint h.comp == this.comp.bb;` on a handle fails at lower, unlocated ("component 'pss_top' has no attribute 'bb'"); the `with` form works. |
| COMP.19 | A compound action may only traverse actions of its context subtree (Ex 51) | 9.1.5.1 | yes | n/a | `tests/unit/integration/test_comp_choice.py::test_ex51_an_action_outside_the_context_subtree_is_refused` | Rule. |
| COMP.20 | Reading `comp` in `pre_solve` before the choice is made | 9.1.5, 13.4.5 | yes | n/a | `tests/unit/integration/test_comp_choice.py::test_pre_solve_reading_comp_before_the_choice_is_a_run_time_error` | A run-time error. |
| COMP.21 | User-defined `ref` component fields in components and actions (non-instance) | 9.1.5, 7.10 | yes | refused | `types.ref.fields.001`; `tests/unit/integration/test_bc_comp_ref.py::test_component_ref_fields_run`, `::test_a_member_access_through_null_is_a_run_time_error`; `tests/progseq/matrix/test_m_refusals.py::component reference fields` | Mostly area A (7.10). op-model refuses `ref T` (corpus FAIL op-model-py/sv). |
| DT-MUT.3 | **3.1 NEW** `instance ref` field: procedural access to the bound instance | 9.1.5.3 | yes | refused | `tests/unit/test_bc_comp_qualifiers.py::test_an_instance_ref_reaches_the_bound_instance`; `tests/progseq/matrix/test_m_refusals.py::component reference fields` | |
| COMP.22 | **3.1 NEW** `instance ref` (and `instance list<ref>`) as an action-traversal context (Ex 53) | 9.1.5.3 | yes | n/a | `tests/unit/integration/test_instance_ref_context.py::test_an_action_runs_in_the_instance_a_ref_is_bound_to` (py, image, C), `::test_the_bound_instance_joins_the_holders_own_instances`, `::test_a_ref_bound_to_another_ref_follows_it`, `::test_a_plain_ref_is_not_a_context`, `::test_a_null_instance_ref_is_not_a_context`, `::test_a_ref_bound_under_a_condition_is_refused_located`, `::test_refs_that_differ_between_context_instances_are_refused_located` | Targets read from top-level `init_down`/`init_up` assignments. `instance list<ref>` is not a context (lists ignored). Refused, located: a target set under control flow; refs that differ between the instances the context may be in. |
| COMP.23 | **3.1 NEW** Static pool binds do not apply through an `instance ref` (Ex 54) | 9.1.5.3 | yes | n/a | `tests/unit/integration/test_instance_ref_context.py::test_static_binds_do_not_reach_through_an_instance_ref` | Pool binds follow the referenced instance (LRM 3.1 example). |
| COMP.24 | `instance` only on a component ref (or a collection of them) | 9.1.5.3 a | yes | yes | `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_collection_and_reference_checks` (`instance sub_c q;` -> PSS149); `packages/pssparser/tests/python/parsing/test_component_instance_31.py::test_component_instance_cannot_combine_with_static_const` | Rule; front end. |
| COMP.25 | No reference cycles through `instance` ref fields | 9.1.5.3 b | partial | n/a | `tests/unit/integration/test_instance_ref_context.py::test_a_ref_cycle_in_a_traversal_context_is_refused_located` | A ref back to its holder in a traversal context is refused, located; a cycle through two refs (A -> B -> A) is not. |

### 9.1.6 Mutable component attributes

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-MUT.2 | **3.1 NEW** `mutable` field written in solve-time execs, read by later actions (Ex 55) | 9.1.6 | yes | yes | `tests/unit/test_bc_comp_qualifiers.py::test_post_solve_updates_a_mutable_field`; `tests/unit/integration/test_bc_interaction_patterns.py::test_ip86_a_mutable_field_accumulates_across_traversals`; `tests/progseq/matrix/test_m_components.py::mutable fields written while the component is constructed` | Ex 55's `mutable list<ref my_comp_c>` untested. |
| COMP.26 | `mutable` propagates into an aggregate's members | 9.1.6 a | untested | yes | `tests/progseq/matrix/test_m_components.py::mutable fields written while the component is constructed` | Matrix writes `q.b` of a `mutable q_s q`; on bc only at construction there. |
| COMP.27 | `mutable` fields not written from target code | 9.1.6 | no | yes | `tests/progseq/matrix/test_m_components.py::a target function writing a mutable field` | Rule. Probe: bc accepts `comp.m = 3;` in `exec body`. |
| COMP.28 | `mutable` not on a component instance field; not with `instance` or `static const`; not on a struct or action field | 9.1.6 b | yes | yes | `packages/pssparser/tests/python/parsing/test_mutable_31.py::test_mutable_on_a_component_field_is_rejected`, `::test_instance_and_mutable_cannot_both_be_written`, `::test_mutable_is_not_permitted_on_an_action_field`, `::test_mutable_is_not_permitted_on_a_struct_member` | Rule; front end. |
| COMP.29 | Atomicity of solve-time execs that update mutable data | 9.1.6 | n/a | n/a | -- | bc runs solve-time execs one at a time; nothing to test separately. |

### 9.1.7 Pure components

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COMP.30 | `pure component` declared and instantiated (register groups) | 9.1.7 | yes | yes | every case of `tests/progseq/matrix/` instantiates `pure component ga_c` (`_matrix.REGS`), e.g. `tests/progseq/matrix/test_m_components.py::calling a sub-component's operation` | The matrix runs pyvm (bc) too. |
| COMP.31 | Pure-component restrictions: no actions, pools, binds, non-static data, exec blocks or non-pure sub-components; a pure component derives only from a pure one | 9.1.7 a-c | no | no | -- | Rule. Probe: `pure component pc { int nonstatic; action X { } }` is accepted on bc and by op-model-py. |

## 9.2 Actions

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACT.1 | Atomic action with `exec body` | 9.2, 9.2.3.1 | yes | yes | `L0.act.single.001` | op-model: an exported atomic action (corpus PASS op-model-py/sv). |
| ACT.2 | Compound action: sub-action handles and an activity | 9.2, 9.2.3.2 | yes | n/a | `L0.nested.001`; `act.traverse.handle.001` | Activities are area D. |
| ACT.3 | An action has either an activity or an `exec body`, not both | 9.2.1 a | yes | n/a | `tests/unit/test_bc_activity_inherit.py::test_a_compound_action_with_an_exec_body_is_refused`, `::test_an_inherited_activity_with_an_own_body_is_refused`, `::test_an_activity_over_an_inherited_body_is_refused` | Rule. |
| ACT.4 | Abstract action: never traversed directly (`do`, handle) | 9.2.1 b | yes | n/a | `tests/unit/test_bc_activity_errors.py::test_do_of_an_abstract_action_is_a_located_error`, `::test_a_handle_of_an_abstract_action_is_a_located_error` | Rule. The message cites "LRM 10.2.3" (3.0 numbering). |
| ACT.5 | Abstract base action: fields, flow objects, claims and constraints inherited by a concrete derived action | 9.2.1 b, 9.2.3.3 | yes | n/a | `flow.inherited.claims.001`; `tests/unit/integration/test_icl_tables.py::test_inherited_references_and_abstract_types` | |
| ACT.6 | Abstract action declared in a package, extended there, derived in a component (Ex 60) | 9.2.3.3 | untested | n/a | `tests/unit/integration/test_package_scope.py::test_package_qualified_super` | IR only (super resolves). Probe of Ex 60 on bc runs and honours base, extension and derived constraints. |
| ACT.7 | An abstract action derives only from an abstract action | 9.2.1 c | no | n/a | -- | Rule. Probe: `abstract action ab : base {}` over a non-abstract `base` is accepted. |
| ACT.8 | An extended abstract action stays abstract | 9.2.1 d | untested | n/a | -- | Rule. Probe: `do` of an abstract action with a top-level `extend action` is refused (ACT.4's message). |
| ACT.9 | **3.1 NEW** `override action` in a component subtype: dispatch by the instance the traversal lands on (Ex 61) | 9.2.2 | partial | n/a | `tests/unit/test_bc_override.py::test_override_action_runs_in_the_instance_it_lands_on`, `::test_override_action_one_candidate_is_retyped`, `::test_base_action_runs_only_where_not_overridden`, `::test_override_action_through_a_handle_dispatches`, `::test_override_action_handle_with_constraint_picks_its_candidates`, `::test_override_action_handle_referenced_outside_is_refused` | Anonymous `do` and a handle traversal (`h;`, `h with {...}`) dispatch on the instance each traversal lands on. With more than one candidate type, a reference to the handle outside its traversals (`h.n` in a constraint), a handle array, a labeled `do` and a `comp ==` steer are refused ("not supported yet"; the first tested). |
| ACT.10 | `override action` only where a base component declares the action; a subtype redeclaring it must say `override`; no override of a template action | 9.2.2 a-c | yes | n/a | `packages/pssparser/tests/python/linking/test_override_actions.py::test_a_target_declared_in_no_base_component_is_reported`, `::test_an_override_in_a_component_with_no_base_is_reported`, `::test_a_subtype_redeclaring_an_override_without_the_keyword_is_reported`, `::test_overriding_a_template_action_is_reported` | Rule; front end (PSS063). |
| ACT.11 | An override action implicitly inherits from the action it overrides | 9.2.2 | yes | n/a | `tests/unit/test_bc_override.py::test_override_action_runs_in_the_instance_it_lands_on` (the base's `n` and constraint reach the override); `packages/pssparser/tests/python/linking/test_override_actions.py::test_the_override_inherits_from_the_action_it_overrides` |  |

## 9.3 Flow objects

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| FLOW.1 | Buffer: one producer, any consumers; a consumer starts after its producer completes; explicit `bind` | 9.3.1 | yes | n/a | `flow.buffer.bind.001`; `flow.buffer.bind.choice.001`; `tests/unit/integration/test_bc_flow_objects.py::test_a_bound_input_is_the_output`, `::test_a_value_the_producers_body_wrote_reaches_the_consumer`, `::test_a_compound_passes_its_childs_output_on` |  |
| FLOW.2 | Buffer input with no `bind` picks a completed output of its pool | 9.3.1, 12.3 | yes | n/a | `flow.buffer.implicit.001`; `tests/unit/integration/test_bc_flow_objects.py::test_an_unbound_input_picks_a_completed_output_of_its_pool` | Inference of a missing producer is area E. |
| FLOW.3 | An action may not have one buffer object as both input and output | 9.3.1.1 f | no | n/a | -- | Rule. Probe: `bind x.i x.o;` on one action is accepted. |
| FLOW.4 | Stream: exactly one producer and one consumer, run in parallel, sharing one object | 9.3.2 | yes | n/a | `flow.stream.pair.001`; `tests/unit/integration/test_activity_bc_runs.py::test_stream_partners_share_one_object`, `::test_stream_partners_share_a_component_instance` |  |
| FLOW.5 | A stream bound across a sequence, or with no possible partner, is an error | 9.3.2 c-d | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_stream_bind_in_sequence_rejected`; `tests/unit/integration/test_activity_bind.py::test_bc_refuses_a_stream_bind_in_sequence`; `tests/unit/integration/test_flow_refusals.py::test_a_stream_input_with_no_producer_can_never_pair`; `tests/unit/integration/test_infer_planner.py::test_a_stream_with_no_possible_partner_is_a_located_error` | Rule. |
| FLOW.6 | State: a reader sees the last state written to its pool | 9.3.3 f, h, i | yes | n/a | `flow.state.basic.001`; `tests/unit/integration/test_bc_flow_objects.py::test_a_reader_sees_the_initial_object_then_the_last_output` |  |
| FLOW.7 | Built-in `initial`: true only for the pool's initial object; `constraint initial -> ...` | 9.3.3 b, 12.5 | yes | n/a | `flow.state.prev.001`; `tests/unit/integration/test_bc_flow_objects.py::test_a_reader_sees_the_initial_object_then_the_last_output`, `::test_the_initial_object_is_random_where_unconstrained`; `tests/unit/integration/test_pss_preprocess.py::test_state_gets_initial_field`, `::test_redeclared_initial_is_a_located_error` | "illegal to access `initial` on an instance field" (9.3.3.1 c) untested. |
| FLOW.8 | Built-in `prev`: constraints relative to the previous state object | 9.3.3 g | yes | n/a | `flow.state.prev.001`; `tests/unit/integration/test_bc_flow_objects.py::test_a_state_follows_from_its_prev`, `::test_a_prev_constraint_no_value_satisfies_is_an_error` |  |
| FLOW.9 | State concurrency: a writer never overlaps a reader or writer of its pool | 9.3.3 a, j-l | yes | n/a | `flow.state.par_rw.001`; `flow.state.par_rw.002` | |
| FLOW.10 | Flow object reference arrays (`output data_buff o[3]`), whole-array default binding | 9.3.4 | yes | n/a | `tests/unit/integration/test_bind_forms.py::test_each_element_of_a_buffer_output_array_may_be_picked`, `test_an_action_picks_several_buffer_objects` | Each element is its own reference; output arrays write one object each, and an input array (or several inputs) picks its objects together, distinct ones first (`test_a_constraint_across_picked_inputs_chooses_their_objects`, `test_two_inputs_may_read_one_buffer_object`). The C engine refuses an action with several buffer inputs to pick, at load. When no output fits, a producer is inferred per element that needs one of its own (`test_inputs_whose_values_differ_infer_a_producer_each`, `test_a_pinned_element_gets_a_producer_of_its_own`). |
| FLOW.11 | Activity `bind` of one element of a flow-object array (Ex 67) | 9.3.4 a | yes | n/a | `tests/unit/integration/test_bind_forms.py::test_a_bind_names_one_element_of_an_input_array`, `test_a_bind_names_one_element_of_an_output_array` | `bind a.x[1] p.o` and `bind a.i p.o[2]` tie that element alone; other elements still pick or infer (`test_binds_may_cross_the_elements_of_two_arrays`). LRM 3.0 Ex 108's conflicting bind fails to solve, naming the tie (`test_a_bound_element_that_cannot_hold_is_a_conflict`). A bind of a whole array (`bind a.x p.o`) is refused, located. |
| FLOW.12 | State-object array: each element on a different pool | 9.3.4 d | yes | n/a | `tests/unit/integration/test_bind_forms.py::test_each_element_of_a_state_array_reads_its_own_pool`, `test_flow_refusals.py::test_a_state_array_on_one_pool_is_refused` | Each element is lowered as its own reference on the pool its bind names (Ex 116 runs, input and output arrays); two elements on one pool are refused, located (`test_bind_forms.py::test_two_elements_bound_to_one_state_pool_are_refused_located`). No writer is inferred for an element-bound state input array. Buffer input arrays of several elements run (FLOW.10). |
| FLOW.13 | Flow object (and resource) inheriting from a struct or from its own kind | 9.3.1.1 b, 9.3.2.1 a, 9.3.3.1 d, 17.1 | untested | n/a | -- | Probe: `buffer`, `state` and `resource` deriving from one struct run with the struct's fields and constraint. |

## 9.4 Resource objects

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| RES.1 | `lock`: concurrent lockers get different instances; a compound holds its lock through its activity | 9.4.2 | yes | n/a | `resource.lock.pool.001`; `neg.lock.overcommit.001`; `tests/unit/integration/test_bc_resources.py::test_parallel_locks_take_different_instances`, `::test_a_compound_holds_its_lock_through_its_activity`, `::test_parallel_over_subscription_is_an_error` |  |
| RES.2 | `share`: shares overlap; a share never overlaps a lock of its instance | 9.4.2 | yes | n/a | `resource.share.pool.001`; `neg.lock.share.overlap.001`; `tests/unit/integration/test_bc_resources.py::test_shares_may_overlap`; `tests/unit/integration/test_flow_refusals.py::test_parallel_shares_need_an_instance_no_branch_locks` |  |
| RES.3 | Built-in `instance_id` in 0..size-1; equal ids in one pool are one object (Ex 134) | 9.4.1.1 a-b, 12.4 | yes | n/a | `resource.lock.pool.001`; `tests/unit/integration/test_bc_resources.py::test_instance_id_is_one_of_the_pools_instances`, `::test_ex134_the_same_channel_of_two_instances`, `::test_ex134_the_same_core_is_a_conflict`; `tests/unit/integration/test_pss_preprocess.py::test_resource_gets_instance_id_field` |  |
| RES.4 | Random resource attributes, constrained by claimers; an instance keeps its attributes | 9.4.1 | yes | n/a | `resource.rand_attr.001`; `tests/unit/test_bc_resource_arrays.py::test_a_constraint_on_an_attribute_holds`, `::test_one_instance_keeps_its_attributes`, `::test_lrm_example_148` | `test_lrm_example_148` is 3.0 numbering. |
| RES.5 | Resource claim arrays: distinct instances, one pool, pool at least as large as the array | 9.4.2.1 a-d | yes | n/a | `resource.lock.array.001`; `tests/unit/test_bc_resource_arrays.py::test_elements_claim_distinct_instances`, `::test_parallel_array_locks_take_four_distinct_instances`, `::test_a_pool_too_small_is_an_error`; `tests/unit/integration/test_flow_refusals.py::test_a_claim_array_larger_than_the_pool_is_refused` |  |
| RES.6 | Large resource pools (more than 63 instances) | 9.4, 12.1 | yes | n/a | `tests/unit/test_bc_resource_arrays.py::test_a_pool_over_63_instances_reaches_its_last_one`, `::test_concurrent_locks_over_a_large_pool_are_distinct` | |

## 12 Pools

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| POOL.1 | Pool declaration; resource pool size a constant expression | 12.1 | yes | n/a | `resource.comp.pool.001`; `tests/unit/integration/test_pool_decl.py::test_literal_pool_size`, `::test_const_expr_pool_size`, `::test_nonconst_pool_size_is_an_error` |  |
| POOL.2 | A resource pool with no size has one instance | 12.1 | yes | n/a | `tests/unit/integration/test_bc_resources.py::test_an_unsized_resource_pool_has_one_instance`; `tests/unit/integration/test_pool_decl.py::test_unsized_pool_is_unbounded` (a buffer pool stays unbounded) | ir-core `pss_lower/pools.py` `PoolInst.size` is 1 for an unsized resource pool (12.4); was "resource pool rp@0 has no instances (12.4)", unlocated |
| POOL.3 | Default bind `bind p *` / `{*}` / `{sub.*}`: a subtree, by object type | 12.3 | yes | n/a | `flow.bind.nested.001`; `resource.comp.pool.001`; `tests/unit/integration/test_pool_binding.py::test_a_wildcard_under_an_instance_reaches_only_its_subtree`, `::test_ex134_each_instance_its_own_channels_one_cpu_pool`, `::test_a_pool_of_another_type_is_not_a_default` |  |
| POOL.4 | Explicit bind of one reference field (`bind gfx0.p obs.gfx0_state`), pool named by a path | 12.3 | yes | n/a | `tests/unit/integration/test_pool_binding.py::test_explicit_over_default_and_top_down`, `::test_a_pool_named_by_a_path_into_a_sub_instance`; `tests/unit/integration/test_component_bind.py::test_targeted_bind_paths_reach_ir`, `::test_bind_through_instance_keeps_path` | The binding table (ir-core `pools.py`) every target reads. |
| POOL.5 | Precedence: explicit over default; top-most component first | 12.3 c, e | yes | n/a | `tests/unit/integration/test_pool_binding.py::test_explicit_over_default_and_top_down`, `::test_explicit_binds_resolve_top_down` |  |
| POOL.6 | Conflicting explicit binds, or two default binds from one component, are errors | 12.3 d, f | yes | n/a | `tests/unit/integration/test_pool_binding.py::test_two_explicit_binds_from_one_component_are_an_error`, `::test_two_defaults_from_one_component_are_an_error` | Rule. |
| POOL.7 | Exact type: a derived object type never binds to its base type's pool | 12.3 g | yes | n/a | `tests/unit/integration/test_pool_binding.py::test_a_derived_type_does_not_bind_to_its_base_pool`, `::test_an_explicit_bind_to_a_pool_of_another_type_is_an_error`; `tests/unit/integration/test_flow_refusals.py::test_a_bind_across_pools_is_refused`, `::test_a_bind_across_kinds_is_refused` | Rule. |
| POOL.8 | Binds over component arrays: whole array by name, elements, closed ranges (Ex 131) | 12.3.1 b | yes | n/a | `tests/unit/integration/test_pool_binding.py::test_a_component_array_is_bound_by_name`, `::test_elements_of_a_component_array_by_index_and_range`, `::test_an_explicit_bind_through_a_component_array`, `::test_an_open_range_runs_to_the_top_element`, `::test_an_open_range_of_explicit_binds`; `tests/unit/integration/test_component_bind.py::test_bind_range_expands_to_elements`, `::test_open_bind_range_runs_to_the_array_end`; `tests/unit/integration/test_bind_forms.py` (on bc) | All four forms of Ex 131, the open range `mem[1..].*` included, on bc; an inferred producer in an array element runs there (was a KeyError). |
| POOL.9 | Explicit bind to one element of a reference array (`obs.gfx_state[0]`, Ex 133) | 12.3.1 | yes | n/a | `tests/unit/integration/test_pool_binding.py::test_each_element_of_a_reference_array_binds_its_own_pool`, `test_bind_forms.py::test_each_element_of_a_state_array_reads_its_own_pool` | The pool table gives each element its pool and the lowering uses it: LRM Ex 116 runs, each element reading its own pool's object (`test_bind_forms.py`). An element bind on a buffer input array is still refused, located (4k2b2). |
| POOL.10 | Binds and pools written in an `extend component` | 12.3, 17.2 | yes | n/a | `tests/unit/integration/test_pool_binding.py::test_binds_and_pools_from_an_extend_component`; `tests/unit/integration/test_pool_decl.py::test_pool_in_extend_component`, `::test_bind_in_extend_component` |  |
| POOL.11 | A base component's default bind applies to a derived component's own actions (Ex 240) | 12.3, 17.1 | untested | n/a | -- | Probe of Ex 240 shape: a derived component's new action locks from the base's pool; parallel lockers take instances 0 and 1. |
| POOL.12 | A reference with no pool bound is reported apart, never guessed | 12.3 | yes | n/a | `tests/unit/integration/test_icl_tables.py::test_an_unbound_reference_is_listed_apart`; `tests/unit/integration/test_component_bind.py::test_no_bind_inference_without_directive` |  |
| POOL.13 | State pool initial object (Ex 135) | 12.5 | yes | n/a | see FLOW.6, FLOW.7; `flow.state.infer_writer.001` | `flow.state.prev.001` passes there. |

## 17.1 Type inheritance

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| INH.1 | Struct inheritance: base members first, with their defaults | 17.1 | yes | yes | `tests/progseq/matrix/test_m_struct.py::a derived struct's inherited members` | A derived struct assigned to a base is a strict pyvm xfail (area A). |
| INH.2 | Struct inheritance of constraints (unnamed added) | 17.1 T27 | untested | n/a | -- | Probe: a derived struct's own and its base's unnamed constraints hold. |
| INH.3 | Component inheritance: base fields first, inherited init blocks and functions | 17.1 | yes | yes | `tests/unit/integration/test_component_tree.py::test_a_derived_component_has_its_bases_attributes_and_blocks`; `tests/progseq/test_op_model_inherit_native.py::test_python`, `::test_c`, `::test_cpp`, `::test_sv` (cases `virtual dispatch`, `constructors`); `tests/progseq/test_op_model_py_inherit.py::test_an_inherited_register_block_is_at_its_address` |  |
| INH.4 | Action inheritance: fields, constraints, flow objects, claims | 17.1 | yes | n/a | `flow.inherited.claims.001`; `constraint.soft_priority_extension.001`; `tests/unit/integration/test_bc_flow_objects.py::test_a_base_actions_constraints_hold_on_an_inferred_consumer` | |
| INH.5 | Field shadowing and `super.<field>` | 17.1 T27 | yes | yes | `tests/unit/integration/test_bc_super_field.py::test_super_field_in_constraint_and_exec`, `::test_inherited_body_reads_the_base_slot`, `::test_super_field_reaches_the_nearest_base`; `tests/progseq/test_op_model_inherit_native.py::test_python` (case `super and a field declared twice`); `tests/progseq/test_op_model_py_inherit.py::test_a_shadowed_field_is_two_fields` | bc tests are actions; component field shadowing on bc untested. |
| INH.6 | Named constraint in a derived action shadows the base's; unnamed ones add (Ex 239) | 17.1 T27 | untested | n/a | -- | Probe of Ex 239/251 (top-level extends): derived `with { b < 5; }` is satisfiable, so base `c { b > 7; }` is shadowed. |
| INH.7 | Named constraint in a derived struct shadows the base's | 17.1 T27 | yes | n/a | `tests/unit/integration/test_bc_constraint_shadow.py::test_a_named_struct_constraint_shadows_its_bases` | ir-core `layout.py:struct_functions` drops a base's named constraint block when a subtype redeclares the name; unnamed blocks add up |
| INH.8 | Virtual instance functions: a base function calling `f()` reaches the override; `super.f()` | 17.1 T27, 20.2 | yes | yes | `tests/unit/integration/test_component_tree.py::test_a_derived_component_has_its_bases_attributes_and_blocks`; `tests/progseq/matrix/test_m_functions.py::a virtual call in a loop and super`; `tests/progseq/test_op_model_inherit_native.py::test_python` (case `virtual dispatch`); `tests/progseq/test_op_model_py_inherit.py::test_super_calls_the_bases_function_statically` |  |
| INH.9 | Polymorphic call through `comp` in a base component's action (Ex 241) | 17.1 | yes | n/a | `tests/unit/integration/test_bc_comp_dispatch.py` | bc: `comp.foo()` runs the override of the instance the action runs in, also with instances of both a base and a derived type: a component type whose functions are overridden carries a hidden `$type` slot, set at construction, and the call branches on it at run time. |
| INH.10 | Static function shadowing: an inherited body calls its own static | 17.1 T27, 20.2 | yes | yes | `tests/progseq/matrix/test_m_functions.py::a shadowed static function called from an inherited body`, `tests/unit/integration/test_bc_comp_dispatch.py` | |
| INH.11 | Derived activity shadows; `super;` runs the base activity; no activity runs the base's | 17.1 T27 | yes | n/a | `tests/unit/test_bc_activity_inherit.py::test_a_derived_action_with_no_activity_runs_its_bases`, `::test_super_runs_the_base_activity_in_place`, `::test_a_derived_activity_shadows_the_bases`, `::test_inherited_activity_reaches_two_levels`, `::test_super_with_no_base_is_an_error` |  |
| INH.12 | Procedural exec block shadowing and `super;` in a derived action | 17.1 T27, 20.1.4 | untested | Py: yes; C, C++, SV: untested | `tests/progseq/test_op_model_py_super.py::test_sync`, `::test_async` | Probe on bc: `super;` in a derived `exec body` and a body-less derived action both run correctly. |
| INH.13 | Exec block shadowing and `super;` in a derived component's init blocks | 17.1 T27, 20.1.4 | yes | C, Py, SV: yes; C++: refused | `tests/progseq/matrix/test_m_components.py::an init block shadowing its base's`, `::super; in init blocks` | Both pass on pyvm and native (`super;`: ST-SUPER.1c). C++ refuses init blocks (tested in both cases). |
| INH.14 | A base action's `override` block is inherited (Ex 254) | 17.1 T27 | yes | n/a | `tests/unit/test_bc_override.py::test_a_base_actions_override_is_inherited`, `::test_lrm_example_226` | `test_lrm_example_226` is 3.1's Ex 254. |
| INH.15 | Actions a derived component inherits run in it; a derived component instance is a base candidate (Ex 242/243) | 17.1 | untested | n/a | `tests/unit/integration/test_icl_tables.py::test_actions_of_a_base_component_and_explicit_binds` | Static table only. Probe of Ex 242 runs. |
| INH.16 | Deriving from an action of an unrelated component is illegal (Ex 244) | 17.1 | refused | Py: yes; C, C++, SV: untested | `tests/unit/test_located_features.py::test_refusal_is_located[INH.16]` | bc refuses the model at the reference to the component attribute ("reference through ExprAttribute (.i) is not supported by bc"); the rule itself is not checked on bc. |

## 17.2 Type extension

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EXT.1 | `extend action`: fields, constraints, exec blocks (after the definition's), inputs and claims | 17.2.1, 17.2.3 | yes | Py: yes; C, C++, SV: untested | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip87_exec_blocks_of_one_kind_then_an_extensions`; `constraint.soft_priority_extension.001`; `tests/unit/integration/test_type_body_semantics.py::test_extend_action_adds_an_input_and_a_claim`; `tests/progseq/test_op_model_py_super.py::test_an_extensions_body_follows_super_and_the_initial_body` |  |
| EXT.2 | `extend component` (top level): functions, actions, fields, init blocks, pools, binds | 17.2.1 | yes | C, Py, SV: yes; C++: refused | `tests/progseq/matrix/test_m_components.py::init_down blocks merged in order, an extension's last`; `tests/unit/test_extend_functions.py::test_extend_and_inline_dispatch_agree`; `tests/unit/integration/test_pool_binding.py::test_binds_and_pools_from_an_extend_component` | C++ refuses the init block in the case, not the extension. |
| EXT.3 | `extend struct` | 17.2.3 | yes | yes | `tests/progseq/matrix/test_m_struct.py::an extended struct` |  |
| EXT.4 | `extend buffer/stream/state/resource` | 17.2.3 | untested | n/a | `tests/unit/integration/test_extend_struct.py::test_extend_struct_fields_merged` | IR only (buffer). |
| EXT.5 | `extend enum`: items take values as if appended; value or name clashes refused | 17.2.4 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::enum extensions, and an empty enum filled by one`, `::an extension item with an existing value is refused`, `::an extension reusing an item name is refused` |  |
| EXT.6 | Extensions in packages; members visible only in that package or through a wildcard import of it (Ex 247/248) | 17.2, 17.2.3, 17.2.4 | yes | yes | `packages/pssparser/tests/python/linking/test_import_visibility_diagnostics.py::test_an_extension_member_used_without_its_package`, `::test_an_extension_member_visible_through_a_wildcard_import`, `::test_an_enum_item_an_extension_adds`; `packages/pssparser/tests/python/linking/test_import_scope.py::test_an_extend_enum_item_is_found_through_its_package` | Front end. Probe on bc: Ex 247 (extend action in a package, constrained from an importing component) and Ex 248 (enum extended in two packages; values in package order) run. |
| EXT.7 | Extension field names unique per package; may repeat across packages | 17.2.3 | yes | yes | `packages/pssparser/tests/python/linking/test_extension_merging.py::test_extension_may_not_redeclare_a_member_of_the_initial_definition`, `::test_two_extensions_in_one_package_may_not_declare_one_name`, `::test_extensions_in_different_packages_may_each_declare_a_field` | Rule; front end. |
| EXT.8 | `extend` nested in a component body (`extend component C { extend action A {...} }`, `component C { extend enum E {...} }`; Ex 250/251) | 17.2.1, 17.3 | yes | untested | `tests/unit/test_bc_nested_extend.py::test_lrm_example_238`, `::test_extend_in_the_declaring_body`, `::test_target_declared_later_in_the_body`, `::test_enum_extended_in_its_component`, `::test_extend_of_another_scopes_type_is_an_error` | Ex 251 (3.1 Ex 238) runs on bc (8 seeds). The 17.3 rule ("Extending types in a component scope is only allowed for types that are defined in that scope") is checked by pssparser where the `extend` is written: Ex 250's illegal line (extending a base component's action from a derived one), a package's enum, and a qualified other component's action are each reported at their line. |
| EXT.9 | Extension order: definition first, then extensions in package order (exec blocks, enum values) | 17.2.5 | yes | yes | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip87_exec_blocks_of_one_kind_then_an_extensions`; `tests/unit/integration/test_type_body_semantics.py::test_an_extensions_body_follows_the_initial_definitions`; `tests/progseq/matrix/test_m_components.py::init_down blocks merged in order, an extension's last` | Enum values across two packages: probe only. |
| EXT.10 | An extension in another file than its target, either order | 17.2, 18 | yes | yes | `tests/unit/test_file_order_independence.py::test_an_extension_declaring_an_action_survives_either_order`, `::test_an_extension_adding_a_field_survives_either_order` | IR; the elaboration all targets share. |
| EXT.11 | Template type extension: generic (all specializations) and of one specialization (Ex 249) | 17.2.6 | untested | untested | `packages/pssparser/tests/python/linking/test_instance_extensions.py::test_lrm_example_249`; `packages/pssparser/tests/python/linking/test_template_extensions.py::test_the_extension_reaches_every_specialization` | Front end links; behaviour untested. Probe: a generic extension's field and constraint reach `domain_s<2,7>` on bc. |

## 17.3 Combining inheritance and extension

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EXT.12 | An extension of a base type reaches its derived types; a derived type's extension does not reach the base (Ex 251) | 17.3 | yes | n/a | `constraint.soft_priority_extension.001`, `tests/unit/test_bc_nested_extend.py::test_lrm_example_238` | The corpus test has a derived action of an extended one (soft constraints). Ex 251 as written (nested extends, EXT.8) runs on bc: der_a gets base_c's `i > 2` with its own `i < 5`. That der_c's extension does not reach base_a is not asserted. |

## 17.4 Access protection

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ACC.1 | `private` attribute reachable only from its declaring type | 17.4 b | yes | yes | `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_a_private_member_of_another_component`, `::test_check`, `::test_a_private_member_from_its_own_type`; `tests/progseq/matrix/test_m_neg.py::a private field read from outside its component`; `tests/progseq/matrix/test_m_struct.py::a private struct member written from outside` | Front end (PSS147). |
| ACC.2 | `protected` attribute reachable from derived types and their extensions | 17.4 c | yes | yes | `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_a_protected_member_from_a_derived_type`, `::test_check` | Front end. |
| ACC.3 | Block access modifiers (`private:` ... `public:`) | 17.4 | untested | untested | `packages/pssparser/tests/python/parsing/test_access_modifiers.py::test_access_modifier_block` | Parse only. Probe: a field under `private:` read from outside is refused (PSS147). |
| ACC.4 | `private`/`protected` component instances and functions are off the op-model API | 17.4 | n/a | yes | `tests/progseq/matrix/test_m_components.py::two private instances of one type, each at its own aperture` | Functions: a pssparser extension of 17.4. |

## 17.5 Overriding types

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| OVR.1 | `type A with B` in an action: action fields and `do` traversals, nested ones too | 17.5 | yes | n/a | `comp.override.type.001`; `tests/unit/test_bc_override.py::test_type_override_replaces_do_and_handle`, `::test_override_reaches_a_nested_action_field`, `::test_an_override_makes_an_abstract_do_run` |  |
| OVR.2 | `instance path with B` retypes one named field | 17.5 | yes | n/a | `comp.override.instance.001`; `tests/unit/test_bc_override.py::test_instance_override_retypes_one_field`, `::test_instance_path_must_name_an_action_field` |  |
| OVR.3 | Precedence: highest container wins; instance over type in one container; later over earlier | 17.5 a-c | yes | n/a | `comp.override.type.001`; `tests/unit/test_bc_override.py::test_the_outer_override_wins`, `::test_instance_beats_type_in_one_container`, `::test_an_outer_type_override_beats_an_inner_instance`, `::test_component_later_override_wins` |  |
| OVR.4 | Overrides with inheritance (Ex 254) | 17.5.2 | yes | n/a | `tests/unit/test_bc_override.py::test_lrm_example_226`, `::test_a_derived_block_comes_after_its_bases` |  |
| OVR.5 | Component instance overrides in a component | 17.5 | yes | Py, C, C++, SV: yes | `tests/unit/test_bc_override.py::test_component_type_override_retypes_instances`, `::test_component_instance_beats_type`, `::test_component_outer_override_wins`, `::test_component_reached_with_two_results_is_refused`; `tests/progseq/matrix/test_m_components.py` "a component type override retypes sub-components", "a component instance override and an overridden array" (all six targets) | bc refuses (tested) an instance two overrides retype differently. The op-model generators built the base type (the field's datatype was not retyped) until 1q. |
| OVR.6 | Struct attribute overrides in an action | 17.5 | yes | n/a | `tests/unit/test_bc_override.py::test_struct_type_override_retypes_attribute_fields`, `::test_struct_override_reaches_a_nested_action`, `::test_struct_instance_beats_type`, `::test_struct_override_reaches_a_struct_field_inside_a_struct`, `::test_struct_instance_override_through_a_struct`, `::test_nested_struct_override_leaves_other_uses_alone`, `::test_struct_override_reaches_an_inherited_struct_field` | A struct field inside a struct is reached (by type or instance path, also through a base struct); the containing struct gets a per-use copy. |
| OVR.7 | The replacement must be a subtype; an action-type override in a component is an error | 17.5 | yes | n/a | `tests/unit/test_bc_override.py::test_with_type_must_be_a_subtype`, `::test_component_override_must_be_a_subtype`, `::test_struct_override_must_be_a_subtype`, `::test_an_action_type_override_in_a_component_is_an_error` | Rule. |
| OVR.8 | A component-type override in an action is an error; overrides never retype `input`/`output`/`lock`/`share` fields | 17.5 | untested | n/a | -- | Rule. No test found. |
| OVR.9 | `compile if` inside an `override` block | 17.5.1, 19.2 | untested | n/a | `packages/pssparser/tests/python/parsing/test_compile_time.py::test_compile_if_multiple_items_in_override` | Parse only. Probe on bc: the enabled branch's `type X with Y;` applies. |

## 18.1 Packages

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| PKG.1 | Package declarations; qualified references (`cfg_pkg::REG_SPAN`) | 18.1.1, 18.1.3 | yes | yes | `types.const.package.001` |  |
| PKG.2 | A package spread over several `package` statements | 18.1.1.1 a | yes | yes | `packages/pssparser/tests/python/errors/test_duplicate_declarations.py::test_a_reopened_package_adding_new_types_still_links`; `packages/pssparser/tests/python/linking/test_extension_merging.py::test_functions_from_two_packages_are_one_function` | Front end. |
| PKG.3 | A package `const` is static without `static` | 18.1.1.1 b | yes | yes | `tests/progseq/matrix/test_m_names.py::a package const named like an enum item` |  |
| PKG.4 | Nested packages: hierarchical and `a::b` forms; declaration order of namespaces free | 18.1.2 | yes | yes | `packages/pssparser/tests/python/parsing/test_package_qualified_types.py::test_nested_package`; `packages/pssparser/tests/python/linking/test_name_resolution.py::test_linking_nested_package_ref`; `packages/pssparser/tests/python/parsing/test_compile_time_multifile.py::test_nested_package_const_from_earlier_unit` | Front end. Probe on bc: `my_lib::impl::Z` and `pkg1::a::b::c` resolve. |
| PKG.5 | Wildcard import; explicit import; a local name over a wildcard import; an ambiguous wildcard name is an error | 18.1.3 | yes | yes | `types.const.package.001`; `packages/pssparser/tests/python/linking/test_import_visibility_diagnostics.py::test_the_own_package_shadows_an_imported_one`, `::test_a_shared_name_two_imports_provide_is_ambiguous`; `packages/pssparser/tests/python/linking/test_import_link.py::test_ambiguous_wildcard_import_reports_resolution_error` |  |
| PKG.6 | Explicit-import rules: not of a name the scope declares; not one name from two packages | 18.1.3 | yes | yes | `packages/pssparser/tests/python/linking/test_import_visibility_diagnostics.py::test_an_explicit_import_of_a_name_the_package_declares`, `::test_two_explicit_imports_of_one_name_used` | Rule; front end. |
| PKG.7 | Imports come first in their scope | 18.1.3 | yes | yes | `packages/pssparser/tests/python/linking/test_import_visibility_diagnostics.py::test_an_import_after_a_declaration_in_a_package_and_a_component`, `::test_imports_first_is_legal` | Rule; front end. |
| PKG.8 | Import scope: its file (global), its own package or component statement or extension only | 18.1.3 | yes | yes | `packages/pssparser/tests/python/linking/test_import_scope.py::test_a_global_import_does_not_reach_another_file`, `::test_an_import_does_not_reach_another_statement_of_the_same_package`, `::test_a_component_import_does_not_reach_an_extension` | Front end. |
| PKG.9 | Imports are not transitive | 18.1.3 | untested | untested | -- | No test found. |
| PKG.10 | Global package visible everywhere; `::name` names it explicitly | 18.1 | yes | yes | `tests/progseq/matrix/test_m_names.py::static reference paths` | Matrix runs pyvm too. |
| PKG.11 | Package aliases `import p::q as a` (Ex 259) | 18.1.4 | yes | yes | `packages/pssparser/tests/python/linking/test_package_aliases.py::test_ex259_aliases_name_their_packages`, `::test_an_alias_is_not_visible_in_another_package_statement`, `::test_a_wildcard_import_does_not_carry_an_alias`; `packages/pssparser/tests/python/parsing/test_compile_time_semantics.py::test_compile_if_alias_imported_static_const` | Front end. Probe on bc: Ex 259 runs. |
| PKG.12 | Illegal aliases: named like a package of the namespace; two of one name in one scope (Ex 260) | 18.1.4 | yes | yes | `packages/pssparser/tests/python/linking/test_package_aliases.py::test_ex260_an_alias_named_like_a_package_in_its_namespace`, `::test_two_aliases_of_one_name_in_one_scope` | Rule; front end. |

## 18.2 Declaration and reference ordering

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ORD.1 | Types and members referenced before their declaration (Ex 261/262) | 18.2 | yes | yes | `packages/pssparser/tests/python/linking/test_declaration_order.py::test_lrm_example_262_type_member_used_before_declaration`; `packages/pssparser/tests/python/linking/test_file_order_independence.py::test_lrm_example_261`; `tests/unit/test_file_order_independence.py::test_an_array_sized_by_a_cross_file_const_folds_in_either_order` |  |
| ORD.2 | A local only after its declaration; an activity handle only after its declaration | 18.2 a-b | yes | yes | `neg.ref.before_decl.001`; `packages/pssparser/tests/python/linking/test_declaration_order.py::test_procedural_use_before_declaration`, `::test_activity_handle_used_before_declaration` | Rule. |
| ORD.3 | A constant's initializer only reads constants declared before it; package constants only package constants (Ex 264) | 18.2 c-d | yes | yes | `tests/progseq/matrix/test_m_neg.py::a constant used before its declaration`; `packages/pssparser/tests/python/linking/test_declaration_order.py::test_lrm_example_264`, `::test_package_constant_may_not_reference_a_type_constant` | Rule. |
| ORD.4 | Multi-file source units, processed in the given order | 18 | yes | yes | `packages/pssparser/tests/python/parsing/test_compile_time_multifile.py::test_compile_has_does_not_see_type_from_a_later_unit`, `::test_forward_reference_to_a_later_unit_const_is_an_error`; `tests/unit/test_file_order_independence.py::test_extend_produces_the_same_type_set_in_either_order` |  |

## 18.3 Name resolution

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| NAME.1 | Unqualified names: own type, extensions, supertypes, component imports, outer types, packages outward | 18.3 b-c | yes | yes | `packages/pssparser/tests/python/linking/test_name_lookup.py::test_an_inherited_member_hides_a_component_import`, `::test_a_base_components_imports_do_not_reach_a_derived_component`, `::test_the_extension_package_chain_is_walked_outward`; `packages/pssparser/tests/python/linking/test_inherited_member_refs.py::test_an_inherited_field_two_levels_up_is_reachable` | Front end. |
| NAME.2 | An unqualified enum item resolved by the expected type | 18.3 a | yes | yes | `packages/pssparser/tests/python/linking/test_enum_expected_type.py::test_ex272_items_of_an_enum_declared_in_another_component`, `::test_the_expected_enum_decides_between_two_enums`; `tests/progseq/matrix/test_m_neg.py::an unqualified enum item on the left of ==` |  |
| NAME.3 | An undeclared name or type is a located error | 18.3 | yes | yes | `neg.ref.undeclared.001`; `neg.type.undeclared.001`; `neg.call.undeclared.001` |  |

## 19 Compile-time statements

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| CIF.1 | `compile if` at package and component scope | 19.2 | yes | yes | `proc.compile_if.001`; `packages/pssparser/tests/python/parsing/test_compile_time_semantics.py::test_component_body_compile_if_selects_branch`, `::test_compile_if_package_static_const` |  |
| CIF.2 | `compile if` in action, struct and constraint bodies | 19.2 | yes | yes | `packages/pssparser/tests/python/linking/test_compile_if_regions.py::test_every_context`; `packages/pssparser/tests/python/parsing/test_compile_time_semantics.py::test_struct_body_compile_if_selects_branch` | Front end drops the disabled branch. Probe on bc: action-, struct- and constraint-scope branches take effect. |
| ST-CIF.1 | `compile if` in procedural code | 19.2 | yes | yes | `proc.compile_if.001`; `tests/progseq/matrix/test_m_control.py::compile if choosing statements` |  |
| ST-CIF.5 | A disabled branch need only parse; an enabled one opens no scope; unbraced branches accepted with a warning | 19.1.1, 19.2.2 | yes | yes | `tests/progseq/matrix/test_m_control.py::compile if: unbraced, a disabled branch, no new scope`; `packages/pssparser/tests/python/parsing/test_compile_time.py::test_compile_if_bare_branch_warns_but_parses` |  |
| ST-CIF.3 | Conditions reference only package-scope constants and types | 19.1.3 | yes | yes | `tests/progseq/matrix/test_m_neg.py::a compile if on a type-scope constant`; `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_compile_if_on_a_type_constant` | Rule; front end (PSS146). |
| ST-CIF.4 | `compile has`: true only for what was declared before (or in an enabled branch) | 19.3 | yes | yes | `proc.compile_if.001`; `tests/unit/integration/test_bc_interaction_patterns.py::test_ip60_compile_has_of_a_later_declaration_is_false`; `tests/progseq/matrix/test_m_control.py::compile has of a type declared later`; `packages/pssparser/tests/python/parsing/test_compile_time_multifile.py::test_compile_has_does_not_see_a_disabled_branch_of_an_earlier_unit` |  |
| CIF.3 | Elaboration order: static-const initializers, then conditions, in source order across source units (Ex 278) | 19.1.2 | yes | yes | `packages/pssparser/tests/python/parsing/test_compile_time_multifile.py::test_nested_and_chained_compile_if_across_units`, `::test_gated_declaration_is_visible_to_a_still_later_unit`, `::test_processing_order_asymmetry_is_deliberate` | Front end. |
| CIF.4 | `compile assert` at package, component, action and struct scope; a false one is a located error | 19.4 | yes | yes | `packages/pssparser/tests/python/cli/test_compile_time_cli.py::test_failing_compile_assert_is_located`; `packages/pssparser/tests/python/parsing/test_compile_time_semantics.py::test_compile_assert_failure_reports_error`; `packages/pssparser/tests/python/parsing/test_compile_time.py::test_compile_assert_in_action` | Front end. Probe on bc: a true package-scope assert is accepted. |
| ST-CIF.7 | `compile assert` is not a procedural statement | 19.4 | yes | yes | `tests/progseq/matrix/test_m_neg.py::compile assert in a function body` | Rule. |
| CIF.5 | `compile has` used as a value outside a `compile if` condition | 19.3 | refused | refused | `tests/unit/ir/test_ir_expressions.py::test_compile_has_in_a_body_is_refused` |  |

### Combinations

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COMB.1 | Resources x `parallel` x component pools (two instances, one shared pool; Ex 134) | 9.4, 12.3, 12.4 | yes | n/a | `tests/unit/integration/test_bc_resources.py::test_ex134_the_same_channel_of_two_instances`, `::test_ex134_the_same_core_is_a_conflict`; `resource.comp.pool.001` |  |
| COMB.2 | Resources x `select` x `parallel` | 9.4, 11 | yes | n/a | `resource.select.lock.enum.001` | |
| COMB.3 | Inheritance x flow objects x resources x inference (abstract base declares them) | 9.2, 9.3, 9.4, 17.1 | yes | n/a | `flow.inherited.claims.001` | |
| COMB.4 | Component choice x component attributes in constraints | 9.1.5, 13.1.4 | yes | n/a | `tests/unit/integration/test_bc_comp_attr_constraints.py::test_a_constraint_on_the_value_steers_the_instance`, `::test_steering_the_instance_fixes_the_value`, `::test_a_child_reads_the_instance_its_parent_chose` |  |
| COMB.5 | Override action x component choice (dispatch per landed instance) | 9.2.2, 9.1.5 | yes | n/a | `tests/unit/test_bc_override.py::test_override_action_runs_in_the_instance_it_lands_on`, `::test_base_action_runs_only_where_not_overridden` |  |
| COMB.6 | Type override x inheritance x activity inheritance (Ex 254) | 17.5, 17.1 | yes | n/a | `tests/unit/test_bc_override.py::test_lrm_example_226` |  |
| COMB.7 | Extension x inheritance x soft constraints | 17.2, 17.3, 13.1.12 | yes | n/a | `constraint.soft_priority_extension.001`; `tests/unit/integration/test_bc_soft_priority.py::test_a_derived_type_wins_over_its_base`, `::test_an_extension_wins_over_the_type_it_extends` |  |
| COMB.8 | `compile if` x `compile has` x package constants x component functions | 19 | yes | yes | `proc.compile_if.001` | PASS on all four corpus back ends. |
| COMB.9 | Component inheritance x register groups x constructors (op-model) | 17.1, 21.14 | n/a | yes | `tests/progseq/test_op_model_inherit_native.py::test_c` (cases `an inherited register block`, `constructors`); `tests/progseq/test_op_model_py_inherit.py::test_inheriting_generates_what_writing_it_out_does` |  |

### Gaps

- **`no` on bc (legal features)**: flow-array element binds in an activity
  (FLOW.11) or a static bind (POOL.9, Ex 133); an unsized resource pool
  (POOL.2, unlocated).
- **`no` on bc (rules not enforced)**: component-field immutability for
  `post_solve` and target code (COMP.11, COMP.27); pure-component restrictions
  (COMP.31, also op-model); abstract derived from non-abstract (ACT.7); one
  buffer both input and output (FLOW.3); nested struct reading component
  fields (COMP.14, unlocated); illegal cross-component inheritance (INH.16,
  unlocated).
- **op-model**: multi-dimensional component arrays (COMP.5).
- **Refused (tested)**: a reference outside its traversals to
  a handle of an override action with several candidates (ACT.9); open ranges in binds (POOL.8).
- **`untested`, works in a probe**: Ex 48 component in a package (COMP.3);
  Ex 60 abstract in a package (ACT.6); flow-object arrays (FLOW.10); flow and
  resource objects deriving from a struct (FLOW.13); inherited default bind
  (POOL.11, Ex 240); struct constraint inheritance (INH.2); action named
  constraint shadowing (INH.6); exec `super;` in derived actions on bc
  (INH.12); Ex 242 inherited actions (INH.15); `extend` of flow and resource
  objects (EXT.4); template extensions (EXT.11); block access modifiers (ACC.3); `compile if` in an override block
  (OVR.9).
- **No test and no probe**: component-type
  override in an action and overrides of reference fields (OVR.8);
  non-transitive imports (PKG.9); `initial` on a state instance field; `uid`
  of flow and resource objects; Ex 55's `mutable list<ref>`.
- **Located refusals with no test** (marked `untested` on rule rows):
  `rand` component field (COMP.6), recursive instantiation (COMP.7).
- Evidence I could not find: any bc-level test of an `instance list<ref>`,
  of package aliases or nested packages through pssc (front-end tests only),
  or of the LRM's Ex 49, 53-55, 61 written as-is (Ex 61 is tested in a
  close variant).
