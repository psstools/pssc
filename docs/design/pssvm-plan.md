# PSS VM: implementation plan and status

Design: `docs/design/pssvm-in-practice.md`. The owner accepted it on
2026-11-25. Its §3.0 is the user-facing target; §4 and §8 record the
rulings. This file is the working plan. Update the status column as each
step lands, so a fresh session can resume from this file alone.

**Owner direction, 2026-11-25: focus on the Python interpreter (pyvm).**
The C interpreter (rt-eng) may fall behind. Whether it is picked up again
depends on what is learned about pyvm's performance. So:
- the steps below are done for pyvm and its host layers only;
- their rt-eng parts are deferred;
- rt-eng should refuse an image it cannot run, at load, rather than run it
  wrong, and nothing more is spent on it;
- record pyvm performance numbers as the work goes (`scripts/bench_bc.py`),
  since they decide whether the C engine comes back.

Rules that apply to every step:
- **Commits and pushes are the owner's.** Never commit or push.
- **pyvm first.** pyvm is the oracle and, for now, the only target. Test
  the C engine only where a change touches it anyway.
- **One ABI version.** Rename and change in place, with no compatibility
  shims.
- **Logs go to files.** Write build and test output to `*.log` and show
  only the tail or failures.

## Steps

| # | Step | Repos | Design § | Status |
|---|---|---|---|---|
| 1 | C engine: turn silent gaps into load-time refusals; triage the 13 rt-eng test failures | rt-eng, be-bc | §4.4 | **done** (uncommitted): see the log |
| 2 | Part select in constraints on bc (`src[1:0] == 0`): wpk inbox `68da22e035f1` | zuspec-solver | §3.0.6 n1 | **done** (uncommitted): see the log |
| 3 | `--export-action` globs (`*`, `**`), wired to `pssc build --image`; exported set recorded in META `pssc.exports` for now (ENTRY rows kept for pssunit; ENTRY flag in step 4); `pssc image ls [--json]`; run-time name lookup helper | pssc | §3.0.7 | **done** (uncommitted): see the log |
| 4 | Image metadata in one format version: API section; IMPORT signatures; CLASS rows; profile flags and per-profile opcode ranges; normative LAYOUT and field operands as offset+width; several root candidates (COMP/ACT per candidate); export flags; per-root api_hash | be-bc, ir-core, rt-core (`zbc_format.h`), rt-eng | §2, §3.1, §5.3, §3.0.6 n2 | **done** (uncommitted), except field operands as offset+width (deferred): see the log |
| 5 | Concurrency: one traversal slot per engine, FIFO queue of traversals; concurrent function calls; deadlock check across calls; IRQ folded into exported function calls; self-wait detection | be-bc, rt-eng | §4.1 | **done** (uncommitted), pyvm; C refuses a second traversal: see the log |
| 6 | Host ABI: handle table, `new`/`release`, `link`/`link_check`, synchronous non-blocking imports (solve imports at construction), listeners (error/fatal; fatal ends sim by default, releases blocked and queued calls), `step`/`pending`, C completion object + `on_done`; per-engine DPI staging | be-bc, rt-eng | §3.2, §3.5, §4.3, §4.5, §3.0.6 n3 | **done** (uncommitted), pyvm; C: deferred, refuses a second DPI engine: see the log |
| 7 | `zsp_rt_bc_pkg`: one interface, two variants chosen by compile (common `.svh` in be-bc `share/sv`, C variant in rt-eng); generated engine classes from one method list; C prefix `zbrt_` | be-bc, rt-eng | §2.1, §4.9 | **done** (uncommitted), pyvm; the C variant is the moved DPI code and refuses the step-6 surface; C ABI rename (`zbrt_`) deferred: see the log |
| 8 | pssc: `pssvm_pkg` (`pssvm_if`, `pssvm::load`, listeners, by-name traverse with overrides and `comp=`), `pssc sv-api` generator from the image (imp_if over `pss_mem_if`, imp_base #(BaseT), exp_if, `<type>_rt::create(pssvm_if, imp, ctor)`); exported actions live; WB DMA bench moved over | pssc | §3.0.2–3.0.4 | todo |
| 9 | Python mirror: typed facade from the image; `pssvm.load`; `--engine` behind one Protocol | pssc, be-bc | §3.4 | todo |
| 10 | Conformance: rt-bc image-level suite (no pssc); corpus runner presented as implementation-neutral | be-bc, pss-corpus | §2.1 | todo |
| later | host constraints on traversals; returning chosen fields; native layout + AOT; multiple outstanding requests in C (M14); cocotb | | §4.7, §5.3, §6.2, §6.5 | — |

Open (not blocking): `zbrt` for the SV generic package as well (§8 Q4).

## Status log

- 2026-11-25: design accepted; plan written; step 1 started.
- 2026-11-25: step 1. `zbc_image_check` (rt-eng `zbc_engine.c`) refuses
  images whose activations infer actions (`act_infers`: actnode
  `infer0`/`sinfer0`, actpick `n_infer`) or number uids (`act_numbers_uids`:
  actinit `unknown == 2`). New halts are `ZBC_HALT_INFER`/`ZBC_HALT_UID`
  (`zbc_engine.h`), with messages in `pssvm_host.c`. be-bc `format/spec.py`
  now documents `unknown == 2`, and rt-core's `zbc_format.h` was
  regenerated (one comment line). New test:
  `tests/unit/test_bc_c_engine_refusals.py` (4 corpus models, passing).
  To do: refresh the `bc-sim.toml` reasons after the sim lane.
- 2026-11-25: step 1. The 13 rt-eng failures (`tests/test_events.py`) are
  fixed. The C engine's `stmt` events lacked `defs`/`uses`, which pyvm has
  emitted since be-bc `0576baa` (`interp/defuse.py`). They are ported in
  `zbc_interp.c` (`du_collect`/`du_emit`), and the detail keys are now
  written sorted, which also fixes `pc` coming before `path`. rt-eng is
  367/367. be-bc `docs/spec/trace-schema.md`'s `stmt` row was updated to
  match.
- 2026-11-25: step 1, revised after the sim lane. Refusing every image with
  inference *candidates* broke three cases that pass on C
  (`flow.state.basic`, `flow.state.prev`, `flow.select.infer.enum`): the
  candidates are there, but no inference is needed. The split now is:
  - refused at load, because these are always wrong without inference: a
    stream needing an inferred partner (`act_infers_streams`, which reads
    sinfer0's stream block), and uid numbering;
  - left to run: an inferred buffer producer or state writer. A solve that
    fails with INFER constraints in its cone, or a buffer pick with
    inferred producers, sets `zbc_yield_t.err_infer`. The host error then
    reads "solve: unsatisfiable (-21): the solve may need an inferred
    action, and action inference is not supported by the C engine yet
    (M14)".

  Checked on 7 of the 8 corpus cases. `resource.prevents_inference` still
  fails as a plain unsat, through the parallel-branch lock check, which is
  a different path; its reason in bc-sim.toml says so. The bc-sim.toml
  reasons are refreshed. The sim lane is unchanged at 1107 pass / 175
  xfail.
- 2026-11-25: step 1 done. pssc `tests/unit` gives 4929 passed and 3
  failed, and none of the 3 is caused by step 1:
  - `test_ir_walk` ×2: `ast2ir.py`/`bc_session.py` walk fields themselves
    (`anchor`). This was already there; it is the packet's IR-walk refactor
    item.
  - `test_doc_references::test_the_archived_notes_say_they_are_archived`:
    `be-bc-survey.md` and `pss-mock-executor.md` are committed without the
    banner, and the owner's untracked `be-bc-sim-interface-review.md` has
    none either. The two new pssvm docs were added to the allow-list.

  Changed files, all uncommitted:
  - rt-eng: `zbc_engine.c`, `zbc_engine.h`, `zbc_interp.c`, `zbc_interp.h`,
    `pssvm_host.c`;
  - rt-core: `zbc_format.h`;
  - be-bc: `format/spec.py`, `docs/spec/trace-schema.md`;
  - pssc: `tests/compliance/expected/bc-sim.toml`,
    `tests/unit/test_bc_c_engine_refusals.py`,
    `tests/unit/test_doc_references.py`.
- 2026-11-25: step 2 started.
- 2026-11-25: the owner put the C engine on hold (see the top of this file).
  rt-eng parts of steps 4–7 are deferred. In step 7, the "two variants" of
  `zsp_rt_bc_pkg` become the pyvm variant now and the C variant later, but
  the one-interface split still holds.

- 2026-11-25: step 2 done. The root cause was in zuspec-solver, not ir-core:
  `translate/walk.py` `_expr` treated every `ExprSubscript` as an array
  element. Subscripts are now decided by the subscripted value's type, the
  same rule as `targets/bit_select.py`:
  - a part select becomes dv-solve `EXPR_EXTRACT`;
  - a constant bit select is a one-bit extract, and a run-time one is
    `(x >> i)` cast to one bit;
  - a non-constant part select or an out-of-range select is refused,
    located at the constraint.

  `sink.py` gained `expr_extract`. pyvm and the C engine share the blob, so
  both solve it. Tests:
  - `tests/unit/integration/test_bc_part_select_constraints.py` (12);
  - zuspec-solver `tests/translate/test_selects.py`.

  Suites: zuspec-solver 88, be-bc 565, ir-core 244, pssc bc-related units
  280 and integration 1280, compliance bc 1280, all passing. `bc.toml` is
  unchanged. Spotted and not fixed:
  - a `rand list` sized only by `l.size() == 3` in a constraint is unsat,
    because the solver takes a list's length as fixed;
  - `pssc build` reports "cannot lower …" errors without a location.
- 2026-11-25: step 3 done (pssc only).
  - `src/pssc/qnames.py` (pure Python): export globs (`*` within a `::`
    segment, `**` across; a pattern matches the whole name or a
    `::`-aligned suffix, so `'*'` is every action) and the run-time
    `lookup` (exact, else unique `::`-aligned suffix; ambiguity lists all
    candidates; not-found lists the closest, by difflib).
  - `pssc compile --export-action`: `driver._expand_export_patterns`
    expands patterns once for every target (sv, sv-pure, op-model-*);
    abstract matches are skipped, a no-match is an error, plain names go
    to each target's own resolver as before.
  - `pssc build --image --export-action PATTERN`: `build_cmd.exports`
    writes META `pssc.exports` (`pssc.exports/1`: roots with api hash and
    constructor, actions with roots, fixed params and `by`, and
    `skipped`). Interim until the ENTRY export flag (step 4); no ENTRY row
    is removed. `pssc build --json` gains `exports` and `skipped`.
  - `pssc image ls IMAGE [--json]` (`devenv/image_cmd.py`; schema
    `docs/schemas/pssc.image-catalog-1.json`); `docs/cli.md` section,
    `docs/cli-reference.rst` regenerated.
  - Decisions: PSS `export` statements whose action is not under the
    root are skipped and reported, not refused (one source set, several
    roots); a plain `--export-action` name is looked up over every action
    in the sources, so it can be ambiguous with one not under the root;
    the constructor is found by name (`initialize`/`init`/`ctor`) and
    `addr_handle_t` prints as `chandle` (the typedef does not reach the
    IR); on op-model targets a pattern's match that the target refuses
    (activity, rand) is still refused, only abstract ones are skipped.
  - Tests: `tests/unit/test_qnames.py`, `tests/unit/test_build_exports.py`,
    two in `tests/progseq/test_op_model_entry.py`, one in
    `tests/unit/test_target_sv_oo.py`. pssc `tests/unit`: 4987 passed,
    3 failed (the same 3 as after step 1).

- 2026-11-25: step 4 done, but for one deferred part. The `.zbc` format is
  now **2.0** (`VERSION_MAJOR` 2), changed in place: a 1.x image is refused
  by both engines ("rebuild the image").
  - **Profiles.** Header bits `ZBC_HDR_EXT_MASK` (0xFF00) declare extension
    profiles; `ZBC_HDR_EXT_PSS` (0x0100) is the `pss` extension. Opcodes are
    ranged per profile: core 0x00–0x7F, `pss` 0x80–0xBF (0xC0–0xFF for the
    next front end). The `pss` opcodes were renumbered: `SELECT` 0x80,
    `SCOPE_ENTER` 0x81, `SOLVE_NODE` 0x82, `COV_SAMPLE` 0x83, `EXEC_SET`
    0x84, `EXEC_GET` 0x85, `LD_COMP` 0x86, `ST_COMP` 0x87. The writer sets the
    bit from what the model uses (`ZbcModel.extensions`). pyvm
    (`ZbcModel.from_container`) and the C engine (`zbc_reader.c`,
    `zbc_image_check`; new `ZBC_ERR_BAD_PROFILE` -29) refuse an extension
    they do not implement and an extension opcode the image does not
    declare.
  - **ENTRY** rows have `flags` (`ZBC_ENTRY_F_EXPORTED`) and `fixed` (the
    export statement's fields); 40 bytes. The exported set is in the API
    hash when it is not empty. The interim META `pssc.exports` is gone.
  - **IMPORT** rows carry `api`, `flags` (blocking, target, solve), the
    qualified name and the signature (`sig` JSON); a read-back image
    restores `ZbcModel.imports`, so generations' reload check names an
    import-only change. ir-core's `ScImportDecl` gained `qname`,
    `is_target`, `is_solve`.
  - **API** section (35): `mem` 0, `config` 1, `seq` 2, then one user API
    per scope declaring imports (16 up, name order). Requests still route
    by `fn_id`; routing by `(api, fn)` is step 6.
  - **CLASS** section (36): per component type in the tree (and its bases),
    per action with an entry (and its bases), per plain-data struct they
    hold: qname, kind, base, the action's coroutine (`traverse`), native
    size/align, fields with offsets, and a component's function entries.
  - **Normative layout** (`be-bc abi/layout.py`, value-abi.md §2.1): C's
    layout over the slot leaves, nested by dotted path. CLASS carries it
    per type, LAYOUT per component slot (`[name, descriptor, offset]`, and
    `size`).
  - **Root candidates**: ROOT section (37), one row per candidate (type,
    constructor, API hash); row 0 is the image's own root. Each other
    candidate is a complete image of its own, nested in ROOTIMG (38)
    (`ZbcModel.root_model`). The C engine ignores both and runs row 0.
    `pssc build --root` is repeatable and takes globs. ir-core now skips,
    rather than refuses, an `export` statement for an action not under an
    explicitly given root (one source set, several roots), and falls back
    to the auto exports when none is under it.
  - **pssc**: `build_cmd.mark_exports` flags ENTRY rows across all root
    candidates; `pssc image ls` reads ROOT rows and ENTRY flags (output and
    `pssc.image-catalog/1` unchanged); `pssc build --json` gains `roots`.
    The step-3 follow-up is in: a plain `--export-action` name resolves
    among the actions under the root candidates only (a not-found name
    that only an action elsewhere has is "not under root").
  - **Deferred: field operands as offset+width.** `LD_FIELD`/`ST_FIELD`/
    `LD_COMP`/`ST_COMP` still take slot indices, and so do the ACT, SOLVE
    (write-back pairs), EVENT and actinit tables. Moving them is not a
    mechanical change in the C interpreter: every table that names a slot
    would need an offset→slot map or a native object store in both engines.
    The layout is normative metadata now, so the operand change can follow
    without a second layout decision, but it is a second format bump.
  - Not done: code sharing between root candidates (each nested image
    carries its own code; only the size changes when it is shared); CLASS
    has no `init_down`/`init_up` methods (they are inlined into
    `$comp_init`); the constructor is still found by name
    (`initialize`/`init`/`ctor`).
  - Docs: be-bc `docs/spec/zbc-format.md` (records, sections, LAYOUT,
    CLASS, ROOT, ENTRY, IDENT, Profiles), `value-abi.md` §2.1,
    `host-abi.md` (image sections), and the opcode numbers in
    `activation.md`, `components.md`, `coverage.md`; pssc `docs/cli.md`,
    `docs/cli-reference.rst`.
  - Tests: be-bc `tests/unit/format/test_metadata_sections.py` (16) and an
    extra generations test; rt-eng `test_engine_safety.py` (3 new: undeclared
    extension opcode ×2, unknown extension bit); pssc
    `test_build_exports.py` (multi-root, root pattern, plain-name
    resolution, CLASS/API in a built image).
  - Suites (before → after): be-bc 589 → 611; rt-eng 367 → 370; ir-core 244;
    compliance bc 1280 → 1280; bc-sim 1107 pass / 175 xfail, unchanged;
    pssc `tests/unit` 4987 passed / 3 failed → 4991 passed / 3 failed (the
    same 3 as after step 1). Two unit tests moved with the format, both on
    purpose: `test_located_errors` (a release image's ROOT row now carries
    its API hash) and `test_release_zbc`, whose snapshot
    (`tests/unit/data/release_zbc_sha256.json`) was retaken after a check
    that all 688 models decode to the same coroutines, code (by opcode
    name), blocks, entries and tables before and after (only the encoding
    changed). Golden snapshots: no content change;
    `-k golden` fails 5 here on the banner only, because this venv has no
    `pssc` dist-info (`importlib.metadata.version("pssc")` raises), which
    is environmental. The op-model-py compliance lane has 106 failures with
    or without step 4 (it does not use be-bc).

- 2026-11-25: step 5 done (pyvm; the C engine only refuses).
  - **Traversal slot and queue** (be-bc `interp/host.py` `CallTable`,
    `calls_of(vm)`): a `HostCall` whose root is an action run
    (`HostCall.traversal`) takes the VM's one slot at its first `run()`;
    while another holds it, `run()` returns `WAIT` `TURN` and runs nothing.
    Queued traversals start in FIFO order of their first `run()`; DONE,
    ERROR or `end()` frees the slot, and ending a queued call drops it. A
    traversal's root-frame state on the VM (`arg_bounds`, `arg_types`,
    `solved`, `bound_frame`, `_bounded`) is saved with its call and put
    back when it runs, so a queued call's `root_frame` cannot change the
    active one's pins.
  - **Function calls** never queue and run alongside (each live call keeps
    its own ready queue over the shared tree, as before).
    `CallTable.start_function(entry, args, comp)` /
    `HostCall.start_function` start one on the live tree.
  - **IRQ folded in.** pyvm has no `N_IRQ`: `HostCall(irq_entry=)`, the
    `irq_entry` platform hook of `run.py` and `HostCall._irq` are gone;
    notify kind 1 is now an error saying an interrupt is a function call.
    pssc `Ctx.raise_irq` starts the handler with `start_function` (it was
    a frame pushed into the running scheduler). The C engine keeps
    `pssvm_set_irq`/`N_IRQ` (deferred, per the C hold).
  - **Cross-call waits and deadlock.** `VM.progress` counts frame runs
    that made progress (neither parked nor stuck) and host channel puts. A
    call idle on EVENT/TIME is `runnable()` again once it moves.
    `run_calls(calls, ...)` drives several calls from one host thread
    (round: run every runnable call, then serve all their requests in issue
    order, non-blocking first; else the earliest timer, running what the
    host did meanwhile first; else `wait_event`; else deadlock). A deadlock
    aborts every live call (`HostCall.abort`) with `deadlock: ..., and no
    other call can run or put to it: T (waits on an event), w (...), T2
    (queued behind traversal T)`. `run_sync` is that loop over one call
    plus the function calls started meanwhile (adopted), so a session's
    interrupt handler runs and finishes inside the call that raised it;
    its single-call behaviour and messages are unchanged.
  - **Self-wait.** The sync loops record what they serve
    (`CallTable.serving`); a traversal that would queue while the same host
    thread is inside a request of the active traversal ends in ERROR at
    once: `self-wait: traversal B was started inside request N (import) of
    the active traversal A; ...`.
  - **C engine** (`pssvm_host.c`): `pssvm_call_start` of an action entry
    while another action call is live (not DONE/ERROR, not ended) fails
    with `PSSVM_E_STATE` ("... does not queue a second traversal yet");
    function calls are unaffected. Nothing else ported.
  - **SV / shim:** the pyvm shim maps WAIT `TURN` to `on` 3, and runs an
    interrupt handler a double starts (`ctx.raise_irq` inside a mocked
    import) to its end at once, its mocked imports answered in Python; one
    that needs SV (an access, an SV import) or waits fails the call that
    raised it, with a message saying to call the handler from the
    testbench (SV cannot be handed a call it did not start);
    `pssvm_pkg.sv` gains `PSSVM_WAIT_TURN = 3` (waits on `notified`, like
    EVENT) and now triggers `notified` when a call ends in error too, so a
    queued traversal starts after a failed one.
  - **Deferred / not done:** `step`/`pending` (step 6); error listeners
    (step 6: deadlock and self-wait are plain call errors for now); the C
    engine's queue, deadlock-across-calls and IRQ fold; self-wait detection
    for asynchronous hosts (SV serves requests in forked processes, so the
    engine cannot tell the caller is inside a request: the step 7/8 facade
    must); in SV, a call waiting on EVENT is woken only by a notify or a
    call's end, not when another call makes progress mid-way (a function
    call that puts and then blocks on an import) -- step 7, with
    `VM.progress` as the signal. `format/spec.py`'s EVENT-kind note still
    names `N_IRQ` (true for the C engine; left to avoid a header regen).
  - Docs: be-bc `docs/spec/host-abi.md` (new "Concurrent calls" section,
    WAIT TURN, Notify, sync loops), `run-api.md` (hooks), `trace-schema.md`
    (`notify`).
  - Tests: be-bc `tests/unit/interp/test_concurrent_calls.py` (11: FIFO
    queue by hand and through `run_calls`, pins kept, function calls
    alongside a parked traversal and each other, an IRQ handler making a
    blocking import while the traversal waits on its own, `run_sync`
    adopting a handler a platform calls, a cross-call wake that is no
    deadlock, a cross-call deadlock with a queued traversal, `run_sync`'s
    cross-call deadlock, self-wait, the shim running a double's handler);
    `test_host_abi.py` and `test_run.py`
    moved to function-call interrupts; rt-eng `test_native_host.py`: the
    pyvm side of the IRQ differential tests is a handler call now (the C
    side keeps `N_IRQ`), and a new test of the C refusal; pssc
    `test_pssvm_shim.py::test_engine_queues_a_second_traversal` (WAIT TURN
    through the shim's int API).
  - Suites (before -> after): be-bc 611 -> 623; rt-eng 370 -> 371;
    ir-core 244 -> 244; compliance bc 1280 -> 1280; bc-sim 1107 pass / 175
    xfail, unchanged; pssc `tests/unit` 4991 passed / 3 failed (the same 3)
    -> 4992 passed / 3 failed with the new shim test (the full run had
    4991/3; the shim, sim-tb, sv-vm, irq, replay and sanitizer files were
    rerun on the final code: 134 passed).
  - Performance (pyvm, CPython 3.12): host-ABI round trips through
    `run_sync` (20k iterations of a write32 + read32, 40k requests):
    0.49-0.52 s before, 0.52-0.54 s after (about +4%; the thread hand-off
    per request dominates both). A procedural loop is unchanged (0.019 s for
    20k iterations). `scripts/bench_bc.py tests/perf/model` cannot measure
    either: every export fails in ir-core `pools.py` (`KeyError: -1` from
    `action_tree._ref_pools`), and `pytest tests/perf` fails 22 the same
    way, with HEAD ir-core too, so it predates steps 4-5.

- 2026-11-26: step 6 done (pyvm; the C engine deferred, and refuses
  what it would run wrongly).
  - **Objects** (be-bc new `interp/handles.py`, through `CallTable.new`,
    `sub`, `release`, `call`, `field`): `new(root_type)` constructs the
    tree and gives the root's handle; `new(action, root)` an action object
    (a traversal's target, fields readable after DONE); `sub(parent,
    path)` an instance's handle; `call(obj, method, args, seed)` is keyed
    by handle (traversal of an action object, a component's function,
    `$run_end` on the root; the first traversal runs `run_start`).
    Handles are ints from 1, never reused; `release` is explicit, the
    root's frees everything under it and is refused while a call is live;
    a released handle is refused by name (`handle 2 (component sub: S)
    was released`). One root per engine; another root candidate is
    refused naming its ROOTIMG; root constructor args refused (bc's root
    takes none yet).
  - **Linking** (`CallTable.link(api, handler, ctx)`, `handler`,
    `link_check`, `missing_links`): per (API id or name, executor), with
    `"*"` as backstop. A **non-blocking import with a handler is called
    synchronously** in `HostCall.import_` (no request). Blocking requests
    with a handler are served by `run_sync`/`run_calls` and by `step`
    (which also accepts `DEFER`, completed later by `req_id`).
    `link_check` walks the coroutines reachable from entries, the image
    entry, construction and run hooks (CALL/SPAWN/INVOKE/SELECT) and names
    every API and import with no handler for every context. Requests now
    carry the import's real API id (IMPORT row), not 16 for every user
    import.
  - **Construction** (`new`): a HostCall over `$comp_init` with
    `_constructing`; a linked solve import is called; an access, a
    blocking import, an unlinked non-blocking import or a wait is
    `construct-yield: ...` naming the import. A failed construction is
    fatal (no tree, no handle). Construction failures in the old
    `HostCall(construct=True)` path are fatal too. `Session.construct`
    (pssc's sync path, the shim) is unchanged: it serves construction
    imports from its import provider.
  - **Listeners** (`CallTable.add_listener`, `Listener`, `HostEvent`:
    sev, msg, call_id, entry, comp_path, file/line/col, src_ref): each
    call ending in ERROR goes to `on_error` (self-wait included); a
    `VMError` with `fatal = True` (deadlock across calls, a failed
    construction) goes to `on_fatal`, synchronously, *before* the release;
    then every other call (started, queued or adopted) ends in ERROR with
    the fatal's message, with no event of its own, and `run` on it gives
    that ERROR again. Later calls are refused (`refused: the engine
    stopped on a fatal error: ...`) until `new` builds a new tree. **With
    no listener the fatal is raised** out of the host loop that met it
    (Python's "end of simulation"); a listener that only records lets
    `run_calls` return. `run_sync` still raises its call's error either
    way. The shim registers a listener per VM: prints `PSSVM FATAL:
    <located>` and keeps it for `Engine.fatal()`.
  - **step/pending** (`CallTable.step(budget)`, `pending()` -> `Pending`
    with `ready`, `reqs`, `next_time`, `flags` PEND_READY/REQS/TIME,
    `set_time(now)` for every call): step runs each runnable call one
    slice, in creation order, round after round; a call waiting on TIME
    runs once the engine clock reaches its timer. `CallTable.calls` now
    lists every call made and not over (a HostCall registers itself).
  - **Completion**: `HostCall.id`, `status`, `on_done(fn)` (at once if
    over). The C completion object (`pssvm_done`/`status`/`on_done`) is
    specified in host-abi.md "Completion", not built.
  - **C engine (rt-eng)**: nothing ported (no handles, links, listeners,
    step/pending, on_done). Two changes: `pssvm_dpi_load` refuses a second
    engine in one simulation (its DPI staging -- `g_seed`, the argument
    stage, the message queue -- is process-global, so a second engine
    would run with the first's seed); and a request now carries its
    import's API id from the IMPORT row (`zbc_image_import_api`), as
    pyvm's does, so a host routing by `api` sees the same on both engines.
    Per-engine DPI staging in C is deferred.
  - **Decisions to confirm:** (1) deadlock = fatal, self-wait = error
    (only the new call fails; the VM goes on); (2) host-ABI misuse
    (unknown req_id, released handle) stays a return code / HostStateError
    to the caller, not a listener event; (3) Python's default fatal
    listener raises rather than prints; the SV default `$fatal` belongs to
    the SV facade (steps 7-8), not done here; (4) fatal is sticky until a
    new root is constructed (`new`; the shim's `fresh` makes a new VM);
    (5) an action object's traversal runs from the root only (a
    traversal in a sub-instance waits for step 8's `comp=`); (6) DEFER is
    honoured by `step` only; the sync loops refuse it.
  - **Deferred / not done:** SV side of listeners (`$fatal` by default),
    SV/DPI methods for handles/link/step (steps 7-8); the C engine's whole
    step-6 surface and its per-engine DPI staging; root constructor
    arguments; `new` of a nested root candidate in the same engine;
    deadlock detection inside `step` (the host, or `run_calls`, decides).
  - Docs: be-bc `docs/spec/host-abi.md` (Handles table, Calls block,
    request `api`, image sections, new sections Objects, Construction,
    Linking, Listeners, Driving every call: step and pending, Completion;
    Concurrent calls' deadlock/self-wait; pyvm mapping table).
  - Tests: be-bc new `tests/unit/interp/test_host_engine.py` (18: handles
    new/sub/call/field, use-after-release, release refused while live,
    `new` refusals, link_check naming missing imports and backstop, a
    synchronous linked import at construction and in a traversal,
    construction without a handler a fatal, a linked blocking handler in
    the sync loop, on_error for a call's error and for a self-wait, a
    deadlock fatal with the default listener (raised; blocked, parked and
    queued calls all released) and with a recording one (no raise, later
    calls refused, a new tree recovers), a raising listener called before
    the release, step/pending incl. queue turn, DEFER and the clock,
    on_done, the shim's fatal); `test_concurrent_calls.py`'s deadlock test
    now registers a listener.
  - Suites (before -> after): be-bc 623 -> 641; rt-eng 371 -> 371;
    ir-core 244 -> 244; compliance bc 1280 -> 1280; bc-sim 1107 pass / 175
    xfail, unchanged; pssc `tests/unit` 4991 passed / 3 failed -> 4991
    passed / 4 failed, the fourth (`test_bc_strings` building a HostCall on
    a fake VM with no `sched`) fixed after the run (`CallTable` tolerates
    it; the file then passes 26/26), so 4992 / the same 3; the shim,
    sim-tb, sv-vm, irq, replay and sanitizer files rerun on the final
    code: 134 passed.
  - Performance (pyvm, CPython 3.12, `run_sync`, 20k write32 + read32):
    0.537-0.548 s before, 0.552-0.563 s after (about +2%, within noise;
    the added work per request is a dict test when nothing is linked). A
    procedural loop is unchanged (0.018-0.019 s for 20k iterations).

- 2026-11-26: step 7 done (pyvm; the C variant is today's DPI code, moved,
  and refuses what it cannot serve).
  - **One package, two variants.** `zsp_rt_bc_pkg` is the generic runtime;
    the file a build compiles chooses the interpreter, and no user code
    names one (`` `ifdef PSSVM_DPI `` is gone everywhere). Both variants
    `` `include `` be-bc `share/sv/zsp_rt_bc_common.svh` (so a build puts
    be-bc's `share/sv` on +incdir): `zsp_rt_bc_status_e`/`_wait_on_e`
    (values `ZSP_RT_BC_*`), `zsp_rt_bc_req`, `zsp_rt_bc_platform_if` (was
    `pssvm_platform_if`; the import-API base class), `zsp_rt_bc_if`,
    `zsp_rt_bc_base`, the run loop `zsp_rt_bc_ctxt` (was `pssvm_ctxt`),
    `zsp_rt_bc_now_fs`, the `+pssvm_dbgsig` state. Each variant has
    `class zsp_rt_bc extends zsp_rt_bc_base` (was `pssvm_engine`) with
    `static function zsp_rt_bc load(string img, string opts="")`.
    - pyvm: be-bc `share/sv/zsp_rt_bc_pkg.sv` (generated; replaces
      `pssvm_hif_pkg.sv` + `pssvm_hif_api_pkg.sv`, both deleted).
    - C: rt-eng `share/sv/zsp_rt_bc_pkg.sv` (new `zuspec.rt.eng.sv_dir()`),
      the `pssvm_engine_dpi` class and DPI imports moved as they were.
    - `pssvm_pkg` keeps the PSS face only, over `zsp_rt_bc_pkg`:
      `pssvm_report`/`pssvm_bench_fail`, `pssvm_dbg_wait`, `pssvm_runner`,
      module `pssvm_dbg`.
    - `pssvm_set_default_engine`/`pssvm_default_engine` are gone. `load`
      returns the engine; `zsp_rt_bc_engines` lists those loaded, and bench
      reports go to each (`pssvm_dbg_wait` uses the first).
  - **One method list, by construction.** be-bc `share/rt_bc_api.py`
    (`METHODS`, 54 methods) generates `zsp_rt_bc_if.svh` (the interface
    class), `zsp_rt_bc_defaults.svh` (`zsp_rt_bc_base`'s body for each
    engine method: a refusal through `error(0)`, printed once per method,
    or for an older query the documented answer of an engine that cannot
    tell) and the whole pyvm variant (a forwarder per method over the
    pyhdl-if class `ZspRtBcPy`, which the shim's `make_api` now builds
    from the same list at import; `hdl_if api-gen-sv` of it is embedded).
    `python -m zuspec.be.bc.share.rt_bc_api [--check]` regenerates.
    The C variant is hand-written and overrides what the C engine serves.
    Tests: be-bc `tests/unit/test_rt_bc_api.py` (files current; interface,
    base defaults and pyvm variant are the list; the shim's API is the
    list), rt-eng `tests/test_zsp_rt_bc_sv.py` (every method the C variant
    declares is the list's signature, both variants agree, the C variant
    refuses the step-6 surface, it lints).
  - **Load options.** Implementation-specific settings are `opts`; each
    variant reports an unknown key (`PSSVM-WARNING: zsp_rt_bc::load:
    option 'k' is not known to ...: ignored`). pyvm: `root`, `platform`,
    `seed` (`platform=fake` is the default under SV, as
    `pssvm_engine_hif::create` had it); C: `root`, `seed`, `seed_mode`,
    `trace`, `trace_mask`, `verbosity`, `step_limit`. `+pss_seed`,
    `+pss_seed_mode` go in front. The shim's `Engine.load(path, opts)`
    replaces `load(path, root_type, platform)` (every caller updated).
  - **Step-6 host ABI in SV** (pyvm variant; the C variant refuses):
    `new_obj(type, parent)` (`new`; `parent` 0 is the root), `sub`,
    `call_obj(obj, method, args)` (a call handle the run loop drives:
    `zsp_rt_bc_ctxt.call_obj`), `release_obj` (`release` is an SV keyword),
    `field`, `api_id`, `missing_links`, `step(budget)`, `pending()`,
    `next_time()`. Shim methods of the same names over `CallTable`; `step`
    then queues each call's new requests for `take`.
  - **Links are SV objects** (`zsp_rt_bc_base`, both variants):
    `link(api, ctx, handler)` keeps a `zsp_rt_bc_platform_if` per ("mem" /
    API name / "*", instance path / "" / "*"), `handler(api, executor)`
    looks it up in pyvm's order, and the run loop serves each request with
    it, else the platform. `link_check()` passes the linked keys to the
    engine (`missing_links`); `error(0)` names what is missing.
  - **Listeners and the default fatal** (`add_listener`,
    `zsp_rt_bc_listener`, `zsp_rt_bc_event`): when a call ends in ERROR the
    run loop asks `fatal()`; none, and the listeners hear the error; else
    they hear the fatal once, however many calls it ends. With no listener
    a fatal ends the simulation with `$fatal(1, "PSSVM FATAL: ...")`. The
    shim's listener no longer prints the fatal (SV does).
  - **Mid-run wake-up.** The run loop asks `progress()` after each `run`
    and wakes the calls waiting on EVENT/TURN when it moved. That needed a
    pyvm change: `VM.progress` did not count a run that ended parked on a
    request, so a function call that put and then blocked on an import
    never moved it. `vm.py` `_drain_one` now counts it (a parked run
    counts; stuck SPIN runs still do not). The C variant answers -1 (no
    count): its waits wake as before.
  - **Self-wait in SV** (done in the common run loop): `zsp_rt_bc_ctxt`
    records the request each serving process is inside; a call started
    from that process is named to the engine (`call_inside(h, outer,
    rid)`), and the shim runs its first `run` with that request on
    `CallTable.serving`, so pyvm's own self-wait check ends it in ERROR.
    Limitation: a call started from a process the import task forked is
    not recognised.
  - **`+pss_impl=vm|gen`.** `<root>_root_vm::create(eng, imp, ...)` and
    `<root>_root_sel::create(eng, imp, ...)` take the engine first (`gen`
    ignores it); `native` is refused. The WB DMA adapter loads the engine
    itself from `+pss_img` (`wb_dma_pss_mem_adapter::engine`, which the
    par-xfer sequences and tests read), and `pssvm_gen.py` copies the
    variant its build needs (rt-eng's for `native`) with the `.svh` files;
    `PssvmImage` gives `+pss_impl=vm` for both images.
  - **`pssc sv-pssvm-path --rt-bc py|c`** prints a variant's path
    (`cli.sv_rt_bc_pkg`). The generic bench (`share/sv/tb`) takes
    `+pssvm_opts` on either engine and `+pssvm_platform` as `platform=`.
  - **Decisions to confirm:** (1) enum values renamed too
    (`PSSVM_DONE` -> `ZSP_RT_BC_DONE`, ...); messages keep their
    `PSSVM-ERROR`/`PSSVM-WARNING` tags for now (the generic tag waits for
    step 8); (2) the run loop's engine handle is `zsp_rt_bc_base` (users
    hold `zsp_rt_bc`); (3) SV links live in SV and the engine is not told,
    so every import still reaches SV as a request (pyvm's synchronous
    handler call cannot reach an SV object); `link_check` asks the engine
    with the linked keys; (4) `pssvm_report` goes to every engine loaded
    (`zsp_rt_bc_engines`), `pssvm_dbg_wait` to the first -- a list, not a
    default to bind to; (5) pre-existing query methods keep their
    documented "cannot tell" answers (`api_check` "", `trace` "", ...);
    only methods new in this step refuse loudly; `progress` -1 and
    `fatal` "" are answers, not refusals, so the C lane prints nothing new;
    (6) pyvm's default platform under SV is `fake`; (7) listener events
    carry `sev`, `msg`, `call_id`, `entry` (no file/line yet: the error
    text is located; step 8's `pssvm_event` adds the fields);
    (8) `VM.progress` counts parked runs (above).
  - **Deferred / not done:** the C ABI rename (`pssvm_*` -> `zbrt_*`,
    `pssvm.h` -> `zbrt.h`, `libpssvm.so` -> `libzbrt.so`, `pssvm_dpi_*`)
    and per-engine DPI staging, with the C engine; the C variant serving
    any step-6 method; `zsp_rt_bc` as the SV package's own stem question
    (§4.9 open detail); self-wait for calls started from forked
    processes; the PSS face's move to pssc (step 8). Found, not fixed: an
    image whose component tree has no slots loses its instance paths and
    types on reload (be-bc `model.py` writes LAYOUT only when
    `comps.names` is non-empty), so `new_obj`/`sub` cannot find them; the
    step-7 test model has a field. `AGENTS.md` still names
    `pssvm_platform_if`/`pssvm_ctxt` (lines ~839-850); left for the owner.
  - Files: be-bc `share/rt_bc_api.py` (new), `share/__init__.py`,
    `share/sv/{zsp_rt_bc_common.svh, zsp_rt_bc_if.svh,
    zsp_rt_bc_defaults.svh, zsp_rt_bc_pkg.sv}` (new),
    `share/sv/pssvm_pkg.sv`, `pssvm_uvm_pkg.sv`, `tb/pssvm_tb{,_pkg}.sv`,
    `share/sv/pssvm_hif{,_api}_pkg.sv` (deleted), `share/py/pssvm_dpi_shim.py`,
    `interp/vm.py`, `sv_entries.py`, `docs/spec/{host-abi,heap}.md`
    (new section "SystemVerilog: zsp_rt_bc_pkg"), tests `test_rt_bc_api.py`
    (new), `test_sim_tb.py`, `test_sim_host.py`, `test_layering.py`,
    `test_sv_entries.py`, `interp/test_host_engine.py`; rt-eng
    `share/sv/zsp_rt_bc_pkg.sv` (new), `__init__.py`,
    `tests/test_zsp_rt_bc_sv.py` (new); pssc `src/pssc/cli.py`,
    `share/py/pssvm_dpi_shim.py`, `targets/sv_vm/{__init__,facade}.py`,
    `docs/{cli.md, cli-reference.rst, simulation.rst}`,
    `tests/compliance/adapters/pssc_bc_sim.py`, `tests/unit/{test_pssvm_pkg,
    test_pssvm_shim, test_sim_tb, test_sv_vm_target,
    test_devenv_sim_channel}.py`, `examples/fw_wb_dma_uvm/` (adapter, env
    pkg, par-xfer tests, `pssvm_gen.py`, flow comments, README).
  - Tests: pssc `test_pssvm_pkg.py` (lint of each variant; the run loop on
    a scripted engine over the common part alone; new: listeners hear an
    error, a fatal once, and with none `$fatal` ends the sim),
    `test_sim_tb.py` (new: a traversal waiting in `get()` ends when a
    function call puts, at t=10, not when the call's import returns at
    1010; a traversal started inside the active one's import is a
    self-wait; handles, `call_obj`, `field` after release, `link`/
    `link_check`, routing to the linked handler, `step`/`pending`), the
    shim/sv-vm tests moved to `load` and the variants (`+pss_impl=native`
    now refused).
  - Suites (before -> after): be-bc 641 -> 647; rt-eng 371 -> 375;
    compliance bc 1280 -> 1280; bc-sim 1107 pass / 175 xfail, unchanged;
    pssc `test_sim_tb` 20 passed (2 new); `test_pssvm_shim`,
    `test_sv_vm_target`, `test_pssvm_pkg`, `test_devenv_sim_channel`,
    `test_bc_addr_owner`, `test_dbg_inferred`, `test_bc_host_events`,
    `test_bc_obj_field`, `test_bc_time_exp`, `test_pssunit_irq` 102 passed;
    doc checks (`test_doc_cli_reference`, `test_doc_references`,
    `test_layering`, `test_package_layout`) pass but the known
    `test_the_archived_notes_say_they_are_archived`. Full pssc unit suite
    (2026-11-26): 4995 passed, 3 failed (the pre-existing doc-references
    and two `test_ir_walk`), 13 skipped, 4 xfailed. The WB DMA UVM flow was
    not run.
  - Found, not fixed: an image whose component tree has no fields loses its
    instance paths and types on reload (wpk `b4d33c31239d`). AGENTS.md's
    executor/time paragraphs now name `zsp_rt_bc_platform_if`/`_ctxt`.
  - Performance: not measured. The added work is one counter increment
    per parked run in pyvm and one `progress()` call per `run` step in SV
    (a pyhdl-if round trip on pyvm).

## Performance notes (pyvm)

2026-11-25 quick measurement on CPython 3.12.3, which has no JIT:
- **Procedural loop.** 200k iterations of `acc = acc + (i*3) ^ (acc >> 2)`
  in an exec body is about 7.6M bytecode instructions in **2.2 s**, roughly
  3.4M instructions/s or 290 ns each. The same loop written as plain
  Python takes **0.018 s**, which leaves about 100x of headroom.
- **Where the time goes** (cProfile): all of it is dispatch.
  `run_frame` → `exec_proc` → the per-op handler closure →
  `_get`/`_set`/`_u64`, so 4–5 Python calls per instruction. The opcodes
  are `Enum` members, registers are a dict, and every write goes through a
  mask call.
- **Solve-heavy toy model.** 2000 traversals of an action with 2 rand fields
  and 2 constraints take **0.03 s**. dv-solve is native, through ctypes, and
  is not the bottleneck there. Real models (WB DMA, the nvme bench) still
  need measuring with `scripts/bench_bc.py` before any of the options below.

JIT and compilation options, best first:

1. **Cheap interpreter fixes,** expected 2–3x:
   - pre-decode each instruction once into a bound handler with its
     operands captured;
   - int opcodes in place of `Enum`;
   - a list for registers;
   - mask only where the width needs it.

   No new dependency, and the interpreter stays the oracle.
2. **Compile coroutine blocks to Python source,** expected 10–50x on
   procedural code. This is "Python as the JIT target". The image already
   splits code into FSM blocks that end at suspend ops (BLOCK section), so
   each block becomes one generated Python function, with registers and
   locals as Python locals and masks inlined. It is compiled at load and
   cached by content hash. Suspend ops return to the scheduler as now. It
   runs on CPython in-sim (pyhdl-if) and on PyPy. Keep the interpreter path
   for debug, trace and watch runs (`run_frame` already branches to
   `_run_frame_ev` for those), and as the oracle, with a differential test
   of compiled against interpreted.
3. **PyPy.** Its tracing JIT is built for exactly this kind of interpreter
   loop, and be-bc and ir-core are pure Python. dv-solve uses ctypes, which
   works on PyPy but is slower than cffi. The catch is that pyhdl-if embeds
   CPython in the simulator, so in-sim runs stay CPython. PyPy suits
   standalone `pssc test` regressions, and it follows CPython's versions
   with a lag.
4. **Cython or mypyc,** ahead of time. Cython 3.3.1 is in the venv. Expect
   1.5–3x untyped, and more with `cdef` types. It works in-sim, but it adds
   a native build to a pure-Python package. Use it only if 1 and 2 are not
   enough.
5. **Not worth it:**
   - **Numba:** nopython mode needs typed arrays, not frames, dicts and
     objects, so it would mean a rewrite.
   - **CPython's own JIT:** experimental from 3.13 on, with gains of a few
     percent. It comes free whenever the venv moves up, but it is not a
     strategy.
