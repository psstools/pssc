# H. Core library: 21.1-21.9, Annex C.1 / C.2 / C.4

Area file for `docs/pss-features.md` (see `PLAN.md` for columns, status words
and evidence rules). Clause numbers are PSS 3.1 final. The corpus and some
test docstrings still use the draft's numbering (executors 24.6, std_pkg 24.1,
channels 21.17); this file uses 3.1 numbers throughout.

Two things to know when reading the matrix rows here:

- Matrix `pyvm` runs only what op-model-c's gate passes (`trace_harness.PYVM_GATE = "c"`).
  When a case is `refused` on `c`, pyvm is "refused" too, and that tells you
  nothing about bc. So a matrix case is cited for bc only when C does not
  refuse it. For the rest, bc is cited from `tests/unit/integration`, the
  corpus, or be-bc's own tests.
- "probe" in Notes means a one-off run in the scratchpad
  (`bc_session.lower`/`run`, or `pssc compile`). A probe is never evidence for
  `yes`/`refused`. It only explains a `no` or `untested`.

Out of scope here: `endianness_e`, `packed_s`, `sizeof_s` (C.1) and memory
delegation to executors (21.13.9.5) are in `i-memory-registers.md`.

## 21.1.1 String formatting: format specifiers

PSS 3.1 defines `d u x X o b B f e E g G n s p` and `%%`. It has no `%c` and no
`%t`, so neither gets a row. These rows apply to `message`, `print`, `format`,
`error`, `fatal` and `file_write` alike. On op-model, C and C++ format through
a seam that `test_c_message_format.py` holds to op-model-py's `_pss_fmt`.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-MSG.4a | `%d` signed decimal, no padding | 21.1.1 | yes | yes | `L0.dec.int32.001`, `L0.dec.int64.001`, `L0.nopad.001` (bc, op-model-py, op-model-sv PASS); `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` |  |
| LIB-MSG.4b | `%u` unsigned decimal | 21.1.1 | yes | yes | `L0.udec.001`; `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` |  |
| LIB-MSG.4c | `%x` lowercase hex | 21.1.1 | yes | yes | `L0.hex.001`; `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` | `%x` of `int -1` prints `ffffffff`, i.e. unsigned at the argument's width |
| LIB-MSG.4d | `%X` uppercase hex | 21.1.1 | yes | C, C++, Py: yes; SV: untested | `tests/progseq/matrix/test_m_library.py::message: flags, width and precision` (c, cpp, py, pyvm); `packages/zuspec-be-bc/tests/unit/interp/test_fmt.py::test_formats` | SV refuses the whole flags case over `%5d`, and no other test has `%X` on SV |
| LIB-MSG.4e | `%o` octal | 21.1.1 | yes | yes | `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` | The corpus uses only `%d %u %x %n %s %%` |
| LIB-MSG.4f | `%b` binary | 21.1.1 | yes | yes | `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` |  |
| LIB-MSG.4g | `%B`, and `#` giving `0b`/`0B` | 21.1.1 | yes | C, C++, Py: yes; SV: untested | `tests/progseq/matrix/test_m_library.py::message: flags, width and precision`; `packages/zuspec-be-bc/tests/unit/interp/test_fmt.py::test_formats` (`%#B`) |  |
| LIB-MSG.4h | `%f %e %E %g %G` floating point | 21.1.1 | yes | yes | `tests/progseq/matrix/test_m_float.py::floats in a message` (all four op-model targets and pyvm) | The corpus float test prints with `%d` only |
| LIB-MSG.8a | `%n` of an enum item | 21.1.1 | yes | yes | `L0.enum.n.001` (all four lanes PASS); `tests/progseq/matrix/test_m_library.py::message: %n of an enum and a bool, %d at the PSS width` |  |
| LIB-MSG.8b | `%n` of a bool (`true`/`false`) | 21.1.1 | yes | yes | `L0.bool.n.001`; same matrix case |  |
| LIB-MSG.8c | `%n` of an escaped-identifier enum item drops the `\` | 21.1.1 d | untested | untested | — | Probe: bc prints `FOO` for `\FOO` |
| LIB-MSG.4i | `%s` string | 21.1.1 | yes | C, C++: refused; Py, SV: yes | `L0.str.s.001` (bc, op-model-py, op-model-sv PASS); `tests/progseq/matrix/test_m_strings.py::a string local, field and parameter` (c/cpp refusal) | C and C++ have no strings (ruling R3) |
| LIB-MSG.4j | `%p` chandle as `0x…` | 21.1.1 | yes | yes | `tests/progseq/matrix/test_m_library.py::message: %p of a chandle` (all six targets) | Prints the chandle in hexadecimal with a leading `0x`. bc `interp/fmt.py` and the C engine `zbc_fmt.c` (msgarg kind chandle); op-model: `expr_types` gives a chandle the `chandle` kind, `check_args` takes it for `%p`; Py `_pss_fmt` pads it, C/C++ print `0x` + the seam's `%x` (a padded `%p` refused, located), SV `0x%0h` |
| LIB-MSG.4k | `%%` literal percent | 21.1.1 | yes | yes | `L0.percent.001`; `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` |  |
| LIB-MSG.5a | Integer flags `- + space # 0`, width, `.precision` (`%.0d` of 0 prints nothing) | 21.1.1 | yes | C, C++, Py: yes; SV: refused | `tests/progseq/matrix/test_m_library.py::message: flags, width and precision` (SV: located refusal "'%5d' has no SystemVerilog rendering yet"); `packages/zuspec-be-bc/tests/unit/interp/test_fmt.py::test_formats` |  |
| LIB-MSG.5b | Float width, precision, `-`, `0` | 21.1.1 | yes | yes | `tests/progseq/matrix/test_m_float.py::floats in a message` (`[%8.3f] [%-8.1f] [%07.2f] [%.10f]`) |  |
| LIB-MSG.5c | Float `+` and space flags | 21.1.1 | yes | C, C++, Py: yes; SV: refused | `tests/progseq/matrix/test_m_float.py::a float message with the + flag` |  |
| LIB-MSG.5d | Float `#` (always print the decimal point) | 21.1.1 | untested | untested | — | Probe: bc prints `%#.0f` of 3.0 as `3.` |
| LIB-MSG.5e | Precision truncates `%s`/`%n` | 21.1.1 | yes | untested | `packages/zuspec-be-bc/tests/unit/interp/test_fmt.py::test_formats` (`%.2n` gives `GR`) | Probe: bc gives `ab` for `%.2s` |
| LIB-MSG.6a | Error: a `%` that starts no valid specifier | 21.1.1 a | partial | refused | `tests/progseq/matrix/test_m_library.py::message: a % that starts no specifier`; `packages/zuspec-be-bc/tests/unit/interp/test_fmt.py::test_invalid_specifier_is_an_error` | bc: the formatter is tested. Probe: bc lowering raises a located `PssSemanticError`, but no pssc test pins it |
| LIB-MSG.6b | Error: specifier count differs from argument count | 21.1.1 b | partial | refused | `tests/progseq/matrix/test_m_library.py::message: fewer arguments than specifiers`; `packages/zuspec-be-bc/tests/unit/interp/test_fmt.py::test_type_or_count_mismatch_is_an_error` | Same as 6a: bc refuses at lowering, located, per the probe |
| LIB-MSG.6c | Error: specifier does not match the type (`%n` of an int; unsigned formats of a float) | 21.1.1 c | partial | C, C++, Py: refused; SV: no | `tests/progseq/matrix/test_m_library.py::message: %n of an int` (SV strict xfail E37: unlocated `ValueError`); `packages/zuspec-be-bc/tests/unit/interp/test_fmt.py::test_type_or_count_mismatch_is_an_error` | bc finds this only at run time (`VMError`), not at compile time. Probe: `%u` of a float is a run-time error on bc. Op-model has no test for `%u` of a float |
| LIB-MSG.7 | Implicit conversion: `%d` of an unsigned value prints the value (signed, wide enough to hold it) | 21.1.1 c | yes | yes | `tests/unit/test_fmt_d_unsigned.py::test_python_vm`, `::test_op_model_py_formatter`; `tests/progseq/test_c_message_format.py::test_c_fields_format_as_op_model_py_formats_them`; `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` | No test has `%f` of an int or `%d` of a float |
| LIB-MSG.9 | Varargs are self-determined (each argument is evaluated at its own width) | 21.1.1, 8.7 | yes | yes | `proc.rt.width.propagate.001` (all four lanes PASS); `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` |  |

## 21.1.2 Solve-time formatting and output: `print`, `format`

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-MSG.1 | `print(fmt, ...)` (solve platform) | 21.1.2 | yes | yes | `tests/unit/integration/test_bc_fileio.py::test_print_formats_at_any_verbosity` (Python VM and C engine); `tests/progseq/matrix/test_m_library.py::print in a constructor` (all four op-model targets) | The matrix pyvm run of the same case is a strict xfail: "bc does not know `print` (solve function) in a constructor". Probe: `print` in `init_down` and in a solve function called from `post_solve` works on bc |
| LIB-MSG.2 | `format(fmt, ...)` returning a string | 21.1.2 | yes | C, C++: refused; Py, SV: yes | `tests/progseq/matrix/test_m_library.py::format in a constructor`; `tests/unit/integration/test_bc_fileio.py::test_format_returns_the_text_print_would_give` | bc lowers `format`/`std_pkg::format` as a `print()` message entry whose builtin (`BUILTIN_FORMAT`) returns the text as a new heap string; the C engine refuses an image calling it up front, naming the heap, as for `file_read` (`test_the_c_engine_refuses_format_as_the_heap`). C and C++ have no strings (R3) |

## 21.1.3 Message logging (3.1 NEW on both platforms)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-MSG.3a | `message(vrb, fmt, ...)` in target code (exec body, target function) | 21.1.3 | yes | yes | `L0.act.single.001`, `L0.multi.001` (all four lanes PASS); `tests/progseq/matrix/test_m_library.py::message: %n of an enum and a bool, %d at the PSS width` |  |
| LIB-MSG.3b | **NEW** `message` on the solve platform (`pre_solve`, `init_down`/`init_up`, solve functions) | 21.1.3 | yes | C, Py, SV: yes; C++: refused | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip98_executor_is_null_until_assigned` (message from `pre_solve`); `tests/progseq/matrix/test_m_components.py::super; in init blocks` (C++: located refusal "`exec init_down` is not lowered") |  |
| LIB-MSG.3c | Messages are filtered by the run's verbosity (`NONE` always shown; above the run level dropped) | 21.1.3 | yes | no | `tests/pssunit/test_bc_path.py::test_verbosity_suppression_happens_in_the_runtime`; `tests/unit/integration/test_bc_fileio.py::test_print_formats_at_any_verbosity` | bc: the threshold defaults to MEDIUM and is set by `RunOpts.verbosity`, `zuspec-bc run --verbosity` or `+pssvm.verbosity`. Only the default threshold is tested. Op-model: all four targets drop the level and print every message (comments in `py/lower_progseq.py`, `c/lower_progseq.py`, `cpp/lower_progseq.py`, `sv/lower_progseq.py`) |
| LIB-MSG.3d | `message` from called and recursive functions, in call order | 21.1.3, 20.2 | yes | yes | `L0.func.message.001`, `L0.func.recursive.001` (all four lanes PASS) |  |

## 21.2 File operations

All of these are solve functions, and the op-model profile refuses them by
design: a generated device model has no file system.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-FILE.1 | `file_open(name, TRUNCATE\|APPEND\|READ)`, `file_close`, `nullfilehandle` on failure | 21.2 | yes | refused | `tests/unit/integration/test_bc_fileio.py::test_file_open_write_close_exists` (Python VM and C engine); `tests/progseq/matrix/test_m_refusals.py::file functions` | `tests/unit/integration/test_bc_strings_rt.py::test_a_file_named_by_a_built_string_opens` covers a file name built at run time |
| LIB-FILE.2 | `file_exists` | 21.2 | yes | refused | `tests/unit/integration/test_bc_fileio.py::test_file_open_write_close_exists`; `tests/progseq/matrix/test_m_refusals.py::the other file functions` |  |
| LIB-FILE.3 | `file_write` (formatted, no newline added); writing to a closed handle is an error | 21.2 | yes | refused | `tests/unit/integration/test_bc_fileio.py::test_file_open_write_close_exists`, `::test_a_write_to_a_closed_file_stops_the_run`; `tests/progseq/matrix/test_m_refusals.py::the other file functions` |  |
| LIB-FILE.4 | `file_read(h, size=-1)`: reads in sequence, a negative size reads to the end; errors on a handle not opened for READ | 21.2 | yes | refused | `tests/unit/integration/test_bc_fileio.py::test_file_read_reads_size_chars_then_the_rest`, `::test_file_read_errors_stop_the_run`; `tests/progseq/matrix/test_m_refusals.py::the other file functions` | Python VM only. |
| LIB-FILE.5 | `file_write_lines` / `file_read_lines` (APPEND starts a new line if needed; the option must be TRUNCATE or APPEND; the argument must be `list<string>`) | 21.2 | yes | refused | `tests/unit/integration/test_bc_fileio.py::test_file_read_and_write_lines`, `::test_file_read_errors_stop_the_run`, `::test_file_write_lines_wants_a_list_of_strings`; `tests/progseq/matrix/test_m_refusals.py::the other file functions` |  |
| LIB-FILE.6 | File functions are solve-only: calling one from target code is an error | 21.2, 20.2.1.3 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a file function called from target code` | Front end (pssparser `TaskCheckProcedural`), so the same check applies on every column |

## 21.3 Error reporting

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-ERR.1 | `error(fmt, ...)` logs the text | 21.3 | yes | yes | `tests/unit/integration/test_bc_fileio.py::test_error_and_fatal_stop_the_run_with_their_text`; `tests/unit/test_fmt_d_unsigned.py::test_python_vm_error_text`, `::test_c_engine_error_text`; `tests/progseq/matrix/test_m_library.py::error()` | The LRM lets `error` stop the run or not. bc stops it |
| LIB-ERR.2 | `fatal(status, fmt, ...)` stops at the nearest point, including inside nested loops of a called function | 21.3 | yes | yes | `tests/unit/integration/test_bc_fileio.py::test_error_and_fatal_stop_the_run_with_their_text`; `tests/progseq/matrix/test_m_library.py::fatal() stops the run`, `::fatal() in nested loops of a called function` (also passes on pyvm) | bc puts the status in the error text (`fatal (status 3): …`). No test checks the process exit status on any column |
| LIB-ERR.3 | In target code, `error`/`fatal` format and string arguments must be known at solve time | 21.3 | no | C, C++: refused; Py, SV: refused | `tests/progseq/matrix/test_m_strings.py::error() and fatal() of run-time strings in target code`, `::error() of constant strings in target code` | Probe: bc does not check this and formats a run-time string anyway. C and C++ refuse every string (R3) |

## 21.4 Randomization functions

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-RAND.1 | `urandom()` returns a `bit[32]` | 21.4.1 | yes | C, C++, Py: refused; SV: yes | `tests/unit/integration/test_bc_fileio.py::test_urandom_same_seeded_numbers_on_both_engines` (in body and in `post_solve`); `tests/progseq/matrix/test_m_refusals.py::urandom` | SV's test checks only that the upper word of the value widened to 64 bits is 0. C, C++ and Py have no PRNG policy (ruling R7 open) |
| LIB-RAND.2 | `urandom_range(min, max)` | 21.4.2 | yes | C, C++, Py: refused; SV: yes | `tests/unit/integration/test_bc_fileio.py::test_urandom_same_seeded_numbers_on_both_engines`; `tests/progseq/matrix/test_m_refusals.py::urandom_range` | bc: inclusive bounds, reversed bounds (`9, 7` gives 7..9), full 32-bit range. SV is tested only on a one-value range |
| LIB-RAND.4 | Same seed, same numbers | 21.4, 13.4.6.2 | yes | C, C++, Py: refused; SV: untested | `tests/unit/integration/test_bc_fileio.py::test_urandom_same_seeded_numbers_on_both_engines` (Python VM equals C engine, and a repeat equals the first run) | `coverage.yaml`: LIB-RAND.4 is open (R7) on the op-model targets |

## 21.5 Floating-point library

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-FP.1a | `sqrt`, `pow`, `round` (halves away from zero), `atan2` | 21.5.2 | yes | yes | `tests/progseq/matrix/test_m_float.py::floating-point library functions` (all four op-model targets and pyvm); `types.float.ops.001` (bc, op-model-py, op-model-sv PASS) | |
| LIB-FP.1b | The other 18 functions: `log log10 exp floor ceil sin cos tan asin acos atan hypot sinh cosh tanh asinh acosh atanh` | 21.5.2 | untested | untested | — | Probe: on bc, all 18 run and give C's values |
| LIB-FP.2 | Float functions are not allowed in constraints | 21.5.2 | refused | n/a | `tests/unit/test_located_features.py::test_refusal_is_located[LIB-FP.2]` | bc refuses it at the constraint's line ("unsupported constraint expression ExprCall"); not yet named as the rule. The front end does not check this. Op-model solves no constraints (`coverage.yaml`: n-a) |
| LIB-FP.3 | `float_mantissa`, `float_exponent`, `float_sign`, `to_float` | 21.5.3 | yes | yes | `tests/progseq/matrix/test_m_float.py::floating-point library functions` | No test runs the Example 326 bfloat16 round trip |
| LIB-FP.4 | Storage types `float_base_s<Wm,We,E>`, `float32_s`, `float64_s` | 21.5.1 | yes | yes | `tests/progseq/matrix/test_m_registers.py::a floating-point storage type as a register value` (all four op-model targets and pyvm) | Only `float32_s` is exercised. No test uses a user specialization (`float_base_s<7,8>`) |

## 21.6 Standard annotations

Front-end features. pssc carries declaration-level annotations into the IR
(7.13). It does not carry a statement's annotation, and no target turns
`@code_doc` into a comment. 21.6.1 makes that use tool-specific.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-ANN.1 | `@code_doc {.text=…}` on statements and other executable elements | 21.6.1 | yes | yes | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_code_doc_on_procedural_stmt`, `::test_std_pkg_annotation_field_is_checked`; `packages/pssparser/tests/python/parsing/test_annotations_lrm.py::test_code_doc_is_declared_in_std_pkg` | Accepted and checked against std_pkg's declaration, then dropped. No generated code carries the text (the Example 328 use is not implemented) |
| LIB-ANN.2 | `@doc {.text=…}` on elements | 21.6.2 | yes | yes | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_std_pkg_annotation_field_is_checked`; `tests/unit/test_annotations.py::test_component_annotation_has_every_field` (IR carriage, shown with a user annotation type) | Reaches the IR and `--emit-manifest` for components, functions and enums. `tests/unit/test_doc_annotations.py` covers pssunit's attributes, not this one |

## 21.7 Executors

Executor claims, groups and traits pick an executor for an ACTION, as part of
the solve. That is outside the op-model profile, so those rows are `n/a` there.
On op-model, only op-model-py delegates to executors
(`supports_executor_delegation`). C, C++ and SV refuse `set_executor`.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-EXEC.5 | Executor component `executor_c<TRAIT>` (subtypes, `trait` field set in init) | 21.7.1.1 | yes | Py: yes; C, C++, SV: refused | `tests/unit/integration/test_bc_exec_ids.py::test_type_arguments_give_the_trait_its_fields`; `exec.claim.trait.001` (bc PASS); `tests/progseq/test_op_model_py_executors.py::test_a_primitive_is_delegated_to_the_assigned_executor`; `tests/progseq/matrix/test_m_library.py::executor() with set_executor` (c/cpp/sv refusal) | Op-model C, C++ and SV refuse once the executor is assigned |
| LIB-EXEC.6 | Error: action types, pools or binds declared in an executor, executor group or execution unit | 21.7.1.1, 21.7.1.2, 21.8 | no | n/a | — | Probe: bc accepts and lowers an action declared in an `executor_c` subtype |
| LIB-EXEC.4 | `get_context()` | 21.7.1.1.1 | no | refused | `tests/progseq/matrix/test_m_refusals.py::get_context()` | Op-model's refusal message wrongly says the function is "not declared by PSS" (M2). Probe: bc gives a located `LoweringError`, and no test pins it. AGENTS.md lists it as "to come" |
| LIB-EXEC.7 | `executor_group_c<TRAIT>` and `add_executor` in init blocks, including in `foreach`, from anywhere in the tree | 21.7.1.2 | yes | n/a | `tests/unit/integration/test_bc_exec_ids.py::test_add_executor_fills_groups_with_their_trait` (LRM Ex 291/292 groups); `exec.group.hybrid.001` (bc PASS) | bc goes further than the LRM: it refuses `add_executor` under a condition (`tests/unit/integration/test_bc_exec_ids.py::test_add_executor_under_a_condition_is_refused`) |
| LIB-EXEC.8 | Errors: an executor added twice to a group; an executor whose trait type differs from the group's | 21.7.1.2.1 b | refused | n/a | `tests/unit/integration/test_bc_exec_ids.py::test_add_executor_twice_to_a_group_is_an_error`, `::test_add_executor_of_another_trait_type_is_an_error` | `PssSemanticError` carries the call's location (probe) |
| LIB-EXEC.9 | `executor_claim_s<TRAIT>` matched to the nearest group with the same trait type | 21.7.2.1, 21.7.2.2 | yes | n/a | `tests/unit/integration/test_bc_exec_ids.py::test_the_nearest_group_wins`; `exec.claim.group.001` (bc PASS) |  |
| LIB-EXEC.10 | Errors: a claim no group matches; two claims in one action | 21.7.2.1, 21.7.2.2 | refused | n/a | `neg.exec.claim.no_group.001`, `neg.exec.claim.two.001` (bc PASS: located); `tests/unit/integration/test_bc_exec_ids.py::test_a_claim_with_no_matching_group_is_an_error`, `::test_two_claims_in_an_action_are_an_error` |  |
| LIB-EXEC.10b | Error: two groups in one context match a claim | 21.7.2.2 | untested | n/a | — | Probe: bc gives a located error ("matches groups 'g1', 'g2'"), but no test pins it |
| LIB-EXEC.11 | Claim trait semantics: trait constraints pick the executor, and the claim's trait values are the executor's | 21.7.2.3 | yes | n/a | `tests/unit/integration/test_bc_exec_ids.py::test_a_claim_takes_the_executor_its_trait_constraint_picks`, `::test_an_unconstrained_claim_takes_a_member_and_its_trait`; `exec.claim.trait.001` (bc PASS) |  |
| LIB-EXEC.12 | Executor resources: a resource derived from `executor_claim_s`, locked or shared, assigns the claimer's executor | 21.7.2.4 | yes | n/a | `tests/unit/test_bc_exec_resources.py::test_the_claimed_trait_matches_the_instance`, `::test_an_image_runs_executor_claims_as_lowered`; `exec.claim.resource.001` (bc PASS) |  |
| LIB-EXEC.1 | `executor()`: null in `pre_solve`, and in a body the executor that is in force | 21.7.2.5 | yes | Py: yes; C, C++, SV: partial | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip98_executor_is_null_until_assigned`; `tests/unit/integration/test_bc_exec_ids.py::test_executor_is_the_default_without_an_executor_and_set_with_one`, `::test_executor_is_the_claimed_one`; `tests/progseq/matrix/test_m_library.py::executor() with no executor` (all four), `::executor() with set_executor` (Py runs it; C, C++, SV refuse) | bc follows an owner ruling (2026-11-26): every model has an executor, so outside `pre_solve`/`post_solve` `executor()` is never null. Without `set_executor` it is the inferred default. Op-model C, C++ and SV give null when there is no executor and refuse `set_executor` |
| LIB-EXEC.2 | Delegating through the executor (Example 333 idiom; a call through an executor handle) | 21.7.2.5 | yes | Py: untested; C, C++, SV: refused | `tests/unit/integration/test_bc_pss_top.py::test_a_call_through_an_executor_handle_runs_in_that_executor`; `tests/progseq/matrix/test_m_library.py::executor() with set_executor` (c/cpp/sv refusal) | For op-model-py, only memory primitive overrides are tested (area I). An `executor().f()` user function is not |
| LIB-EXEC.3 | `set_executor(x)` in init blocks: the last call wins, and children inherit it | 21.7.2.6 | yes | Py: yes; C, C++, SV: refused | `tests/unit/integration/test_bc_exec_ids.py::test_each_sub_components_requests_carry_its_executor`; `L0P.tap.rw32.001` (bc, op-model-py PASS); `tests/unit/test_sim_tb.py::test_sim_routes_accesses_by_executor_pyvm`; `tests/progseq/test_op_model_py_executors.py::test_a_sub_component_inherits_its_parents_executor`, `::test_a_later_set_executor_overrides_an_earlier_one`, `::test_an_assignment_in_init_up_reaches_the_children`; `tests/progseq/matrix/test_m_library.py::executor() with set_executor` | On bc, inheritance from the parent and "last call wins" are not tested. |
| LIB-EXEC.13 | `set_executor` errors: outside an init block; an argument that is not an executor; an executor assigned to an executor | 21.7.2.6 | no | Py: refused; C, C++, SV: refused | `tests/progseq/test_op_model_py_executors.py::test_set_executor_outside_an_init_block_is_refused`, `::test_set_executor_of_a_non_executor_is_refused`, `::test_assigning_an_executor_to_an_executor_is_refused`; `tests/progseq/matrix/test_m_library.py::executor() with set_executor` | Probe: bc accepts an executor component that calls `set_executor` and runs it |
| LIB-EXEC.14 | No executor assigned: the tool picks the execution context | 21.7.1, 21.7.2 | yes | Py: yes; C, C++, SV: untested | `tests/unit/integration/test_bc_exec_ids.py::test_without_set_executor_requests_carry_the_default_executor`; `tests/progseq/test_op_model_py_executors.py::test_with_no_executor_assigned_a_primitive_reaches_the_platform` | bc infers a default executor (path `""`). Because one always exists, the 21.7.2.6 error "no executor for a component with target execs" never arises on bc |
| LIB-EXEC.15 | Flow/resource objects default to the executor of the pool's component; a struct uses its container's | 21.7.2 | untested | n/a | — | Not probed |
| LIB-EXEC.16 | Concurrent actions on one executor run cooperatively | 21.7.2 | yes | n/a | `tests/unit/integration/test_bc_channels.py::test_a_blocking_get_waits_for_the_producer` (two parallel bodies on the inferred executor); `tests/unit/test_sim_tb.py::test_sim_executor_multitasks_imports_unordered_pyvm` | Op-model runs one operation at a time (`coverage.yaml` LIB-CHAN.7 n-a) |

## 21.8 Target execution units (3.1 NEW)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-TEU.1 | **NEW** `target_execution_unit_c` with `set_filename`/`get_filename`, `set_target_language`/`get_target_language` (`target_language_e`) | 21.8 | no | no | — | Parses and links. Probe: bc lowering fails (located `LoweringError`). Op-model C, Py and SV give a located refusal that wrongly says "no function named 'set_filename' is declared by PSS". C++ refuses the `init_down`. No test pins any of these |
| LIB-TEU.2 | **NEW** `set_target_execution_unit`/`get_target_execution_unit` on an executor, grouping its realizations into one file per unit | 21.8 | no | no | — | Probe: bc fails with "call to 'set_target_execution_unit': not a known function or import", and op-model-py refuses it in the same way. No target groups output per execution unit |
| LIB-TEU.3 | Error: an executor without an execution unit when units are declared | 21.8 | no | no | — | Never reached, since LIB-TEU.1-2 are not lowered |

## 21.9 Synchronization and communication: channels (3.1 NEW)

3.1's 21.9 defines only `channel_c`. Nothing in the LRM is called
`wait_time` or an event. bc's `WAIT TIME` tick
(`test_bc_time_exp.py::test_time_exp_round_trips_through_the_image`,
`test_sim_tb.py::test_sim_wait_time_is_the_images_unit_pyvm`) and its host
EVENT rows are host-ABI mechanisms with no PSS source form, so they get no
rows. The one exception is LIB-CHAN.9, which bc builds from channels.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-CHAN.1a | **NEW** `channel_c<T>` of depth 1 (the default) | 21.9.1 | yes | yes | `tests/progseq/test_op_model_channel.py::test_depth_defaults_to_one`; `tests/progseq/matrix/test_m_channels.py::a channel's try_put and try_get` (all four op-model targets and pyvm); `sync.channel.try.001` (all four lanes PASS) |  |
| LIB-CHAN.1b | `channel_c<T, DEPTH>` with DEPTH > 1: FIFO order up to DEPTH items | 21.9.1 | yes | SV: yes; C: refused; C++, Py: no | `tests/unit/integration/test_bc_channels.py::test_fifo_order_and_capacity`, `::test_the_ring_wraps`; `sync.channel.depth.001` (bc, op-model-sv PASS); `tests/progseq/matrix/test_m_channels.py::a channel of depth 3` (C++ and Py strict xfail E19: unlocated `ValueError`); `tests/progseq/test_op_model_channel.py::test_c_refuses_a_deeper_channel_by_depth` |  |
| LIB-CHAN.1c | Error: DEPTH not positive | 21.9.1 b | refused | refused | `tests/progseq/test_op_model_channel.py::test_zero_depth_is_rejected` | pssparser PSS140 (front end) |
| LIB-CHAN.1d | Allowed element types: numeric, bool, enum with a base type, packed struct | 21.9.1 a | partial | C++, Py, SV: yes; C: no | `tests/unit/integration/test_bc_channels.py::test_an_element_takes_the_element_type` (integers); `sync.channel.depth.001`; `tests/progseq/matrix/test_m_channels.py::channels of a struct, an enum and a bool` (pyvm, native, C++, Py, SV; C strict xfail E40: unlocated `ValueError`) | bc: integers, enum, bool and packed-struct elements run |
| LIB-CHAN.1e | Error: a disallowed element type (`string`) | 21.9.1 a | refused | refused | `tests/progseq/matrix/test_m_neg.py::a channel of strings` | pssparser PSS140 |
| LIB-CHAN.2 | `get()` blocks until an item arrives and returns the oldest | 21.9.1.1 | yes | SV: yes; Py: partial; C, C++: refused | `tests/unit/integration/test_bc_channels.py::test_a_blocking_get_waits_for_the_producer`; `sync.channel.depth.001` (bc, op-model-sv PASS); `tests/progseq/matrix/test_m_channels.py::a channel's put and get`; `tests/progseq/test_op_model_py.py::test_a_blocking_channel_receive_really_suspends`, `::test_a_blocking_channel_call_is_refused_in_sync_and_rendered_in_async`; `tests/progseq/test_op_model_channel.py::test_c_refuses_a_blocking_channel_op_by_name`, `::test_cpp_refuses_a_blocking_channel_op_by_name` | Py: works with `--py-await async`; the default sync form refuses it. bc goes further: a `get` nothing can satisfy is a deadlock error (`tests/unit/integration/test_bc_channels.py::test_a_get_nothing_will_satisfy_is_a_deadlock`) |
| LIB-CHAN.3 | `put()` blocks until there is space | 21.9.1.2 | yes | SV: yes; Py: partial; C, C++: refused | `tests/unit/integration/test_bc_channels.py::test_the_ring_wraps`, `::test_a_put_to_a_full_channel_nobody_reads_is_a_deadlock`; `sync.channel.depth.001`; `tests/progseq/matrix/test_m_channels.py::a channel's put and get` | As LIB-CHAN.2 |
| LIB-CHAN.4 | `try_get(output T)`: false when empty, otherwise true with the oldest item | 21.9.1.3 | yes | yes | `tests/unit/integration/test_bc_channels.py::test_fifo_order_and_capacity`; `sync.channel.try.001` (all four lanes PASS); `tests/progseq/matrix/test_m_channels.py::a channel's try_put and try_get` |  |
| LIB-CHAN.4b | `try_get` into a struct field or array element | 21.9.1.3 | untested | C++, SV: yes; C, Py: no | `tests/progseq/matrix/test_m_channels.py::try_get into a struct field and an array element` (C, Py strict xfail E17: unlocated `ValueError`) | Probe: works on bc. bc refuses an argument that cannot be assigned (`tests/unit/integration/test_bc_channels.py::test_try_gets_argument_must_be_assignable`) |
| LIB-CHAN.5 | `try_put(T)`: false when full | 21.9.1.4 | yes | yes | `tests/unit/integration/test_bc_channels.py::test_fifo_order_and_capacity`; `sync.channel.try.001`; `tests/progseq/matrix/test_m_channels.py::a channel's try_put and try_get` |  |
| LIB-CHAN.6 | Channel functions are target-only: calls from a constructor or `init_down` are errors | 21.9.1 | refused | refused | `tests/progseq/matrix/test_m_channels.py::try_put in a constructor`, `::try_put in init_down` | Front-end check (LRM 20.2.1.3) |
| LIB-CHAN.8a | One channel per component instance, reached through component functions | 21.9.1 | yes | yes | `tests/unit/integration/test_bc_channels.py::test_a_channel_per_instance`; `sync.channel.guard.001` (all four lanes PASS) |  |
| LIB-CHAN.8b | An array of channels indexed at run time | 21.9.1 | yes | yes | `tests/progseq/matrix/test_m_channels.py::an array of channels` (all six) |  |
| LIB-CHAN.9 | A channel shared across executors or languages (the host side puts and wakes a waiting `get`) | 21.9.1 d | yes | untested | `tests/unit/integration/test_bc_host_events.py::test_a_host_put_wakes_a_waiting_get_on_the_python_engine`, `::test_a_host_put_on_a_full_channel_or_no_channel_is_an_error`; `tests/unit/test_sim_tb.py::test_sim_bench_put_wakes_a_get_pyvm` | bc gives each channel an EVENT row that a host finds by path (`tests/unit/integration/test_bc_host_events.py::test_the_python_shim_finds_a_channel_by_path`) |

### Combinations

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LIB-X.1 | Executor resource × `lock`/`share` × `schedule`/`replicate`/`select` (Example 332) | 21.7.2.4, 15, 13 | yes | n/a | `tests/unit/test_bc_exec_resources.py::test_ex294_select_over_lock_and_share`; `exec.claim.resource.001` (bc PASS) |  |
| LIB-X.2 | `set_executor` × an executor overriding memory primitives × body accesses (executor tap) | 21.7.2.6, 21.13.9.5 | yes | Py: yes; C, C++, SV: refused | `L0P.tap.rw8.001`, `L0P.tap.rw16.001`, `L0P.tap.rw32.001`, `L0P.tap.rw64.001` (bc, op-model-py PASS; op-model-sv UNSUPPORTED); `tests/progseq/matrix/test_m_library.py::an executor's write64 in terms of write32` | Override details are in area I |
| LIB-X.3 | `executor()` in `pre_solve` versus in `body` (IP-98) | 21.7.2.5 | yes | n/a | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip98_executor_is_null_until_assigned` |  |
| LIB-X.4 | Blocking `get` in one parallel branch × a register poll loop with `yield` in the other (IP-49) | 21.9.1.1, 20.8 | yes | n/a | `tests/unit/integration/test_bc_interaction_patterns.py::test_ip49_a_poll_loop_yields_to_a_body_blocked_on_get` |  |
| LIB-X.5 | `try_get` in a loop into fields and elements × DEPTH > 1 (IP-54/55) | 21.9.1 | partial | SV: yes; C++: partial; C, Py: no | `tests/progseq/matrix/test_m_channels.py::a channel of depth 3`, `::try_get into a struct field and an array element` | bc: depth > 1 is tested (LIB-CHAN.1b); `try_get` into a field or element is only probed |
| LIB-X.6 | `fatal` in nested loops of a called function (IP-99) | 21.3 | yes | yes | `tests/progseq/matrix/test_m_library.py::fatal() in nested loops of a called function` (op-model and pyvm) |  |
| LIB-X.7 | Mixed widths and signedness across one message (IP-67) | 21.1.1 c, 8.7 | yes | yes | `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` (op-model and pyvm) |  |
| LIB-X.8 | `message` from atomic actions nested in compound actions | 21.1.3, 11.3 | yes | n/a | `L0.nested.001`, `L0.seq.bodies.001` (bc PASS) | Op-model refuses an entry that has an activity |
| LIB-X.9 | Float storage type as a register value | 21.5.1, 21.14 | yes | yes | `tests/progseq/matrix/test_m_registers.py::a floating-point storage type as a register value` |  |

### Gaps

- **`format()` (21.1.2) fails on bc** with an error no test pins: "call to unknown function 'format'". op-model-py and op-model-sv support it.
- **Target execution units (21.8, 3.1 NEW) are unimplemented everywhere.** No test pins the failures, and op-model's refusal wrongly says "not declared by PSS". The same wrong message comes with `get_context()` (21.7.1.1.1): bc does not support it, and op-model refuses it with the M2 message.
- **Message verbosity (21.1.3) is dropped on all four op-model targets**, so every message prints. bc filters, but only the default MEDIUM threshold is tested.
- **The `%p` format is unsupported on every column** (M1).
- **bc misses some errors:**
  - a run-time string in `error`/`fatal` in target code (LIB-ERR.3)
  - an executor assigned to an executor (LIB-EXEC.13)
  - action types in an executor component (LIB-EXEC.6)
  - float functions in a constraint, which give an unlocated lowering error (LIB-FP.2)

  bc finds format type mismatches only at run time (LIB-MSG.6c).
- **Missing channel forms on op-model:**
  - C and C++ have no blocking `get`/`put`; Py has them only with `--py-await async`.
  - DEPTH > 1 works on SV only.
  - `try_get` into a field or element fails on C and Py (E17).
  - C has no struct, enum or bool element (E40).
  - op-model-sv's integer specifier errors are unlocated (E37).
- **Untested, though a probe shows they work:**
  - `%n` of an escaped identifier
  - float `#`
  - 18 of the 22 float math functions
  - "two groups match a claim" (located error)
  - `try_get` into fields on bc
  - parent inheritance of `set_executor` on bc
  - flow/resource default executors (not probed)
- **Evidence not found:** a test of the fatal status as the process exit code; a test of a non-default run verbosity; any op-model-c or op-model-cpp corpus run. `tests/unit/test_doc_annotations.py` and `tests/unit/integration/test_stdlib_stubs.py` were checked and are not evidence for this area (pssunit attributes; addr_reg_pkg/sml_pkg stubs).
- **Side finding:** `pssc run` translates without `floats=True`, so it refuses any float that `pssc test` and the corpus adapter accept.
