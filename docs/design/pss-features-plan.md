# PSS 3.1 features: phased plan for what remains

Status: proposed 2026-12-02, for review. Nothing in it has started.

This plan works from the feature survey: the area files in
`docs/design/pss-features-work/`, which `assemble.py` builds into
`docs/pss-features.md`. The docs build generates that page; it is not tracked.
The survey was taken at commit `d34d561`.

The plan covers the **bc** column, which is pyvm, the Python interpreter.
The C engine is to be aligned with pyvm later, and the op-model profile has
its own plans. The only op-model row here is OVR.5, which is on the list of
silently wrong results.

`docs/design/full-pss-implementation-plan.md` (F0-F14) is still the
architecture plan. This one orders the survey's remaining rows, and each
phase names the F item it advances.

## What remains

Rows per bc status, assembled 2026-12-04 after P5 closed (after P4: 39 `no`, 39 `partial`,
86 `untested`, 152 `refused`; after P3: 54 `no`, 45 `partial`, 95 `untested`, 171 `refused`; the 2026-12-01 survey had 128 `no`,
53 `partial`, 107 `untested`):

| | no | partial | untested | refused (all) | refused, but legal PSS |
|---|---|---|---|---|---|
| rows | 33 | 37 | 81 | 144 | about 60 (survey count, not recounted) |

There are about 85 more `refused` rows. They refuse illegal PSS, as the LRM
says to, so they are done.

The remaining rows come in four kinds, and each kind needs different work:

1. **Silently wrong**: the model is accepted and does something else, with no
   diagnostic. These are the worst rows: a user cannot tell.
2. **Missing**: legal PSS that is refused with a location (`refused`), or that
   fails (`no`, `partial`).
3. **Unchecked rules**: illegal PSS that is accepted. Most of these checks
   belong to the front end, which is pssparser and in another repo.
4. **Untested**: it appears to work, a probe passes, but no test checks it.

## Rules for every phase

- **A row moves only with evidence.** The change that fixes a row also edits
  its area file: the status word, the test it cites, and its Notes. The page
  then rebuilds with the docs. A row becomes `yes` only when a test checks
  the behaviour.
- **Refuse first, then implement.** When a silently wrong row cannot be fixed
  inside its phase, it is first turned into a located refusal, which makes it
  `refused`. Its implementation stays in a later phase.
- **Untested rows travel with their area.** Each phase also clears the
  `untested` rows in the areas it touches, by turning the probe into a test.
  They get no phase of their own.
- **A re-survey moves `SURVEYED`** in `assemble.py`. It is the commit the
  rows were checked at.
- **Calibration.** A test that stands for a silently wrong row must fail on
  the old behaviour. Keep the probe that showed the bug as the test case.

## Proposed order

| Phase | What | Rows (approx.) | Why here |
|---|---|---|---|
| P1 | Silently wrong results: fix or refuse | 35 | Trust. A wrong answer with no diagnostic undoes every `yes` beside it |
| P2 | Every failure located; small legal gaps | 20 | Cheap. Every later phase needs failures that say where they are |
| P3 | Expressions, data types, calls on bc | 40 | Procedural code under everything else; the matrix already holds strict xfails for most |
| P4 | Activities and constraints, completeness | 45 | The scenario language, bc's reason to exist; includes the 3.1 `instance ref` |
| P5 | Coverage on bc | 20 | Its sampling defects are listed as silent; per-instance collection is what users read |
| P6 | Core library, executors, memory, registers | 30 | The 3.1 additions (TEU, shared claims, mnemonics); depends on P3's calls |
| P7 | Rule checks: illegal PSS refused | 35 | Mostly pssparser; can run as a parallel track from P2 |
| P8 | Large features: monitors and cover, target templates | 45 | Each one is a design, F11 and a target-template ruling |

P7 does not depend on P3 to P6. It can run alongside them in the pssparser
repo. The others are in dependency order: P3's calls through component arrays
and derived-struct passing are used by P4 and P6.

## P1. Silently wrong results

Each row here is either fixed with a test that fails on today's behaviour, or
refused with a location until a later phase implements it. The sub-phases
are independent of each other.

**P1a. Constraints and the solver** (F3, F9)

| Row | Defect | Fix |
|---|---|---|
| CS.25, EX-IN.12 | `unique arr[a..b]` (3.1) is not enforced | lower the slice to `unique` over its elements; random bounds (CS.26) go to P4 |
| EX-CON.11, EX-CTX.3 | `op.s == {.a = 3}` drops the constraint | type the literal from the left side; compare leaf by leaf |
| ACT-NAME.3 | `b1.my_seq.a.x == 7` through a named sub-activity is ignored | resolve label paths in the action tree, as for handles |
| INF.10 | `gd1.src == gd2.src` infers two producers | equality of two inputs is object identity in the arrangement |
| CS.6 | probe: a subtype's named constraint did not shadow the base's (Ex 141) | confirm; shadow by name in the layout's constraint table |
| INH.7 | named constraint in a derived struct is added, not shadowed (unsat) | same mechanism as CS.6 |

**P1b. Activities** (F8)

| Row | Defect | Fix |
|---|---|---|
| ACT-REP.7, ACT-X.14 | `replicate` in a `select` is one branch that runs every copy | expand into N branches; until then refuse |
| ACT-CF.16 | `match` with several matching choices always takes the first | a seeded pick among the matches, like `select` |
| ACT-TRAV.12 | `a; a;` on one handle runs it twice | refuse the second traversal in any sequential, parallel or schedule scope |
| ACT-JOIN.7 | the scope of a fine-grained join ends wrongly in an unlabeled one-statement `sequence` | end it at the containing sequential block |

**P1c. Values and calls** (F6)

| Row | Defect | Fix |
|---|---|---|
| DT-STR.1 | an uninitialized `string` reads the model's first literal | initialize it to the empty string's index |
| ST-MATCH.9 | procedural `match` compares at the wrong width | compare at the common type (`IntSemantics`) |
| EX-SHIFT.4 | a 64-bit shift by 64 gives 1, not 0 | saturate the count in pyvm's shift (strict xfail exists) |
| DT-ADDR.2s, DT-ADDR.3s | `sub=true` (3.1 negative offsets) is ignored | subtract; op-model already passes |
| FN-IMPORT.4 | an import's `output`/`inout` argument is passed by value | write back from the host reply (`param_dirs`); the host ABI carries it |
| DT-LIST.14 | a list parameter is passed by value (a test pins it) | pass by handle (20.3.2); flip the pinning test. Shares the mechanism with FN-PARAM.2a |

**P1d. Inheritance**

| Row | Defect | Fix |
|---|---|---|
| INH.9 | `comp.foo()` in a base component's action runs the base function on a derived instance (Ex 241) | dispatch on the instance's type, as for an inherited body |
| FN-VIRT.5, INH.10 | an inherited body calls the shadowing static function | statics are not virtual: bind them in the declaring type |
| OVR.5 | op-model-py ignores a component type override | apply the override in op-model-py's class choice |

**P1e. Coverage** (F4)

| Row | Defect | Fix |
|---|---|---|
| COV-BIN.4 | `[v..]` is read as `[v]` | carry the open bound from the parser (it gives both the same node; needs a pssparser field) |
| COV-BIN.6 | sized array bins drop duplicate values | keep the duplicates (b.2) |
| COV-X.5 | cross `with` is evaluated on sampled values, not bins (Ex 210) | evaluate over bin tuples |
| COV-CP.6 | a coverpoint's declared type is ignored | convert the sample to the declared type before binning |
| COV-SMP.2, COV-SMP.3 | flow and resource covergroups are never sampled | refuse now, implement in P5 |
| COV-COL.2 | `per_instance = true` changes nothing | refuse now, implement in P5 |

**P1f. Accepted, then ignored**

`ACT-CF.12` (a one-branch `select` runs), `DT-LIST.13a` (`size()` outside a
`foreach`), `RZ.4` (a constraint on an absent list element) and `RZ.23` (a
body that breaks the constraints) are rule checks, but each runs a wrong
scenario. P1 refuses them in pssc, located. P7 moves any that belong in the
front end.

**Done when** the survey's "Silently wrong today" section is empty and each
row cites a calibrated test.

## P2. Every failure located; small legal gaps

**P2a. Located errors.** These rows fail with no location, or crash:

- EX-TQS.5, TPL.6, EX-CON.3, EX-CON.7, EX-CON.9, COMP.14, INH.16, ACT-REP.4,
  CS.47, LIB-FP.2, FN-DECL.7, FN-TT.1p, ST-SUPER.1c
- crashes: ACT-HARR.3 (`KeyError`) and COV-X.3 (`KeyError` in the binner)

Add a guard: one test that runs each probe and requires a `file:line:col`,
in the same shape as `_matrix.LOCATED`.

**P2b. Small legal gaps.** Implement these rather than refuse them:

| Row | What |
|---|---|
| POOL.2 | a resource pool with no size has one instance |
| ACT-HARR.3, ACT-HARR.5 | traversing a whole handle array (expand like `foreach`) |
| ACT-CF.7 | `foreach` over a list, map or set in an activity |
| COV-X.3 | a cross that names a variable (an implicit coverpoint) |
| ST-SUPER.1c, INH.13 | `super;` in component `init_down`/`init_up` |
| EX-CON.3, EX-CON.7 | `**` with a constant exponent; `v in arr[a..b]` (3.1) in a constraint |
| FN-DECL.2q | type-qualified static call `comp_t::sf()` |

## P3. Expressions, data types and calls on bc (F6)

Most of these rows are strict pyvm xfails in `tests/progseq/matrix/`, so the
test is already written. A fix flips an xfail.

| Cluster | Rows |
|---|---|
| Bit and part select | EX-SEL.1, .2, .4, .5, .6, .7; EX-ASSIGN.9 |
| Derived struct as its base | DT-STRUCT.5, EX-ASSIGN.11, FN-PARAM.4, ST-ASSIGN.4d |
| Struct and array results and parameters | FN-DECL.4, FN-DECL.4a, DT-TYPEDEF.2, FN-PARAM.2a, DT-ARR.18 |
| Aggregate `?:` arms | EX-COND.3, EX-AGG.7, EX-COND.7 |
| Constant folding of `pure` calls | EX-CEXP.2, DT-INT.3 |
| Domain-typed fields | DT-INT.5, DT-ENUM.9 |
| Calls through component and channel arrays | EX-IN.10, EX-IDX.6, FN-CALL.5, INH.8, FN-VIRT.1, FN-VIRT.3, LIB-CHAN.8b |
| Collections | COL.3, COL.5, DT-REF.7, DT-ARR.11-13, DT-STR.10, DT-ARR.10 (float) |
| Strings | DT-STR.15 (`rand string`: pssparser PSS142 is wrong; with DT-STR.2), LIB-MSG.2 `format()`, LIB-MSG.4j `%p` |
| Declarations | DT-TYPEDEF.4 (typedef in a component), FN-SOLVE.4 (classified per component, not by short name), TPL.5, TPL.9 |

Leave >64-bit integers (DT-INT.4a, EX-WIDTH.16) to a ruling. bc holds 64 bits;
supporting more means a second value representation in pyvm.

## P4. Activities and constraints, completeness (F8, F3, F9)

| Cluster | Rows |
|---|---|
| `replicate` | ACT-REP.6 and ACT-X.13 (in `parallel`/`schedule`, the LRM's headline use), ACT-REP.5 (labeled), ACT-REP.7 implemented (after P1's refusal) |
| Multi-dimensional arrays (3.1) | ACT-HARR.4, COMP.5 |
| Label paths | ACT-REP.4, ACT-INH.5 (after P1a's ACT-NAME.3) |
| Several activities | ACT-DECL.2, ACT-INH.1 (an implied `schedule`), ACT-DECL.6 |
| Control flow in `with` and activity constraints | ACT-TRAV.5, CS.9, CS.10, CS.21 |
| Soft and dist | CS.46, CS.54 (under `if`/`foreach`), CS.47 (aggregate), CS.45 and X.4 (flow priority), CS.53, X.3 |
| `forall` | CS.20 (anonymous traversals), CS.22 |
| Generic constraints | GC.13 (as an activity statement; unblocks RZ.16, X.13), GC.11 (gated recursion), GC.14 |
| Scheduling constraints | SC.6 (members of compound members), SC.7 (vacuous), SC.4 |
| Struct, flow and resource exec blocks | EXEC-KIND.2b, RZ.22, ST-RAND.5, DT-STRUCT.9 (`pre_solve`/`post_solve`); EXEC-KIND.5b, EXEC-ORD.3 (`run_start`/`run_end` in actions) |
| Binds | FLOW.11, POOL.9 (one element), POOL.8 (open range), ACT-BIND.4 |
| `instance ref` (3.1) | COMP.22, COMP.23 |
| Override and extension | ACT.9 (override action through a handle), EXT.8 (nested `extend`), OVR.6 |
| Joins | ACT-JOIN.4, .5, .6: tests that check the join itself, not only that the branches ran |
| Inference combinations | INF.5, X.14, X.15, X.24 |

## P5. Coverage on bc (F4)

| Rows | What |
|---|---|
| COV-SMP.2, COV-SMP.3, COV-COL.3, COV-CMB.12 | flow and resource covergroups (after P1's refusal) |
| COV-COL.2, COV-CMB.3, COV-CMB.4 | per-instance collection along named-handle paths (Ex 213) |
| COV-SMP.1, COV-CMB.6 | sample point: the LRM samples after the body sets the value |
| COV-SMP.5 | struct covergroups in non-`rand` and component context |
| COV-OPT.5, .6, .8, .10; COV-BIN.18; COV-CP.5 | options that are accepted and ignored; overlap and value-resolution warnings |
| COV-X.6, COV-BIN.15, COV-BIN.17 | illegal cross bins, empty bins, value resolution |

## P6. Core library, executors, memory, registers (F5, F7)

| Cluster | Rows |
|---|---|
| Execution units (3.1) | LIB-TEU.1, .2, .3; EXEC-ORD.2 |
| Executors | LIB-EXEC.4 (`get_context()`), LIB-EXEC.15 |
| Executor overrides | LIB-MEM.7q (qualified `addr_reg_pkg::write64`, `super.write32`), LIB-MEM.7a (`addr_value`), LIB-MEM.7r, MEM-C10 |
| Memory | MEM-GROUP.1 (`addr_space_group_c`), DT-ADDR.1n (`nullhandle`), LIB-MEM.3, LIB-MEM.4 (`read_bytes`/`write_bytes`; need P3's lists by handle), DT-ADDR.8 |
| Claims | MEM-CLAIM.13 (in a nested struct), MEM-CLAIM.14 (in a resource), MEM-CLAIM.15 (3.1 shared claims), MEM-CLAIM.16 (`SKIP`) |
| Packed structs | DT-PACK.8, DT-PACK.9 (array field), MEM-C1 |
| Registers | LIB-REG.12, MEM-C7 (register arrays, run-time index), LIB-REG.7p (`get_offset_of_path`), DT-REG.4, LIB-REG.9 |
| Mnemonics (3.1) | LIB-REG.11, LIB-REG.11r |
| Channels | LIB-CHAN.1d (packed-struct elements), LIB-X.5 |
| Messages | LIB-MSG.6c (type mismatch at compile time, not at run time) |

## P7. Rule checks: illegal PSS that is accepted (parallel track)

Most of these checks belong in the pssparser front end. Each lands with a
located negative test, in the corpus (`neg.*`) where the LRM states the rule.

- **Templates:** TPL.12, TPL.13
- **Components and actions:** COMP.25, COMP.31, ACT.7, ACT.8, FLOW.3, INH.16,
  OVR.8, PKG.9, ACC.3
- **Activities and constraints:** ACT-INIT.4, ACT-REP.8, GC.15, SC.8 (the
  message), RZ.4, RZ.23, ST-RAND.6
- **Functions and execs:** FN-DECL.7, FN-CALL.6i, G-COMB.3, LIB-ERR.3,
  EXEC-KIND.10
- **Executors, memory, registers:** LIB-EXEC.6, LIB-EXEC.13, LIB-REG.6b,
  LIB-REG.8s, MEM-SPACE.4, MEM-SPACE.8
- **Coverage:** COV-CG.7, COV-OPT.10
- **Writes to component fields from target code:** COMP.11, COMP.27,
  EXEC-KIND.11, FN-NATIVE.3. Today bc allows these, pinned by an xfail under
  ruling R13. Needs a decision (see below).

## P8. Large features

Each one needs its own design note before code.

- **Monitors and cover statements** (F11): BCOV-DECL.1-7, BCOV-ACT.1-10,
  BCOV-CON.1-3, BCOV-CG.1-2, BCOV-INH.1-2, COV-CG.6, COV-INST.6, COV-SMP.4,
  COV-COL.4, COV-CMB.14. That is about 30 rows. It needs a matching service
  over the run's trace (attempts, checkpoints, first match). The trace and the
  realised plan (`pss-plan` 1.0) are what it would match against.
- **Target templates:** EXEC-TT.1, .1r, .2, .4, .5, .6 (3.1 tags), FN-TT.1,
  EXEC-KIND.6, EXEC-ORD.4. bc does not generate code. Today it skips a
  template body with a note (decision D2). Supporting them on bc means
  emitting the expanded text per execution unit, so this depends on P6's TEU.
- **Held by rulings:** FN-PARAM.8 and FN-PARAM.9 (generic and varargs
  parameters, R23), FN-IMPORT.7 (`import class`, F6.13), and wider integers
  (P3). Each moves only if its ruling is reopened.

## Decisions for the owner

1. **The order:** P1, then P2, then P3 to P6, with P7 alongside. P8 last.
2. **Component writes from target code** (COMP.11 and related): refuse them
   as the LRM says, or keep bc's permissive behaviour under R13 and mark the
   rows `n/a`.
3. **Target templates on bc:** implement them (P8), or keep the skip-with-note
   and mark the rows a deliberate non-goal.
4. **Integers over 64 bits on bc:** a non-goal like C/C++, or implement them.

## Status log

- 2026-12-02: plan written from the 2026-12-01 survey. The area files are
  tracked; `docs/pss-features.md` is generated by the docs build.
- 2026-12-02: P1 closed (pss-features-p1-p3-plan.md 1a-1z). Every silently-wrong row is fixed or refused at its
  line except COV-BIN.4, blocked on pssparser (`[v]` and `[v..]` share one AST shape).
- 2026-12-03: P2 closed (2a-2z). Every failure in the plan's P2 rows carries a location; the small legal gaps
  (unsized pools, handle-array traversal, `foreach` over a list, cross on a variable, `super;` in init blocks, `**`
  and slice membership in constraints, type-qualified static calls) run. Activity `foreach` over a set or map stays
  refused, with its location.
- 2026-12-03: P3 closed (3a-3z). The listed expression, data-type and call gaps run on bc (bit selects, casts,
  string and float operations, struct and array forms, static and type-qualified calls). All suites pass; one
  regression found at the close (a bit select in a constraint broke `pssc build --api`) is fixed. Assembled counts
  on bc: 54 `no`, 45 `partial`, 95 `untested`.
- 2026-12-03: P4 and P5 planned in `pss-features-p4-p5-plan.md`: step 0, then 5a (an action's covergroups are
  sampled when it completes, after its body and activity; owner ruling), then 4a-4z, then 5b-5z.
- 2026-12-04: P4 closed (4a-4z). The listed activity, constraint, inference, bind and override gaps run on bc
  (replicate in parallel/schedule, multi-dimensional handle and component arrays, several activities, structured
  and soft constraints in `with` blocks, `forall`, generic and scheduling constraints, struct and flow exec blocks,
  flow-object array binds, `instance ref`, run-time component dispatch, joins, slices, inferred stream partners).
  `dist` under conditions (4e2) and activity `foreach` over a map (4o2b) stay refused, located. All suites pass;
  the release `.zbc` snapshot moved for 4 component-dispatch models (expected). Assembled counts on bc: 39 `no`,
  39 `partial`, 86 `untested`, 152 `refused`.
- 2026-12-04: P5 closed (5a-5z). Coverage on bc: covergroups sampled when the action completes; buffer, stream, state,
  resource and struct covergroups sampled; per-instance collection along named handles and per pool, summed into the
  type; `option.name`, `weight`, `auto_bin_max`, `comment`; duplicate options, unlabeled expression coverpoints and
  illegal cross-bin hits are located errors; `detect_overlap` and out-of-type bin values warn; empty bins are left out;
  `[12..]` runs to the type's top. `dist` under conditions (4e2) stays refused. All suites pass (pre-existing fails only).
  The "Silently wrong today" list is empty. Assembled counts on bc: 33 `no`, 37 `partial`, 81 `untested`, 144 `refused`.
