# F. Coverage (LRM 15 data coverage, 16 behavioral coverage)

Area file for `docs/pss-features.md` (see `PLAN.md`). Op-model is `n/a`
throughout: coverage is outside the operation-model profile.

How coverage runs on bc: ast2ir builds an ir-core `CovergroupDef`
(`src/pssc/ast2ir.py` `_translate_covergroup`); be-bc lowering
(`packages/zuspec-be-bc/src/zuspec/be/bc/lower/coverage.py`) inserts one
`COV_SAMPLE` per covergroup at the action's sample point and describes the
bins in the image's `COVG` section; the host bins the sampled values
(`zuspec.be.bc.cov.covergroup`, `bin_samples`). In SV the runtime writes each
sample as a `cov` trace record and the host bins it with the same binner
(`tests/compliance/adapters/pssc_bc_sim.py` `_write_coverage`). So a row that
only concerns binning behaves the same in both columns, but the SV column
says `yes` only where a bc-sim run (corpus) checks it.

Test locations: `packages/zuspec-be-bc/tests/...` are be-bc's own tests
(they bin hand-written `COVG` documents; pssc's tests check the IR the
document is made from). Corpus ids are from `corpus-index.tsv`; the corpus
still cites the draft's clause numbers (19.x = 3.1's 15.x).

Probes cited in Notes as "(probe)" were run on 2026-12-01 with
`pssc run x.pss --root ... --cov out.json`; they are not tests.

## 15.1 Defining the coverage model: covergroup

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-CG.1 | Inline covergroup in an action (`covergroup { ... } cs;`) | 15.1 b, 15.2 | yes | n/a | `cov.action_cg_post_solve.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_sampled_after_the_body_on_bc`; `tests/unit/integration/test_type_body_registry.py::test_body_element[Covergroup]` |  |
| COV-CG.2 | Inline covergroup in a struct | 15.1 b | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_struct_fields_sample_their_covergroups` (`In::ci`) | Sampled with the action or flow/resource object holding the struct (COV-SMP.5). |
| COV-CG.3 | Covergroup type (with formal parameters) declared in a package | 15.1 a, 15.1.1 | yes | n/a | `cov.cg_type_instances.001`; `cov.struct_cg_sample.001` |  |
| COV-CG.4 | Covergroup type declared in a component | 15.1 a | yes | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CovergroupType]`, `::test_body_element[CovergroupInstantiation]` | Expanded at each instance; the registry test checks the instance's IR (field bound), behaviour of a component-declared type is otherwise as COV-CG.3. |
| COV-CG.5 | Covergroup type declared in an action or a struct | 15.1 a | untested | n/a | -- | Refused with a located error, "a covergroup type in action 'pss_top::A' is not supported yet" (probe; same for a struct). No test pins it. |
| COV-CG.6 | Covergroup type or instance in a monitor / cover statement | 15.1 a, 15.2, 16.5 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]`, `::test_body_element[CoverStmtInline]` | Refused with the enclosing monitor or cover statement (BCOV-DECL.1). |
| COV-CG.7 | Explicit type references only its own parameters, not fields of its scope | 15.1 a | untested | n/a | -- | Not checked by any test. Inside a type, `self.<p>` is bound to the instance's argument (`_bind_cg_params`). |
| COV-CG.8 | `compile if` in a covergroup body | 15.1.1 | untested | n/a | -- | Works with a package-scope constant (probe). |
| COV-CG.9 | Annotations on covergroup body items | 15.1.1, 7.13 | untested | n/a | -- | Not probed. |

## 15.2 Covergroup instantiation

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-INST.1 | Instance with positional arguments (`cg_t cx(x, f);`) | 15.2.1 | yes | n/a | `cov.cg_type_instances.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_type_expands_per_instance` |  |
| COV-INST.2 | Instance with a named port map (`cg_t cy(.v(y), .f(f));`) | 15.2.1 | yes | n/a | `cov.cg_type_instances.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_type_expands_per_instance` |  |
| COV-INST.3 | Wrong number of arguments is an error | 15.2 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_instance_bad_args` | A port-map name the type does not have is also an error (`_body_covergroup_inst`), untested. |
| COV-INST.4 | Instance-specific options (`with { option.x = v; }`) | 15.2.1, 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` (`ct` goal 50 from `with`); `cov.options.001` | Instance options override the type's. |
| COV-INST.5 | Instance in a struct | 15.2 | yes | n/a | `cov.struct_cg_sample.001`; `tests/unit/test_pssunit_cov_ucis.py::test_struct_fields_sample_their_covergroups` |  |
| COV-INST.6 | Instance in a monitor or cover statement | 15.2 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` | See BCOV-DECL.1. |

## 15.3 Defining coverage points

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-CP.1 | Labeled coverpoint on a field | 15.3.1 a | yes | n/a | `cov.bins_forms.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_sampled_after_the_body_on_bc` |  |
| COV-CP.2 | Unlabeled coverpoint on a variable (named after it) | 15.3.1 a | untested | n/a | -- | Named after the variable (`coverpoint y` -> `y`) and usable in a cross (probe). |
| COV-CP.3 | Coverpoint on a struct-field path (`cfg.mode`) | 15.3 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_struct_field_and_enum_coverpoints` |  |
| COV-CP.4 | Coverpoint on an expression (`xw : coverpoint w + 1`) | 15.3.1 a | untested | n/a | -- | Samples the expression (probe). |
| COV-CP.5 | An expression coverpoint must be labeled | 15.3.1 a | yes | n/a | `packages/pssparser/tests/python/test_coverpoint_label.py`, `tests/unit/test_pssunit_cov_ucis.py::test_unlabeled_expression_coverpoint_is_a_located_error` | `coverpoint a + 1;` is PSS050 at the expression: `t.pss:6:24: error: coverpoint on expression 'a+1' requires a label (15.3.1)`; `coverpoint a;` and `coverpoint b[0];` still take the variable's name (5g2). |
| COV-CP.6 | Coverpoint data type (`bit[2] cp : coverpoint x`) | 15.3.1 b-c | yes | n/a | `tests/unit/integration/test_bc_cov_defects.py::test_coverpoint_data_type_converts_the_sample` | The sample is converted to the declared type (assignment rules) before binning; automatic bins range over that type. |
| COV-CP.7 | Coverpoint `iff (expr)` | 15.3.1 e | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir`, `::test_wide_covergroup_samples_and_raises_cov_event`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_iff_off_skips_the_point_and_its_crosses` | A point whose `iff` is false is not sampled, nor are crosses over it. |
| COV-CP.8 | Coverpoint options | 15.3.1, 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` | See 15.5. |

### 15.3.3 Specifying bins

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-BIN.1 | Value bin (`bins two = [2];`) | 15.3.3 | yes | n/a | `cov.bins_forms.001`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_corpus_bins_forms` |  |
| COV-BIN.2 | Range bin (`[4..7]`), and value lists mixing values and ranges | 15.3.3 | yes | n/a | `cov.bins_forms.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir` |  |
| COV-BIN.3 | Open-low range (`[..3]`) | 15.3.3.1 a.3 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_open_ends_and_with_filter` |  |
| COV-BIN.4 | Open-high range (`[1000..]`) | 15.3.3.1 a.3 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_open_range_bins_run_to_the_type_bounds` | `bins hi = [12..]` runs to the top of the coverpoint's type, so 13 hits it; `[..2]` from the bottom; `[5]` stays one value. pssparser `ExprOpenRangeValue.single` (set from the `..`) tells `[v]` from `[v..]`; ast2ir reads it (5g3). |
| COV-BIN.5 | Array of bins, one per value (`bins v[] = [8..10];`) | 15.3.3.1 a | yes | n/a | `cov.bins_forms.001`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_corpus_bins_forms` | Named `v[<value>]`. More than the binner's value limit is an error (`test_unknown_name_and_huge_array_are_errors`). |
| COV-BIN.6 | Fixed number of array bins (`bins q[3] = [0..6];`), remainder in the last | 15.3.3.1 b | yes | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_sized_array_keeps_duplicate_values`; `tests/unit/integration/test_bc_cov_defects.py::test_sized_array_bins_keep_duplicate_values` | Duplicate values are retained (b.2): the LRM `fixed[4] = [1..10, 1, 4, 7]` spreads 13 values. An unsized `b[]` keeps one bin per distinct value. |
| COV-BIN.7 | `with (expr)` filter on a range list | 15.3.3.3 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_open_ends_and_with_filter`; `packages/zuspec-be-bc/tests/unit/lower/test_cov_doc.py::test_bins_values_ranges_and_with` | Expression kinds bc cannot describe are a lowering error (`test_unsupported_with_expr_is_an_error`). |
| COV-BIN.8 | Coverpoint name in place of the range list (`bins m[] = a with (...)`) | 15.3.3.3 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir` (`odd[]`); `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_open_ends_and_with_filter` | Every value of the coverpoint's domain, filtered. |
| COV-BIN.9 | `default` bin (excluded from coverage and crosses) | 15.3.3.1 d | yes | n/a | `cov.bins_forms.001`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_corpus_bins_forms` | Reported with kind `default`, not counted (`counted_bins`). Exclusion from crosses untested. |
| COV-BIN.10 | Bin bound that is not a constant | 15.3.3 | refused | n/a | `packages/zuspec-be-bc/tests/unit/lower/test_cov_doc.py::test_non_constant_bin_value_is_an_error` | A lowering error naming the bin (with its location). |

### 15.3.4 - 15.3.7 Automatic, ignored and illegal bins; value resolution

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-BIN.11 | Automatic bins, integer coverpoint (2^M values, at most `auto_bin_max`, equal ranges) | 15.3.4 | yes | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_auto_bins_small_and_large`; `tests/unit/test_cli_run.py::test_cov_writes_covergroups_as_pssc_test_does` | Bins are named `auto[0:63]`, not the LRM's `auto[0..63]`. A non-power-of-two `auto_bin_max` (remainder in the last bin) is untested. |
| COV-BIN.12 | Automatic bins, enum coverpoint (one per enumerator, `auto[NAME]`) | 15.3.4 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_struct_field_and_enum_coverpoints`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_enum_auto_bins_one_per_enumerator` |  |
| COV-BIN.13 | `ignore_bins` (values removed from other bins) | 15.3.5 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_ignore_and_illegal_take_values_out_of_other_bins` | A coverpoint with only ignore/illegal bins keeps its automatic bins. |
| COV-BIN.14 | `illegal_bins`: a hit is a run-time error at the bin | 15.3.6 | yes | n/a | `cov.illegal_bin_hit.001`; `tests/unit/test_pssunit_cov_ucis.py::test_illegal_bin_hit_fails_the_test`; `packages/zuspec-be-bc/tests/test_illegal_bins.py::test_hit_is_at_its_bin` | Fails with or without `--cov`, reported at `file:line` of the bin. |
| COV-BIN.15 | Empty bins (all values ignored or illegal) excluded from coverage | 15.3.5, 15.3.6 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_empty_bins_are_left_out_of_coverage` | A `bins` bin with no values left (all outside the type, or all `ignore_bins`/`illegal_bins` values) is left out of the report, the score and the crosses (be-bc `_Point._drop_empty`); a coverpoint whose declared bins are all empty gets no automatic bins. |
| COV-BIN.16 | Signed coverpoints and negative bin bounds | 15.3.7 | yes | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_signed_values_are_sign_extended` |  |
| COV-BIN.17 | Value resolution: bin bounds cast to the coverpoint's type, out-of-range parts dropped | 15.3.7 b | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_bin_values_outside_the_type_are_cut_with_a_warning` | Example 208 (3.0 Ex 180): a singleton the type cannot hold is left out, a range is cut to the type's domain (`[1, 2..5, 6..10]` on `bit[3]` is `[1, 2..5, 6..7]`); a bin left with no values is marked `empty` and left out (COV-BIN.15). Resolved in bc lowering (`covg_doc`); enum coverpoints are not resolved. |
| COV-BIN.18 | Value resolution warnings | 15.3.7 b | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_bin_values_outside_the_type_are_cut_with_a_warning` | One `CoverageWarning` per offending value or range, located at the bin's line, naming the type's domain and what was done (`cut to 6..7`, `left out`). |
| COV-BIN.19 | Wildcard bins | -- | n/a | n/a | -- | Not in PSS 3.1: `bins_keyword` is `bins`, `illegal_bins`, `ignore_bins`. |

## 15.4 Defining cross coverage

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-X.1 | Cross of two coverpoints, one bin per combination of their bins | 15.4, 15.4.2 | yes | n/a | `cov.cross.001`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_corpus_cross_auto_bins`; `tests/unit/integration/test_covergroup_native.py::test_struct_field_and_enum_coverpoints` | Combination bins are named `<lo,z>`. |
| COV-X.2 | Cross of three or more coverpoints | 15.1.1 d | untested | n/a | -- | Works (probe, 3-way cross). |
| COV-X.3 | Cross naming a variable (implicit coverpoint, `aXb : cross a, b;`) | 15.4 | yes | n/a | `tests/unit/integration/test_bc_cov_defects.py::test_cross_on_variables_adds_implicit_coverpoints`; `tests/unit/test_located_features.py::test_model_runs[COV-X.3]` | ast2ir `_translate_covergroup` adds an implicit coverpoint named after each crossed variable (automatic bins, the covergroup's `at_least`/`auto_bin_max`); was a `KeyError` in the binner, then a located refusal. Examples 198 and 209 use this form. |
| COV-X.4 | Cross `iff (expr)` | 15.4.1 b | untested | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_cross_bins_reach_ir` (IR only) | Reaches the IR and the binner; no test runs a false cross `iff`. |
| COV-X.5 | Cross bins `bins b = X with (expr)` | 15.4.3 | yes | n/a | `tests/unit/integration/test_bc_cov_defects.py::test_cross_with_bins_select_coverpoint_bins`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_cross_with_selects_coverpoint_bins`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_cross_bins_reach_ir`; `packages/zuspec-be-bc/tests/unit/lower/test_cov_doc.py::test_cross_select_doc`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_cross_select_bins_take_samples_out_of_auto_bins` | A `with` selects the products whose coverpoint bins hold some value tuple it is true of (Example 210: a = 130 hits `med_a_b`); auto products a user bin selects are dropped from the report and score. More than 2^20 value tuples is refused with the cross and bin named. |
| COV-X.6 | `ignore_bins` / `illegal_bins` in a cross | 15.4.1 | yes | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_cross_select_bins_take_samples_out_of_auto_bins`, `tests/unit/test_pssunit_cov_ucis.py::test_illegal_cross_bin_hit_fails_the_test` | Ignore tested; a hit on an illegal cross bin fails the run at the bin's line, naming it (5g1). Selects coverpoint bins as COV-X.5. |
| COV-X.7 | Cross options (`weight`, `goal`, `comment`, `at_least`) | 15.4.1, 15.5 | untested | n/a | -- | Accepted and graded by `grade()`; no test sets one. |

## 15.5 Specifying coverage options

Options grade the report; they never change hit counts (`cov.options.001`).

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-OPT.1 | `option.at_least` (covergroup level is the default for its points) | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report`, `::test_cov_gaps_lists_uncovered_covergroup_bins`; `cov.options.001` | `at_least = 0` is accepted (LRM: positive). |
| COV-OPT.2 | `option.goal` | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` | Covergroup goal drives `met`/"below goal"; a coverpoint's goal is recorded, not graded. |
| COV-OPT.3 | `option.weight` | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_weight_auto_bin_max_and_comment`; `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` | A coverpoint's or cross's weight weights its covergroup's score (weight 0 drops it out); a covergroup's weight (relative to other instances) is recorded, not used. |
| COV-OPT.4 | `option.auto_bin_max` | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_weight_auto_bin_max_and_comment` | Set on a covergroup, its coverpoints take it (4 bins on a `bit[8]`); a coverpoint's own wins. Default 64 is tested (COV-BIN.11). |
| COV-OPT.5 | `option.per_instance` | 15.5 T25, 15.7 | yes | n/a | `tests/unit/integration/test_bc_cov_defects.py::test_per_instance_true_bins`; `tests/unit/integration/test_bc_cov_per_instance.py::test_named_handle_collects_per_instance` | `= true` collects per named-handle path (COV-COL.2); `= false` is per type. On bc in pyvm; the C engine and the SV VM image collect per type. |
| COV-OPT.6 | `option.name` | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_option_name_labels_the_instance` | Names the covergroup instance in the report: the entry stays keyed by its path (unique when two instances share a name) and carries `options.name`; `pssc cov report` prints `<name> (<path>)` and its JSON gives `label`; a `.cdb` keeps it. Checked on the Python VM. |
| COV-OPT.7 | `option.comment` | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_weight_auto_bin_max_and_comment` | Kept in the JSON report's `options` of a covergroup, coverpoint or cross; not written to a `.cdb`. |
| COV-OPT.8 | `option.detect_overlap` | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_detect_overlap_warns_at_the_later_bin` | Set on a coverpoint or on its covergroup: two `bins` declarations whose range lists share a value give a warning at the later one, naming both and the first shared value; the compile goes on. `ignore_bins`/`illegal_bins` are not compared (they overlap `bins` on purpose). A bin's `with` filter is not applied first, so filtered bins may warn on values the filter removes. Checked on bc lowering (Python warning `CoverageWarning`). |
| COV-OPT.9 | Unknown or misplaced option is a located error | 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_unknown_option_is_an_error` | `per_instance`/`name` on a coverpoint are misplaced. A non-constant value is also an error (`_cov_options`), untested. |
| COV-OPT.10 | Setting one option twice is an error | 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_option_set_twice_is_a_located_error` | An option set twice in a covergroup, a coverpoint, a cross or an instance's `with` is an error at the second setting (`'<owner>': 'option.<name>' is set more than once`); a `with` setting an option its type sets overrides it. |
| COV-OPT.11 | Which covergroup options are defaults for points (`weight`, `goal`, `comment`, `per_instance` are not) | 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` | `cp_v` takes `at_least` from `cg_t`, not its goal. |

## 15.6 Covergroup sampling (Table 26)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-SMP.1 | Action covergroup sampled once per traversal | 15.6 | yes | n/a | `cov.action_cg_post_solve.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_sampled_after_the_body_on_bc`; `tests/unit/integration/test_cov_sample_point.py::test_a_return_in_the_body_samples_once` | Sampled once, when the action completes: after `exec body` and after its activity. A `return` in `exec body` samples before it leaves. Documented in docs/coverage.rst. |
| COV-SMP.2 | Flow object (buffer/stream/state) covergroup, sampled when the producer completes | 15.6 T26 | yes | n/a | `tests/unit/integration/test_cov_flow_objects.py::test_buffer_stream_and_state_objects_are_sampled_by_their_producer`; `tests/unit/integration/test_cov_flow_objects.py::test_each_element_of_an_output_array_and_its_struct_are_sampled` | Sampled in the outputting action's end-of-action sample (also an inferred producer), re-rooted on the output: named `<action>::o.cs`, `o[1].cs` for an output array element; a struct in the object samples with it (be-bc `_flow_covergroups`). Example 212. |
| COV-SMP.3 | Resource object covergroup, sampled before the first referencing action | 15.6 T26 | partial | n/a | `tests/unit/integration/test_cov_flow_objects.py::test_resource_object_is_sampled_by_each_claimer` | Sampled when each action that locks or shares the resource starts, after the solve that picks the instance and before `exec body` (be-bc `claim_covergroups`); named `<action>::r.cs`. Deviation: LRM 18.6 Table 23 samples once, before the first referencing action; bc keeps no per-instance flag, so an instance claimed twice is sampled twice (hit counts, not bins, differ). |
| COV-SMP.4 | Monitor covergroup, sampled at the cover's first match | 15.6 T26, 16.5.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| COV-SMP.5 | Struct covergroup, sampled with its context | 15.6 T26 | yes | n/a | `cov.struct_cg_sample.001`; `tests/unit/test_pssunit_cov_ucis.py::test_struct_fields_sample_their_covergroups`; `tests/unit/integration/test_cov_flow_objects.py::test_non_rand_struct_is_sampled_with_its_context` | Every struct field of an action, `rand` or not (nested included), samples with the action at completion, so an `exec body` value is seen; a struct in a flow object samples with its producer, one in a resource with each claimer (as COV-SMP.3). One instance per field path (be-bc `_struct_covergroups`). |
| COV-SMP.6 | No explicit `sample()` | 15.6 | n/a | n/a | -- | PSS has none; `cg.sample()` is an unknown-identifier error (docs/coverage.rst). |

## 15.7 Per-type and per-instance coverage collection

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-COL.1 | Per-type collection (default) | 15.7 | yes | n/a | `cov.cg_type_instances.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_type_expands_per_instance`; `tests/unit/integration/test_bc_cov_per_instance.py::test_report_sums_instances_into_the_type`; `tests/unit/integration/test_bc_cov_per_instance.py::test_covergroup_type_instances_roll_up` | One collection per declaration site: an inline covergroup per action/struct type (all traversals merged), each instance of a covergroup type apart (`A::cx`, `A::cy`) with its `type` named. `pssc cov report` adds `types`: each type with instances graded over its own collection and all of its instances' (Ex 185: `A::cg` 14 = 10 `do A` + 4 `entry.a1.cg`; `cg_t` = `A::cx` + `A::cy`), from the JSON report or a `.cdb` (`pssunit.type`). The collections stay apart, as Ex 185 places them. |
| COV-COL.2 | Per-instance collection along a named-handle path (`entry.a1.cg`) | 15.7, 15.7.2 | yes | n/a | `tests/unit/integration/test_bc_cov_per_instance.py::test_named_handle_collects_per_instance`; `tests/unit/integration/test_bc_cov_per_instance.py::test_ucis_files_instances_under_their_type` | Example 185: `entry.a1.cg` gets a1's 4 samples, the type's `A::cg` the 10 `do A`; nested named paths too (`entry.m.a.cg`). The image holds one COVG per named tree node (`type` = the per-type one); the VM redirects a sample by its frame's node. UCIS: under the type's component, named by path, `pssunit.type`. pyvm only (the C engine and SV VM image collect per type). |
| COV-COL.3 | Per-instance coverage of flow/resource objects, per pool | 15.7.1 | yes | n/a | `tests/unit/integration/test_cov_flow_objects.py::test_flow_object_is_collected_per_pool_ex184`; `tests/unit/integration/test_cov_flow_objects.py::test_each_pool_has_its_own_collection`; `tests/unit/integration/test_cov_flow_objects.py::test_pool_is_chosen_by_the_producers_component_instance` | With `per_instance = true`, a buffer, stream, state or resource object's covergroup is collected once per pool, named `<pool path>.<covergroup>` (Ex 184: `pss_top.b1_p.cs`, `type` the per-type collection), whichever action produces or claims the object; the pool is chosen by the producer's component instance. bc infers one `P_a` in Ex 184 (its buffer feeds all 10 `C_a`), so the pool sees 1 sample, not the LRM's 10. Python VM only. |
| COV-COL.4 | Per-instance coverage in cover statements and monitors | 16.5.2 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |

## 16.1 Cover statements and monitors

Monitors and cover statements are plan item F11 (`docs/design/full-pss-implementation-plan.md`, M11 "not started"). In a component they are refused at their line. A monitor declared in a package (or at file scope) parses, every activity form included, and is then ignored with no diagnostic (probe); nothing can use it, since `cover` is legal only in a component and is refused there. Every row below is refused through that one refusal.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| BCOV-DECL.1 | `monitor` declaration (fields, activity, constraints, covergroups) | 16.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` | "a monitor in component 'pss_top' is not supported yet". Package-scope monitor: ignored, see above. |
| BCOV-DECL.2 | Inline `cover { ... }` statement | 16.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-DECL.3 | `cover <monitor_type>;` | 16.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtReference]` |  |
| BCOV-DECL.4 | Abstract monitors (declare, derive, extend; not instantiable) | 16.1 b-d | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| BCOV-DECL.5 | Monitor fields: action and monitor handles, `static const` only | 16.1 a | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| BCOV-DECL.6 | Several activities in a monitor (combined as `schedule`) | 16.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| BCOV-DECL.7 | Template monitors (`template_param_decl_list`) | 16.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` | Not probed separately. |

## 16.2-16.3 Monitor activity

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| BCOV-ACT.1 | Action traversal scenario (handle or `do T`, inline constraints) | 16.3.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.2 | Sequence (`sequence { }` or a bare block) | 16.3.2 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.3 | `concat` | 16.3.3 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.4 | `eventually` | 16.3.4 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.5 | `overlap` | 16.3.5 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.6 | `select` | 16.3.6 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.7 | Empty scenario; a degenerate top-level scenario is an error | 16.3.7 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.8 | `schedule` | 16.3.8 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |
| BCOV-ACT.9 | Monitor traversal (handle or `do M`, with constraints) | 16.3.9 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtReference]` |  |
| BCOV-ACT.10 | Matching semantics: attempts, checkpoints, first match | 16.2 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtReference]` | No monitor matching service exists (F11.2-F11.3). |

## 16.4 Monitor action handles and constraints

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| BCOV-CON.1 | Action handles in monitors, traversed once per scope | 16.4, 16.3.1 d | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| BCOV-CON.2 | Standalone monitor constraints (`constraint`, named constraint blocks) | 16.4 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| BCOV-CON.3 | Activity constraint statement and inline traversal constraints | 16.4 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |

## 16.5 Covergroups in monitors

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| BCOV-CG.1 | Covergroup in a monitor or cover statement, sampled at the first match | 16.5.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| BCOV-CG.2 | Per-instance monitor coverage along named monitor handles | 16.5.2 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |

## 16.6 Monitor inheritance and extension

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| BCOV-INH.1 | Monitor inheritance; derived activity shadows, `super;` traverses the base's | 16.6, 17.1 T27 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| BCOV-INH.2 | `extend monitor` | 16.6, 17.2 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` | An `extend` in a component is refused anyway (`test_body_element[ExtendType]`). |

### Combinations

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-CMB.1 | Covergroup in an action x `repeat` | 15.6 | yes | n/a | `tests/unit/test_cli_run.py::test_cov_writes_covergroups_as_pssc_test_does` | 4 samples from `repeat (4)`. |
| COV-CMB.2 | Covergroup in an action x `replicate` | 15.6, 11.3.4 | untested | n/a | -- | One sample per replicated traversal (probe: 4 + 10 + `replicate (3)` = 17). |
| COV-CMB.3 | Covergroup in an action x named handle vs. `do` type traversal x `per_instance` | 15.7.2 | yes | n/a | `tests/unit/integration/test_bc_cov_per_instance.py::test_named_handle_collects_per_instance`; `tests/unit/integration/test_bc_cov_per_instance.py::test_nested_named_path_and_cross` | Named handles collect per path; a `do` traversal (anonymous `#k` step in the path) collects per type, as LRM 18.7.2 says. |
| COV-CMB.4 | Cross x `per_instance` | 15.4, 15.7 | yes | n/a | `tests/unit/integration/test_bc_cov_per_instance.py::test_nested_named_path_and_cross` | A cross is binned in each instance. |
| COV-CMB.5 | Covergroup x a field set in `post_solve` | 15.6, 20.1 | yes | n/a | `cov.action_cg_post_solve.001` | Pins the sample point after `post_solve`. |
| COV-CMB.6 | Covergroup x a field set in `exec body` / a compound action's activity | 15.6 | yes | n/a | `tests/unit/integration/test_cov_sample_point.py::test_an_atomic_action_samples_after_its_body`; `tests/unit/integration/test_cov_sample_point.py::test_a_compound_action_samples_after_its_activity` | The sample sees the body's value, and a child's value read through a handle (`coverpoint c.z`). |
| COV-CMB.7 | Struct covergroup x nested `rand` structs x several fields of one type | 15.6 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_struct_fields_sample_their_covergroups` | One instance per field path; a non-`rand` field is sampled too (5c). |
| COV-CMB.8 | Coverpoint `iff` x cross | 15.3.1 e, 15.4 | yes | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_iff_off_skips_the_point_and_its_crosses` |  |
| COV-CMB.9 | Cross select bin x range coverpoint bins | 15.4.3 | yes | n/a | `tests/unit/integration/test_bc_cov_defects.py::test_cross_with_bins_select_coverpoint_bins` | Example 210 (COV-X.5). |
| COV-CMB.10 | Illegal bin x simulation | 15.3.6 | yes | n/a | `cov.illegal_bin_hit.001` | |
| COV-CMB.11 | Simulation samples x standalone samples merged in one `.cdb` | 15.7 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_sim_and_standalone_runs_merge_in_one_cdb`; `cov.cross.001` | |
| COV-CMB.12 | Flow object covergroup x pool (per pool collection) | 15.7.1 | yes | n/a | `tests/unit/integration/test_cov_flow_objects.py::test_flow_object_is_collected_per_pool_ex184`; `tests/unit/integration/test_cov_flow_objects.py::test_each_pool_has_its_own_collection`; `tests/unit/integration/test_cov_flow_objects.py::test_pool_is_chosen_by_the_producers_component_instance` | With `per_instance = true` a flow object's covergroup is collected per pool (COV-COL.3); without it, per type. Python VM only. |
| COV-CMB.13 | Covergroup type instance x instance `with` options x type-level options | 15.2, 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report`; `cov.options.001` |  |
| COV-CMB.14 | `cover` x monitor covergroup x per-instance monitor path | 16.5 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |

### Gaps

- **Behavioral coverage (clause 16) is not implemented.** Monitors and `cover`
  in a component are refused at their line (one registry test); a monitor in
  a package parses and is silently ignored. Plan item F11, not started.
- **Resource object covergroups are sampled once per claim**, not once per
  instance before its first claim (COV-SMP.3).
- **`per_instance = true` collects per named-handle path in pyvm only**; the
  C engine and the SV VM image collect per type (also a flow or resource
  object's per-pool collection, COV-COL.3).
- **Untested but working in a probe**: a coverpoint on a variable left
  unlabeled (COV-CP.2), a labeled expression coverpoint (COV-CP.4), 3-way
  crosses, cross `iff`, `compile if` in a covergroup, `replicate`. (An
  unlabeled expression coverpoint is a located error, COV-CP.5; a hit on an
  illegal cross bin fails the run, COV-X.6.)
- **Refused but untested**: a covergroup type declared in an action or a
  struct ("not supported yet", located).
- Not used as evidence: `tests/unit/integration/test_covergroup_sampling.py`
  and `test_covergroup_e2e.py` run the legacy be-py runtime, not bc;
  `test_sample_points.py` is about activity cut points, not covergroups. The
  construct-test-audit inventory has no coverage IDs, so the COV-/BCOV- IDs
  here are new.
