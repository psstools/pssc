# zuspec-be-bc: what it supports (survey, 2026-11-24)

> **Archived working note.** A survey of be-bc as it stood on 2026-11-24; the
> code and be-bc's `docs/spec/` are the authority where they disagree.

Scope: `packages/zuspec-be-bc` (src `src/zuspec/be/bc/`, specs `docs/spec/`,
tests `tests/`), plus its native peer `packages/zuspec-rt-eng` where the
question is "which engine runs what". Paths below are relative to
`packages/zuspec-be-bc/` unless they start with `packages/` or `src/pssc`.
This records what the code and specs say today. Where they disagree, both
are quoted.

## 1. Summary

be-bc is the Zuspec ByteCode (ZBC) backend. It does three things:

- It lowers ir-core's Scenario IR (`ScenarioModule` / `ScCoroutine`) to a
  register-SSA, coroutine-structured bytecode.
- It defines the on-disk `.zbc` container, the value ABI, the trace schema
  and the determinism contract. Each is declared once, and the C header,
  the ctypes overlay and the dataclasses are generated from it (ADR-001).
- It runs images in a pure-Python interpreter ("pyvm", "the oracle"), which
  is the reference semantics.

The native C engine lives in a separate package, `zuspec-rt-eng`. It must
reproduce pyvm's values and traces byte for byte.

Around the VM, be-bc also ships a host ABI (`pssvm_*`), a SystemVerilog
runtime that runs an image inside a simulator, a debug stub, hot reload, a
register-fake platform, trace sanitizers, trace replay and diff, code,
register and functional coverage, fault injection and a run API/CLI. Today
its only real producer is PSS through pssc and ir-core's `PSSToScenarioPass`,
and its semantics are written against the PSS LRM throughout.

Size: about 28.5k lines of Python and SV in `src`. The largest files are
`lower/procedural.py` (5.3k), `model.py` (2.3k) and `interp/activation.py`
(2.3k). There are 54 test files with about 390 test functions. Most
PSS-level tests live in pssc: 116 unit files touch be-bc, plus the pss-corpus
compliance tier.

## 2. Inputs: what feeds it

- **Entry points.** `lower_module(module, entry_action, profile, ...)`
  (`lower/driver.py:481`) takes a `ScenarioModule`. Below it are
  `lower_scenario(coros, ...)` (`:293`) and `lower_coroutine(coro, ...)`
  (`:28`). They consume ir-core's `CoroutineFSMPass` output (`lower/__init__.py`).
- **The IR is ir-core's Layer-1 "scenario" dialect**
  (`packages/zuspec-ir-core/src/zuspec/ir/core/scenario.py`). It describes
  itself as "the shared waist of the PSS-lowering hourglass ... target-neutral".
  Its nodes are PSS-shaped:
  - control and concurrency: `ScCoroutine`, `ScPar`, `ScSelect`, `ScLoop`,
    `ScAtomic`, `ScMatch`, `ScInvoke`, `ScSpawn`, `ScJoin`, `ScWait`;
  - external calls: `ScImport`;
  - solving: `ScSolveProblem`, `ScScopeProblem`;
  - activations: `ScActionTree`, `ScActionNode`, `ScTraversalSite`;
  - flow and resources: `ScPool`, `ScClaim`, `ScBufferPick`, `ScStateWrite`;
  - components: `ScComponentTree`.

  Statements and expressions inside exec blocks are ir-core Layer-0
  `Stmt`/`Expr`, which `lower/procedural.py` lowers by LRM 8.7 typing rules.
- **Producers in this tree.** Only one thing builds a `ScenarioModule`:
  `PSSToScenarioPass` (`packages/zuspec-ir-core/.../xf/pss_lower/lower.py:208`),
  which lowers a PSS-semantic `Context`. pssc drives it (`bc_session.lower`).
- **Hand-built input.** be-bc's own unit tests build
  `ScCoroutine`/`ScenarioModule` directly (15 test files). Untyped refs are
  treated as `bit[64]` (`lower/procedural.py` docstring).
- **No other front end.** Nothing in `zuspec-dataclasses`, `zuspec-synth`,
  `zuspec-be-sv` or `zuspec-be-py` produces Scenario IR or imports be-bc.
  `zuspec-be-sw` consumes the same `ScenarioModule`, as a peer C-codegen
  backend (`be/sw/scenario/driver.py`), but does not feed be-bc.
- **Dependencies of be-bc.**

  | Dependency | Required? | What uses it |
  |---|---|---|
  | `zuspec-ir-core` (scenario, `xf/pss_lower` action/comp trees, layout, infer, `coro_fsm`, validate) | required | lowering |
  | `zuspec-solver` (`zuspec.solver.translate`) | required | constraint translation |
  | `dv-solve` | required | every solve |
  | `zuspec-rt-core` | required | only `format/emit_c.py` (regenerates `zbc_format.h` into rt-core) |
  | `zuspec-rt-eng` | required in pyproject | not imported by `src` at all |
  | `covsight-core` | optional (`[cov]`) | UCIS export |
  | `systemrdl-compiler` | optional | `platform/reg_semantics.py` |
  | `hdl_if` / pyhdl-if | optional | `share/py/pssvm_dpi_shim.py` |
  | `zuspec.be.py` | test-only | the differential in `tests/diff/` |

- **Who imports be-bc.**
  - pssc: `testing/*`, `devenv/*` (build, cov, trace, debug sessions),
    `cli.py`, `targets/expr_types.py`.
  - zuspec-rt-eng: `host.py` and `generations.py` mirror its shapes, and it
    lists be-bc as a dev dependency for its 30-plus differential tests.
  - zuspec-rt-core: its `zbc_format.h` is generated from be-bc's spec, but it
    does not import be-bc.
  - zuspec-be-py: names `zuspec.be.bc.interp` as `SUCCESSOR_ENGINE` to its
    legacy runtime (`be/py/rt/legacy_status.py:34`).
- **Layering.** `tests/unit/test_layering.py` forbids any `pssc` import in
  be-bc. The backend is PSS-semantic but front-end-independent.

## 3. The image format and the ISA

**Container** (`docs/spec/zbc-format.md`; authority `format/spec.py`):

- Layout: magic `ZBC\x1a`, version 1.0, a 48-byte header, then a directory
  of 32-byte section records with 8-aligned payloads. Everything is
  little-endian and naturally aligned, so a C reader can mmap and cast.
- Integrity: an FNV-1a/64 `content_hash`.
- Section kinds (`format/spec.py:762-798`):

| # | Section | # | Section |
|---|---|---|---|
| 1 | CODE | 18 | SRC (PSS sources, debug) |
| 2 | CORO | 19 | IDENT (api_hash + generation) |
| 3 | TYPE | 20 | META (host docs: pssc test catalog, reg map) |
| 4 | CONST (>64-bit pool) | 21 | COMP (component tree) |
| 5/15 | SOLVE / SPROB (dv-solve blobs) | 22 | MSG (message table) |
| 6/7 | STRB/STRO strings | 23/24/25 | REG / CHAN / COV (debug side tables) |
| 8-11 | FILE/PROV/CMNT/LINE (provenance) | 26 | IMPORT (user import names) |
| 12 | BLOCK (FSM blocks) | 27 | ACT (activation table) |
| 13 | OPLIST | 28/29 | LAYOUT / REGMAP |
| 14 | SELECT (weighted) | 30 | SEEDKEY (keyed seeds) |
| 16 | ENTRY (actions + component functions) | 31/32/33/34 | COVG / EXEC / EVENT / MEMMAP |
| 17 | LOCAL (named locals) | | |

**Profiles:**

- `runtime`: no provenance.
- `codegen`: provenance (strings, files, prov, comments).
- `debug`: codegen plus LINE/LOCAL/SRC/META/IDENT.

The writer refuses a runtime image that still carries provenance. Entries
are actions (`ZBC_ENTRY_ACTION`) or component functions
(`ZBC_ENTRY_FUNCTION`, `dev_c::put`), each with a JSON signature. A host can
therefore call component functions as an API, not only run actions.

**ISA** (`model.py:41-125`, mirrored by rt-eng `zbc_ops.h`). Up to 4 inline
args plus `imm`, 64-bit registers.

- Procedural ops:
  - moves and constants: `CONST`, `MOV`;
  - storage: `LD/ST_LOCAL`, `LD/ST_FIELD` (action object), `LD/ST_COMP`
    (component object);
  - calls: `ARG`, `LD_ARG`, `LD_RES`;
  - integer arithmetic: `ADD` .. `NOT`;
  - float: `FARITH`, `FCVT`, `FCMP`, `FMATH`;
  - compare: `CMP_*`;
  - branch: `BR`, `BRZ`;
  - `HEAP` (strings and collections).
- Orchestration ops:
  - `SPAWN`, `INVOKE`, `PAR` (never emitted), `JOIN`, `WAIT`, `SELECT`;
  - solving: `SOLVE`, `SOLVE_NODE` (cone solve), `SOLVE_PIN`, `SOLVE_GET`;
  - `BIND`, `YIELD`, `IMPORT`, `SCOPE_ENTER`, `CALL` (recursion only);
  - `COV_SAMPLE`;
  - executors: `EXEC_SET`, `EXEC_GET`.
- Instruction flags: `NODE`, `INITED`, `BLOCKING`, `HAS_RET`, `SPIN`,
  `SUBSET`.
- Builtin imports (`BUILTIN_BASE = 0xFFFFFF00`):
  - output and errors: message, error, print;
  - memory primitives: read/write 8-64;
  - files: std_pkg file I/O;
  - random: urandom.

**Contracts:**

- Value ABI (`docs/spec/value-abi.md`, `abi/value.py`, `abi/codec.py`):
  little-endian, two's complement, wrapping modulo the width.
- Determinism (`docs/spec/determinism.md`, `determinism.py`):
  - the legacy LCG seed stream;
  - fork rules;
  - keyed versus stream seeds;
  - weighted SELECT;
  - solver variable order;
  - byte-identical traces across "the Python oracle, the C interpreter, and
    the AOT model".
- Disassembler and inspector: `format/disasm.py` and `format/inspect.py`,
  with golden tests.

## 4. Engines

| Engine | Where | Status |
|---|---|---|
| **pyvm / oracle** | `interp/` (`vm.py`, `scheduler.py`, `ops_proc.py`, `ops_orch.py`, `activation.py`, `components.py`, `heap.py`, `extern.py`) | The reference. Implements everything in the specs. The canonical path round-trips through bytes before running (`interp/oracle.py`). |
| **C engine** | `packages/zuspec-rt-eng` (`zbc_engine.c`, `zbc_interp.c`, `pssvm_host.c`, `pssvm_dpi.c`, `pssvm_stub.c`, about 9.8k lines of C) over the `zuspec-rt-core` substrate (scheduler and frame arena) | Runs most images. Refuses the rest up front, before running anything (P1-D6). Driven from Python via ctypes (`zuspec.rt.eng.host`) or from SV via DPI-C. Its README still says "walking skeleton", which is stale. |
| Legacy zuspec-be-py runtime | `packages/zuspec-be-py` | Superseded. Kept only as a gated differential reference (`tests/diff/`, `ZUSPEC_LEGACY_REFERENCE`). |
| AOT / JIT / generated Python or SV ("gen-py", "gen-sv") | none | Not present. AOT appears only as an intended third tier (`determinism.md:10`, ADR-001, rt-core "interp as coroutine"). be-bc's emitters generate only format bindings (C header, ctypes, dataclasses), not models. |

**C engine refusals** (`zbc_engine.c` `zbc_image_check`, `:120-196`; specs
§"Native engine"), against pyvm:

| Feature | pyvm | C engine |
|---|---|---|
| Procedural, int and float, calls and recursion (`CALL`, depth 1024) | yes | yes |
| Activities: INVOKE/SPAWN/JOIN(all)/SELECT/WAIT, activation table, `SOLVE_NODE` cones, lookahead | yes | yes (P4.10) |
| Cones with state and buffer pools, resource pools of at most 63 or 64 instances | yes | yes. Other pool kinds, or larger resource pools, are refused (`act_solve_supported`). The code says 63 and activation.md says 64. |
| Component tree `$comp_init`, `LD/ST_COMP` | yes | yes with a COMP section. Refuses `ZBC_COMP_F_NODE_INST` without ACT. components.md's opening line "the native engine refuses it" is stale. |
| `exec run_start` / `run_end` (`ZBC_COMP_F_RUN_HOOKS`) | yes | refused (`ZBC_ERR_COMP_INIT`) |
| `join_select` / `join_branch` (`JOIN` + `SUBSET`) | yes | refused until M14 |
| Heap: run-time strings, list/map/set, file_read* | yes (F6.9c) | refused until M14 (`heap.md` §9). heap.md's status line "not implemented" is stale for pyvm. |
| Address claims (ledger, contiguous first-fit) | yes | refused until M14 (`act_claims_addrs`) |
| Inference (buffer/state/stream producers) | yes | never enables `INFER` constraints (plan.md "Inference"). Pass/fail cases are listed in pssc `tests/compliance/expected/bc-sim.toml`. |
| State wait | yes | not yet (bc-sim.toml) |
| `dist` with expression weights in a cone | yes (whole-problem solve) | refused (`DVS_COMPILE_ADD_UNSUPPORTED`) |
| Unsat core naming source lines | yes (`interp/unsat_core.py`) | raw keys only. A Python host can explain them (pssc `testing/native.py`). |
| Solve-event softs and dropped constraints | yes | raw keys; the host fills them in |
| Memory builtins | yes | only with a host `mem_access` or `yield`, else refused |
| Coverage `COV_SAMPLE` | yes | yes (F4.6b) |
| `action` debug events, PlanLog (`--plan-out`) | yes | no |
| Debug stub | full | partial. It steps the stopped thread only, runs no snippets, and has no backdoor without peek (`pssvm_stub.c`). |
| Hot reload (generations) | yes | yes, via Python `reload_engine` and native `pssvm_reload` |
| Fault injection | yes | no (test-only, pyvm) |

pss-corpus executable tier (198 `.pss` files):

- pyvm (pssc `tests/compliance/expected/bc.toml`): the expected-failure list
  is empty, so every case passes.
- C engine under Verilator (`bc-sim.toml`): 30 expected failures.
  - 9 address claims;
  - about 10 involving inference (producer, stream partner, state writer,
    select seeds);
  - 4 heap;
  - 2 subset join;
  - 2 state wait;
  - 1 uid numbering;
  - 1 undiagnosed unsat.

## 5. Semantic features (pyvm unless noted)

**Procedural code** (`lower/procedural.py`):

- Locals, assignment and compound assignment.
- `if`/`match`, loops with `break`/`continue`, `return`.
- Typing per LRM 8.7, with signed operations built from unsigned ones.
- Inlined function calls; `CALL` only for recursion (`docs/spec/calls.md`).
- Structs moved leaf by leaf; arrays; packed values; floats.
- `message()` formatting per LRM 21.1.1 (`interp/fmt.py`; `%p` is refused).
- Suspends inside loops and branches run on pyvm
  (`tests/unit/interp/test_suspend_in_loop.py`). The "M1 scope" text in
  `lower/__init__.py` and `lower/control.py`, which says this is rejected, is
  partly stale.
- 125 `LoweringError` sites, each refusing with a location.

**Activities** (`docs/spec/activation.md`, `plan.md`):

- One object per activation, with nodes at static bases.
- Sequence, parallel (SPAWN/JOIN), select (weights, guards, `allow_none`,
  dead-branch pruning), repeat, foreach, while.
- Labeled replicate, unrolled.
- `atomic`.
- `schedule` and scheduling constraints, lowered onto PAR/SELECT/JOIN
  (planner v0).
- `join_select` / `join_branch`.
- `SCOPE_ENTER` handle reset (13.4.8).
- Traversal initializers (`INITED`).
- Symbols are expanded upstream.
- The realised plan is `PlanLog`, in the `pss-plan` 1.0 format.

**Solving** (`docs/spec/solve.md`):

- All solving goes through dv-solve.
- Constraints:
  - hard, `if`/`implies`;
  - top-level `soft` with ranks;
  - `dist`;
  - `unique` (arrays refused);
  - `forall` (expanded in pssc).
- Cone and scope problems give lookahead. A node with no cone keeps its own
  problem.
- `randomize ... with` uses `SOLVE`/`SOLVE_PIN`/`SOLVE_GET`.
- Keyed seeds (`SEEDKEY`).
- A compiled-problem cache, with checkpoint and restore
  (`interp/solve_cache.py`).
- Unsat cores.
- `solve` trace events with the softs that were dropped.

**Components** (`docs/spec/components.md`):

- The tree is one object in pre-order.
- `init_down` / `init_up`.
- Component-function entries.
- Choosing among candidate instances is a solve variable (`comp`).
- Component arrays are reached by dispatch and unrolled `foreach`.
- Inheritance comes in already flattened by ir-core.

**Flow objects and resources:**

- Pools come from ir-core `pools.py`.
- Buffers, state (with `prev`), streams (paired by constraints), `bind`.
- Resource `lock`/`share` with parallel footprints.
- Resource arrays and attributes.
- Inference of buffer, state and stream producers: chains up to 8 deep and
  32 candidates (`xf/pss_lower/infer`, `interp/activation.py`).
- Run-time `select` pruning.
- Refused: claim arrays (partly) and the shared allocation mode.

**Memory** (`docs/spec/memory.md`):

- Transparent address spaces. An `addr_handle_t` is its address.
- `read/write8..64` go to the executor in force or a builtin import.
- Transparent claims are solved. Contiguous claims are placed first-fit
  after the solve.
- A run ledger keeps live and permanent claims apart.
- The MEMMAP section.
- Refused: opaque spaces, shared alloc modes, non-constant regions.

**Executors** (LRM 21.7.2.6, 24.6):

- `set_executor` is resolved at lowering; a dynamic executor is refused.
- `EXEC_SET` / `EXEC_GET`.
- Every host request carries its executor id; the EXEC section maps id to
  path.

**Registers:**

- REG and REGMAP side tables.
- Register accesses lower to `mem` API requests that carry `reg_id`.

**Events, channels and time:**

- Host-fed channels are listed in the EVENT section, looked up by path.
- `notify` covers IRQ and channel put.
- Blocking `get`/`put` spin on a `SPIN` yield. Deadlock is detected.
- `WAIT TIME` is in image ticks of `10**time_exp` s.

**Heap** (`docs/spec/heap.md`):

- One heap per engine instance.
- Run-time strings, `list`/`map`/`set` with value semantics and a cap.
- std_pkg file I/O is served by the engine itself.

**Functional coverage** (`docs/spec/coverage.md`):

- Inline and type covergroups, struct covergroups.
- `COV_SAMPLE` after `post_solve`.
- Binning is done on the host and shared (`cov/covergroup.py`), including
  illegal bins (`run.IllegalBinError`).

## 6. Hosting and integration

- **Run API** (`run.py`, `docs/spec/run-api.md`):
  - `run(image, entry, platform, seed, opts) -> RunResult` with a verdict;
    `run_on(vm)`.
  - `Platform` is memory plus imports, with optional `wait_time`,
    `wait_event`, `on_notify`, `irq_entry`, `observe`.
  - `RunOpts` covers setup/teardown entries, solve backend, cache and bounds,
    trace sinks, coverage, `seed_mode`, `plan` and others.
- **CLI.** `zuspec-bc run IMAGE [--entry --seed --arg --verbosity
  --platform py:mod:attr]` (`cli.py`). There is no build command in be-bc;
  images come from pssc (`pssc build --image`).
- **Session** (`session.py`): a component tree is constructed once, then the
  host calls entries on instances (`call(inst, fn, *args)`). It supports
  `reload` and `bind`. pssc subclasses it.
- **Host ABI v2** (`docs/spec/host-abi.md`; pyvm `interp/host.py`; C
  `pssvm.h`):
  - The engine never blocks. It yields requests, which the host
    `take`s and `complete`s in any order. Many requests can be outstanding
    per call.
  - The **import interface** carries named APIs: `mem` (0), `config` (1,
    reserved), `seq` (2, reserved), and user PSS `import` functions (id 16
    and up).
  - Also: notify, bench reports (`pssvm_report`, attribution to the action in
    flight), reload, events.
  - The header status line still talks of moving "to v2"; the Versioning
    section and the code say v2.
- **SystemVerilog** (`share/sv/`, `share/py/`):
  - `pssvm_pkg.sv` holds the engine class, the platform interface, `pssvm_ctxt`
    (one SV process per request, a FIFO per executor) and the runner.
  - The engine behind it is either pyvm through pyhdl-if (`pssvm_hif_pkg`,
    the generated `pssvm_hif_api_pkg`, `pssvm_dpi_shim.py`) or the C engine
    over DPI-C (`+define+PSSVM_DPI`). Switching engines changes one line of
    SV.
  - `pssvm_uvm_pkg.sv` is a UVM report catcher that forwards
    `uvm_error`/`fatal` into failure attribution.
  - `tb/pssvm_tb.sv` and `pssvm_tb_pkg.sv` are a generic bench: sparse memory
    with windows from MEMMAP (`bench.py`), register, IRQ and observation
    models, `+img=`, `+pssvm_entry`, `+pss_seed`, `+pssvm_trace`.
  - `sv_entries.py` generates a typed SV task per exported action.
  - Tests: `tests/unit/test_sim_tb.py`, `test_sim_host.py`.
- **Server / daemon mode.** pssvm can register with a workspace debug daemon
  (`PSSC_SIM_SOCKET`, `pssvm_pkg.sv:188-213`, the shim at `:708-766`) and
  hold on failure for debugging. The daemon itself, and DAP, live in pssc
  (`src/pssc/devenv/debug/`), not in be-bc.
- **Platforms** (`platform/`):
  - `base.py`: sparse memory.
  - `fake.py`: Tier-0 `RegisterFake`, per-register storage on debug images.
  - `reg_semantics.py`: field kinds (RC, W1C, W1S, hardware-written) from a
    SystemRDL `.rdl` file or another description.

## 7. Tooling

- **Traces:**
  - NDJSON schema v2 (`trace/schema.py`, `docs/spec/trace-schema.md`).
  - Orchestration events: SPAWN, INVOKE, PAR, JOIN, WAIT, SELECT, SOLVE,
    BIND, IMPORT, YIELD.
  - Debug events: stmt, access, import, message, check, chan, notify,
    action, bench, solve, cov, sanitizer.
  - A binary `.pstrace` form (`trace/binary.py`), also written by the C
    engine.
  - `TraceWriter` adds source lines.
- **Replay and diff:**
  - `--platform replay:<trace>` answers reads and imports from a recorded
    trace and checks the order (`trace/replay.py`).
  - `trace/steps.py` `diff` finds the first divergent step.
  - `interp/defuse.py` gives per-statement def/use for trace queries.
- **Sanitizers** (`trace/sanitizers.py`): poll-budget, unmapped,
  access-rule, inflight, rc-read, unbound, unconsumed-irq. They work on
  access events, so they apply to fakes or RTL alike.
- **Debug stub** (`interp/debug.py`, `docs/spec/debug-stub.md` v1):
  - A gdbserver-like JSON protocol: attach, step, continue, pc breaks, access
    watches, stop-on, threads, frames, `read_frame`, `read_comp`,
    `read_heap`, backdoor reads, `exec_snippet`, reload.
  - Transport is in-process or a socket (`interp/stub_socket.py`).
  - The source-level debugger (line to pc, DAP) is pssc's.
- **Hot reload** (`interp/generations.py`, `docs/spec/generations.md`):
  - The API is checked by `api_hash`.
  - The new image loads beside the old one, waits for a quiet point, then
    migrates. There is no on-stack replacement.
- **Coverage** (`cov/`):
  - code (stmt and branch) and register coverage (`coverage.py`);
  - covergroup binning (`covergroup.py`);
  - UCIS `.cdb` export via covsight (`ucis.py`).
- **Fault injection** (`interp/faults.py`, `docs/faults.md`):
  - 8+ scheduler faults, such as ignore-lock, stale-prev and no-lookahead.
  - Enabled by `ZSP_BC_FAULT`.
  - pssc's kill matrix (`tests/compliance/test_fault_kill.py`) proves the
    corpus catches each one. pyvm only.
- **Benchmarks:** `tests/perf/` (oracle performance harness). The bench
  scripts are pssc's (`scripts/bench_bc.py`).

## 8. Is it more than, or different from, PSS?

**The language it executes: PSS only, in practice.**

- The ISA and container are general in shape: coroutines,
  register-SSA, a solve op over dv-solve blobs, and imports.
- The input contract is ir-core's "target-neutral" scenario dialect. Nothing
  in be-bc parses PSS or imports pssc.
- However:
  - the only producer of that dialect is `PSSToScenarioPass`;
  - the dialect's nodes are PSS concepts (action trees, pools, claims,
    traversal sites);
  - lowering applies PSS LRM rules directly: 8.7 typing, 21.1.1 formatting,
    executors (21.7), address spaces (21.13), std_pkg file functions,
    covergroups (19.3).
- There is no zuspec-dataclasses front end and no other language front end.
- Hand-built `ScenarioModule`/`ScCoroutine` input works, and the unit tests
  use it, but it is a test fixture, not a supported second front end.

**Beyond a PSS interpreter: yes, substantially.** be-bc is the whole
execution and verification platform for PSS:

- two interchangeable engines behind one C host ABI;
- running inside an SV/UVM simulation (pyhdl-if or DPI);
- component-function APIs callable from a testbench, which is closer to a
  firmware/driver runtime than to a scenario generator;
- register fakes with SystemRDL field semantics;
- bus-protocol sanitizers;
- record and replay;
- hot reload;
- a debugger stub;
- code, register and functional coverage with UCIS export;
- deterministic cross-engine traces;
- fault injection for checker validation.

**What it is not:**

- not a code generator: gen-py and gen-sv do not exist here, and the
  op-model C/Python/SV targets are pssc's;
- not an AOT compiler (planned only);
- not a host for non-PSS models.

## 9. Gaps and open items

**C engine parity, M14.** The C engine lacks:

- the heap (strings, list/map/set, file_read*);
- address-claim ledger;
- inference;
- state wait;
- subset JOIN;
- `run_start` / `run_end` hooks;
- pools other than state, buffer and small resource pools;
- expression-weighted `dist` in cones;
- source-level unsat cores;
- action events and the plan log;
- parts of the debug stub (snippets, multi-thread step).

**Refused on every engine (located):**

- `soft` or `dist` below the top level;
- `unique` over arrays (M6);
- dynamic `set_executor`;
- opaque address spaces;
- shared allocation modes;
- claims inside structs;
- `%p`;
- string ordering;
- some aggregate literals.

**Reserved but not implemented:** the `config` and `seq` import APIs
(M6/M8).

**Doc and code drift to clean up:**

- `heap.md` status line ("not implemented");
- `host-abi.md` status line (moving to v2);
- `components.md` opening ("native refuses");
- rt-eng README ("walking skeleton");
- `lower/__init__.py` and `control.py` "M1 scope" text;
- resource pool limit: 63 in `zbc_engine.c` versus 64 in `activation.md`.

**Packaging:** `pyproject.toml` lists `zuspec-rt-eng` as a hard dependency,
but no be-bc module imports it. rt-eng in turn lists be-bc as a dev
dependency, so the two are circular at the packaging level only.

**AOT / compiled tier:** named in the determinism contract and ADR-001; no
code exists.
