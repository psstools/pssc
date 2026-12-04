# pssc / Zuspec: existing assets for a "see what your PSS test is doing" product

Survey of the local checkout (`/packets/psstools/pssc-debug`, branch `labs/cuts`,
2026-12-01). Paths are relative to the repo root; `be-bc` is
`packages/zuspec-be-bc/src/zuspec/be/bc/`, `ir-core` is
`packages/zuspec-ir-core/src/zuspec/ir/core/`.

**Headline finding.** The brief assumed a compiler with some trace hooks. The
checkout already holds a nearly complete develop/test/debug environment:
`pssc test` (pssunit runner), a per-statement NDJSON trace with source
locations and sim time, `pssc dbg` (CLI debugger with reverse step), `pssc dap`
(a DAP server VS Code can use), `pssc trace why` (dataflow back-trace of a
register value), `pssc cov` (statement/branch/register/covergroup coverage into
covsight/UCIS), a workspace daemon, server-mode simulations with hot reload,
and a UVM bridge package. The plan tracking it
(`docs/design/pss-test-debug-env-plan.md`) has 164 of 167 items ticked. What
is missing is mostly *presentation*: no GUI, no VS Code extension shipped, no
UVM transaction recording, no constraint-level "why this value".

---

## 1. Execution / trace data produced when a model runs on bc

### 1.1 The trace file (the primary asset)

- `be-bc/trace/schema.py` -- `TraceEvent(seq, kind, coro, src_ref, detail)`,
  serialized as JSONL with a one-line versioned header (`{"zbc_trace": 2, ...}`),
  sorted keys, so a run's trace is a deterministic byte stream (used for
  differential testing). Version 2.
- Two event families, one file:
  - **Orchestration** (`EventKind.ALL`): `SPAWN INVOKE PAR JOIN WAIT SELECT
    SOLVE BIND IMPORT YIELD` -- mirror the ZBC opcodes; the activity
    skeleton of the run.
  - **Debug** (`EventKind.DEBUG`, `be-bc/trace/events.py`, bit-masked per
    coroutine via `VM.watch`): `stmt` (PSS statement start, with `pc`, `path`,
    `scope`, and `defs`/`uses` from `interp/defuse.py`), `branch` (arm taken,
    incl. implicit else), `call`/`return` (fn, depth, retval), `test.start/end`,
    `access` (`rw`, `width`, `addr`, `data`; register path and fields added by
    the pssc fake platform), `import` (name, args, ret, mocked), `message`
    (severity/text), `check` (pass/fail of a named check function), `chan`
    (put/get/try, value), `notify` (irq/channel delivered), `sanitizer`
    (inflight, unmapped...), `action` (stimulus id, type, start/end,
    `inferred_for`), `bench` (a UVM error/assert attributed to the action in
    flight; `in_flight` list), `reload`, `solve` (site, type, seed, `values`,
    `softs`, `dropped` softs with file/line), `cov` (covergroup sample).
- Every event with a location carries `file`/`line` (NDJSON) or a `src_ref`
  into the image's provenance table (binary `.pstrace`, what the C engine
  writes); `pssc trace` resolves the latter through the image.
- In a simulation each event also has `t`, sim time in fs
  (`be-bc/trace/writer.py:94`, `+pssvm.trace=DIR`; `docs/simulation.rst`
  "Traces and waveforms"), so a waveform time maps to the PSS line that was
  running (`pssc trace show --at 1.234us`).
- Where written: `pssc test --trace all|fail` ->
  `.pssunit/traces/<test-id>.ndjson`; `pssc run`; `+pssvm.trace=DIR` from SV.
- Readers: `src/pssc/devenv/trace_cmd.py` (`show`, `--at`, `--line FILE:N`),
  `trace_why.py` (`why`: the last write to a register, its statement, each
  value it read followed back through `defs`/`uses` to a `read`, `import`,
  `call`, `input` or `initial` leaf), `trace_reg.py` (`slice`: every access to
  a register with its statement; `diff`: first divergence of two runs).
  JSON schemas: `docs/schemas/pssc.trace-{show,why,slice,diff}-1.json`.
- Replay: `be-bc/trace/replay.py`, `pssc run --platform replay:<trace>`
  (`EV_PLATFORM` = access/import/notify is what a replay feeds back).

### 1.2 Other run-time records

- **Solve hook**: `be-bc/run.py` `RunOpts(on_solve=...)` -- a Python callback
  per solve; `scripts/bench_bc.py --variety` uses it to histogram every
  `rand` leaf over seeds. The `solve` trace event records values, seed, softs
  in force and dropped softs (with locations). NOT recorded: which hard
  constraint bound a value, the solver's search, or an unsat core for a
  successful solve.
- **Activation table / action tree at run time**: `be-bc/interp/activation.py`
  (`ActivationTable`, `describe`, `_conflict`, `_why_producers`),
  `interp/state_chain.py` (`StateChains.why`), `interp/unsat_core.py`
  (`explain`). These produce *failure* explanations as located text (see §2),
  not a persisted record of a successful activation.
- **Host requests**: `be-bc/interp/host.py` `HostCall` (one call against a
  host; frame, root, notify hook) -- every request carries its executor id
  (`EXEC_SET`, `exec_path`/`exec_id`; `packages/zuspec-be-bc/docs/spec/host-abi.md`). Memory and
  import requests are Python objects in process, SV `zsp_rt_bc_platform_if`
  requests in simulation; they are *not* logged as such -- the `access` and
  `import` trace events are their record.
- **Channels / events**: image `EVENT` section, `event_id(path)`; `chan` and
  `notify` trace events.
- **pssvm Python face**: `src/pssc/pssvm.py` -- `pssvm.load("x.zbc")`,
  `vm.create(platform, ...)`, exports by name, `traverse(action, **fields)`.
  The fake platform (`be-bc/platform/fake.py`) keeps `RegisterFake.bus`
  (one dict per access: op, width, addr, data, `reg` path, `fields`,
  `src` as `file:line`) and `pv.on_write/on_read` hooks.
- **SV runtime**: `zsp_rt_bc_pkg.sv` (be-bc `share/sv/` and rt-eng's native
  variant), `src/pssc/share/sv/pssvm_pkg.sv` (`pssvm_if`, runner, listener
  events `pssvm_event` with `action` and `located()`), `tb/pssvm_tb*.sv`
  (generic bench). `pssvm_dbg` module (`pssvm_pkg.sv:1161`,
  `+pssvm.dbg_signal=1`): `cur_op`, `cur_file`, `cur_line`, `seq` as
  waveform signals -- the only waveform-side visibility today.
- **pssunit**: `src/pssc/std_libs/pssunit_pkg.pss`; `pssc test --json`
  prints NDJSON `pssunit.events/1` (`run.start/end`, `test.start/end`,
  `mutate.end`, `mutant.end`), plus CTRF/JUnit/`--report`; `.pssunit/results.json`,
  `lastfailed`; `--seeds N` reports the failing seed.
- **Coverage**: `pssc test --cov PATH` (JSON or covsight `.cdb`/UCIS),
  `pssc cov gaps|diff|report|lcov|cobertura|merge|from-trace`
  (`src/pssc/devenv/cov_cmd.py`, `be-bc/cov/`). Statements, branch arms,
  registers, field bins, covergroups.

### 1.3 What is NOT recorded today

- Which **constraint** produced a value (only soft constraints dropped, and
  unsat cores on failure). No per-variable domain before/after.
- **Timing** outside simulation (no wall-clock or tick per event in
  `pssc test`; `t` exists only under `+pssvm.trace`).
- The **DUT side**: bus latency, response data beyond `data`, interrupts
  other than `notify`.
- `action`, `solve` events: **Python VM only** (not the C engine); `stmt`,
  `branch`, `chan` need a **debug lowering** (release images carry none).
- Inferred-action *reasoning* for a successful run (only `inferred_for` id).
- No persistent record of the action tree instance / activation table per run
  (the `SOLVE`/`INVOKE` orchestration events are the proxy).

## 2. Static "intent" data

- **`pssc cuts`** (`src/pssc/cuts.py`, ir-core `xf/pss_lower/cut_report.py`,
  `docs/design/cut-points.md` §5): per export, each solve `Piece` (cone,
  nodes, n_vars/n_rand/n_constraints, `scaling` O(1)/O(count)/hub/model,
  repeated sites) with `Merge` records (cause, nodes, source locs) saying
  which construct tied actions together, and `Inexact` records (a state or
  buffer input whose producer is inferred). `--json`, `--strict`.
- **Inference failure explanations** (`docs/design/inference-debug.md`,
  steps 1-5 done, uncommitted): conflicting constraints printed as PSS text
  with owning traversal and `file:line`, pins in the core, per-candidate
  buffer chains (`cons <- xf2 <- xf1 <- src`), state reachability per
  writer with the blocking constraints. Tests
  `tests/unit/integration/test_infer_debug.py`. Not yet: static projection
  warnings in `pssc cuts` (step 6), solver-native cores (7), who holds a
  locked object (8).
- **`--emit-manifest`** (`src/pssc/targets/manifest.py`, VERSION 1,
  `docs/op-model-manifest.md`): components, operations with signatures and
  the registers each reads/writes, register offsets/strides, value-struct bit
  layouts, annotations, produced files, and `_flow` (pools, bindings, icl).
  `pssc model api|regs|explain|tests` queries it (schema `pssc.model/1`).
- **Elaboration tables** in ir-core `xf/pss_lower/`: `pools.py` (`PoolTable`),
  `icl.py` (`IclTable`: producers/consumers per pool), `ConeTable`,
  `FlowChecks`, `SamplePoints`, `action_tree.py` (`ScActionTree`: every
  handle, anonymous site and replicate instance as a node with slot range;
  cones), `comp_tree.py`. One walk, read by the manifest and SV target.
- **`pssc image ls`** (`pssc.image/1`): roots, API hash, exported actions.
- **`scripts/bench_bc.py --variety`**: per-leaf value distributions, solve
  counts, stage times, cone shape, over seeds and a constant sweep.
- **`pssc build --image`** keeps PSS sources in the image unless
  `--no-sources`, so a trace can be shown against source without the tree.

## 3. Source-location story

- ast2ir gives every IR node a `loc`; `src/pssc/diag.py` renders
  `file:line:col: severity: message [PSSnnn]` with a caret, from pssparser's
  structured markers (`ParseException.markers`); `diag.at` / `diag.Refusal`
  make every gate refusal located (the matrix requires it).
- be-bc `lower/provenance.py` `ProvenanceBuilder` carries `loc`, the
  statement `comment` and the original name into the image's `Prov` table;
  `src_ref` on every opcode/trace event indexes it. `fake.py:370 where()`
  and `cov/ucis.py where()` resolve to `file:line`.
- Comments: `src/pssc/targets/comments.py` carries PSS prose into generated
  C/SV/Python; the provenance table also carries statement comments into the
  image (T1-E asserts it).
- **Yes, a runtime event maps to a PSS line today**: `pssc trace show --at
  IDX|TIME`, `--line FILE:N` (events that ran a line), `pssvm_dbg` signals,
  and `pssvm_event.located()` in SV reports. Granularity is the statement;
  there is no column/expression-level mapping for a value, and a `call`
  event without a location maps to the last located event before it.

## 4. CLI / agent interface

- Subcommands (`pssc --help`): `compile parse cuts test run model build image
  dbg sim dap cov trace daemon help targets sv-core-path sv-pssvm-path sv-api
  py-api c-core-path cpp-core-path`.
- `--json` on: `test` (NDJSON events / catalog), `cuts`, `build`, `daemon`,
  `help` (`pssc.help/1`: every command, its arguments and output schemas --
  machine-discoverable), `trace show|why|slice|diff`, `cov *`, `model *`,
  `image ls`, `dbg *` (`pssunit.stop/1` for run/step results). Schemas in
  `docs/schemas/*.json`; CLI reference `docs/cli-reference.rst`
  (generated by `pssc help --rst`).
- **Workspace daemon** `pssd` (`src/pssc/devenv/daemon.py`, `protocol.py`,
  `client.py`): length-framed JSON over a Unix socket; `run argv` keeps the
  elaborated model and debug sessions warm, restarts on a source fingerprint
  change. This is the "fast stateful `--json` CLI" the memory note refers to
  (design §14: CLI, not MCP).
- `pssc dbg`: start/break/watch (register or field access)/run/step/next/out/
  back/rc (reverse)/pause/bt/locals/regs/bus/eval (PSS expressions)/threads/
  reload/end/list. `pssc dap`: DAP on stdio (conditional, hit-count, log
  points; `pssc/reload` custom request), `src/pssc/devenv/debug/dap.py`.
  Engine side: `packages/zuspec-be-bc/docs/spec/debug-stub.md`, `interp/debug.py` (pyvm
  `Stub`), rt-eng `NativeStub` / `pssvm_stub.c`.
- `pssc sim list|run|log|reload|attach|resume|end`: server-mode simulations
  (`+pssvm.serve=NAME`) registered with the daemon; `attach` opens a `dbg`
  session on a live sim; `dbg_on_fail` holds a failing test for it.
- `pssc sv-api` / `pssc py-api`: typed SV package / typing-only Python module
  from the image alone.
- `pssc test`: `-k`, `-m`, `--lf`, `--changed` (slice-based), `--watch`,
  `--seeds`, `-j`, `--engine py|c|gen-py|gen-sv`, `--platform
  fake|py:MOD|sim:S`, `--trace`, `--cov`, `--mutate`, `--ctrf/--junit`.
- `packages/agent-skills-pss/`: an agent-skills package for PSS (pssparser
  skills); nothing debug-specific yet.

## 5. UVM / SV integration points

- `src/pssc/share/sv/pssvm_pkg.sv`: `pssvm::load(img, opts)`, `pssvm_if`,
  the runner (prints `PSSVM-TEST`, `PSSVM-TRACE`, `PSSVM-SUMMARY`),
  `pssvm_listener` (`on_error/on_fatal` with `pssvm_event.action` and
  `located()`), `pssvm_dbg` module, `pssvm_dbg_wait`.
- `src/pssc/share/sv/pssvm_uvm_pkg.sv`: **the UVM bridge, both ways** --
  `pssvm_uvm_listener` (VM failures -> `uvm_error/uvm_fatal` id `PSSVM`,
  located at the PSS source) and `pssvm_report_catcher` (every `uvm_error`/
  `uvm_fatal` -> `pssvm_report`, recorded against the action in flight as a
  `bench` trace event and fails the test). Design:
  `docs/design/bench-failure-attribution.md` (stimulus ids, attribution by
  evidence).
- Generic bench `share/sv/tb/pssvm_tb.sv`, `pssvm_tb_pkg.sv`;
  plusargs `+pssvm.[<engine>.]key=value` (`docs/runtime-options.rst`):
  `img root platform seed seed_mode verbosity trace dbg_signal dbg_start
  dbg_on_fail serve run impl`, `+pssvm.tb.*` (entry/args/mem/reg/irq/lat/
  fuzz/win/out), `+pssunit.tests`.
- op-model-sv (`src/pssc/targets/sv/`): generated classes keep PSS names,
  `<root>_root#(Timp)::create(imp, ...)` returns `<root>_ctxt_if` with exported
  actions/functions; `op-model-sv-vm` facade over the VM; `+pssvm.impl=vm|gen`
  swaps them at run time.
- Example UVM bench: `examples/fw_wb_dma_uvm/tests/uvm/` (env, scoreboard,
  comparator, `wb_dma_xact_tap`, `wb_dma_mon_adapter`, reg forward, tests).
- **No transaction recording anywhere**: grep for `begin_tr`, `end_tr`,
  `tr_db`, `uvm_transaction`, `record_field`, `$fsdbDump*` in `src/pssc/share`,
  be-bc `share`, and `examples` finds nothing. No `uvm_sequence` bridge
  (PSS drives through the import/memory seam, not as a sequence).
- `docs/simulation.rst` "Not yet": exported actions are not run by the C
  engine in sim (functions are); string results and struct-argument writes
  not carried.

## 6. Existing design writing on debug / visibility / UI

- `docs/design/pss-test-debug-env-design.md` (1426 lines, rev 2) -- the
  design of record: §10 simulation integration, §12 debugging, §14 "the CLI
  as the AI interface", §13 formal (deferred). Plan:
  `pss-test-debug-env-plan.md` (4398 lines; §11 status log; P0-P4 done or
  in progress, P5 replay/time travel partly landed).
- `docs/design/bc-debugger-plan.md` -- DAP-native debugger for both engines,
  "stop on anything, watch anything".
- `docs/design/inference-debug.md` -- why inference fails (cores, chains,
  reachability).
- `docs/design/bench-failure-attribution.md`, `pss-checking-design.md` --
  attributing bench failures to PSS stimulus; moving checks into PSS.
- `docs/design/verification-engineer-value.md`, `pss-as-test-language-vision.md`,
  `simulation-entry-point.md` -- the value-proposition and positioning
  papers; mention `trlog` (github.com/fvutils/trlog) as a transaction-log
  direction.
- `docs/design/cut-points.md` §5 "Telling users where we cannot cut";
  `long-scenario-bench.md`, `inference-scaling-report.md`.
- User docs: `docs/debugging.rst` (breakpoints, watches, variables,
  expressions, Python API, CLI sessions, VS Code via launch.json, traces,
  replay and time travel, "where a value came from"), `docs/simulation.rst`,
  `docs/coverage.rst`, `docs/hot-reload.rst`, `docs/test-command.rst`.
- `docs/pss-features.md` / `docs/design/pss-features-work/*`: a per-LRM-row
  support matrix; "debug" appears only as evidence (traces as tests), e.g.
  CS.49 "which softs were dropped, and why, is in the solve trace", INF.8
  "no valid completion: located error that says why". **No doc discusses a
  GUI, a waveform-side viewer, or visualization.**

## 7. Release / distribution

- pssc: `pyproject.toml` name `pssc`, **Apache-2.0** (`LICENSE`, `NOTICE`),
  Python >= 3.12, depends on `pssparser>=3.6`, `zuspec-ir-core>=0.3.0`,
  `zuspec-be-{py,sv,sw,bc}`, `zuspec-dataclasses`; console script `pssc`,
  entry points for `dv_flow.mgr` and `pytest11`. Dev checkout via **ivpm**
  (`ivpm.yaml`: git clones of psstools/pssparser, zuspec/*, fvutils/dv-solve,
  covsight/covsight; vendored venv `packages/python/`).
- PyPI: `docs/design/zuspec-pypi-release-plan.md` -- the zuspec set released
  0.1.0 (2026-09-01) via a shared tag-triggered workflow; goal `uvx pssc`.
- Editor: **no VS Code extension or language server in the tree.**
  `docs/debugging.rst` names a `vscode-pss-support` extension as "still to
  come" (debug type `pss` would run `pssc dap`). pssparser ships
  `@psstools/pssparser` (`packages/pssparser/ts/`): the C++ core compiled to
  WASM with a TypeScript API, runs in Node and the browser, aimed at
  "editor parity" -- a building block for a web/editor UI, not an LSP.

---

## Gaps (honest)

1. **Presentation layer**: everything is CLI/JSON. No GUI, no waveform-viewer
   integration beyond four signals in `pssvm_dbg`, no timeline/action-tree
   visualization, no web UI. The WASM parser exists but nothing consumes it
   for a UI.
2. **No VS Code extension shipped**; DAP server exists, the extension is a
   stated TODO.
3. **No UVM transaction recording / `trlog` integration**: PSS activity is not
   visible in a vendor's transaction-stream viewer. The UVM bridge is
   report-level (errors in/out), not transaction-level.
4. **Constraint-level "why"**: a successful solve records values and dropped
   softs only; no "this constraint bound x", no domains. Unsat cores exist only
   on failure, and are solver-expensive (deletion cores).
5. **Engine asymmetry**: `action`/`solve` events and reverse-step are Python
   VM only; the C engine (what a commercial-sim deployment would run) writes
   binary traces with `src_ref` and no `stmt`/`solve` events, so `trace why`
   degrades to "the access alone".
6. **Debug lowering required** for statement/branch/channel events; release
   images carry none -- a lab/CI run has only the orchestration skeleton and
   accesses.
7. **No per-run persisted action-tree instance** (which node ran where, slot
   values at each solve) beyond reconstructing it from `SOLVE`/`INVOKE`/
   `action` events.
8. **Exported actions do not yet run on the C engine in simulation**
   (`docs/simulation.rst` "Not yet"); commercial simulators untested
   (Verilator only, per the plan's owner answers).
9. **Timing** outside simulation is absent; in simulation only `t` per event,
   no latency/bus-occupancy derived views.
10. **No evidence base for an "easier to debug" claim**: no user study,
    benchmark design or metrics exist in the tree (`user_framing.md` asks for
    one); `inference-debug.md`'s calibrated probe models are the closest
    thing to a "did the message name the right line" measure.
