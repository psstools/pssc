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
| 1a unique slice | CS.25, EX-IN.12 | |
| 1b struct literal `==` in constraints | EX-CON.11, EX-CTX.3 | |
| 1c named constraint shadowing | CS.6, INH.7 | |
| 1d label paths into named sub-activities | ACT-NAME.3 | |
| 1e input equality is object identity | INF.10 | |
| 1f `replicate` in `select` | ACT-REP.7, ACT-X.14 | |
| 1g activity `match` picks at random | ACT-CF.16 | |
| 1h traverse-once rule | ACT-TRAV.12 | |
| 1i fine-grained join scope | ACT-JOIN.7 | |
| 1j string default | DT-STR.1 | |
| 1k shift by width or more | EX-SHIFT.4 | |
| 1l procedural `match` common type | ST-MATCH.9 | |
| 1m `sub=true` handles | DT-ADDR.2s, DT-ADDR.3s | |
| 1n import `output`/`inout` | FN-IMPORT.4 | |
| 1o collections by handle | DT-LIST.14, FN-PARAM.2a | |
| 1p polymorphic `comp.f()`, non-virtual statics | INH.9, FN-VIRT.5, INH.10 | |
| 1q op-model-py type override | OVR.5 | |
| 1r coverage defects | COV-BIN.4, COV-BIN.6, COV-X.5, COV-CP.6 | |
| 1s coverage refusals | COV-SMP.2, COV-SMP.3, COV-COL.2 | |
| 1t accepted-and-ignored checks | ACT-CF.12, DT-LIST.13a, RZ.4, RZ.23 | |
| 1z P1 close: suites, survey section empty | -- | |
| 2a locate every failure | see step | |
| 2b unsized resource pool | POOL.2 | |
| 2c whole handle-array traversal | ACT-HARR.3, ACT-HARR.5 | |
| 2d activity `foreach` over collections | ACT-CF.7 | |
| 2e cross on a variable | COV-X.3 | |
| 2f `super;` in component init blocks | ST-SUPER.1c, INH.13 | |
| 2g `**` and slice membership in constraints | EX-CON.3, EX-CON.7 | |
| 2h type-qualified static call | FN-DECL.2q | |
| 2z P2 close | -- | |
| 3a bit and part select | EX-SEL.1, .2, .4, .5, .6, .7; EX-ASSIGN.9 | |
| 3b derived struct as its base | DT-STRUCT.5, EX-ASSIGN.11, FN-PARAM.4, ST-ASSIGN.4d | |
| 3c struct and array results | FN-DECL.4, FN-DECL.4a, DT-TYPEDEF.2, DT-ARR.18 | |
| 3d aggregate `?:` arms | EX-COND.3, EX-AGG.7, EX-COND.7 | |
| 3e constant `pure` calls | EX-CEXP.2, DT-INT.3 | |
| 3f domain-typed fields | DT-INT.5, DT-ENUM.9 | |
| 3g calls through component and channel arrays | EX-IN.10, EX-IDX.6, FN-CALL.5, INH.8, FN-VIRT.1, FN-VIRT.3, LIB-CHAN.8b | |
| 3h collections | COL.3, COL.5, DT-REF.7, DT-ARR.10-13, DT-STR.10 | |
| 3i strings | DT-STR.15, DT-STR.2, LIB-MSG.2, LIB-MSG.4j | |
| 3j declarations | DT-TYPEDEF.4, FN-SOLVE.4, TPL.5, TPL.9 | |
| 3z P3 close | -- | |

## Rules

- **Git.** Never commit or push. Leave the changes in the working tree.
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
