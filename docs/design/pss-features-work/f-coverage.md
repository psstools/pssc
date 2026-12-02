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
| COV-CG.1 | Inline covergroup in an action (`covergroup { ... } cs;`) | 15.1 b, 15.2 | yes | n/a | `cov.action_cg_post_solve.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_sampled_after_post_solve_on_bc`; `tests/unit/integration/test_type_body_registry.py::test_body_element[Covergroup]` |  |
| COV-CG.2 | Inline covergroup in a struct | 15.1 b | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_struct_fields_sample_their_covergroups` (`In::ci`) | Sampled only through a `rand` struct field of an action (COV-SMP.5). |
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
| COV-CP.1 | Labeled coverpoint on a field | 15.3.1 a | yes | n/a | `cov.bins_forms.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_sampled_after_post_solve_on_bc` |  |
| COV-CP.2 | Unlabeled coverpoint on a variable (named after it) | 15.3.1 a | untested | n/a | -- | Named after the variable (`coverpoint y` -> `y`) and usable in a cross (probe). |
| COV-CP.3 | Coverpoint on a struct-field path (`cfg.mode`) | 15.3 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_struct_field_and_enum_coverpoints` |  |
| COV-CP.4 | Coverpoint on an expression (`xw : coverpoint w + 1`) | 15.3.1 a | untested | n/a | -- | Samples the expression (probe). |
| COV-CP.5 | An expression coverpoint must be labeled | 15.3.1 a | no | n/a | -- | Not checked: `coverpoint a + 1;` is accepted and named `a+1` (probe). |
| COV-CP.6 | Coverpoint data type (`bit[2] cp : coverpoint x`) | 15.3.1 b-c | no | n/a | -- | Parsed, then ignored without a word: values are not converted to the declared type (16 bins for `bit[2]` over a `bit[4]`, probe). ast2ir never reads the type. |
| COV-CP.7 | Coverpoint `iff (expr)` | 15.3.1 e | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir`, `::test_wide_covergroup_samples_and_raises_cov_event`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_iff_off_skips_the_point_and_its_crosses` | A point whose `iff` is false is not sampled, nor are crosses over it. |
| COV-CP.8 | Coverpoint options | 15.3.1, 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` | See 15.5. |

### 15.3.3 Specifying bins

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-BIN.1 | Value bin (`bins two = [2];`) | 15.3.3 | yes | n/a | `cov.bins_forms.001`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_corpus_bins_forms` |  |
| COV-BIN.2 | Range bin (`[4..7]`), and value lists mixing values and ranges | 15.3.3 | yes | n/a | `cov.bins_forms.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir` |  |
| COV-BIN.3 | Open-low range (`[..3]`) | 15.3.3.1 a.3 | yes | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_open_ends_and_with_filter` |  |
| COV-BIN.4 | Open-high range (`[1000..]`) | 15.3.3.1 a.3 | no | n/a | -- | Read as the single value: `bins hi = [12..]` is not hit by 13 (probe). ast2ir: "The parser gives `[v]` and `[v..]` the same shape". The binner handles an open high end (`test_open_ends_and_with_filter`), so the loss is in the parser/ast2ir. docs/coverage.rst claims open-range bins. |
| COV-BIN.5 | Array of bins, one per value (`bins v[] = [8..10];`) | 15.3.3.1 a | yes | n/a | `cov.bins_forms.001`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_corpus_bins_forms` | Named `v[<value>]`. More than the binner's value limit is an error (`test_unknown_name_and_huge_array_are_errors`). |
| COV-BIN.6 | Fixed number of array bins (`bins q[3] = [0..6];`), remainder in the last | 15.3.3.1 b | partial | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_sized_array_spreads_values_remainder_last`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_bins_reach_ir` | Duplicate values are dropped, not retained (b.2): `fixed[4] = [1..10, 1, 4, 7]` spreads 10 values, not 13, and 7 lands in one bin only (probe; binner `dict.fromkeys`). |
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
| COV-BIN.15 | Empty bins (all values ignored or illegal) excluded from coverage | 15.3.5, 15.3.6 | untested | n/a | -- |  |
| COV-BIN.16 | Signed coverpoints and negative bin bounds | 15.3.7 | yes | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_signed_values_are_sign_extended` |  |
| COV-BIN.17 | Value resolution: bin bounds cast to the coverpoint's type, out-of-range parts dropped | 15.3.7 b | untested | n/a | -- | Example 208's bins hit as the LRM says for in-range values (probe): the binner compares within the coverpoint's domain. |
| COV-BIN.18 | Value resolution warnings | 15.3.7 b | no | n/a | -- | No warning is issued for Example 208 (probe). |
| COV-BIN.19 | Wildcard bins | -- | n/a | n/a | -- | Not in PSS 3.1: `bins_keyword` is `bins`, `illegal_bins`, `ignore_bins`. |

## 15.4 Defining cross coverage

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-X.1 | Cross of two coverpoints, one bin per combination of their bins | 15.4, 15.4.2 | yes | n/a | `cov.cross.001`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_corpus_cross_auto_bins`; `tests/unit/integration/test_covergroup_native.py::test_struct_field_and_enum_coverpoints` | Combination bins are named `<lo,z>`. |
| COV-X.2 | Cross of three or more coverpoints | 15.1.1 d | untested | n/a | -- | Works (probe, 3-way cross). |
| COV-X.3 | Cross naming a variable (implicit coverpoint, `aXb : cross a, b;`) | 15.4 | no | n/a | -- | Internal error: `KeyError` in the binner when the run is binned (probe). Example 198 and 209 use this form. |
| COV-X.4 | Cross `iff (expr)` | 15.4.1 b | untested | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_cross_bins_reach_ir` (IR only) | Reaches the IR and the binner; no test runs a false cross `iff`. |
| COV-X.5 | Cross bins `bins b = X with (expr)` | 15.4.3 | partial | n/a | `tests/unit/integration/test_covergroup_native.py::test_covergroup_cross_bins_reach_ir`; `packages/zuspec-be-bc/tests/unit/lower/test_cov_doc.py::test_cross_select_doc`; `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_cross_select_bins_take_samples_out_of_auto_bins` | The `with` is evaluated on the SAMPLED values, not on the coverpoint bins: Example 210's `med_a_b = X with (cp_a==128 ...)` is not hit by a = 130 (LRM: hit, 130 is in bin `med`) (probe). Auto bins that intersect a user cross bin stay in the report and in the score (LRM: removed). |
| COV-X.6 | `ignore_bins` / `illegal_bins` in a cross | 15.4.1 | partial | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_cross_select_bins_take_samples_out_of_auto_bins` | Ignore tested; an illegal cross bin hit fails the run (probe), untested. Same sampled-value semantics as COV-X.5. |
| COV-X.7 | Cross options (`weight`, `goal`, `comment`, `at_least`) | 15.4.1, 15.5 | untested | n/a | -- | Accepted and graded by `grade()`; no test sets one. |

## 15.5 Specifying coverage options

Options grade the report; they never change hit counts (`cov.options.001`).

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-OPT.1 | `option.at_least` (covergroup level is the default for its points) | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report`, `::test_cov_gaps_lists_uncovered_covergroup_bins`; `cov.options.001` | `at_least = 0` is accepted (LRM: positive). |
| COV-OPT.2 | `option.goal` | 15.5 T25 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` | Covergroup goal drives `met`/"below goal"; a coverpoint's goal is recorded, not graded. |
| COV-OPT.3 | `option.weight` | 15.5 T25 | untested | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` (recorded only) | A point's weight weights the covergroup's score in `grade()`, but no test has two points of different weight; a covergroup's weight (relative to other instances) is recorded, not used. |
| COV-OPT.4 | `option.auto_bin_max` | 15.5 T25 | untested | n/a | -- | Works at covergroup and coverpoint level (probe: 4 bins on a `bit[8]`). Default 64 is tested (COV-BIN.11). |
| COV-OPT.5 | `option.per_instance` | 15.5 T25, 15.7 | no | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` (recorded) | Accepted and recorded; collection is unchanged (COV-COL.2). |
| COV-OPT.6 | `option.name` | 15.5 T25 | no | n/a | -- | Accepted and dropped: the instance keeps its declared name (probe). |
| COV-OPT.7 | `option.comment` | 15.5 T25 | untested | n/a | -- | Recorded in the report's `options` for a coverpoint (probe). |
| COV-OPT.8 | `option.detect_overlap` | 15.5 T25 | no | n/a | -- | Accepted; no warning for overlapping bins (probe). |
| COV-OPT.9 | Unknown or misplaced option is a located error | 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_unknown_option_is_an_error` | `per_instance`/`name` on a coverpoint are misplaced. A non-constant value is also an error (`_cov_options`), untested. |
| COV-OPT.10 | Setting one option twice is an error | 15.5 | no | n/a | -- | Accepted; the last value wins (probe). |
| COV-OPT.11 | Which covergroup options are defaults for points (`weight`, `goal`, `comment`, `per_instance` are not) | 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report` | `cp_v` takes `at_least` from `cg_t`, not its goal. |

## 15.6 Covergroup sampling (Table 26)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-SMP.1 | Action covergroup sampled once per traversal | 15.6 | partial | n/a | `cov.action_cg_post_solve.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_sampled_after_post_solve_on_bc` | Sampled after `post_solve` (else after the solve), BEFORE the body and the activity; the LRM samples when the action completes. A value an exec body or a compound action's activity sets is not seen. Documented in docs/coverage.rst. |
| COV-SMP.2 | Flow object (buffer/stream/state) covergroup, sampled when the producer completes | 15.6 T26 | no | n/a | -- | Not sampled, no diagnostic: Example 212's buffer covergroup reports nothing (probe). be-bc `action_covergroups` collects only the action's own and its `rand` struct fields'. |
| COV-SMP.3 | Resource object covergroup, sampled before the first referencing action | 15.6 T26 | no | n/a | -- | Not sampled, no diagnostic (probe). |
| COV-SMP.4 | Monitor covergroup, sampled at the cover's first match | 15.6 T26, 16.5.1 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[Monitor]` |  |
| COV-SMP.5 | Struct covergroup, sampled with its context | 15.6 T26 | partial | n/a | `cov.struct_cg_sample.001`; `tests/unit/test_pssunit_cov_ucis.py::test_struct_fields_sample_their_covergroups` | Only for `rand` struct fields of an action (nested included), one instance per field path. A non-`rand` struct field is not sampled (LRM: sampled with the action); a struct in a flow/resource object is not sampled. |
| COV-SMP.6 | No explicit `sample()` | 15.6 | n/a | n/a | -- | PSS has none; `cg.sample()` is an unknown-identifier error (docs/coverage.rst). |

## 15.7 Per-type and per-instance coverage collection

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COV-COL.1 | Per-type collection (default) | 15.7 | partial | n/a | `cov.cg_type_instances.001`; `tests/unit/integration/test_covergroup_native.py::test_covergroup_type_expands_per_instance` | One collection per declaration site: an inline covergroup per action/struct type (all traversals merged), each instance of a covergroup type apart (`A::cx`, `A::cy`) with its `type` named. Summing a type's instances is left to the reader (the corpus checker does). |
| COV-COL.2 | Per-instance collection along a named-handle path (`entry.a1.cg`) | 15.7, 15.7.2 | no | n/a | -- | `per_instance = true` changes nothing: Example 213's 4 `a1` and 10 `do A` traversals land in one `pss_top::A::cg` (probe). |
| COV-COL.3 | Per-instance coverage of flow/resource objects, per pool | 15.7.1 | no | n/a | -- | Flow/resource covergroups are not sampled at all (COV-SMP.2/3). |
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
| COV-CMB.3 | Covergroup in an action x named handle vs. `do` type traversal x `per_instance` | 15.7.2 | no | n/a | -- | Example 213: one merged collection (COV-COL.2). |
| COV-CMB.4 | Cross x `per_instance` | 15.4, 15.7 | no | n/a | -- | Crosses are collected per declaration like their covergroup. |
| COV-CMB.5 | Covergroup x a field set in `post_solve` | 15.6, 20.1 | yes | n/a | `cov.action_cg_post_solve.001` | Pins the sample point after `post_solve`. |
| COV-CMB.6 | Covergroup x a field set in `exec body` / a compound action's activity | 15.6 | no | n/a | -- | Sampled before the body (COV-SMP.1); the body's value is not seen. |
| COV-CMB.7 | Struct covergroup x nested `rand` structs x several fields of one type | 15.6 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_struct_fields_sample_their_covergroups` | One instance per field path; a non-`rand` field not sampled. |
| COV-CMB.8 | Coverpoint `iff` x cross | 15.3.1 e, 15.4 | yes | n/a | `packages/zuspec-be-bc/tests/unit/cov/test_covergroup.py::test_iff_off_skips_the_point_and_its_crosses` |  |
| COV-CMB.9 | Cross select bin x range coverpoint bins | 15.4.3 | no | n/a | -- | Selects on sampled values, not bins (COV-X.5): differs from Example 210. |
| COV-CMB.10 | Illegal bin x simulation | 15.3.6 | yes | n/a | `cov.illegal_bin_hit.001` | |
| COV-CMB.11 | Simulation samples x standalone samples merged in one `.cdb` | 15.7 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_sim_and_standalone_runs_merge_in_one_cdb`; `cov.cross.001` | |
| COV-CMB.12 | Flow object covergroup x pool (per pool collection) | 15.7.1 | no | n/a | -- | See COV-SMP.2. |
| COV-CMB.13 | Covergroup type instance x instance `with` options x type-level options | 15.2, 15.5 | yes | n/a | `tests/unit/test_pssunit_cov_ucis.py::test_options_grade_the_report`; `cov.options.001` |  |
| COV-CMB.14 | `cover` x monitor covergroup x per-instance monitor path | 16.5 | refused | n/a | `tests/unit/integration/test_type_body_registry.py::test_body_element[CoverStmtInline]` |  |

### Gaps

- **Behavioral coverage (clause 16) is not implemented.** Monitors and `cover`
  in a component are refused at their line (one registry test); a monitor in
  a package parses and is silently ignored. Plan item F11, not started.
- **Covergroups in flow and resource objects are never sampled**, with no
  diagnostic (COV-SMP.2/3, COV-COL.3, COV-CMB.12). Example 212 reports nothing.
- **`per_instance` is accepted and ignored**: no named-handle-path collection
  (COV-COL.2, COV-CMB.3/4). `option.name` and `option.detect_overlap` are
  likewise accepted with no effect (COV-OPT.6/8).
- **Silently wrong binning**: an open-high range `[v..]` is the single value
  `v` (COV-BIN.4, though docs/coverage.rst claims open ranges); a coverpoint
  data type is ignored (COV-CP.6); sized array bins drop duplicate values
  (COV-BIN.6); cross `with` bins select on sampled values, not on bins, and
  auto cross bins they overlap are kept (COV-X.5).
- **Crash**: a cross naming a variable that is not a coverpoint (Example 198,
  209) is an internal `KeyError` at binning (COV-X.3).
- **Unchecked rules**: an expression coverpoint without a label (COV-CP.5), an
  option set twice (COV-OPT.10), value resolution warnings (COV-BIN.18).
- **Sample point**: an action's covergroups are sampled before its body and
  activity, not at completion (COV-SMP.1, COV-CMB.6); a non-`rand` struct
  field's covergroup is not sampled (COV-SMP.5).
- **Untested but working in a probe**: unlabeled and expression coverpoints,
  3-way crosses, cross `iff`, illegal cross bins, `auto_bin_max`, `weight`
  grading, `comment`, `compile if` in a covergroup, `replicate`.
- **Refused but untested**: a covergroup type declared in an action or a
  struct ("not supported yet", located).
- Not used as evidence: `tests/unit/integration/test_covergroup_sampling.py`
  and `test_covergroup_e2e.py` run the legacy be-py runtime, not bc;
  `test_sample_points.py` is about activity cut points, not covergroups. The
  construct-test-audit inventory has no coverage IDs, so the COV-/BCOV- IDs
  here are new.
