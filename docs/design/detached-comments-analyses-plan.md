# Comment-only statements in analyses: fix, test and release plan

Source: `requests.md` (repo root, untracked, received 2026-11-20, updated
2026-12-01). The requester is a downstream level-2 pssc target, called **the
HAL plugin** here as in `hal-plugin-requests-plan.md`; it sets
`keep_detached_comments = True` on its target class and refuses a component
whose constructor is not `Binding.pure_bindings`. Nothing in this plan or in
the tests it adds names the requester or their model.

The request has three items. Every claim was checked against pssc `ae7dee5`
(main, 2026-12-01).

| # | Item | Found |
|---|---|---|
| U1 | `group_binding._pure()` treats a comment-only statement as impure | **confirmed by running it**: a `//` or `/* */` line on its own after the last `set_handle` makes `pure_bindings` False with `keep_detached_comments=True`; `params` stays right |
| U2 | Every analysis skips comment-only statements, and a test holds it | **six more sites** found by survey (§1); none tested |
| U3 | A release carrying U1 and U2 | main is 80 commits past v0.3.0 and needs unreleased pssparser and zuspec; **pssc 0.4.0 from main, after pssparser 3.7.0 and the release-plan chain** (§5, ruling 1) |

## Status

| Phase | Content | State |
|-------|---------|-------|
| 1 | U1: `_pure()` skips comment-only statements; tests | done (e54010a, merged b485eb9) |
| 2 | U2: one helper, seven sites, the differential test | done (e54010a) |
| 3 | Docs: release notes, AGENTS.md rule | done (e54010a) |
| 4 | U3: release, Route B: pssc 0.4.1 via `release-plan-2026-11.md` Phase 3 (§5, ruling 1) | done: pssc 0.4.1 on PyPI (v0.4.0 tagged, never published), with pssparser 3.7.1 and the zuspec chain |

### Implementation notes (2026-12-02)

- `comments.executable(body)` is used at B1 (`group_binding._pure`), B2/B3
  (`progseq_model._check_offset_fns`, `scalar_offset`, and
  `_OffsetEval.result`, so a note-only `get_offset_of_instance_array` is
  refused as an empty one is), B4/B5 (`export_action`) and B6
  (`sv/lower_progseq._initialize_def`, whose flat path now renders the
  notes after the bindings). B7 (`py/backend.py`) uses `block()`'s rule.
  SV `enter_block` skips a comment-only statement; `effect_seq` puts the
  repeat-while test before the trailing ones.
- `tests/progseq/test_comment_only_analyses.py` (19 tests) runs on c, py
  and sv, not cpp: op-model-cpp lowers no `exec init_down` yet. B7 needs a
  DERIVED class (only then does Python emit `_pss_ctor`); effect_seq needs
  op-model-c with `reg_read_form = "statement"`, and a check of the note's
  position, since stripping notes hides it. An empty `else` holding only a
  note is kept to carry it, by design, so the model's `else` has a statement.
- Calibrated: each of the ten fixes reverted alone fails at least one test
  (B1 2, B2 15, B3 15, B3b 1, B4 1, B5 1, B6 2, B7 7, SV hoist 1,
  effect_seq 2). With all reverted, the B2/B3 refusal stops every compile
  first, which is why each was reverted alone.
- Suites (2026-12-02): `tests/unit` 5243 passed, 2 failed; `tests/progseq`
  3970 passed, 90 failed. Every failure also fails on `ae7dee5` without
  this change (`test_release_zbc_unchanged`, 54 matrix refusals, 5 goldens,
  ...: this venv's sibling packages, not this work). Because goldens
  already fail here, the golden check was done directly: all 10 golden
  configs (94 files) generate byte-identical with and without the change.
  The behavioural and read-order tests AGENTS.md names
  (`test_op_model_behaviour_c`, `test_build_wb_dma_c`, `test_effect_seq`,
  `test_reg_read_form`, `test_hal_fixture`) pass.
- Included at the user's request (2026-12-02): op-model-py's flat
  `_pss_init` was a comment alone for an empty init block, with or without
  the option (a syntax error); `py/backend._suite` is now the one
  `pass` rule for `_pss_ctor`, the per-kind init methods and `_pss_init`.
  Test: `test_op_model_py_init_blocks.py::test_an_empty_block_is_a_method_that_does_nothing`
  (4 flat cases fail without it). Rerun: progseq 3978 passed, the same 90
  baseline failures; goldens byte-identical.
- `test_doc_references` allow-lists this plan (a note being written now).
- `tests/unit/test_group_binding.py` +10 cases (comment placements x kept or
  dropped; an assignment stays impure); `tests/unit/test_comments.py` new.

## 1. What is wrong

### 1.1 Where the statement comes from

ast2ir adds the `StmtPass` with provenance `comment_only` in ONE place,
`_translate_block_children` (`ast2ir.py:5477-5503`), when a `{ }` scope has
trailing detached comments. That function builds every procedural block, so
the statement can end:

- a function body and a constructor (`_translate_exec_scope`);
- every exec block kind (`body`, `init_down`, `init_up`, `pre_solve`,
  `post_solve`) via `_body_exec`;
- each `if` / `else if` clause and the `else`;
- `while`, `repeat`, `repeat … while`, `foreach` bodies and `match` arms;

and three things the word "trailing" hides:

- **a block can be nothing but the comment**: `{ // note }` is `[StmtPass]`,
  so "the body is empty" (`if fn.body:`) is now a different question from
  "the body does nothing";
- **a stand-alone nested `{ }`** merges its statements into the parent's
  list, so its StmtPass lands mid-list;
- **two exec blocks of one kind are merged** (`_add_exec`), so the first
  block's StmtPass sits mid-list too.

Activities, constraint blocks, target-template exec blocks and file scope
never get one.

### 1.2 Sites whose RESULT changes (the bugs)

| # | Site | What goes wrong |
|---|---|---|
| B1 | `targets/group_binding.py:340` `_pure()` | U1. A trailing comment makes the constructor impure. |
| B2 | `targets/progseq_model.py:532` | `fn.body and fn.name in _REG_OFFSET_FNS…`: an offset function whose body is only a comment counts as implemented, so the "implements `get_offset_of_path`" / "implements all three" refusals can fire wrongly. |
| B3 | `targets/progseq_model.py:584`, `:638` | `get_offset_of_instance { // note }` runs `_OffsetEval`; `StmtPass` is `_FELL_OFF`, `result()` is None, and the build refuses "declares no instance named …" instead of falling back to the dense layout. |
| B4 | `targets/export_action.py:213` | `exec pre_solve { // note }` is refused as "has exec pre_solve". |
| B5 | `targets/export_action.py:229` `_is_marker` | A marker action whose exec block holds only a comment stops being a marker; `_chain` raises "not an action of the model". |
| B6 | `targets/sv/lower_progseq.py:2628` `if ctor.body:` | A constructor of only a comment takes the `_CtorEmitter` path, which renders the comment and never binds the groups to the first argument: unbound groups, a wrong address. |
| B7 | `targets/py/backend.py:752-753` | `lines += body or ["        pass"]` tests rendered lines; a constructor of only a comment and no groups renders as `#` lines alone: a Python syntax error. `py/lower_progseq.py` `block()` already does this right. |

### 1.3 Sites whose OUTPUT changes but stays correct (fixed here, ruling 2)

- `targets/sv/lower_progseq.py:528-535` `enter_block`: a mid-list StmtPass
  sets `seen_stmt`, so later declarations are hoisted. Correct SV, different
  text.
- `targets/effect_seq.py:355-356` `visit_StmtRepeatWhile`: the until-test is
  appended after the trailing comment, so the comment is no longer last.
- Legacy SV target, `targets/sv/lower_components.py:135` and
  `targets/sv/context.py:140`: a comment-only function is lowered instead of
  skipped. Arguably more correct; leave it, note it.

### 1.4 Checked and safe

`_OffsetEval` maps `StmtPass` to `_FELL_OFF`; `body_kinds` (every emitter
renders `StmtPass`); `executors.py`, `reg_rmw.py`, `sw_tgt.py`,
`c/lower_progseq.py:1793`, `bc_session.py` look only for specific kinds;
`state_uses`, `field_writes`, `int_width`, `reserved_access`,
`array_literal`, `c_names`, `index_bounds`, `match_width`, `match_overlap`,
`comp_inherit`, `action_inherit`, `export_action._has_super`,
`reg_value_locals`, `effect_seq._Sequencer`, `body_walker` scans and
`sv/lower_api_types` are generic walks that see a no-op. The two emitters
(`body_walker.py:478`, `cpp/lower_progseq.py:1173`) already skip it; they are
the only callers of `is_comment_only` today. Constraint code never receives
one. C and C++ constructor emission is fine.

Tests that turn `keep_detached_comments` on today
(`tests/progseq/test_comment_ir.py`, `test_comment_propagation.py`,
`test_body_walker.py`, `test_emitter_kind_registry.py`) cover rendering only:
no constructor, offset function, solve exec, marker action, nested `{ }`,
merged exec blocks or `repeat … while` carries a detached comment, so none of
B1–B7 is caught.

## 2. Phase 1 — U1

**Change** (`targets/group_binding.py`, `_pure`): import `is_comment_only`
from `.comments` and `continue` on it before the `StmtExpr` test. Nothing
else in `group_binding` inspects a body by position (`_set_handle_paths`,
`walk` are generic).

**Tests** (`tests/unit/test_group_binding.py`; `_model()` gains a
`keep_detached_comments` keyword, default False, passed to
`driver.translate`):

- `test_a_trailing_comment_keeps_the_constructor_pure`: parametrized over
  `// a comment` and `/* a comment */` after the last `set_handle`;
  `pure_bindings` is True and `params` equals the comment-free model's.
- `test_a_comment_does_not_make_an_assignment_pure`: a constructor with an
  assignment is impure with and without the trailing comment.
- The same two placements before the first call and at the end of a call
  line, as a regression guard (they pass today).

The repro script that confirmed U1 is in this session's scratch only; the
tests replace it.

## 3. Phase 2 — U2

### 3.1 One helper, not seven `if`s

Add to `targets/comments.py`, next to `is_comment_only`:

```python
def executable(body) -> list:
    """*body* without its comment-only statements: what an analysis asks
    about. An emitter renders ``body`` itself."""
```

and state the rule in its docstring: an analysis that tests a body by
TYPE or POSITION (`body[0]`, `body[-1]`, `len`, truthiness, "every statement
is a …") asks `executable(body)`. Then:

| Site | Fix |
|---|---|
| B1 | `for st in executable(ctor.body)` (or the `continue`; either way through the helper's rule) |
| B2, B3 | `executable(fn.body)` in the three truthiness tests; a comment-only offset function is ABSENT (ruling 3): it falls back to the dense layout, as an undeclared one does |
| B4, B5 | `executable(fn.body)` in both comprehensions |
| B6 | `if executable(ctor.body):`; the flat path must still render the comment (check what the flat path does with `ctor.body`; if it drops the body, render `comment_lines` of the comment-only statements there) |
| B7 | replace the line test with `block()`'s rule, or call `block()`; a suite of only comments gets `pass` |
| §1.3 `enter_block` | `seen_stmt` ignores a comment-only statement |
| §1.3 `effect_seq` | insert the until-test before the trailing comment-only statements, so the comment stays last |

Do not change ast2ir (dropping the statement would lose the comment, which
is the feature) and do not teach `_OffsetEval` or emitters anything new.

### 3.2 The differential test (the request's "test matters more")

New `tests/progseq/test_comment_only_analyses.py`. One generic PSS model (no
requester vocabulary) exercising every block kind of §1.1 with a detached
trailing comment, written twice from one template: with the comment lines
and without. The template has a slot for a comment in each of:

- a target function body; the constructor (after the last `set_handle`, and
  a variant whose constructor is ONLY a comment, binding its one group
  implicitly); each exec kind; `if`, `else if`, `else`; `while`, `repeat`,
  `repeat … while`, `foreach`; a `match` arm; a nested `{ }` mid-body; two
  `exec body` blocks of one kind (merged); an empty clause holding only a
  note;
- a register group with `get_offset_of_instance { // note }` (B3) and one
  with a real offset function ending in a comment;
- an action with `exec pre_solve { // note }` (B4) and a package-scope marker
  action with a comment-only exec block (B5).

Compile both with `keep_detached_comments=True` (the comment-free one gets
no StmtPass either way) and assert, for the `OpModel`:

1. `bindings` (every `Binding`: `params`, `pure_bindings`, conflicts) equal;
2. `collect_accessors` offsets and strides equal;
3. export entries (`EntryPoint.functions` names, markers) equal;
4. `state_uses(fn)` equal for every operation;
5. `--emit-manifest` JSON byte-identical (the manifest carries no comments,
   so it is the single strongest check and costs one line);
6. every op-model target generates, and C compiles, Python imports and SV
   passes the Verilator lint used by `trace_harness` (B6 and B7 fail here,
   not in 1–5);
7. the generated text with comment lines removed is identical to the
   comment-free build's (catches §1.3 drift and anything the survey
   missed, for every target at once). Both §1.3 sites are fixed in this
   change (ruling 2), so this holds with no xfail.

Each B1–B7 is marked `covers=` in the test's docstring so the row can be
checked off. Before the fixes land, run the test once to see B1–B7 fail
(the agent's analysis says each will; the request wants that shown, not
assumed) and record the failing set in this plan's status line.

### 3.3 Keeping it fixed

- A unit test in `tests/unit/test_comments.py`: `executable` drops exactly
  the comment-only statements and keeps order; `is_comment_only` is false
  for a plain `StmtPass`.
- `tests/progseq/test_emitter_kind_registry.py` already pins that every
  emitter renders `StmtPass`; no change.
- There is no reliable grep for "truthiness of a body", so the guard is the
  differential test plus the rule in `comments.py` and AGENTS.md (§4.2).
  A new analysis that forgets the helper fails assertion 1–5 or 7 above.

### 3.4 Suites to run

```
direnv exec . packages/python/bin/python -m pytest tests/unit -q > unit.log 2>&1
direnv exec . packages/python/bin/python -m pytest tests/progseq -q > progseq.log 2>&1
```

Goldens must be unchanged: no golden config keeps detached comments, so a
golden diff means a fix leaked into default output. Also
`tests/unit/test_group_binding.py`, `test_comment_propagation.py`,
`test_export_action*.py`, `test_sv_*ctor*` and the Python driver tests, which
touch the sites changed.

## 4. Phase 3 — docs

- `docs/release-notes.md`: a **Fixes** entry under the next release: "A
  detached comment at the end of a block no longer changes an analysis":
  constructor purity (`pure_bindings`), offset-function detection, solve
  exec and marker-action detection, SV constructor binding, Python `pass`.
  Say that only compiles with `--keep-detached-comments` (or a target
  setting it) were affected, so default output is unchanged.
- `AGENTS.md`, in the "One body walk, three renderings" section after the
  comment-only paragraph: one sentence: an analysis that tests a body by
  type or position asks `comments.executable(body)`, never `fn.body`
  itself; `test_comment_only_analyses.py` holds it on every target.
- `docs/custom-generator-styles.md`: only if it shows a body inspection in a
  quoted block (it quotes source files; check that a quoted file did not
  change shape — `test_doc_examples.py` will say).

## 5. Phase 4 — U3, the release

### 5.1 The facts that decide the route

- pssc main (`ae7dee5`) is **80 commits past v0.3.0**. Those commits depend
  on unreleased dependency work: pssparser past v3.6.0 (`pss_top` resolution
  `a9d910c`, action-declared functions, PSS137 float, bug 36, dist items:
  **8 commits**, GitHub master mirrors Forgejo at `ea57130`), zuspec-ir-core
  past v0.3.0 (**30 commits**, e.g. `DataTypeFloat`), zuspec-be-bc past
  v0.1.1 (39), be-sv (10), rt-eng (10), rt-core (5), be-py (3), solver (2),
  be-sw (2), dv-solve (released 0.5.0 on GitHub/PyPI; Forgejo tags lag).
- `docs/release-plan-2026-11.md` already plans that chain as Phase 3
  (dv-solve 0.6.0 → ir-core 0.4.0 → rt-core → **pssparser 3.7.0** → solver →
  rt-eng → be-py → be-bc → **pssc 0.4.0**). Every checkbox is still open.
- pssparser's version is the tag (CI stamps it); a release is a CHANGELOG
  heading, a tag and nothing else. Its `## Unreleased` lists the action
  functions, LINT412 and PSS137 but **not** the `pss_top` root rule, bug 36
  or the dist-items fix; those entries are missing.
- The requester's fallback: if the release is not out in time, they pin
  0.3.0 and add a 25-line workaround (L1b), then delete it when the pin
  moves.

### 5.2 Two routes (Route B chosen, ruling 1)

**Route A — patch release 0.3.1 from the v0.3.0 tree (not taken).** Branch
`release/0.3.x` from `v0.3.0`, cherry-pick phases 1–3 by hand, BASE 0.3.1,
floors unchanged, no pssparser bump. Rejected: it keeps a second release
line alive, puts the fix on a tree this venv cannot fully test, and goes
against keeping current with main.

**Route B — 0.4.0 from main (chosen).** The fix ships in the release the
release plan already intends, `docs/release-plan-2026-11.md` Phase 3, in its
dependency order (dv-solve 0.6.0 → ir-core 0.4.0 → rt-core → **pssparser
3.7.0** → solver → rt-eng → be-py → be-bc → **pssc 0.4.0**). This plan adds
no release of its own; it adds the U1/U2 fix to what 0.4.0 carries, and the
pssc-side checks below.

### 5.3 Risk exposure of Route B (assessed 2026-12-01)

**To the requester: low.** From `v0.3.0` to main (`ae7dee5`):
`docs/override-surface.json` is unchanged (every hook their target
subclasses means what it did); `manifest.VERSION` is still 1; every golden
under `tests/progseq/golden/` is byte-identical; the HAL fixture and
`test_hal_fixture.py` (the generic stand-in for their API shape) are
unchanged. `src/` is +28,311 / −457 lines, nearly all new bc, pssvm and
activity work off the op-model path.

**To us: moderate, recoverable.**

| Risk | Mitigation |
|---|---|
| Each tag's CI is main's first run against *released* dependencies, not this venv's sibling checkouts | expect one fix round per repo; the chain is ordered so each step installs what the previous one published |
| A floor too low for a behaviour-only dependency (`pss_top` linking needs pssparser 3.7; `test_dependency_floors` only sees Python APIs) installs and silently misbehaves | before tagging pssc: a clean venv with every dependency at exactly its floor, running `tests/unit` and the new differential test (§5.4 step 4) |
| PyPI versions are immutable | a bad one is yanked and patched; a chain stalled midway is harmless, since pssc's floors move only when pssc releases |
| The release plan still has one open question (which repos get a release) | settle it before Phase 3 |
| Schedule: the chain may miss the requester's 1.9.0 | bounded: they pin 0.3.0 plus the 25-line L1b, or pin the main merge commit (§5.4 step 2) |

### 5.4 Steps (each push/tag on the user's explicit go-ahead)

1. Land phases 1–3 on main (branch `labs/…`, PR, merge) with the suites
   green.
2. Reply to the requester (`requests-reply.md` at the repo root, untracked
   like `requests.md`): U1 and U2 are on main at merge commit `<sha>` with
   the test that holds U2; they ship in pssc 0.4.0; their `ivpm.yaml` pins
   pssc by git commit, so they may pin `<sha>` now and skip L1b, or keep
   their plan (0.3.0 + L1b) until 0.4.0.
3. pssparser 3.7.0, inside the release plan's chain: add the three missing
   CHANGELOG entries (the `pss_top` root rule `a9d910c`, bug 36 `2fc0158`,
   the dist-items fix `90c4081`) under `## Unreleased`, retitle it
   `## 3.7.0 — <date>`, commit, push, tag `v3.7.0` (GitHub is the release
   authority), confirm PyPI.
4. pssc 0.4.0 prep, after its dependencies are on PyPI:
   - `pyproject.toml`: `pssparser>=3.7` with a comment naming the
     `pss_top` rule and action-declared functions; the zuspec floors raised
     to the versions just released;
   - `test_dependency_floors.API_INTRODUCED`: a row for every
     Python-visible pssparser or zuspec API main reads that the old floor
     lacks; a behaviour-only dependency is stated in the pyproject comment;
   - **floor check**: a fresh venv, `pip install` each dependency at
     exactly its floor from PyPI plus pssc from the tree, run `tests/unit`
     and `tests/progseq/test_comment_only_analyses.py`, log to a file;
     any failure raises a floor, never edits a test;
   - BASE 0.4.0; `docs/release-notes.md` `## 0.4.0` covering the 80
     commits, with the U1/U2 entry under Fixes.
5. Commit `Release 0.4.0`, push, wait for CI, tag `v0.4.0`, watch the
   GitHub publish job, `pip index versions pssc` shows 0.4.0.
6. Tell the requester to move the pin to 0.4.0 and delete L1b if they
   added it. Record 0.4.0 in the release plan's Status.

## 6. Rulings (user, 2026-12-01; ruling 1 revised 2026-12-02)

1. **Route B**: the fix ships in pssc 0.4.0 from main, after pssparser
   3.7.0 and the rest of `release-plan-2026-11.md` Phase 3; no 0.3.x
   branch (revised 2026-12-02 from Route A after the risk review, §5.3:
   the user prefers keeping current, and the exposure is acceptable).
   The requester is offered the main merge commit as an interim pin.
2. **Fix both §1.3 sites in this change** (SV `enter_block` hoisting and
   `effect_seq` repeat-while ordering); the differential assertion 7 holds
   with no xfail. Default output (comments off) must not change: goldens
   stay byte-identical.
3. **A comment-only `get_offset_of_instance[_array]` is absent**: it falls
   back to the dense layout exactly as an undeclared one does, never the
   "declares no instance" refusal it hits by accident today.

Next: §5.4 step 2/6, the reply to the requester: move the pin to pssc 0.4.1 (not 0.4.0, which was never published) and drop L1b.
