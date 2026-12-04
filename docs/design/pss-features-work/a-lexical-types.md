# Area A: lexical conventions, data types, templates (LRM 4, 7, 10)

Status as of 2026-12-01, per the conventions in `PLAN.md`. Shorthand used in
Evidence cells, all repo-relative:

- `M/<file>::<case>` = `tests/progseq/matrix/<file>::<case>`. A matrix case
  runs on op-model c/cpp/py/sv, on pyvm (bc) and on native (the C engine).
  pyvm applies op-model-c's gate first, so a case op-model-c refuses (all
  string, collection and reference cases) says nothing about bc.
- `I/<file>` = `tests/unit/integration/<file>`, `U/<file>` = `tests/unit/<file>`.
- `PP/<file>` = `packages/pssparser/tests/python/<file>` (the front end).
- A bare dotted ID (`types.enum.values.001`) is a corpus test; its verdicts per
  back end are in `corpus-index.tsv`.

bc in SV is the C engine run over DPI-C (`expected/bc-sim.toml`). Where the
only bc evidence is a matrix case, the bc in SV cell is `untested` and Notes
say "native passes" when the C engine runs the same case. Features that need
bc's heap (lists, maps, sets, strings built at run time) are refused up front
by the C engine with no PSS location (corpus FAIL in bc-sim), so they are `no`
there.

"Probe" in Notes means a one-off run during this survey
(`pssc run` on a scratch model), not a test.

## 4 Lexical conventions

### 4.1-4.5 Comments, identifiers, keywords

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| LEX.1 | Block `/* */` and line `//` comments | 4.1 | yes | yes | `packages/pssparser/tests/python/tokens/test_lexer_probes.py::test_block_comments_do_not_nest`, `tests/unit/integration/test_struct_exec_blocks.py::test_single_line_comment_owns_its_newline` | Front end. Op-model also carries statement comments into generated code (`tests/progseq/test_comment_ir.py::test_a_leading_statement_comment_lands_on_its_statement`). |
| LEX.2 | Identifiers: case-sensitive, letters/digits/`_` | 4.2 | yes | yes | `tests/progseq/matrix/test_m_names.py::fields, locals and a parameter named as C keywords`, `tests/progseq/matrix/test_m_names.py::fields, a local and a parameter named as SV keywords` | Front end. Op-model renames identifiers that are target-language keywords. |
| LEX.3 | Escaped identifier is the same name as its plain spelling (`\cpu3` is `cpu3`); escaping admits a keyword | 4.3 | yes | untested | `packages/pssparser/tests/python/linking/test_escaped_identifiers.py::test_escaped_declaration_is_visible_under_the_plain_name`, `tests/unit/integration/test_struct_exec_blocks.py::test_escaping_admits_a_name_that_would_otherwise_be_a_keyword` | Front end. No op-model test emits an escaped name. |
| LEX.4 | Escaped identifier with punctuation (`\busa+index`, `\a*(b+c)`) | 4.3 | untested | no | `packages/pssparser/tests/python/linking/test_escaped_identifiers.py::test_punctuation_is_legal_inside_an_escaped_name` (front end only) | Probe: bc runs a field and an enum item named so, and `%n` prints the item without its backslash. Probe: op-model-py writes the name into Python as is (SyntaxError) and op-model-sv into an SV enum (Verilator error). C/C++ not tried. |
| LEX.5 | Keywords are reserved (Table 3) | 4.4 | yes | yes | `packages/pssparser/tests/python/errors/test_syntax_errors.py::test_extraneous_keyword_message` | Front end. |
| LEX.6 | Operators | 4.5 | n/a | n/a | — | Covered in `b-expressions.md` (clause 8). |

### 4.6 Numbers

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-LIT.1 | Unsized decimal is a signed `int`, at least 32 bits, wider when needed (`4294967296` is 34 bits) | 4.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::literal forms`, `tests/progseq/matrix/test_m_ints.py::masks with bit 31 set, wider than 32 bits, and negative`, `types.literal.type.001`, `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_procedural_code` | Op-model evidence is the matrix. |
| EX-LIT.2 | Unsized hex `0x` and binary `0b` are unsigned | 4.6.1 | yes | yes | `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_a_constraint`, `tests/progseq/matrix/test_m_ints.py::literal forms`, `types.literal.type.001` | `0xFFFFFFFF > -1` compares unsigned (false). |
| EX-LIT.3 | Leading `0` is octal and signed; `08` is an error | 4.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::literal forms` (`017`), `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_a_constraint` (`020`), `packages/pssparser/tests/python/parsing/test_numeric_literals_31.py::test_non_octal_digit_rejected` | |
| EX-LIT.4 | Based literals `'d 'h 'o 'b` (case-insensitive), optional `s`, optional size (`8'hFF`, `4'sb1000`) | 4.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::literal forms`, `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_a_constraint`, `types.literal.type.001` |  |
| EX-LIT.5 | Sized literal zero-pads, sign-extends or truncates from the left (`4'hFF` is `0xF`) | 4.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::literal forms` | |
| EX-LIT.6 | `_` separators anywhere but first | 4.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::literal forms` (`1_000`), `packages/pssparser/tests/python/parsing/test_numeric_literals_31.py::test_a_separator_in_the_size_does_not_change_the_width` | |
| EX-LIT.7 | Negated based literal loses its sign (`-'d12 / 3` is 1431655761; `-4'sd12 / 3` is 1) | 4.6.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::literal forms` | |
| EX-LIT.8 | Floating-point literals, decimal and scientific (`14.72`, `1e9`, `1e-9`) | 4.6.2 | yes | yes | `types.float.ops.001`, `tests/progseq/matrix/test_m_float.py::float literals converted to integers`, `packages/pssparser/tests/python/parsing/test_float_types.py::test_float_sci_literal_parses` | See DT-FP.1 for `pssc run`. |

### 4.7 String literals

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-STR.11 | Quoted-string escapes `\t \\ \" \' \? \ddd` | 4.7 T4 | yes | yes | `tests/progseq/matrix/test_m_strings.py::escapes and a triple-quoted literal` | `\a \b \f \v \r` probe only. |
| LEX.7 | An unknown escape is an error | 4.7 | refused | refused | `tests/progseq/matrix/test_m_strings.py::an unknown escape` | Front end. |
| DT-STR.12 | Triple-quoted literal: newlines, quotes, no escapes | 4.7 | yes | yes | `types.string.triple_quoted.001` | |
| EX-TQS.1-4 | **3.1 NEW** Formatted triple-quoted string in a string expression: `{{expr}}` mustache, `{% if/repeat/foreach %}` directives, local variable directives, `{# #}` embedded comments | 4.7.1 | refused | refused | `tests/unit/ir/test_ir_expressions.py::test_a_template_string_is_refused_not_taken_as_text`, `tests/progseq/matrix/test_m_refusals.py::template strings in a body` | The front end parses every special element (`packages/pssparser/tests/python/parsing/test_template_strings_31.py::test_mustache_is_recognized`, `tests/unit/integration/test_struct_exec_blocks.py::test_variable_declaration_and_assignment`); ast2ir refuses the string at its line on every back end. Use in target-template execs is in `g-exec-functions-proc.md`. |
| EX-TQS.5 | A triple-quoted string referencing only constants is a constant (`static const string S = """c={{K}}""";`) | 4.7.1 | refused | no | `tests/unit/test_located_features.py::test_refusal_is_located[EX-TQS.5]` | bc refuses it at the declaration (the field initializer now takes the declaration's location); expanding a constant one is still unsupported. |

### 4.8 Aggregate literals

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| EX-LIT.11 | Empty aggregate `{}` empties a list, map or set | 4.8.1 | untested | refused | `tests/progseq/matrix/test_m_refusals.py::a map of lists` (op-model refusal) | Probe: `l = {}; m = {}; s = {};` gives sizes 0 on bc. |
| EX-LIT.12 | Value-list literal for arrays (element count must match), lists and sets; elements may be non-constant | 4.8.2 | yes | partial | `tests/unit/integration/test_bc_data_arrays.py::test_array_literals_assign_every_element`, `tests/unit/integration/test_bc_lists.py::test_list_methods_index_in_eq_foreach`, `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`, `tests/progseq/matrix/test_m_array.py::array initializers`, `tests/progseq/matrix/test_m_array.py::in over a value-list literal` | Op-model: arrays yes, list/set literals refused (`tests/progseq/matrix/test_m_refusals.py::list and set literals compared and converted`). |
| EX-LIT.12a | Array literal of the wrong length is an error | 4.8.2 | refused | refused | `tests/unit/integration/test_bc_data_arrays.py::test_refused`, `tests/progseq/matrix/test_m_array.py::an array initializer of the wrong size` |  |
| EX-LIT.13 | Map literal `{k:v, ...}`; a repeated key keeps the last value | 4.8.3 | partial | refused | `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`, `tests/progseq/matrix/test_m_refusals.py::map literal, copy, equality and delete` | bc: literal tested; last-value-wins only by probe (`{1:1, 1:5}` gives 5). |
| EX-LIT.14 | Struct literal `{.a=1, .b=2}`: any order, unnamed fields default; naming a field twice is an error | 4.8.4 | yes | yes | `tests/progseq/matrix/test_m_struct.py::struct equality with a partial literal`, `tests/progseq/matrix/test_m_struct.py::a struct literal overwrites every member`, `packages/pssparser/tests/python/linking/test_struct_literal_names.py::test_an_attribute_named_twice` | |
| EX-LIT.15 | Nested aggregate literals | 4.8.5 | partial | partial | `tests/progseq/matrix/test_m_struct.py::a struct literal overwrites every member`, `tests/unit/integration/test_bc_lists.py::test_nested_collections`, `tests/unit/integration/test_bc_heap_refuse.py::test_a_collection_is_refused_at_its_line` | Op-model: struct nesting yes; collections refused. |

## 7 Data types

### 7.1 General: plain data, `rand`, constants, access

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-CONST.1 | `static const` fields in packages, components and structs, usable as constants (widths, sizes) | 7.1.1 | yes | yes | `types.const.package.001`, `tests/progseq/matrix/test_m_ints.py::integer widths from constant expressions` | Corpus passes on all four back ends. |
| DT-CONST.2 | A constant is never assigned (scalar, struct member, array element) | 7.1 | refused | refused | `tests/progseq/matrix/test_m_neg.py::assigning a static const`, `tests/progseq/matrix/test_m_neg.py::assigning a member of a static const struct`, `tests/progseq/matrix/test_m_neg.py::assigning an element of a static const array` | Front end. |
| DT-CONST.5 | Constant aggregates (static const struct, array) read like any value | 7.1 | yes | yes | `tests/progseq/matrix/test_m_struct.py::a static const struct in a component`, `tests/progseq/matrix/test_m_array.py::a static const array` | |
| DT-RAND.1 | `rand` only on randomizable types: `rand chandle`, `rand float64`, `rand map`, `rand set` are errors | 7.1 | refused | refused | `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_check`, `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_collection_and_reference_checks`, `tests/progseq/matrix/test_m_neg.py::a rand chandle field`, `tests/progseq/matrix/test_m_neg.py::a rand map field` | Front end (PSS142). |
| DT-STR.15 | `rand string` (strings are randomizable: 7.1, Example 9) | 7.1, 7.6.4 | refused | n/a | `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py` (rand string accepted); `tests/unit/test_located_features.py::DT-STR.15` | The front end takes `rand string` (PSS142 now refuses only chandle and float, 7.1). bc's solver has integers only, so ir-core refuses the field where it is declared ("rand string 's' is not solved on bc"); a domain is refused the same way (DT-STR.2) |
| DT-STRUCT.16 | Access modifiers `public`/`protected`/`private` on fields; access from outside is an error | 7.1.1, 17.4 | yes | yes | `tests/progseq/matrix/test_m_struct.py::access modifiers on struct members`, `tests/progseq/matrix/test_m_struct.py::a private struct member written from outside`, `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_check` | The outside-access refusal (PSS147) holds on every column. |

### 7.2 Integer types

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-INT.1 | `int`: 32-bit signed, default 0, wraps at 2**31 | 7.2 | yes | yes | `tests/progseq/matrix/test_m_ints.py::int and bit defaults, truncation and wrap`, `tests/progseq/matrix/test_m_ints.py::an int accumulating past 2**31`, `L0.dec.int32.001` |  |
| DT-INT.2 | `bit`: 1-bit unsigned, default 0, truncates on assignment | 7.2 | yes | yes | `tests/progseq/matrix/test_m_ints.py::int and bit defaults, truncation and wrap` | |
| DT-INT.3 | Sized `bit[N]`/`int[N]`, width from any constant expression (static const, enum item, template parameter) | 7.2.1 c | yes | yes | `tests/progseq/matrix/test_m_ints.py::a sized int wraps; signed to unsigned keeps the pattern`, `tests/progseq/matrix/test_m_ints.py::integer widths from constant expressions`, `tests/progseq/matrix/test_m_ints.py::integer widths from template value parameters` | A width given by a `pure function` call folds (`tests/progseq/matrix/test_m_ints.py::an integer width from a pure function call`, EX-CEXP.2). |
| DT-INT.3a | Width 0 or negative is an error | 7.2.1 c | refused | refused | `tests/progseq/matrix/test_m_neg.py::a zero-width integer`, `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_check` | Front end (PSS138). |
| DT-INT.4 | Widths 33..64 | 7.2.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::masks with bit 31 set, wider than 32 bits, and negative`, `L0.dec.int64.001` |  |
| DT-INT.4a | Widths over 64 bits | 7.2.1 | no | partial | `tests/progseq/matrix/test_m_ints.py::a local, parameter and result wider than 64 bits`, `tests/progseq/matrix/test_m_ints.py::a struct field wider than 64 bits` | Op-model: Py, SV yes; C, C++ refused (by design). bc: probe gives a located lowering error "bit width 100 exceeds the 64 bits bc holds"; no test. |
| DT-INT.5 | Value domain `bit[5] in [1,2,4]`, `int in [-10..-5]`, open ranges; default is the smallest domain value when 0 is outside it | 7.2.1 d | yes | yes | `tests/progseq/matrix/test_m_ints.py::domain-typed locals default to the smallest domain value`, `tests/progseq/matrix/test_m_ints.py::a domain-typed field`, `tests/unit/ir/test_ir_types.py::test_a_domain_sets_the_default`, `tests/unit/integration/test_bc_interaction_patterns.py::test_rand_domain_typed_fields_solve_inside_their_domains` | bc: locals and fields default to the domain's first value; a rand action field solves inside its domain. A component field's domain gives only its default (a component is never randomized). |
| DT-INT.6 | A domain constrains randomization | 7.2.1 d | yes | n/a | `tests/unit/integration/test_activity_bc_runs.py::test_select_skips_branch_whose_with_contradicts_the_action`, `tests/unit/ir/test_ir_types.py::test_a_domain_is_a_constraint` | The bc test relies on `rand bit[8] in [1..3] ch`. |
| DT-INT.7 | Signed/unsigned conversion keeps the bit pattern | 7.2, 8.5.1.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a sized int wraps; signed to unsigned keeps the pattern` | |
| DT-INT.8 | 4-state X/Z from foreign code becomes 0 | 7.2 | untested | untested | — | No test passes X or Z through an import. |

### 7.3 Floating-point types

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-FP.1 | `float32`/`float64` variables, arithmetic, printing | 7.3 | yes | yes | `types.float.ops.001`, `tests/progseq/matrix/test_m_float.py::floats in a message`, `tests/progseq/matrix/test_m_float.py::a floating-point parameter` | `pssc run` translates without floats (`src/pssc/testing/run_cmd.py`) and refuses every float at its line; `pssc test`, the corpus adapter and the matrix enable them. Probe. |
| DT-FP.2 | Floats are not randomizable (`rand float64` is an error); a struct with a non-rand float field is still randomizable | 7.1, 7.3.1 | refused | refused | `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_check`, `tests/progseq/matrix/test_m_float.py::a struct with a floating-point field` | Front end. |
| DT-FP.4 | `float32` rounds to binary32 | 7.3 | yes | yes | `tests/progseq/matrix/test_m_float.py::a float32 compared with a float64`, `types.float.ops.001` |  |
| DT-FP.5 | int to float and float to int (truncates toward zero) | 7.3, 8.7.2 | yes | yes | `tests/progseq/matrix/test_m_float.py::float literals converted to integers`, `types.float.ops.001` |  |
| DT-FP.6 | Integers mixed with floats | 7.3, 8.7.1 | yes | yes | `tests/progseq/matrix/test_m_float.py::integer operands mixed with floating point` | |
| DT-FP.8 | IEEE infinities and NaN | 7.3.2 | yes | no | `tests/progseq/matrix/test_m_float.py::float infinities and NaN` | Strict xfail on every op-model target: C, C++, SV print `-nan`; Py raises ZeroDivisionError. 7.3.2 allows platform differences. |

### 7.4 Booleans

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-BOOL.1 | `bool` default `false`; `true`=1, `false`=0; `%n` prints true/false | 7.4 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::bool operators and a bool cast to an integer`, `L0.bool.n.001` |  |
| DT-BOOL.3 | Casts to and from `bool` | 7.4, 7.12.1 b | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::a bool cast as a condition`, `tests/unit/integration/test_bc_constraint_casts.py::test_cast_from_and_to_bool`, `types.cast.constraint.001` |  |
| DT-BOOL.4 | Relational and bitwise operators on `bool` are errors | 8.4 T10 | refused | refused | `tests/progseq/matrix/test_m_bool_enum_cast.py::a relational operator on bools is refused`, `tests/progseq/matrix/test_m_neg.py::a bitwise and of bools` | Front end. |

### 7.5 Enumeration types

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-ENUM.1 | Implicit values: first 0, each next +1 | 7.5.1 b | yes | yes | `types.enum.values.001`, `tests/progseq/matrix/test_m_bool_enum_cast.py::enum values and casts to and from an integer` |  |
| DT-ENUM.2 | Explicit values: sparse, unordered, negative | 7.5.1 d | yes | yes | `types.enum.values.001`, `types.enum.rand.001`, `tests/unit/integration/test_bc_enum_domain.py::test_negative_members` | |
| DT-ENUM.3 | Base type `enum e : bit[8]` sets width and sign | 7.5.1 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::an enum's base type sets its items' sign` | |
| DT-ENUM.3a | Base-type rules: an item outside the base type, an implicit item after the maximum, a base type with a domain | 7.5.1 c | untested | untested | — | Probe: the front end reports each, located (PSS134). Only the message-to-ID table is tested (`packages/pssparser/tests/python/test_marker_ids.py::test_message_maps_to_expected_id`), not that the check fires. |
| DT-ENUM.4 | Two items with one value is an error (also via an extension) | 7.5.1 e | refused | refused | `tests/progseq/matrix/test_m_bool_enum_cast.py::two enum items with one value are refused`, `tests/progseq/matrix/test_m_bool_enum_cast.py::an extension item with an existing value is refused` |  |
| DT-ENUM.5 | Default is the first declared item, not 0 | 7.5.1 k | yes | yes | `types.enum.values.001`, `tests/progseq/matrix/test_m_bool_enum_cast.py::enum extensions, and an empty enum filled by one` |  |
| DT-ENUM.6 | Qualified item `E::ITEM` | 7.5.1 h | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::unqualified enum items, as arguments and defaults`, `types.enum.match.001` |  |
| DT-ENUM.7 | Unqualified item where the expected type is the enum; on the left of `==` it is an error | 7.5.1 i, 8.4.3 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::unqualified enum items, as arguments and defaults`, `tests/progseq/matrix/test_m_neg.py::an unqualified enum item on the left of ==`, `packages/pssparser/tests/python/linking/test_enum_expected_type.py::test_ex37_the_legal_lines` | |
| DT-ENUM.8 | `extend enum`; an empty enum filled by extensions; an itemless enum variable and a reused item name are errors | 7.5.1 f/g/j | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::enum extensions, and an empty enum filled by one`, `tests/progseq/matrix/test_m_bool_enum_cast.py::a variable of an itemless enum is refused`, `tests/progseq/matrix/test_m_bool_enum_cast.py::an extension reusing an item name is refused` | |
| DT-ENUM.9 | Domain restriction `E in [A..C]`, `[A, C]`, `[..B]`, `[B..]`: default and randomization | 7.5.1, 7.5.2 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::an enum domain sets a local's default`, `tests/progseq/matrix/test_m_bool_enum_cast.py::an enum domain on a field`, `tests/unit/ir/test_ir_types.py::test_a_domain_is_a_constraint`, `tests/unit/integration/test_bc_interaction_patterns.py::test_rand_domain_typed_fields_solve_inside_their_domains` | bc: a local's and a field's default yes; `rand E in [BLUE..]` on an action field draws only in the domain (test over 3 seeds x 16 draws). Op-model: defaults only (no randomization). |
| DT-ENUM.10 | Casts enum to int/bit/bool, int/bool to enum, enum to enum | 7.5.1, 7.12.1 e | yes | yes | `types.enum.values.001`, `tests/progseq/matrix/test_m_bool_enum_cast.py::enum values and casts to and from an integer`, `tests/unit/integration/test_bc_constraint_casts.py::test_cast_of_an_enum_reads_its_value` | Enum-to-enum cast only by probe. |
| DT-ENUM.11 | Enum in `==`, `in` and `match` | 7.5.1 | yes | yes | `types.enum.match.001` | All four back ends. |
| DT-ENUM.12 | `%n` prints the item name | 7.5, 21.1.1 | yes | yes | `L0.enum.n.001`, `tests/progseq/matrix/test_m_names.py::two enums with an item of one name` |  |
| DT-ENUM.13 | `rand` enum holds one of its items | 7.5 | yes | n/a | `tests/unit/integration/test_bc_enum_domain.py::test_action_field`, `tests/unit/integration/test_bc_enum_domain.py::test_sparse_enum`, `types.enum.rand.001` |  |
| DT-ENUM.14 | Items are constants (array size, `compile if`) | 7.5.1 a | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::an enum item as an array size`, `tests/progseq/matrix/test_m_bool_enum_cast.py::an enum item in a compile-if condition` | |

### 7.6 Strings

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-STR.1 | Default value `""` | 7.6 | yes | partial | `tests/progseq/matrix/test_m_strings.py::an empty string by default, and in over strings`; test_bc_string_default.py | bc: the lowerer's string table holds `""` at id 0 (as the image's), so an attribute with no initializer reads `""` even beside other literals (before, `string hs;` beside `string w = "zz";` printed `zz`). Op-model: Py, SV yes; C, C++ refuse strings (by design). |
| DT-STR.1a | Assignment, `==`, `!=` on strings; ordering (`<`) is an error | 7.6, 8.5.3 | yes | partial | `tests/unit/integration/test_bc_strings.py::test_equality`, `tests/unit/integration/test_bc_strings.py::test_a_local_assigned_from_another_compares_equal`, `tests/unit/integration/test_bc_strings.py::test_refused`, `types.string.match.001`, `tests/progseq/matrix/test_m_strings.py::a string local, field and parameter` | Op-model: Py, SV yes; C, C++ refused. |
| DT-STR.2 | String domain `string in ["a", "b"]` | 7.6.1 | refused | n/a | `tests/unit/test_located_features.py::DT-STR.2`; `tests/progseq/matrix/test_m_strings.py` "a rand string field of a struct" | bc refuses a `rand string` with a domain where it is declared, as DT-STR.15 ("rand string 's' is not solved on bc"): solving one needs a string table carried from the solve problem through the image to the VM's writeback. On the op-model targets a body never solves, so a struct's rand string is a plain field (SV now declares a string member of an unpacked struct). |
| DT-STR.13 | Strings in `match` and `in`; a range of strings is an error | 7.6.4 | yes | partial | `types.string.match.001`, `tests/unit/integration/test_bc_strings.py::test_match_on_a_string_takes_the_equal_arm_or_the_default`, `tests/unit/integration/test_bc_strings.py::test_refused`, `tests/progseq/matrix/test_m_strings.py::an empty string by default, and in over strings` | Op-model: Py, SV yes; C, C++ refused. |
| EX-SUBSTR | Sub-string `s[a..b]`, `s[..b]`, `s[a..]`, `s[i]`; out of range is a run-time error; never an assignment target | 7.6.2, 8.6.3 | yes | partial | `tests/unit/integration/test_bc_strings_rt.py::test_example_7_string_methods`, `tests/unit/integration/test_bc_strings_rt.py::test_a_substring_out_of_range_is_a_run_time_error`, `tests/progseq/matrix/test_m_strings.py::sub-strings`, `tests/progseq/matrix/test_m_strings.py::an assignment to a sub-string` | Op-model: Py, SV yes but out-of-range is no error (strict xfail W37); C, C++ refused. The assignment-target refusal holds everywhere. |
| DT-STR.3-5,7 | `size()`, `find()`, `find_last()`, `lower()`, `upper()` | 7.6.3 | yes | partial | `tests/unit/integration/test_bc_strings_rt.py::test_example_7_string_methods`, `types.string.methods.001`, `tests/progseq/matrix/test_m_strings.py::string methods`, `tests/progseq/matrix/test_m_strings.py::chained string method calls` | Op-model: Py, SV yes; |
| DT-STR.6,8,9 | `find_all()`, `split()`, `chars()` (return lists) | 7.6.3 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_string_list_conversions`, `tests/progseq/matrix/test_m_strings.py::string methods that return a list`, `tests/progseq/matrix/test_m_strings.py::find_all and chars return a list` |  |
| DT-STR.10 | `join()` and `str_from_chars()` | 7.9.2.2, 7.9.3.2 | yes | no | `tests/unit/integration/test_bc_lists.py::test_string_list_conversions`, `tests/unit/integration/test_bc_lists.py::test_array_conversions`, `tests/progseq/matrix/test_m_strings.py::join and str_from_chars of an array` | bc: on lists and arrays (an array element keeps its low 8 bits in `str_from_chars`). Op-model: C, C++ refused; Py, SV strict xfail M3 (arrays). |

### 7.7 Chandles

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-CHND.1 | Default null; `==`/`!=` with `null` | 7.7 | yes | untested | `tests/unit/integration/test_bc_chandle.py::test_chandle_round_trips_through_imports` | Op-model passes `addr_handle_t` (a `typedef chandle`) as every matrix constructor's parameter, but never tests a plain chandle's default or `null`. |
| DT-CHND.2 | `rand chandle` is an error | 7.1, 7.7 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a rand chandle field`, `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_check` |  |
| DT-CHND.3 | Chandle from an import, stored in a local or struct field, passed back | 7.7.2 | yes | untested | `tests/unit/integration/test_bc_chandle.py::test_chandle_round_trips_through_imports` | |
| DT-CHND.4 | Casts to and from chandle are errors | 7.12 | refused | refused | `tests/progseq/matrix/test_m_bool_enum_cast.py::a cast to chandle is refused`, `tests/progseq/matrix/test_m_bool_enum_cast.py::casts from a chandle or a struct, or to a struct, are refused` |  |

### 7.8 Structs

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-STRUCT.1 | Fields, defaults, initializers (an initializer reads its own struct) | 7.8 | yes | yes | `types.struct.fields.001`, `tests/unit/integration/test_bc_struct_values.py::test_a_local_takes_its_fields_initial_values`, `tests/unit/integration/test_bc_struct_values.py::test_a_struct_field_initializer_reads_its_own_struct` |  |
| DT-STRUCT.2 | Nested structs | 7.8 | yes | yes | `types.struct.fields.001`, `tests/unit/integration/test_bc_struct_values.py::test_a_nested_struct_assigns_as_a_value` |  |
| DT-STRUCT.3 | Inheritance `struct D : B` | 7.8, 17.1 | yes | yes | `tests/progseq/matrix/test_m_struct.py::a derived struct's inherited members` | |
| DT-STRUCT.4 | Assignment copies deeply; `==`/`!=` compare by value | 7.8, 8.3, 8.5.3 | yes | yes | `types.struct.copy.001`, `tests/unit/integration/test_bc_struct_values.py::test_assignment_copies_deeply`, `tests/unit/integration/test_bc_struct_compare.py::test_not_equal_is_any_scalar_differing` |  |
| DT-STRUCT.5 | A derived struct assigned to, or passed as, its base | 8.3, 20.3.2 | yes | no | `tests/progseq/matrix/test_m_struct.py::a derived struct assigned to a base`, `tests/progseq/matrix/test_m_struct.py::a derived struct passed for a base parameter` (pyvm, native); `tests/unit/integration/test_bc_struct_values.py::test_a_derived_struct_is_its_base` | bc: the base's leaves are a prefix of the derived layout, moved when the type derives from the base (P3 3b). Op-model: strict xfails (W31); only Py passes the assignment case. |
| DT-STRUCT.8 | `rand` fields and constraints, including the base's | 7.8, 13.4.1 | yes | n/a | `tests/unit/integration/test_bc_struct_values.py::test_a_rand_struct_attribute_solves_each_leaf_under_its_types_constraints`, `comp.attr.struct.001` |  |
| DT-STRUCT.9 | Exec blocks in structs (`pre_solve`, `post_solve`) | 7.8, 20.1.2 | yes | n/a | `tests/unit/integration/test_struct_exec_blocks.py::test_struct_solve_execs_run_top_down`, `tests/unit/integration/test_struct_exec_blocks.py::test_pre_solve_sets_what_the_solver_reads`, `tests/unit/integration/test_bc_struct_values.py::test_a_struct_exec_block_runs`, `tests/progseq/matrix/test_m_struct.py::exec body in a struct` | bc runs a struct attribute's blocks with its action's, top-down in field order (16.4.12 a, e), and a `randomize` target's around its solve. `exec body` in a struct is an error everywhere. Op-model runs no solve execs. |
| DT-STRUCT.13 | `static const` struct | 7.1 | yes | yes | `tests/progseq/matrix/test_m_struct.py::a static const struct in a package`, `tests/progseq/matrix/test_m_struct.py::a static const struct in a component` | |
| DT-STRUCT.14 | `extend struct` adds fields | 7.8, 17.2 | yes | yes | `tests/progseq/matrix/test_m_struct.py::an extended struct`, `tests/unit/integration/test_extend_struct.py::test_extend_struct_fields_merged` | |
| DT-STRUCT.15 | Fields are plain data: a `ref` field in a struct is an error | 7.8, 7.10.1 a | refused | refused | `tests/progseq/matrix/test_m_struct.py::a ref member of a struct`, `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_collection_and_reference_checks` |  |
| DT-STRUCT.17 | A struct where a scalar is needed is an error | 7.8 | refused | untested | `tests/unit/integration/test_bc_struct_values.py::test_a_struct_where_a_scalar_is_needed_is_an_error` | Front end for operators (PSS131); bc for `%u` of a struct. |

### 7.9 Collections

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| COL.1 | Collections hold elements by value (a pushed value is copied) | 7.9.1 Ex 13 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_nested_collections`, `tests/progseq/matrix/test_m_refusals.py::list delete, insert and shuffle, and storage by value` | Op-model refuses list, map and set throughout (`tests/progseq/matrix/test_m_refusals.py::a list`, `::a map`, `::a set`). |
| COL.2 | Methods that change a collection are errors in constraints and activities | 7.9.1 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a list-changing method in a constraint`, `packages/pssparser/tests/python/parsing/test_misc_lrm_checks.py::test_collection_and_reference_checks` | Front end (PSS148). |
| COL.3 | Nested collections (`list<list<int>>`, `set<list<int>>`, `map<string, list<int>>`) | 7.9.1 Ex 14 | partial | refused | `tests/unit/integration/test_bc_lists.py::test_nested_collections`, `tests/unit/integration/test_bc_lists.py::test_map_keyed_by_a_list`, `tests/progseq/matrix/test_m_refusals.py::a map of lists` | bc (pyvm; the C engine has no heap yet): lists of lists, sets of lists, maps of lists, and a map keyed by a list (held by value, compared by contents; literal and named keys, `in keys()`, `delete`, foreach) run (3h3). The front end does not type a foreach map key that is a list (`foreach (m[k]) k.size()`: "root ref-path element k is not a composite scope"); copy it to a local first. The matrix case stays refused: op-model-c refuses a map of lists (ruling R4). |
| COL.4 | Collections as struct, action and component fields | 7.9 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_collections_as_struct_fields`, `tests/unit/integration/test_bc_lists.py::test_collections_as_action_and_component_fields`, `tests/progseq/matrix/test_m_refusals.py::a struct with a list field passed by handle` |  |
| COL.5 | List, map or set of structs | 7.9 | partial | refused | `tests/unit/integration/test_bc_lists.py::test_collections_of_structs`, `tests/unit/integration/test_bc_heap_refuse.py::test_a_collection_is_refused_at_its_line`, `tests/progseq/matrix/test_m_refusals.py::foreach over a list of structs writing an element's field` | Arrays of structs work (DT-ARR.14). bc (pyvm; the C engine has no heap yet) holds a struct element by value as a nested list of its leaves: push, insert, `l[i].f` read and write, whole-element copy, foreach, `==`, `in`, map values and sets (3h2). Refused, located: a struct with a string or collection field, a struct map key, and `pop_front`/`pop_back`/`delete` returning a struct. op-model not rechecked. |
| DT-ARR.1 | `int a[N]` and `array<int,N>` are one type | 7.9.2 Ex 15 | yes | yes | `tests/progseq/matrix/test_m_array.py::the two array syntaxes are one type`, `tests/unit/integration/test_bc_data_arrays.py::test_a_local_array` | |
| DT-ARR.2 | Multi-dimensional arrays | 7.9.2 | yes | yes | `tests/unit/integration/test_bc_data_arrays.py::test_two_dimensions`, `tests/progseq/matrix/test_m_array.py::array copies and rows of a two-dimensional array` | |
| DT-ARR.3 | Elements default to the element type's default | 7.9.1 | yes | yes | `tests/unit/integration/test_bc_data_arrays.py::test_array_literals_assign_every_element`, `tests/progseq/matrix/test_m_array.py::array initializers` | See EX-LIT.12a for the length check. |
| DT-ARR.4 | Index read and write, run-time index; out of bounds is a run-time error | 7.9.2.1, 8.6.2 | yes | partial | `types.array.index.001`, `types.array.oob.001`, `tests/unit/integration/test_bc_data_arrays.py::test_a_run_time_index_reads_and_writes`, `tests/unit/integration/test_bc_data_arrays.py::test_a_run_time_index_out_of_bounds_is_a_run_time_error` | Op-model: index yes; the out-of-bounds error has no PSS location on py and sv (corpus UNLOCATED). |
| DT-ARR.5 | Assignment copies | 7.9.2.1 | yes | yes | `tests/unit/integration/test_bc_data_arrays.py::test_an_array_assignment_copies_every_element`, `tests/progseq/matrix/test_m_array.py::array copies and rows of a two-dimensional array` |  |
| DT-ARR.6 | `==`/`!=` element by element; different lengths are an error | 7.9.2.1 | yes | yes | `tests/progseq/matrix/test_m_array.py::array equality`, `tests/unit/integration/test_bc_data_arrays.py::test_component_array_initializers_and_literal_compare`, `tests/progseq/matrix/test_m_array.py::an array compared with a literal of another length` | |
| DT-ARR.7 | `in` an array (slices are 3.1 NEW, see `b-expressions.md`) | 7.9.2.1 | yes | yes | `types.array.index.001`, `tests/unit/integration/test_bc_data_arrays.py::test_in_value_lists_arrays_and_slices`, `tests/progseq/matrix/test_m_array.py::in over an array` |  |
| DT-ARR.9 | `size()` (a constant) | 7.9.2.2 | yes | yes | `types.array.index.001`, `tests/unit/integration/test_bc_data_arrays.py::test_size_and_sum`, `tests/progseq/matrix/test_m_array.py::size and sum of an array` | `size()` of a two-dimensional `foreach` row is a strict xfail everywhere (`tests/progseq/matrix/test_m_array.py::size of a foreach row`, M6). |
| DT-ARR.10 | `sum()` (int for integers, float64 for floats) | 7.9.2.2 T8 | yes | yes | `types.array.index.001`, `tests/unit/integration/test_bc_data_arrays.py::test_size_and_sum`, `tests/progseq/matrix/test_m_array.py::size and sum of an array`, `tests/progseq/matrix/test_m_float.py::sum of a float array` | A float array sums as float64 on all six (3h1). |
| DT-ARR.11-12 | Array `join()`, `str_from_chars()` | 7.9.2.2 | yes | no | `tests/unit/integration/test_bc_lists.py::test_array_conversions`, `tests/progseq/matrix/test_m_strings.py::join and str_from_chars of an array` | See DT-STR.10. |
| DT-ARR.13 | Array `to_list()`, `to_set()` | 7.9.2.2 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_array_conversions`, `tests/progseq/matrix/test_m_refusals.py::collection conversions` | bc: runs (3h1). Op-model refuses collection locals. |
| DT-ARR.14 | Arrays of structs | 7.9.2.3 | yes | yes | `tests/unit/integration/test_bc_data_arrays.py::test_struct_elements_and_their_fields`, `tests/progseq/matrix/test_m_struct.py::struct defaults in array elements` | |
| DT-ARR.17 | `rand` arrays | 7.9 | yes | n/a | `tests/unit/integration/test_bc_data_arrays.py::test_rand_array_elements_are_solved` | Constraints over them are in `e-constraints-inference.md`. |
| DT-ARR.18 | Array parameter (by handle) and result | 20.3.2 | yes | partial | `tests/unit/integration/test_bc_lists.py::test_a_collection_parameter_is_the_callers`, `tests/progseq/matrix/test_m_array.py::an array parameter`, `tests/progseq/matrix/test_m_array.py::an array literal as an argument and as a result` | Op-model: Py yes; C, C++, SV refused. bc: an array parameter is the caller's (1o); an array result is a copy, also through a typedef (3c). |
| DT-ARR.19 | Element types: enums, strings | 7.9 | partial | partial | `tests/progseq/matrix/test_m_array.py::local arrays: enum elements, two dimensions, copied structs`, `tests/progseq/matrix/test_m_strings.py::an array of strings` | bc: enum elements yes; string elements probe only. Op-model: string arrays Py, SV yes; C, C++ refused. |
| DT-LIST.1-5 | List declaration, literal, `[]`, `=`, `==`/`!=`, `in`, `size()`, `clear()` | 7.9.3 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_list_methods_index_in_eq_foreach`, `types.list.methods.001`, `tests/progseq/matrix/test_m_refusals.py::a list` |  |
| DT-LIST.6-8 | `delete`, `insert`, `push_front`/`push_back`, `pop_front`/`pop_back` | 7.9.3.2 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_list_methods_index_in_eq_foreach`, `types.list.methods.001`, `tests/progseq/matrix/test_m_refusals.py::list delete, insert and shuffle, and storage by value` |  |
| DT-LIST.9 | List `join`, `str_from_chars`, `to_set`; set `to_list` | 7.9.3.2 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_string_list_conversions`, `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`, `tests/progseq/matrix/test_m_refusals.py::collection conversions` |  |
| DT-LIST.10 | `shuffle()` | 7.9.3.2 | untested | refused | `tests/progseq/matrix/test_m_refusals.py::list delete, insert and shuffle, and storage by value` | Probe: bc keeps size and sum. |
| DT-LIST.13 | List randomization: elements solved, size fixed | 7.9.3.4 | yes | n/a | `tests/unit/integration/test_bc_lists.py::test_rand_list_foreach_bounds_each_element`, `tests/unit/integration/test_bc_lists.py::test_c_engine_refuses_rand_list`, `constraint.list_rand.001` | `rand list<string>` is refused (`tests/unit/integration/test_bc_lists.py::test_rand_list_of_strings_is_refused`). |
| DT-LIST.13a | A constraint on `size()` outside a `foreach` over the list is an error | 7.9.3.4 Ex 20 | yes | n/a | `tests/unit/integration/test_bc_accepted_ignored.py::test_list_size_constraint_outside_foreach_is_refused` | A located error for a `rand list` field's `size()` in a type's constraint outside a `foreach` over it (pssc `_list_size_refused`); it used to be accepted. Inline `with` constraints are not checked. |
| DT-LIST.14 | A list parameter is a handle to the caller's list | 20.3.2 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_a_collection_parameter_is_the_callers`, `tests/unit/integration/test_bc_lists.py::test_collections_as_function_parameters_and_results`, `tests/progseq/matrix/test_m_refusals.py::a list parameter iterated and grown by the callee` | bc (1o): a list, map, set or array argument that names a collection (a local, a field, an element) is passed by handle; the callee's changes, and a whole replacement, reach the caller, inlined or recursive. The F6.10c test pinned by-value semantics and was rewritten to 20.3.2 (`dbl` now grows the caller's list). A literal or call result is the callee's own. |
| DT-MAP.1-9 | Map literal, `[]` read and write (insert or replace), `insert`, `delete`, `keys()`, `values()`, `size`, `clear`, `=`, order-free `==`, `foreach` | 7.9.4 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`, `types.map_set.methods.001`, `tests/progseq/matrix/test_m_refusals.py::a map`, `tests/progseq/matrix/test_m_refusals.py::map literal, copy, equality and delete` | Reading a missing key (illegal) is untested. |
| DT-MAP.5 | `in` directly on a map is an error | 7.9.4.1 | refused | refused | `tests/progseq/matrix/test_m_neg.py::in directly on a map` | Front end (PSS148). |
| DT-SET.1-5 | Set literal (de-duplicates), `insert` (no-op if present), `delete`, `in`, `==`, `size`, `clear`, `to_list`, `foreach` | 7.9.5 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_maps_and_sets`, `types.map_set.methods.001`, `tests/progseq/matrix/test_m_refusals.py::a set` |  |
| DT-SET.6 | Indexing a set is an error | 7.9.5 | refused | refused | `tests/progseq/matrix/test_m_neg.py::an index of a set` |  |
| DT-MAP.10, DT-SET.7 | `rand map`, `rand set` are errors | 7.9 | refused | refused | `tests/progseq/matrix/test_m_neg.py::a rand map field`, `tests/progseq/matrix/test_m_neg.py::a rand set field` |  |

### 7.10 Reference types

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-REF.1 | `ref C` to a component: local, parameter, result; members reached through it | 7.10.1 a/b | yes | refused | `tests/unit/integration/test_bc_comp_ref.py::test_component_refs_run`, `types.ref.fields.001`, `tests/progseq/matrix/test_m_refusals.py::reference locals, a reference result and a reference in ?:`, `tests/progseq/matrix/test_m_refusals.py::a reference parameter` | Op-model refuses refs by design (corpus FAIL on py, sv). |
| DT-REF.2 | Component-reference fields in components and actions | 7.10.1 a | yes | refused | `tests/unit/integration/test_bc_comp_ref.py::test_component_ref_fields_run`, `tests/unit/integration/test_bc_action_ref_fields.py::test_an_action_ref_field_is_set_by_its_traversal`, `types.ref.fields.001`, `tests/progseq/matrix/test_m_refusals.py::component reference fields` |  |
| DT-REF.3 | Default `null`; `== null`; member access through null is a run-time error | 7.10.1 c/d | yes | refused | `tests/unit/integration/test_bc_comp_ref.py::test_a_member_access_through_null_is_a_run_time_error`, `types.ref.fields.001` |  |
| DT-REF.6 | Upcast implicit; downcast `(ref D)x` gives null when the type differs; an unrelated cast is an error | 7.12.1 f/g | yes | refused | `tests/unit/integration/test_bc_comp_ref.py::test_component_ref_downcast`, `tests/unit/integration/test_bc_comp_ref.py::test_refused`, `tests/progseq/matrix/test_m_refusals.py::a reference downcast` | |
| DT-REF.7 | Collections of references (`list<ref C>`) | 7.10.1 a, Ex 26 | partial | refused | `tests/unit/integration/test_bc_lists.py::test_list_of_component_references`, `tests/unit/integration/test_bc_lists.py::test_component_list_of_references_in_many_instances`, `tests/progseq/matrix/test_m_refusals.py::a list of references and a register reference parameter` | bc (pyvm): a list or map of `ref C` runs (3h4): push, foreach, an index, a call and `==` through an element, a component's list. A component's list read in an action of a component with several instances is refused with a location, as a `ref` field is. The matrix case stays refused: op-model-c refuses the register reference parameter. |
| DT-REF.12 | References to action, flow and resource object types (locals, parameters) | 7.10.1 a | untested | untested | — | Flow-object and claim reference fields are in `c-model-structure.md`. |

### 7.11 User-defined types (typedef)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-TYPEDEF.1 | Scalar typedef behaves as its type | 7.11 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a package typedef` | |
| DT-TYPEDEF.2 | Typedef of a struct or array, as a parameter and result type | 7.1, 7.11 | yes | yes | `tests/progseq/matrix/test_m_struct.py::typedefs of a struct and an array`; `tests/unit/integration/test_bc_struct_values.py::test_a_typedef_array_is_returned_by_value` | bc: runs on pyvm and native (3c). Probe: `typedef list<int>` and `typedef s` locals work on bc. |
| DT-TYPEDEF.3 | Cast to a typedef | 7.12.1 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::casts to typedefs` | |
| DT-TYPEDEF.4 | Typedef inside a component or struct | 7.8.1, 7.11 | yes | yes | `tests/progseq/matrix/test_m_ints.py::a typedef in a component and in a struct` | Every back end. A use resolves to the declaration it links to, so two scopes' typedefs of one name stay apart; also registered as `<scope>::<name>`. |

### 7.12 Data type conversion (casts)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| DT-CAST.1 | Numeric to numeric: widen, narrow, reinterpret sign | 7.12.1 d | yes | yes | `types.bitpack.001`, `types.cast.constraint.001`, `tests/unit/integration/test_bc_constraint_casts.py::test_narrowing_cast_keeps_the_low_bits`, `tests/progseq/matrix/test_m_bool_enum_cast.py::size, sign and bool casts` | |
| DT-CAST.2 | To and from `bool` | 7.12.1 b | yes | yes | see DT-BOOL.3 |  |
| DT-CAST.3 | To an enum | 7.12.1 e | yes | yes | `types.enum.values.001`, `tests/progseq/matrix/test_m_bool_enum_cast.py::enum values and casts to and from an integer` |  |
| DT-CAST.4 | Float to int and back | 7.12, 8.7.2 | yes | yes | see DT-FP.5 |  |
| DT-CAST.5 | Precedence: a cast binds tighter than binary operators | 8.4.1 | yes | yes | `proc.expr.cast.precedence.001`, `tests/progseq/matrix/test_m_ints.py::precedence and associativity` |  |
| DT-CAST.6 | A cast gives the expected type (`(color_e)RED`); an integer cast gives none | 7.12, 8.4.3 | yes | yes | `tests/progseq/matrix/test_m_bool_enum_cast.py::an unqualified item under an enum cast`, `tests/progseq/matrix/test_m_bool_enum_cast.py::an unqualified item under an integer cast is refused` | |
| DT-CAST.7 | Casts from or to string, struct, chandle are errors | 7.12.1 a | refused | refused | `tests/progseq/matrix/test_m_bool_enum_cast.py::a cast from a string is refused`, `tests/progseq/matrix/test_m_bool_enum_cast.py::casts from a chandle or a struct, or to a struct, are refused` |  |
| DT-CAST.8 | No explicit cast needed between numeric types | 7.12.1 c | yes | yes | `tests/progseq/matrix/test_m_ints.py::the target width in assignment-like contexts`, `tests/progseq/matrix/test_m_ints.py::extension follows the source's sign` | |
| DT-CAST.9 | Reference casts | 7.12.1 f/g | yes | refused | see DT-REF.6 |  |

### 7.13 Annotation types (3.1 NEW)

Annotations are metadata: the front end checks them and ast2ir records them on
the IR (`Base.annotations`); nothing executes them. Rows are `yes` on every
column when the front end and IR are tested.

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| ANN.1 | **NEW** `annotation` declaration in a package: plain-data attributes with defaults | 7.13 | yes | yes | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_annotation_declaration_basic`, `tests/unit/test_annotations.py::test_component_annotation_has_every_field` |  |
| ANN.2 | Declaration outside a package is an error | 7.13 b | refused | refused | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_annotation_declared_outside_package_scope_is_error` |  |
| ANN.3 | Annotation inheritance (`: base`) and template parameters | 7.13 | yes | yes | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_annotation_declaration_with_super_and_params`, `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_inherited_annotation_field_is_accepted`, `packages/pssparser/tests/python/parsing/test_annotation_values.py::test_explicit_default_inherited_and_extended_values` |  |
| ANN.4 | `extend annotation` | 7.13 c | yes | yes | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_extend_annotation_basic`, `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_extend_annotation_field_is_accepted` |  |
| ANN.5 | `compile if` in an annotation body | 7.13 | yes | yes | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_annotation_compile_if_in_body` |  |
| ANN.6 | Element annotation `@a {.x = v}` on a component, action, struct, enum, field, function, exec block, import function, type extension | 7.13 | yes | yes | `tests/unit/test_annotations.py::test_field_function_and_nested_declarations`, `tests/unit/test_annotations.py::test_enum_and_its_extension`, `tests/unit/test_annotations.py::test_import_function`, `tests/unit/test_annotations.py::test_merged_exec_blocks_keep_each_blocks_annotations`, `tests/unit/test_annotations.py::test_an_exported_actions_entry_carries_the_actions_annotations` | Annotations on statements are resolved by the front end (`packages/pssparser/tests/python/parsing/test_annotation_attachment.py::test_annotation_on_a_compound_procedural_statement_is_resolved`) but not carried into the IR. Op-model's manifest reports annotations. |
| ANN.7 | Standalone annotation `@a {...};` attaches to the enclosing scope | 7.13 | yes | yes | `tests/unit/test_annotations.py::test_extension_and_standalone_join_the_component`, `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_standalone_annotation_anchors_to_enclosing_scope` |  |
| ANN.8 | An element annotation with nothing after it is an error | 7.13 | refused | refused | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_dangling_annotation_is_error`, `packages/pssparser/tests/python/parsing/test_annotations_lrm.py::test_unattached_annotation_in_a_component_is_reported` |  |
| ANN.9 | Unrecognized annotation types are disregarded | 7.13 | yes | yes | `tests/unit/test_annotations.py::test_unresolved_annotation_type_is_disregarded`, `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_unknown_annotation_type_warns_and_parse_succeeds` |  |
| ANN.10 | Parameter values are constant; an unknown parameter is an error | 7.13 a | refused | refused | `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_non_constant_initializer_rejected`, `packages/pssparser/tests/python/parsing/test_annotations_31.py::test_unknown_annotation_param_is_error` | Constant expressions fold (`tests/unit/test_doc_annotations.py::test_a_constant_expression_parameter_folds`). |
| ANN.11 | Annotations do not change the model | 7.13 | yes | yes | `tests/unit/test_annotations.py::test_equality_ignores_annotations` |  |
| ANN.12 | A tool-defined annotation drives behaviour (`@pssunit_pkg::test` skip/xfail/group) | 7.13 | yes | n/a | `tests/pssunit/test_annotated_suite.py::test_a_skipped_test_is_reported_as_skipped`, `tests/pssunit/test_annotated_suite.py::test_group_selects_only_that_group` | pssunit runs on bc. |

### Combinations

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| AX.1 | Literal typing x constraints (an unsigned literal makes a comparison unsigned) | 4.6.1, 8.7.1 | yes | n/a | `tests/unit/integration/test_bc_literal_types.py::test_literal_type_in_a_constraint`, `types.literal.type.001` |  |
| AX.2 | Collection contents read by a constraint (`x in l`, `l.size()`) | 7.9, 13 | yes | n/a | `tests/unit/integration/test_bc_lists.py::test_constraint_reads_list_contents`, `tests/unit/integration/test_bc_lists.py::test_c_engine_refuses_constraint_over_list` | |
| AX.3 | Strings x collections (`list<string>`, `map<string,int>`, `set<string>`) | 7.6, 7.9 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_list_methods_index_in_eq_foreach`, `tests/unit/integration/test_bc_lists.py::test_maps_and_sets` |  |
| AX.4 | Struct with collection fields: copy, `==`, by-handle parameter | 7.8, 7.9, 20.3.2 | yes | refused | `tests/unit/integration/test_bc_lists.py::test_collections_as_struct_fields`, `tests/progseq/matrix/test_m_refusals.py::a struct with a list field passed by handle` |  |
| AX.5 | Enum x `match` with item sets and default | 7.5, 20.7.10 | yes | yes | `types.enum.match.001` |  |
| AX.6 | String x `match`, with a `-1` result converted to `bit[64]` | 7.6, 20.7.10 | yes | yes | `types.string.match.001` |  |
| AX.7 | Rand enum and struct leaves inside a constraint cone | 7.5, 7.8 | yes | n/a | `tests/unit/integration/test_bc_enum_domain.py::test_enum_in_a_cone`, `tests/unit/integration/test_bc_enum_domain.py::test_enum_in_a_cone_struct_leaf` |  |
| AX.8 | Template struct x randomization (category parameter with a restriction and a constraint over `T`) | 10.3.2, 13 | untested | n/a | — | Probe: `rand my_container_s<>` and `<my_sub2_t>` (Example 75/77) solve on bc with the template's constraint in force. |

## 10 Template types

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
| TPL.1 | Template struct with value parameters and defaults; a default may use an earlier parameter | 10.2, 10.3.1 | yes | yes | `tests/progseq/matrix/test_m_ints.py::integer widths from template value parameters`, `tests/progseq/matrix/test_m_struct.py::template struct specializations`, `packages/pssparser/tests/python/linking/test_template_binding.py::test_unsupplied_parameter_takes_declared_default` | |
| TPL.2 | Each distinct argument list is its own type; equal arguments are one type | 10.4 | yes | yes | `tests/unit/ir/test_ir_types.py::test_each_template_specialization_is_its_own_type`, `packages/pssparser/tests/python/linking/test_template_identity.py::test_explicit_argument_equal_to_default_does_not_add_a_specialization` | C names a specialization with its arguments appended (`s_s_4`, ruling R17); a user struct already so named is refused (`tests/unit/ir/test_ir_types.py::test_a_specialization_name_taken_by_a_struct_is_refused`). |
| TPL.3 | Instantiation: `<>` required, positional values, defaults filled, too many/too few arguments are errors | 10.4.1 | yes | yes | `packages/pssparser/tests/python/errors/test_template_errors.py::test_bare_use_of_a_generic_is_reported`, `packages/pssparser/tests/python/errors/test_template_errors.py::test_too_many_arguments_is_reported`, `packages/pssparser/tests/python/errors/test_template_errors.py::test_no_arguments_where_none_default_is_reported`, `packages/pssparser/tests/python/linking/test_template_binding.py::test_explicit_argument_overrides_default` | Front end. |
| TPL.4 | Type parameters: `type T`, category (`struct T`, `buffer B`, ...), restriction (`: base_t`), defaults; a value for a type parameter and a violated restriction are errors | 10.3.2 | yes | yes | `packages/pssparser/tests/python/parsing/test_type_categories_31.py::test_every_category_is_accepted_as_a_template_parameter`, `packages/pssparser/tests/python/errors/test_template_errors.py::test_category_restriction_violation_is_reported`, `packages/pssparser/tests/python/errors/test_template_errors.py::test_a_default_violating_the_restriction_is_reported`, `packages/pssparser/tests/python/errors/test_template_errors.py::test_value_supplied_for_a_type_parameter_is_reported` | Front end checks only; see TPL.5-6 for what runs. |
| TPL.5 | Template struct whose field is typed by a type parameter | 10.3.2 | partial | partial | `tests/progseq/matrix/test_m_struct.py::a template struct field typed by a type parameter`, `tests/unit/test_located_features.py::test_refusal_is_located[TPL.5-action]` | Struct: every back end; a built-in argument names the specialization by its type (`box_s<bit[4]>` is `box_s_bit4`, `box_s<int>` `box_s_int32`), a struct argument by its name. A generic action is refused at its declaration ("pssc does not specialize action templates yet"). |
| TPL.6 | Template parameter as the base type (`struct C<struct T> : T`) | 10.3.2 Ex 76 | refused | untested | `tests/unit/test_located_features.py::test_refusal_is_located[TPL.6]` | bc refuses it at the struct's declaration ("type 'T' is not known to the layout"; the base type now carries the struct's location). |
| TPL.7 | Template component whose type parameter is its base (`component W<component T> : T`) | 10.3.2 | yes | untested | `tests/unit/integration/test_bc_action_ref_fields.py::test_a_register_reference_reaches_its_register` | The pssunit fixture shape. |
| TPL.8 | Template component and action instantiated and traversed (`my_comp1_c<64> c;`, `do my_comp1_c<64>::my_action2_a<>;`) | 10.4, Ex 78 | untested | untested | `packages/pssparser/tests/python/parsing/test_template_declarations.py::test_generic_action_specializes` (front end) | Probe: runs on bc when no parameter is read. `do my_comp1_c<32>::my_action2_a<9>;` (a value argument on the action) fails to parse ("is not an action type"). |
| TPL.9 | A value parameter read inside a template component's or action's body | 10.3.1 a | refused | refused | `tests/unit/test_located_features.py::test_refusal_is_located[TPL.9-action]` | A generic action is refused at its declaration, traversed or not ("pssc does not specialize action templates yet"); a template component reading a value parameter in its body is refused there (`unresolved reference 'W'`), since a component specialized by values alone stays the template (`test_refusal_is_located[TPL.9-component]`). Struct templates are not affected (TPL.1). |
| TPL.10 | A template parameter is not visible in a subtype | 10.3 | yes | yes | `packages/pssparser/tests/python/linking/test_template_specialization_semantics.py::test_a_base_types_template_parameter_is_not_visible_in_a_subtype` | Front end. |
| TPL.11 | Extending a template type reaches every specialization | 10, 17.2 | yes | yes | `packages/pssparser/tests/python/linking/test_template_extensions.py::test_the_extension_reaches_every_specialization` | Front end only; nothing runs an extended template. |
| TPL.12 | Declaration rules: defaults must come last; a value parameter may not be `chandle`; a `>` in a default needs parentheses | 10.3 | yes | yes | `tests/unit/integration/test_bc_template_decl.py` | Each refused at the parameter's line (pssc `ast2ir.py` `_template_decl_refused`; the `>` rule reads the source text, as the parser keeps no parentheses). Probe before: all three accepted. |
| TPL.13 | Restrictions: no generic root component or root action; no template type in an import or export signature | 10.5 | no | no | — | Probe: a generic root action runs on bc; a generic root component and a template parameter type on an import are accepted. |
| TPL.14 | Core-library templates (`reg_c<...>`, `packed_s<>`, `sizeof_s<>`) | 10, 21 | yes | yes | `packages/pssparser/tests/python/linking/test_template_corelib.py::test_a_register_group_of_parameterized_registers_links` | Behaviour is in `i-memory-registers.md`. |

### Gaps

- **Front end:** `do C<32>::A<9>;` does not parse (TPL.8);
  10.5 restrictions (TPL.13) are not enforced.
- **Templates on bc:** a generic action is refused at its declaration (TPL.5,
  TPL.9), and a value parameter read in a template component's body is refused
  there (TPL.9); a parameter as base type (TPL.6, unlocated) does not run.
  Struct templates run with value parameters and with type parameters,
  built-in or struct (TPL.5).
- **3.1 NEW formatted strings (EX-TQS):** refused everywhere in string
  expressions; a constant one is refused at its declaration.
- **bc `no` with a located lowering error but no test:** integers wider than
  64 bits (DT-INT.4a), array `to_list`/`to_set`/`join`/`str_from_chars`
  (DT-ARR.11-13), `list<ref C>` (DT-REF.7).
- **`untested` on bc (works in probe):** escaped identifiers with punctuation
  (LEX.4), `{}` (EX-LIT.11), last-key-wins in a map literal, `shuffle()`,
  array parameters and results, string arrays, `rand E in [..]`, enum-to-enum
  casts, typedefs of aggregates, template struct randomization (AX.8),
  traversing template actions (TPL.8).
- **Untested everywhere:** 4-state values through imports (DT-INT.8), string
  domains (DT-STR.2), enum base-type checks (DT-ENUM.3a, located in probe),
  `sum()` of a float array, reading a missing map key, refs to action and
  flow-object types (DT-REF.12).
- **Op-model:** escaped identifiers with punctuation produce invalid Python and
  SV (LEX.4); float NaN/infinity output differs (DT-FP.8); derived-to-base
  struct use fails (DT-STRUCT.5); array `join`/`str_from_chars` fail on Py/SV
  (M3).
- `pssc run` refuses floats (located) while `pssc test` accepts them
  (DT-FP.1).
