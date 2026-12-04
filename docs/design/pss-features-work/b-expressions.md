# B. Expressions (LRM clause 8)

Area file for `docs/pss-features.md` (see `PLAN.md` in this directory for the
columns, status words and evidence rules). LRM text: `Portable_Test_Stimulus_Standard_v3.1.md`
lines 4169-5195 (clause 8, 3.1 final). 3.1 NEW in this clause: array-slice
syntax with `in` and `unique` (8.5.9), and the clarified numeric-evaluation
rules (8.7).

How to read the evidence here:

- **bc** procedural evidence is mostly the construct matrix's `pyvm` target
  (`tests/progseq/matrix/`; the model is lowered to bytecode and run on the
  Python VM) plus `tests/unit/integration/test_bc_*.py` and the corpus. A
  matrix case is cited as `tests/progseq/matrix/test_m_<area>.py::<case name>`;
  "all six" means it passes on c, cpp, py, sv, pyvm and native. The matrix
  runs pyvm behind op-model-c's gate, so where op-model-c refuses a model
  (strings, lists, values wider than 64 bits) the matrix says nothing about bc
  and other tests are cited.
- **bc constraint** rows (`EX-CON.*`) are separate: an expression in a
  constraint is lowered to the solver, not to bytecode, and support differs.
  `tests/unit/integration/test_pss_*_constraints_rt.py` run a different
  vehicle (`load_pss` + `zuspec.dataclasses.randomize`, see
  `tests/unit/integration/_bc_harness.py`) and are NOT cited as bc evidence.
- **op-model** rows for constraints are `n/a` (the profile has no solver).
- Probes mentioned in Notes were run with `pssc run` on scratch models on
  2026-12-01; a probe is never the evidence for `yes`.

## 8.1 Syntax, 8.4.1 Operator precedence and associativity

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-PREC.1 | Precedence levels of Table 11 (`() []` > cast/unary > `**` > `* / %` > `+ -` > shifts > relational/`in` > `== !=` > `&` > `^` > `\|` > `&&` > `\|\|` > `?:`) | 8.4.1 T11 | yes | yes | `tests/progseq/matrix/test_m_ints.py::precedence and associativity` (all six); corpus `proc.expr.cast.precedence.001` (bc, op-model-py, op-model-sv PASS) | |
| EX-PREC.2 | Left associativity, including `**` (`2 ** 3 ** 2` = 64) | 8.4.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::precedence and associativity`; `tests/progseq/matrix/test_m_ints.py::a power with a run-time operand` |  |
| EX-PREC.3 | Right associativity of `?:` and cast | 8.4.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::precedence and associativity` |  |
| EX-PREC.4 | Unary operators bind tighter than `**`; `1 << n + 1` is `1 << (n+1)` | 8.5.1, T11 | yes | yes | `tests/progseq/matrix/test_m_ints.py::precedence and associativity` |  |
| EX-ARITH.9 | Unary `+` (in Table 22, missing from the 8.1 `unary_operator` list) | 8.1, T22 | yes | yes | `tests/progseq/matrix/test_m_ints.py::unary plus` (all six); `tests/unit/test_unary_operators.py::test_unary_plus_is_not_a_negation` | Accepted as the identity (ruling R16) |
| EX-UNARY.1 | Unary operators reach the IR (`!x`, `-x`, `~x` are not dropped) | 8.1 | yes | yes | `tests/unit/test_unary_operators.py::test_unary_operator_survives_translation` | Front-end regression guard (pssparser D5) |

## 8.2 Constant expressions

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-CEXP.1 | Literals, `static const`s and template value parameters as constant expressions (widths, sizes) | 8.2 | yes | yes | `tests/progseq/matrix/test_m_ints.py::integer widths from constant expressions` (all six); `tests/progseq/matrix/test_m_ints.py::integer widths from template value parameters` (all six) |  |
| EX-SEL.5 | Bit/part select of a named constant (`C[7:4]`) | 8.2, 8.6 | yes | yes | `tests/progseq/matrix/test_m_ints.py::selects of a static constant` (all six); `tests/progseq/matrix/test_m_ints.py::selects of a package static constant` (all six) | bc: lowered to shift and mask, read-modify-write for a target (P3 3a) |
| EX-CEXP.2 | A call of a `pure` function with constant arguments as a constant expression (`bit[k::sq(2)]`) | 8.2, 20.2.6 | yes | yes | `tests/progseq/matrix/test_m_ints.py::an integer width from a pure function call`, `tests/unit/ir/test_ir_types.py::test_field_type`, `tests/unit/ir/test_ir_types.py::test_a_constant_from_a_pure_call` | Folded by ast2ir (`_eval_const_ir` with `_pure_call`) for a width, an array size, a `static const` and an enum value: the body runs over constants (locals, assignment, `if`, `while`, `return`, other pure calls). Package- and global-scope functions only; a component's pure function, a `foreach`/`repeat` body or a non-pure call does not fold (the width is refused, located). A call as an `array<T, N>` size argument fails earlier, in pssparser (PSS042) |
| EX-CEXP.3 | Constant-expression checks: constant `/ 0`, constant negative shift amount | 8.2, 8.5.1, 8.5.7 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a division by a constant zero`; `tests/progseq/matrix/test_m_neg.py::a shift by a constant negative amount`; `tests/progseq/test_op_model_py_int.py::test_a_constant_division_by_zero_is_a_build_error` | Front end, located |

## 8.3 Assignment operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-ASSIGN.1 | `=` on integers, bools, enums, structs, arrays | 8.3 T9 | yes | yes | corpus `proc.assign.basic.001` (bc, op-model-py/-sv PASS); `tests/progseq/matrix/test_m_ints.py::a narrow local wraps at its own width` (all six) |  |
| EX-ASSIGN.2 | `+=` `-=` | 8.3 T9 | yes | yes | corpus `proc.assign.compound.001`; `tests/progseq/matrix/test_m_ints.py::compound assignment wraps at the target's width` (all six) |  |
| EX-ASSIGN.3 | `&=` `\|=` | 8.3 T9 | yes | yes | corpus `proc.assign.compound.001` | The 8.7 grid (`tests/progseq/matrix/test_m_grid.py::grid &`) also checks them on op-model |
| EX-ASSIGN.4 | `<<=` `>>=` (signed `>>=` arithmetic) | 8.3 T9 | yes | yes | corpus `proc.assign.compound.001`; `tests/progseq/matrix/test_m_ints.py::a signed >>= shifts arithmetically` (all six) |  |
| EX-ASSIGN.5 | `*=` `/=` `%=` `^=` are not PSS | 8.1 assign_op | refused | refused | `tests/progseq/matrix/test_m_refusals.py::*= is not PSS` |  |
| EX-ASSIGN.6 | Compound assignment is `a = a op b` at the LHS width (`bit[8] a=0xFF; a += 1` is 0) | 8.3 | yes | yes | `tests/progseq/matrix/test_m_ints.py::compound assignment wraps at the target's width` (all six); corpus `proc.rt.trunc.assign.001` |  |
| EX-ASSIGN.7 | Assignment is not an expression (`a = b = c`, `if (a = b)`, `x = (y += 1)`) | 8.3 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a chained assignment`; `tests/progseq/matrix/test_m_neg.py::an assignment as a condition`; `tests/progseq/matrix/test_m_neg.py::a compound assignment as an operand` |  |
| EX-ASSIGN.8 | Aggregate assignment copies element by element (struct, array) | 8.3 | yes | yes | `tests/progseq/matrix/test_m_struct.py::a struct copy is a value` (all six); `tests/progseq/matrix/test_m_array.py::array copies and rows of a two-dimensional array` (all six); corpus `types.struct.copy.001` | Lists/maps/sets: bc `tests/unit/integration/test_bc_lists.py::test_collections_as_struct_fields`; op-model refuses them (ruling R4) |
| EX-ASSIGN.11 | Struct assignment from a derived struct type (base elements only) | 8.3 | yes | Py: yes; C, C++, SV: no | `tests/progseq/matrix/test_m_struct.py::a derived struct assigned to a base` (py, pyvm, native); `tests/unit/integration/test_bc_struct_values.py::test_a_derived_struct_attribute_is_its_base` | Strict xfails: W31 on C, C++, SV |
| EX-ASSIGN.9 | Lvalue forms: field path, array element, bit/part select | 20.7.3.1, 8.6 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a part and a bit select assigned` (all six); `tests/unit/integration/test_bc_data_arrays.py::test_a_run_time_index_reads_and_writes` | bc: element, field and bit/part select targets (P3 3a) |
| EX-ASSIGN.10 | Reference assignment (`ref T` aliases; `null`) | 8.3 | yes | refused | `tests/unit/integration/test_bc_comp_ref.py::test_component_refs_run`; corpus `types.ref.fields.001` (bc PASS); `tests/progseq/matrix/test_m_refusals.py::reference locals, a reference result and a reference in ?:` | op-model refuses `ref T` (corpus op-model verdict FAIL with that refusal) |

## 8.4.2 Aggregate literals in expressions

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-AGG.1 | Struct literal assigned / compared; unspecified fields take defaults (Ex 33, procedural) | 8.4.2 | yes | yes | `tests/progseq/matrix/test_m_struct.py::struct equality with a partial literal` (all six); `tests/progseq/matrix/test_m_struct.py::a struct literal overwrites every member` (all six) |  |
| EX-AGG.2 | Value-list literal compared with / assigned to an array (sizes must match) | 8.4.2 | yes | yes | `tests/progseq/matrix/test_m_array.py::an array compared with an array literal` (all six); `tests/unit/integration/test_bc_data_arrays.py::test_component_array_initializers_and_literal_compare`; `tests/progseq/matrix/test_m_array.py::an array compared with a literal of another length` (refused, all six) |  |
| EX-AGG.3 | Aggregate literal against a variable-size collection (size and content, Ex 34) | 8.4.2 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_list_methods_index_in_eq_foreach`; `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`; `tests/progseq/matrix/test_m_refusals.py::list and set literals compared and converted` | |
| EX-AGG.4 | Non-constant elements in a literal (Ex 35: loop index, function call) | 8.4.2 | yes | yes | `tests/progseq/matrix/test_m_functions.py::calls in aggregate literals and mutual recursion` (all six) |  |
| EX-AGG.5 | Aggregate literal as a function argument | 8.4.2 | untested | Py: yes; C, C++, SV: refused | `tests/progseq/matrix/test_m_array.py::an array literal as an argument and as a result` | Matrix pyvm follows op-model-c's refusal ("an array parameter"), so bc is not exercised |
| EX-AGG.6 | Literal positions: not on the left of `in` or `==` | 8.4.2, 8.5.3, 8.5.9 | refused | refused | `tests/progseq/matrix/test_m_neg.py::an aggregate literal on the left of in` | Front end; literal as an assignment target has no test |
| EX-AGG.7 | Struct literal as an arm of `?:` | 8.4.2, 8.5.8 | yes | no | `tests/unit/integration/test_bc_struct_values.py::test_struct_literals_are_the_arms_of_a_conditional`; `tests/progseq/matrix/test_m_struct.py::struct literals as the arms of a conditional` | bc runs it (3d), also as a member of an enclosing literal. Matrix: strict xfail on all six (E21): the op-model targets refuse it with a location, and the matrix runs pyvm/native behind op-model-c's gate |

## 8.4.3 Type inference rules (contextual typing)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-CTX.1 | Unqualified enum item typed by the LHS of `=`, a parameter, a default, a `?:` | 8.4.3, Ex 37 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::unqualified enum items, as arguments and defaults` (all six) |  |
| EX-EQ.9 | Unqualified enum item on the RIGHT of `==` (`e == RED`); on the left is an error | 8.4.3 | yes | yes | `tests/progseq/matrix/test_m_names.py::enum items named as the core library's` (all six); `tests/progseq/matrix/test_m_neg.py::an unqualified enum item on the left of ==` (refused) | Ruling R22 |
| EX-CTX.2 | Cast as context: `(E)ITEM` resolves, `(int)ITEM` is an error (Ex 37) | 8.4.3, 7.12 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::an unqualified item under an enum cast`; `tests/progseq/matrix/test_m_bool_enum_cast.py::an unqualified item under an integer cast is refused` | Front end (PSS130), located |
| EX-CTX.3 | Struct literal typed by the left of `==` in a constraint (Ex 36) | 8.4.3 | yes | n/a | `tests/unit/integration/test_bc_struct_compare.py::test_equal_to_a_struct_literal`; `::test_struct_literal_through_a_traversed_handle` | The literal takes the other side's type and is compared leaf by leaf (ir-core `constraints.py:_literal_compare`); unnamed fields stay free. Works in the action's own problem and through a traversed handle (`c.s == {.a = 3}`, solved in the action tree's cone) |

## 8.4.4 Short-circuit evaluation

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-LOG.2 | `&&` does not evaluate its RHS when the LHS is false | 8.4.4 | yes | yes | `tests/progseq/matrix/test_m_control.py::short-circuit operators and the conditional with calls` (all six); `tests/progseq/matrix/test_m_control.py::&& guarding an index in a while condition` (all six) |  |
| EX-LOG.3 | `\|\|` does not evaluate its RHS when the LHS is true | 8.4.4 | yes | yes | `tests/progseq/matrix/test_m_control.py::short-circuit operators and the conditional with calls` |  |
| EX-COND.2 | `?:` evaluates only the chosen arm | 8.4.4 | yes | yes | `tests/progseq/matrix/test_m_control.py::short-circuit operators and the conditional with calls` |  |
| EX-ARITH.8 | Other operators evaluate every operand (`f() * 0` calls `f`) | 8.4.4 | yes | yes | `tests/progseq/matrix/test_m_control.py::no short-circuit for arithmetic operators` (all six) |  |

## 8.5.1 Arithmetic operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-ARITH.1 | `+ - *` wrap at the expression width | 8.5.1, 8.7.1 | yes | yes | corpus `proc.expr.arith.001`, `proc.rt.width.propagate.001` (bc, op-model-py/-sv PASS); `tests/progseq/matrix/test_m_ints.py::an int accumulating past 2**31` (all six); `tests/progseq/matrix/test_m_grid.py::grid +` (all six) | The generated 8.7 grid runs on bc since P3 3a, except `int[8] ** bit[16]` (g80: bf8, want f8; strict pyvm xfail) |
| EX-ARITH.2 | `/` truncates toward zero | 8.5.1 | yes | yes | corpus `proc.rt.div.mod.001`; `tests/progseq/matrix/test_m_ints.py::signed division and modulus in a loop` (all six); `tests/progseq/matrix/test_m_ints.py::the most negative value divided by -1` (all six) |  |
| EX-ARITH.3 | `%` takes the sign of the dividend | 8.5.1 | yes | yes | corpus `proc.rt.div.mod.001`; `tests/progseq/matrix/test_m_ints.py::signed division and modulus in a loop` |  |
| EX-ARITH.4 | Division / modulus by zero is illegal: constant (compile time) and run time | 8.5.1 | partial | partial | `tests/progseq/matrix/test_m_neg.py::a division by a constant zero` (refused, all six) | Run-time zero is untested everywhere; probe: bc stops with "division by zero" (no location) |
| EX-ARITH.5 | `**` (Table 13 incl. negative exponents; result at LHS width; RHS self-determined) | 8.5.1 T13 | yes | yes | `tests/unit/integration/test_bc_int_pow.py::test_int_pow` (Python VM and C engine); corpus `proc.exp_operator.001` (bc, op-model PASS); `tests/progseq/matrix/test_m_ints.py::a power with a run-time operand` (all six); `tests/progseq/test_op_model_py_int.py::test_power` |  |
| EX-ARITH.6 | Unary `-` at the context width (`-x` of `bit[8] 1` is 255 / 0xFFFFFFFF) | 8.5.1, T22 | yes | yes | `tests/progseq/matrix/test_m_ints.py::unary minus of an unsigned value` (all six); corpus `proc.expr.arith.001` |  |
| EX-ARITH.7 | Mixed signedness is unsigned; signed/unsigned conversion keeps bits | 8.5.1.1 | yes | yes | corpus `proc.rt.sign.compare.001`; `tests/progseq/matrix/test_m_ints.py::a sized int wraps; signed to unsigned keeps the pattern` (all six); `tests/progseq/test_op_model_py_int.py::test_mixed_signedness_arithmetic_is_unsigned` |  |
| EX-ARITH.10 | `+` on strings is not PSS | T10 | refused | refused | `tests/progseq/matrix/test_m_strings.py::string concatenation with +` |  |

## 8.5.2 Relational operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-REL.1 | `< <= > >=` on numeric operands, bool result | 8.5.2 | yes | Py, SV: yes; C, C++: partial | corpus `proc.expr.logic.001`; `tests/progseq/matrix/test_m_ints.py::relational and equality operators across widths and signs` (py, sv, pyvm, native) | C, C++: that case is a strict xfail (W62: a folded `u == -1` leaves a parameter unused, -Werror fails the build); simpler comparisons pass everywhere |
| EX-REL.2 | Unsigned comparison if either operand is unsigned (Ex 43: `bit[32] 1 < int -10` is true) | 8.5.2, Ex 43 | yes | yes | corpus `proc.rt.sign.compare.001`; `tests/progseq/matrix/test_m_ints.py::a mixed-sign comparison in a loop counting down` (all six) |  |
| EX-REL.3 | Narrower operand zero-/sign-extended | 8.5.2 | yes | Py, SV: yes; C, C++: partial | `tests/progseq/matrix/test_m_ints.py::relational and equality operators across widths and signs`; `tests/progseq/test_op_model_py_int.py::test_the_narrower_operand_is_zero_extended_when_unsigned` | C, C++: W62 as in EX-REL.1 |
| EX-REL.4 | Float operand: the integer operand converted | T22 | yes | yes | `tests/progseq/matrix/test_m_float.py::integer operands mixed with floating point` (all six) |  |
| EX-REL.5 | Non-numeric operands and chaining (`a < b < c`, `"a" < "b"`) are errors | 8.5.2 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a chained relational operator`; `tests/unit/integration/test_bc_strings.py::test_refused` | Front end (PSS131) |

## 8.5.3 Equality operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-EQ.1 | Numeric equality with width/sign extension (`bit[8] 255 == -1` false) | 8.5.3 | yes | Py, SV: yes; C, C++: partial | `tests/progseq/matrix/test_m_ints.py::relational and equality operators across widths and signs`; corpus `proc.expr.logic.001` | C, C++: W62 |
| EX-EQ.2 | String equality (size and content) | 8.5.3 | yes | Py, SV: yes; C, C++: refused | `tests/unit/integration/test_bc_strings.py::test_equality`; `tests/unit/integration/test_bc_strings_rt.py::test_example_7_string_methods`; `tests/progseq/matrix/test_m_strings.py::a string local, field and parameter` | |
| EX-EQ.3 | bool / enum equality | 8.5.3, 7.5 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::bool operators and a bool cast to an integer` (all six) |  |
| EX-EQ.4 | Struct equality, element by element | 8.5.3 | yes | yes | `tests/progseq/matrix/test_m_struct.py::struct equality` (all six); `tests/unit/integration/test_bc_struct_values.py::test_equality_compares_every_field`; corpus `types.struct.copy.001` (bc, op-model PASS) |  |
| EX-EQ.5a | Fixed-size array equality (different sizes illegal) | 8.5.3 | yes | yes | `tests/progseq/matrix/test_m_array.py::array equality` (all six); `tests/progseq/matrix/test_m_array.py::an array compared with a literal of another length` (refused) |  |
| EX-EQ.5b | List (ordered), map and set (order-free) equality | 8.5.3 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_list_methods_index_in_eq_foreach`; `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`; `tests/unit/integration/test_bc_lists.py::test_nested_collections`; `tests/progseq/matrix/test_m_refusals.py::list and set literals compared and converted` | |
| EX-EQ.6 | Aggregate literal on the right typed by the left (Ex 33) | 8.5.3, 8.4.2 | yes | yes | `tests/progseq/matrix/test_m_struct.py::struct equality with a partial literal` (all six) | Constraint form: EX-CON.11 |
| EX-EQ.7 | Reference equality: identity, `null`, ref vs instance path | 8.5.3 | yes | refused | `tests/unit/integration/test_bc_comp_ref.py::test_component_refs_run`; corpus `types.ref.fields.001` (bc PASS); `tests/progseq/matrix/test_m_refusals.py::reference locals, a reference result and a reference in ?:` |  |
| EX-EQ.8 | chandle equality with `null`, `0`, another chandle | 7.7, 8.5.3 | yes | yes | `tests/progseq/matrix/test_m_library.py::chandle typedefs compared with null, 0 and each other` (all six); `tests/unit/integration/test_bc_chandle.py::test_chandle_round_trips_through_imports` |  |

## 8.5.4 Logical operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-LOG.1 | `&& \|\| !` on bool | 8.5.4 | yes | yes | corpus `proc.expr.logic.001` (bc, op-model PASS); `tests/progseq/matrix/test_m_bool_enum_cast.py::bool operators and a bool cast to an integer` (all six) |  |
| EX-LOG.4 | `&&` above `\|\|`, both below equality; operands self-determined | 8.5.4, T22 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::logical precedence and self-determined operands` (all six) | Short-circuit: 8.4.4 above |

## 8.5.5 Bitwise operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-BIT.1 | `& \| ^` on integers (width larger, signed iff both) | 8.5.5, T22 | yes | yes | corpus `proc.expr.bitwise.001` (bc, op-model PASS); `tests/progseq/matrix/test_m_grid.py::grid &` (c, cpp, py, sv) | Grid is a strict pyvm xfail (bit selects) |
| EX-BIT.2 | `~` at the context width (`bit[32] y = ~x` with `bit[8] x = 0` is 0xFFFFFFFF) | 8.5.5, T22 | yes | yes | `tests/progseq/matrix/test_m_ints.py::~ in a context wider than its operand` (all six); `tests/progseq/matrix/test_m_ints.py::~ in a context narrower than int` (all six); corpus `proc.expr.bitwise.001` |  |
| EX-BIT.3 | `&` > `^` > `\|` precedence | T11 | yes | yes | `tests/progseq/matrix/test_m_ints.py::precedence and associativity` |  |
| EX-BIT.4 | Bitwise operators on bool are errors | T10 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a bitwise and of bools`; `tests/progseq/matrix/test_m_neg.py::a bitwise not of a bool` |  |

## 8.5.6 Reduction operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-RED.1 | Unary `&x \|x ^x` (1-bit result, operand self-determined) | 8.5.6 T20 | refused | refused | `tests/progseq/matrix/test_m_refusals.py::a reduction operator`; `tests/progseq/matrix/test_m_refusals.py::reduction operators on signed operands and in arithmetic`; `tests/unit/ir/test_ir_expressions.py::test_a_reduction_operator_is_refused_with_its_line` | Not implemented: ast2ir has no IR node and refuses with the line (procedural). In a constraint see EX-CON.9 |

## 8.5.7 Shift operators

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-SHIFT.1 | `<<` zero fill; result at LHS type, LHS context-propagated | 8.5.7, T22 | yes | yes | corpus `proc.expr.bitwise.001`, `types.bitpack.001` (expr.shift.context; bc, op-model PASS); `tests/progseq/matrix/test_m_grid.py::grid <<` (c, cpp, py, sv) |  |
| EX-SHIFT.2 | `>>` arithmetic for a negative signed LHS, logical otherwise | 8.5.7 | yes | yes | corpus `proc.rt.shift.signed.001`; `tests/progseq/matrix/test_m_ints.py::a signed >>= shifts arithmetically` (all six); `tests/progseq/test_op_model_py_int.py::test_right_shift_fills_with_ones_only_when_signed_and_negative` |  |
| EX-SHIFT.3 | A negative shift amount is illegal | 8.5.7 | partial | partial | `tests/progseq/matrix/test_m_neg.py::a shift by a constant negative amount` (refused, all six) | Run-time negative amount: untested |
| EX-SHIFT.4 | Shift by the width or more vacates every bit | 8.5.7 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a shift by the width or more` (all six); `tests/progseq/matrix/test_m_ints.py::a 64-bit shift by 64` (all six); `tests/unit/integration/test_bc_shift_width.py` (bc pyvm and C: counts 64, 65, 200; signed `>>` and `>>=`) |  |
| EX-SHIFT.5 | Shifted literal takes the target width (`bit[64] y = 1 << 40`; `0xFFFFFFFF << 4` in 64 bits) | T21, 8.7.2 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a shift of a literal, by a loop index, in 32 and 64 bits` (all six) |  |

## 8.5.8 Conditional operator

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-COND.1 | `c ? a : b` with a bool predicate, numeric arms | 8.5.8 | yes | yes | corpus `proc.expr.cond.001` (bc, op-model PASS); `tests/progseq/matrix/test_m_ints.py::a conditional expression` (all six); `tests/progseq/matrix/test_m_ints.py::a nested conditional whose arm reads a register` (all six) |  |
| EX-COND.3 | Struct (and other aggregate) arms | 8.5.8 | yes | yes | `tests/progseq/matrix/test_m_struct.py::a conditional of struct values` (all six); `tests/unit/integration/test_bc_struct_values.py::test_a_conditional_of_structs_copies_the_chosen_arm` | bc (3d): be-bc `_struct_cond` branches and copies the chosen arm into a temporary |
| EX-COND.4 | Numeric arms: width larger, signed iff both, propagated | T22 | yes | yes | `tests/progseq/matrix/test_m_ints.py::nested ?: with arms of different widths in a wider target` (all six); `tests/progseq/matrix/test_m_grid.py::grid ?:` (c, cpp, py, sv) |  |
| EX-COND.5 | Expected type flows into the arms (unqualified enum items) | 8.4.3 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::unqualified enum items, as arguments and defaults` | Struct-literal arms: EX-AGG.7 |
| EX-COND.6 | Lowest precedence, nests right-to-left | T11 | yes | yes | `tests/progseq/matrix/test_m_ints.py::precedence and associativity` |  |
| EX-COND.7 | Reference arms (`c ? r1 : r2`) | 8.5.8 | refused | refused | `tests/progseq/matrix/test_m_refusals.py::reference locals, a reference result and a reference in ?:` | Blocked on reference locals (DT-REF.1): the front end refuses a `ref T` local with its location, so no arm reaches a target |

## 8.5.9 Set membership operator

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-IN.1 | `x in [v, lo..hi, ...]` open range list (procedural) | 8.5.9.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::in with values and ranges` (all six); `tests/progseq/matrix/test_m_ints.py::in with a negative range` (all six) | Only `expr..expr` is legal in an `in` list in 3.1 (`[..b]` is a parse error, correctly) |
| EX-IN.2 | Empty (lo > hi) and overlapping ranges, run-time bounds | 8.5.9.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::in with run-time range bounds that cross` (all six) |  |
| EX-IN.3a | `in` an array or value-list literal | 8.5.9.1 | yes | yes | `tests/progseq/matrix/test_m_array.py::in over an array` (all six); `tests/progseq/matrix/test_m_array.py::in over a value-list literal` (all six); corpus `types.array.index.001` (bc, op-model PASS) |  |
| EX-IN.3b | `in` a list or a set | 8.5.9.1 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_list_methods_index_in_eq_foreach`; `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`; `tests/progseq/matrix/test_m_refusals.py::in over a returned list and a map's keys` | `in` directly on a map is an error: `tests/progseq/matrix/test_m_neg.py::in directly on a map` |
| EX-IN.4 | **3.1 NEW** `in` an array slice `arr[a..b]`, `arr[a..]`, `arr[..b]`; empty slice is false (procedural) | 8.5.9.1 | yes | yes | `tests/unit/integration/test_bc_data_arrays.py::test_in_value_lists_arrays_and_slices`; `tests/progseq/matrix/test_m_array.py::in over an array slice` (all six); `tests/progseq/matrix/test_m_array.py::in over a slice with run-time bounds, some empty` (all six); `tests/progseq/matrix/test_m_neg.py::an index of a set` (slice of a set refused) | Slice of a list: untested (op-model has no lists). Constraint form: EX-CON.7 |
| EX-IN.5 | Collection typing: larger width, signed iff both (Ex 45 first case) | T22, Ex 45 | yes | yes | `tests/progseq/matrix/test_m_array.py::in over a value-list literal` (all six) |  |
| EX-IN.6 | Range-list typing: LHS and every bound share one type (Ex 45 second case) | T22, Ex 45 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::in: operands at a common type` (all six) |  |
| EX-IN.7 | LHS may not be an unqualified enum item or an aggregate literal; a struct LHS needs a collection | 8.5.9.1 | refused | refused | `tests/progseq/matrix/test_m_neg.py::an unqualified enum item on the left of in`; `tests/progseq/matrix/test_m_neg.py::an aggregate literal on the left of in`; `tests/progseq/matrix/test_m_neg.py::a struct on the left of in with a range list` |  |
| EX-IN.8a | Enum `in` with unqualified items on the right | 7.5, 8.5.9 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::unqualified enum items, as arguments and defaults` (all six) |  |
| EX-IN.8b | String `in ["a", "b"]` | 7.6, 8.5.9 | untested | Py, SV: yes; C, C++: refused | `tests/progseq/matrix/test_m_strings.py::an empty string by default, and in over strings` | bc: probe works; matrix pyvm follows op-model-c's string refusal |
| EX-IN.9 | Float LHS with integer items | T22 | yes | yes | `tests/progseq/matrix/test_m_float.py::integer operands mixed with floating point` (all six) |  |
| EX-IN.10 | `in` a component array (ref LHS) | 8.5.9.1 | yes | Py, SV: yes; C, C++: no | `tests/progseq/matrix/test_m_components.py::size() of and in over a component array` (pyvm, native, py, sv; constant and run-time index) | Strict xfails: C, C++ W66 (compares components by value, does not compile) |
| EX-IN.12 | **3.1 NEW** `unique arr[a..b]` (slice in a unique constraint) | 13.1.10, 8.5.9 | yes | n/a | `tests/unit/integration/test_bc_unique.py::test_unique_over_a_constant_slice_holds_for_its_elements_only` | Constant bounds: the slice's elements are distinct, the rest free; random bounds are refused (CS.26). Plain `unique arr` / `unique {a, b}` work: `tests/unit/integration/test_bc_data_arrays.py::test_unique_array_makes_its_elements_distinct`, `tests/unit/integration/test_bc_unique.py::test_fields_of_the_type`. Belongs with area e; listed here because 8.5.9 introduces the slice |

## 8.6 Primary expressions

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-REF.1 | Field paths `s.a.b`, `comp.sub.x`, `a[i].f` | 8.6 | yes | yes | `tests/progseq/matrix/test_m_struct.py::struct defaults in a local and a nested struct` (all six); `tests/progseq/matrix/test_m_components.py::a sub-component's register written from above` (all six); corpus `types.struct.fields.001` (bc, op-model PASS) |  |
| EX-REF.2 | `this.x` (incl. past a shadowing local) | 8.6 | yes | yes | `tests/unit/integration/test_bc_call_member_and_this.py::test_passes`; `tests/progseq/matrix/test_m_names.py::names the generated code also uses` (all six) |  |
| EX-REF.3 | `comp` and its sub-tree from an action | 9.1.5 | yes | Py, SV: yes; C, C++: no | `tests/unit/integration/test_bc_comp_attr_constraints.py::test_the_value_read_is_the_chosen_instances`; corpus `comp.instances.001` (bc, op-model-py/-sv PASS); `tests/progseq/test_op_model_entry.py::test_the_entry_runs_its_exec_body_against_the_component` (py) | C, C++: no action entries (`--export-action`) yet (coverage.yaml EX-REF.3: P6) |
| EX-REF.4 | Sub-component and component-array element (`sub[i].f()`) | 9.1.4 | yes | yes | `tests/progseq/matrix/test_m_components.py::operations of a sub-component array` (all six) | A run-time index into an array of structs is refused on bc: `tests/unit/integration/test_bc_data_arrays.py::test_refused` |
| EX-REF.5 | `super.field` | 17.1 | yes | yes | `tests/unit/integration/test_bc_super_field.py::test_super_field_in_constraint_and_exec`; corpus `constraint.super_field.001` (bc PASS); `tests/progseq/test_op_model_inherit_native.py::test_python`, `::test_c`, `::test_cpp`, `::test_sv` |  |
| EX-REF.6 | Static paths `pkg::C`, `comp_t::CONST`, `E::ITEM` | B.18 | yes | yes | `tests/progseq/matrix/test_m_names.py::static reference paths` (all six); corpus `types.const.package.001` (bc, op-model PASS) |  |
| EX-REF.7 | A parameter named like a field wins inside the function | 20.3 | yes | yes | `tests/progseq/matrix/test_m_functions.py::a parameter named like a field` (all six) |  |
| EX-REF.9 | Member of a call's result (`f().x`, `csr.read().done`) | B.18 | yes | Py: yes; C, C++, SV: partial | `tests/unit/integration/test_bc_call_member_and_this.py::test_passes`; `tests/progseq/matrix/test_m_struct.py::a struct returned by a function` (c, cpp, py, sv) | Matrix pyvm xfails `f()` returning a struct used in a path ("a function returning a struct is not supported by bc") although `tests/unit/integration/test_bc_struct_values.py::test_a_struct_is_returned_by_value` passes. op-model C, C++, SV refuse an array result used directly: `tests/progseq/matrix/test_m_refusals.py::an aggregate-returning call used directly` |
| EX-PRIM.1 | Function call as an operand | 8.6 | yes | yes | `tests/progseq/matrix/test_m_functions.py::calls in aggregate literals and mutual recursion` (all six); corpus `types.return.convert.001` (bc, op-model PASS) |  |
| EX-LIT.10 | `null` | 8.1 | yes | yes | `tests/progseq/matrix/test_m_library.py::a chandle compared with null` (all six); `tests/unit/integration/test_bc_comp_ref.py::test_component_refs_run` |  |

### 8.6.1 Bit-selects and part-selects

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-SEL.1 | Bit select `x[i]`, constant or run-time index (procedural) | 8.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a bit select with a run-time index` (all six) | bc: lowered to shift and mask, read-modify-write for a target (P3 3a) |
| EX-SEL.2 | Part select `x[h:l]` read, unsigned, h-l+1 bits (procedural) | 8.6.1, T21 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a part select read` (all six); `tests/progseq/matrix/test_m_ints.py::a bit select and the high half of 64 bits` (all six) | bc: lowered to shift and mask, read-modify-write for a target (P3 3a) |
| EX-SEL.3 | Out-of-bounds or reversed constant select is an error | 8.6.1 | refused | refused | `tests/progseq/matrix/test_m_ints.py::a bit select past the width`; `tests/progseq/matrix/test_m_ints.py::a part select past the width`; `tests/progseq/matrix/test_m_ints.py::a part select with reversed bounds`; `tests/progseq/matrix/test_m_ints.py::a bit select past the width, assigned` | Front end (all six) |
| EX-SEL.4 | Select as an assignment target (`v[7:4] = 0`, compound) | 8.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a part and a bit select assigned` (all six); `tests/progseq/matrix/test_m_ints.py::a part select as a compound-assignment target`; `tests/progseq/matrix/test_m_ints.py::a value built bit by bit` | bc: lowered to shift and mask, read-modify-write for a target (P3 3a) |
| EX-SEL.6 | Select of a path (`a[i].f[7:0]`, register field) | B.18 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a part select of a field of an array element, compound-assigned` (all six); `tests/progseq/matrix/test_m_registers.py::a part select of a register field assigned` (all six) | bc: lowered to shift and mask, read-modify-write for a target (P3 3a) |
| EX-SEL.7 | A select is unsigned in a wider context (`int y = x[7:0]` zero-extends) | T21 | yes | yes | `tests/progseq/matrix/test_m_ints.py::selects are unsigned in a wider context` (all six) | bc: lowered to shift and mask, read-modify-write for a target (P3 3a) |

### 8.6.2 Collection indexing

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-IDX.1 | Array/list index, run-time index, out-of-bounds is an error | 8.6.2 | yes | yes | `tests/unit/integration/test_bc_data_arrays.py::test_a_run_time_index_reads_and_writes`; `tests/unit/integration/test_bc_data_arrays.py::test_a_run_time_index_out_of_bounds_is_a_run_time_error`; corpus `types.array.index.001`, `types.array.oob.001` (bc PASS); `tests/progseq/matrix/test_m_array.py::an array index past the end` (c, cpp, py, sv, pyvm) | op-model: corpus `types.array.oob.001` is UNLOCATED on op-model-py and -sv (the trap has no PSS file and line) |
| EX-IDX.2 | Map index; missing-key read is an error; write inserts | 8.6.2 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`; `tests/progseq/matrix/test_m_refusals.py::a map` | Missing-key read: untested on bc. |
| EX-IDX.3 | Indexed lvalue (`a[i] = v`, `a[i].f = v`, `a[i][j] = v`) | 8.6.2 | yes | yes | `tests/unit/integration/test_bc_data_arrays.py::test_a_run_time_index_in_two_dimensions_and_struct_fields`; `tests/progseq/matrix/test_m_array.py::local arrays: enum elements, two dimensions, copied structs` (all six) |  |
| EX-IDX.4 | Any integral index type | 8.6.2 | yes | C, Py, SV: yes; C++: no | `tests/progseq/matrix/test_m_array.py::array indices of every integer type` (c, py, sv, pyvm, native) | C++: strict xfail W65 (-Werror=type-limits on a narrow index's bounds check) |
| EX-IDX.6 | Index of a component or channel array | Ex 25 | yes | yes | `tests/progseq/matrix/test_m_components.py::operations of a sub-component array` (all six); `tests/progseq/matrix/test_m_channels.py::an array of channels` (all six) |  |
| EX-IDX.7 | Index of a `static const` array | 7.9 | yes | yes | `tests/progseq/matrix/test_m_array.py::a static const array` (all six) |  |

### 8.6.3 Sub-string operator

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-SUBSTR.1 | `s[i]`, `s[m..k]`, `s[..k]`, `s[m..]` | 8.6.3 | yes | Py, SV: yes; C, C++: refused | `tests/unit/integration/test_bc_strings_rt.py::test_example_7_string_methods`; corpus `types.string.methods.001`; `tests/progseq/matrix/test_m_strings.py::sub-strings` | C, C++ have no strings |
| EX-SUBSTR.3 | Out-of-range positions are an error | 8.6.3 | yes | Py, SV: no; C, C++: refused | `tests/unit/integration/test_bc_strings_rt.py::test_a_substring_out_of_range_is_a_run_time_error`; `tests/progseq/matrix/test_m_strings.py::a sub-string with loop-index bounds, then one past the end` | Py, SV: strict xfail W37 (not an error; ruling R12 open) |
| EX-SUBSTR.4 | A sub-string is not an lvalue | 7.6.2 | refused | refused | `tests/progseq/matrix/test_m_strings.py::an assignment to a sub-string` |  |
| EX-METH.1 | Built-in method calls as operands, chained (`s.lower().find("x")`, `l.size()`) | 7.6.3, 7.9 | yes | Py, SV: yes; C, C++: refused | `tests/unit/integration/test_bc_strings_rt.py::test_example_7_string_methods`; `tests/unit/integration/test_bc_lists.py::test_string_list_conversions`; `tests/progseq/matrix/test_m_strings.py::chained string method calls` | Detail belongs to areas a/h |
| EX-METH.3 | Two modifying method calls in one expression | 7.9.3.2 | refused | refused | `tests/progseq/matrix/test_m_refusals.py::two modifying method calls in one expression` | pssc refuses (evaluation order unspecified) |

## 8.7 Evaluation rules for numeric expressions (clarified in 3.1)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-WIDTH.1 | Types of primaries (Table 21): decimal `int[>=32]`, hex/bin `bit[>=32]`, sized as given, select unsigned | 8.7.1 T21 | yes | yes | `tests/progseq/matrix/test_m_ints.py::literal forms` (all six); `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_procedural_code`; corpus `types.literal.type.001` (bc PASS; op-model n/a: rand) |  |
| EX-WIDTH.2 | Binary arithmetic/bitwise: larger width, signed iff both, propagated into operands (the generated 8.7 grid) | 8.7.1 T22 | yes | yes | `tests/progseq/matrix/test_m_grid.py::grid +` and the other 13 `grid` cases (all six; reference model `tests/progseq/matrix/ref8_7.py`, held by `tests/progseq/matrix/test_ref8_7.py`); corpus `proc.rt.width.propagate.001` (Ex 42; bc, op-model PASS) | One grid row is a strict pyvm xfail: `int[8] ** bit[16]` (g80) gives bf8, want f8 |
| EX-WIDTH.3 | Assignment-like context widens the source before evaluating (`bit[16] z = x+y` is 0x10e0); source sign self-determined | 8.7.2 | yes | yes | `tests/progseq/matrix/test_m_ints.py::the target width in assignment-like contexts` (all six); `tests/progseq/matrix/test_m_ints.py::extension follows the source's sign` (all six); corpus `proc.rt.width.propagate.001`, `proc.rt.extend.assign.001` |  |
| EX-WIDTH.4 | Narrower target: evaluate, then truncate | 8.7.2 | yes | yes | `tests/progseq/matrix/test_m_ints.py::the target width in assignment-like contexts`; corpus `proc.rt.trunc.assign.001` |  |
| EX-WIDTH.5 | Every Table 23 context: initializer, argument, `return`, cast, value-list element | 8.7.2 T23 | yes | yes | `tests/progseq/matrix/test_m_ints.py::the target width in assignment-like contexts` (all six); corpus `types.return.convert.001`, `proc.local.decl.001`; `tests/progseq/test_op_model_py_int.py::test_an_argument_converts_to_its_parameter_type` | Map-literal, template-value and coverpoint contexts not separately tested |
| EX-WIDTH.6 | Generic / varargs arguments are self-determined (`print("%x", x+y)` is 0xe0) | T23, Ex 42 | yes | yes | `tests/progseq/matrix/test_m_library.py::message: every integer specifier at mixed widths` (all six); corpus `proc.rt.width.propagate.001` |  |
| EX-WIDTH.7 | Integer/float mixing: integer subexpression self-determined, then converted (Ex 44) | 8.7.1 | yes | yes | `tests/progseq/matrix/test_m_float.py::integer operands mixed with floating point` (all six); corpus `types.float.ops.001` (bc, op-model PASS) |  |
| EX-WIDTH.8 | Relational/equality propagate a common type to both operands | T22 | yes | Py, SV: yes; C, C++: partial | corpus `proc.rt.sign.compare.001`; `tests/progseq/matrix/test_m_ints.py::relational and equality operators across widths and signs` | C, C++: W62 (EX-REL.1) |
| EX-WIDTH.10 | Shift and `**`: LHS propagated, RHS self-determined | T22 | yes | yes | `tests/unit/integration/test_bc_int_pow.py::test_int_pow`; corpus `types.bitpack.001`; `tests/progseq/matrix/test_m_grid.py::grid <<` (c, cpp, py, sv) |  |
| EX-WIDTH.13 | Unary `-`/`~` take the context width | T22 | yes | yes | `tests/progseq/matrix/test_m_ints.py::~ in a context wider than its operand` (all six); `tests/progseq/matrix/test_m_ints.py::unary minus of an unsigned value` (all six) |  |
| EX-WIDTH.14 | Same rules in constraints as in procedural code | 8.7 | yes | n/a | `tests/unit/integration/test_bc_constraint_casts.py::test_widening_cast_widens_the_operand`; `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_a_constraint`; corpus `types.cast.constraint.001`, `types.literal.type.001` (bc PASS) | See EX-CON.* for operator coverage in constraints |
| EX-WIDTH.16 | Integers wider than 64 bits | 7.2, 8.7 | no | Py, SV: yes; C, C++: refused | `tests/progseq/matrix/test_m_ints.py::a struct field wider than 64 bits` (py, sv; c, cpp refused); `tests/progseq/matrix/test_m_ints.py::a local, parameter and result wider than 64 bits` | bc: probe gives a located lowering error ("bit width 128 exceeds the 64 bits bc holds"); no test checks it (matrix pyvm follows op-model-c's refusal) |

## 8.x Expressions in constraints (bc solver lowering)

Constraint-context rows. op-model is `n/a` for all of them.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-CON.1 | `+ - *` and `>>` in a constraint | 8.5.1, 8.5.7 | yes | n/a | `tests/unit/integration/test_bc_constraint_casts.py::test_widening_cast_widens_the_operand`; `tests/unit/integration/test_bc_comp_attr_constraints.py::test_the_value_read_is_the_chosen_instances`; corpus `types.cast.constraint.001`, `flow.state.prev.001` (bc PASS) |  |
| EX-CON.2 | `/` `%` `<<` and unary `-` in a constraint | 8.5.1, 8.5.7 | untested | n/a | none | Probes solve correctly (`x / 10 == 3; x % 10 == 7` gives 37) |
| EX-CON.3 | `**` in a constraint | 8.5.1 | partial | n/a | `tests/unit/integration/test_bc_con_exp_slice.py::test_power_with_a_constant_exponent`; `tests/unit/test_located_features.py::test_model_runs[EX-CON.3]`; `::test_refusal_is_located[EX-CON.3-var]` | A constant exponent 0-64 expands to products; a rand exponent (`2 ** b`) is refused at the constraint's line. |
| EX-CON.4 | Relational, equality, logical and implication | 8.5.2-8.5.4 | yes | n/a | `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_a_constraint`; `tests/unit/integration/test_bc_boolean_antecedents.py::test_the_values_are_exactly_the_satisfying_ones`; corpus `types.literal.type.001` (bc PASS) |  |
| EX-CON.5 | Bitwise `& \| ^ ~` in a constraint | 8.5.5 | partial | n/a | `tests/unit/integration/test_bc_part_select_constraints.py::test_bit_selects` (`(w & (w - 1)) == 0`) | `\|`, `^`, `~` untested (probes correct, including `~a == 0xF0` being unsat at 32 bits per 8.7) |
| EX-CON.6 | Bit and part selects of a rand integer / array element in a constraint | 8.6.1 | yes | n/a | `tests/unit/integration/test_bc_part_select_constraints.py::test_scalar_selects`; `::test_bit_selects`; `::test_array_element_selects`; `::test_list_element_selects`; `::test_cone_selects`; `::test_refusals_are_located` (non-constant part-select bounds refused) | |
| EX-CON.7 | **3.1 NEW** `v in arr[a..b]` in a constraint (Ex 41) | 8.5.9 | yes | n/a | `tests/unit/integration/test_bc_con_exp_slice.py::test_membership_in_a_constant_slice`; `::test_membership_in_an_open_slice`; `tests/unit/test_located_features.py::test_model_runs[EX-CON.7]`; `::test_refusal_is_located[EX-CON.7-list]`; `tests/unit/integration/test_bc_slice_bounds.py::test_membership_in_a_slice_with_random_bounds`; `::test_membership_in_an_empty_slice_is_false` | Constant bounds expand to the slice's elements. A random bound gives `(lo <= k && k <= hi && v == arr[k])` or-ed over the array (`constraints.py:_slice_guarded`); an empty constant slice is false. A slice of a list is refused, located. |
| EX-CON.8 | `in` a range list (expression bounds) and a list in a constraint | 8.5.9 | yes | n/a | `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_a_constraint`; `tests/unit/integration/test_bc_lists.py::test_constraint_reads_list_contents`; `tests/unit/integration/test_bc_lists.py::test_constraint_in_empty_list_is_unsat`; corpus `act.with.order.001`, `flow.state.prev.001` (bc PASS) | `in` a set in `randomize with` is refused: `tests/unit/integration/test_bc_lists.py::test_randomize_with_reads_a_set_is_refused`. |
| EX-CON.9 | Reduction operators in a constraint | 8.5.6 | refused | n/a | `tests/unit/test_located_features.py::test_refusal_is_located[EX-CON.9]` | Refused by ast2ir at the constraint's line, as in procedural code. |
| EX-CON.10 | `?:` value in a constraint | 8.5.8 | yes | n/a | `tests/unit/integration/test_bc_conditional_value.py::test_a_conditional_value_takes_the_branch_its_condition_selects`; `::test_a_constraint_on_the_value_narrows_the_condition` |  |
| EX-CON.11 | Struct `==` in a constraint: struct vs struct, and vs a struct literal (Ex 33, 36) | 8.5.3, 8.4.2 | yes | n/a | `tests/unit/integration/test_bc_struct_compare.py::test_equal_within_one_action`; `::test_equal_across_the_action_tree`; `::test_different_struct_types_are_refused`; `::test_equal_to_a_struct_literal`; `::test_not_equal_to_a_struct_literal`; `::test_struct_literal_through_a_traversed_handle` | Struct vs struct and struct vs literal (either side, `==` and `!=`, nested literals). A literal naming no field is a parse error |
| EX-CON.12 | Casts in a constraint (assignment-like, 8.7.2) | 7.12, 8.7.2 | yes | n/a | `tests/unit/integration/test_bc_constraint_casts.py::test_narrowing_cast_keeps_the_low_bits`; `::test_cast_to_signed_reinterprets`; `::test_cast_from_and_to_bool`; `::test_cast_of_an_enum_reads_its_value`; corpus `types.cast.constraint.001` |  |
| EX-CON.13 | Hierarchical refs in a constraint: `comp.f`, `super.f`, a sibling's field | 8.6 | yes | n/a | `tests/unit/integration/test_bc_comp_attr_constraints.py::test_the_value_read_is_the_chosen_instances`; `tests/unit/integration/test_bc_super_field.py::test_super_field_in_constraint_and_exec`; corpus `constraint.super_field.001`, `act.with.order.001` |  |
| EX-CON.14 | Array element index in a constraint | 8.6.2 | yes | n/a | `tests/unit/integration/test_bc_data_arrays.py::test_rand_array_elements_are_solved` |  |

### Combinations

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-COMB.1 | Width propagation through `?:` nested in a wider target | 8.5.8, 8.7 | yes | yes | `tests/progseq/matrix/test_m_ints.py::nested ?: with arms of different widths in a wider target` (all six) |  |
| EX-COMB.2 | `~` then `>>` assigned to 8 bits | 8.5.5, 8.5.7, 8.7.2 | yes | yes | `tests/progseq/matrix/test_m_ints.py::~ then a right shift, assigned to 8 bits` (all six) |  |
| EX-COMB.3 | Short-circuit `&&` guarding an index in a loop condition | 8.4.4, 8.6.2 | yes | yes | `tests/progseq/matrix/test_m_control.py::&& guarding an index in a while condition` (all six) |  |
| EX-COMB.4 | Selects and casts in one constraint across a cone (`with`, parent over children) | 8.6.1, 13.x | yes | n/a | `tests/unit/integration/test_bc_part_select_constraints.py::test_cone_selects` |  |
| EX-COMB.5 | `~0` inside a struct literal member written to a register (width from the member) | 8.4.2, 8.7.2 | yes | yes | `tests/progseq/matrix/test_m_library.py::write_masked with ~0 in a literal's member` (all six) |  |

### Gaps

- **3.1 NEW slice syntax in constraints**: `v in arr[a..b]` (EX-CON.7) and
  `unique arr[a..b]` (EX-IN.12) work with constant bounds; random bounds are
  refused, located (P4). Procedural `in arr[a..b]` works.
- **Struct literal in a constraint** (Ex 33/36) works, in the action's own
  problem and through a traversal handle (EX-CTX.3, EX-CON.11).
- `**` in a constraint: constant exponents only; a rand exponent is refused,
  located (EX-CON.3). Reduction
  operators: unimplemented everywhere; refused with a line in procedural code,
  without one in a constraint (EX-RED.1, EX-CON.9).
- bc: derived-to-base struct assignment rejected (EX-ASSIGN.11);
  values wider than 64 bits refused without a test (EX-WIDTH.16).
- op-model: C/C++ W62 build failure on a folded mixed-width comparison
  (EX-REL.1/3, EX-EQ.1); C/C++ W66 `in` over a component array; C++ W65
  narrow index types; Py/SV W37 out-of-range sub-string not an error; derived
  struct to base (W31) on C/C++/SV; lists/maps/sets and `ref` refused by
  design (ruling R4, F6.8).
- `untested` on bc (probes work, no test): `/ % <<` and unary `-` in
  constraints (EX-CON.2), `| ^ ~` in constraints (EX-CON.5), string `in`
  (EX-IN.8b), aggregate literal as an argument (EX-AGG.5), reference arms of
  `?:` (EX-COND.7); run-time division by zero and negative shift amounts on
  every column; map missing-key read.
- Evidence not found: no test for an aggregate literal as an assignment
  target (8.4.2), map-literal / template-value / coverpoint assignment-like
  contexts (Table 23), slice of a list, `in` with float items on the right.
