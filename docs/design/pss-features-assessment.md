# pssc against the PSS 3.1 feature list: assessment, 2026-12-03

Source: the area files in `docs/design/pss-features-work/` as of the P3 close
(working tree on `labs/cuts`), assembled with `assemble.py`. Remaining work is
planned in `pss-features-plan.md` (P4-P8). P1-P3 are recorded in
`pss-features-p1-p3-plan.md`.

## Where it stands

1166 rows. Rows per status:

| Column | yes | partial | refused | no | untested | n/a | mixed |
|---|---|---|---|---|---|---|---|
| bc | 791 (68%) | 45 | 171 | 54 | 95 | 10 | -- |
| op-model | 336 | 16 | 160 | 20 | 27 | 528 | 79 |

At the 2026-12-01 survey bc had 128 `no`, 53 `partial` and 107 `untested`.

- **bc** (pyvm with the solver) is the full-language back end. It passes all
  197 executable tests in the corpus. Every area is at least 60% `yes` except
  coverage (39%) and memory/registers (56%).
- **Silently wrong**: one row is left, COV-BIN.4 (`[v..]` bins are read as
  `[v]`). It is blocked on pssparser, which gives both forms the same AST shape.
  Every other failure gives a located diagnostic.
- **op-model** is a profile, so 528 rows are `n/a` by design. In the other 79
  rows the four targets differ. Most of those are C and C++ refusing strings
  or collections, under the rulings.

## Outstanding on bc (54 `no` + 45 `partial`)

Listed by the plan phase each row belongs to.

**P4: Activities and constraints**
- New in 3.1 and not yet supported:
  - multi-dimensional handle and component arrays (ACT-HARR.4, COMP.5)
  - `instance ref` traversal context (COMP.22, COMP.23)
  - `override action` through a handle that has more than one candidate type (ACT.9)
  - random bounds on an array slice in a constraint (EX-CON.7)
- A generic constraint used as an activity statement (GC.13). This also blocks
  RZ.16, X.13 and GC.14 (`dynamic constraint`).
- `foreach` inside a `with` (CS.10). Activity `foreach` over a set or map
  (ACT-CF.7).
- Soft priority of an output over an input across a flow binding (CS.45, X.4).
- The SC.7 rule that an untraversed handle satisfies a scheduling constraint
  vacuously.
- Binding one element of a flow-object or reference array (FLOW.11, POOL.9),
  and an open-range bind (POOL.8).
- `super.` activity paths (ACT-INH.5).
- Join tests check only that each branch ran. They do not check the join's
  run-time semantics (ACT-JOIN.4-6).

**P5: Coverage**
- The sample point is wrong. An action covergroup is sampled before the body
  runs, so a value the body sets is not seen (COV-SMP.1, COV-CMB.6).
- Struct covergroups outside `rand` action fields are not sampled (COV-SMP.5).
- Options are accepted but ignored: `option.name`, `detect_overlap`, and an
  option set twice (COV-OPT.6, COV-OPT.8, COV-OPT.10).
- No value-resolution warnings (COV-BIN.18).
- An unlabeled expression coverpoint is not checked (COV-CP.5).
- The illegal cross-bin path has no test (COV-X.6).

**P6: Core library, executors, memory and registers**
- New in 3.1 and missing: target execution units (LIB-TEU.1-3) and register
  mnemonics (LIB-REG.11). Register base types are partial (DT-REG.7).
- Executors:
  - `get_context()` (LIB-EXEC.4)
  - in overrides, `super.write32`, a qualified `addr_reg_pkg::write64` and
    `addr_value` (LIB-MEM.7q, LIB-MEM.7a)
- Memory:
  - `addr_space_group_c` (MEM-GROUP.1)
  - `nullhandle` (DT-ADDR.1n)
  - `read_bytes`/`write_bytes` (LIB-MEM.3, LIB-MEM.4)
  - `list<addr_handle_t>` (DT-ADDR.8)
- Packed structs: an array field (DT-PACK.9), a nested struct used as a
  register value (DT-PACK.8), and a handle field written with `write_struct`
  (MEM-C1).
- Registers:
  - register arrays `r[i]`, even with a constant index (LIB-REG.12, MEM-C7)
  - `get_offset_of_path` (LIB-REG.7p)
  - a register value with a nested struct or array field (DT-REG.4)
- Message format errors are found at run time, not at compile time
  (LIB-MSG.6c).

**P8: Large features, or waiting on a decision**
- Monitors and cover statements: about 30 rows, all refused. This needs a
  design for a matching service over the run's trace.
- Target templates (EXEC-TT.*). bc skips them with a note (decision D2).
- Integers wider than 64 bits (DT-INT.4a, EX-WIDTH.16). bc refuses them with
  a location, but no test pins the refusal.

**P7: Rule checks (illegal PSS that is accepted)**

There are about 30 of these, and most belong in pssparser:
- pure-component restrictions (COMP.31)
- an abstract action derived from a concrete one (ACT.7)
- one buffer bound as both input and output of an action (FLOW.3)
- `set_executor` misuse (LIB-EXEC.13)
- actions declared in an executor (LIB-EXEC.6)
- TPL.13
- writes to component fields from target code (COMP.11, COMP.27,
  EXEC-KIND.11, FN-NATIVE.3). bc allows these under ruling R13, and changing
  that needs an owner decision.

**Untested**: 95 rows appear to work in a probe but have no test.
Components/actions (21), constraints (17) and coverage (15) have the most.

## How 3.1's additions stand

| Status | 3.1 additions |
|---|---|
| Supported | annotations; `in`/`unique` slices; `mutable`; inline traversal initializers; exported functions; negative-offset handles; `message` on both platforms; channels; generic and soft constraints (some forms refused) |
| Partial | `override action`; `mem_access_desc_s`; register base types |
| Refused, with a location | formatting strings (triple-quoted, mustache); exec block tags; shared address claims |
| Missing | multi-dimensional handle arrays; `instance ref`; target execution units; register mnemonics |

## Housekeeping found while assessing

- The "What remains" table in `pss-features-plan.md` still shows the
  2026-12-01 counts (128/53/107). Its status log has no entry for the P3
  close.
- `assemble.py` still says the page was surveyed at `d34d561`. Each step
  updated its own rows, but the rows have not been re-surveyed as a whole.
  Some "probe" notes may predate P1-P3 fixes, so a re-survey pass before P4
  would correct the baseline.

## Owner decisions still open

These are from `pss-features-plan.md`:

- Component writes from target code: refuse them, or keep R13 and mark the
  rows `n/a`.
- Target templates on bc: implement them, or make them a non-goal.
- Integers wider than 64 bits on bc: implement them, or make them a non-goal.
