# be-bc's simulation interface: review (2026-11-24)

> **Archived working note.** The review the accepted design
> (`pssvm-in-practice.md`) builds on; it describes the tree of 2026-11-24, and
> that design and the code supersede it.

Question: how far is be-bc's SystemVerilog interface from a generic one, of
the shape

    zsp_be_bc_pkg:  engine = create(<zbc file>, <init params>, <import-API instance>)
                    engine is an <export-API instance>

This records what exists, where it is PSS-specific, and what a generic
package would need. Paths are relative to `packages/zuspec-be-bc/` unless
they start with `src/pssc` or `packages/`.

## 1. What exists, by layer

| Layer | Where | What |
|---|---|---|
| C host ABI | `packages/zuspec-rt-eng/.../include/pssvm.h`, `rt/pssvm_dpi.c`; spec `docs/spec/host-abi.md` | `pssvm_load/construct/call_start/run/take/complete/notify/...`; never blocks, yields requests, out-of-order completion. DPI shapes in `pssvm_dpi.c`. |
| Python ABI | `interp/host.py` (`HostCall`), rt-eng `host.py` (`NativeCall`) | Same calls, for pyvm and for the C engine through ctypes. |
| pyhdl-if shim | `share/py/pssvm_dpi_shim.py` (be-bc base) + `src/pssc/share/py/pssvm_dpi_shim.py` (pssc subclass) | `Engine` with ~45 methods; `pssvm_hif_api_pkg.sv` is generated from it. |
| SV core | `share/sv/pssvm_pkg.sv` (1130 lines) | `pssvm_req`, `pssvm_engine` (abstract), `pssvm_engine_dpi`, `pssvm_platform_if`, `pssvm_ctxt` (the run loop), `pssvm_runner` (tests), report/debug globals. |
| SV pyvm engine | `share/sv/pssvm_hif_pkg.sv`, `pssvm_hif_api_pkg.sv` | `pssvm_engine_hif::create(path, root_type, platform)`. |
| SV extras | `pssvm_uvm_pkg.sv`, `tb/pssvm_tb*.sv` | UVM report catcher (failure attribution); a generic bench with plusargs. |
| Typed exports, generated | `sv_entries.py` (be-bc) | One SV task per exported **action**, `task pss_top_X(pssvm_ctxt, args..., output ok)`. |
| Typed facade, generated | `src/pssc/targets/sv_vm/facade.py` (pssc, target `op-model-sv-vm`) | `<type>_exp_vm implements <type>_exp_if` over `pssvm_ctxt`; `<root>_vm_plat #(Timp) extends pssvm_platform_if` (dispatches imports to the user's `imp_if`); `<root>_root_vm::create(imp, ctor args)`. |

The pssc facade is already the requested shape: `create(import-API object,
init params)` returns an export-API object (`<root>_exp_if`). It is
PSS-only, because it is generated from the PSS op-model, not from the
image, and it lives in pssc.

## 2. The core is generic; the packaging is not

The run model under `pssvm_ctxt.call` is sound and language-neutral, and
should be kept as it is:

- the engine never blocks; the host serves each request in an SV process
  of its own and completes it in any order;
- per-thread program order and per-executor issue order are the only
  ordering promises;
- time is in image ticks (`time_exp`);
- values cross as 64-bit leaves (value ABI), structs flattened;
- an engine error is a located failure (JSON), never a simulation stop;
- one SV API, two engines (pyvm by pyhdl-if, C by DPI).

About a dozen calls carry all of that: `call_start`, `run`, `take`,
`request`, `complete`, `set_ret`, `string_ret`, `result`, `call_end`,
`notify`, `error`, `set_time`, `time_exp`.

## 3. Where it is PSS-heavy

### 3.1 One engine class holds five concerns

`pssvm_engine` has about 45 virtual methods. Only the dozen above belong
to the run model. The rest:

| Concern | Methods | Belongs in |
|---|---|---|
| PSS test runner (pssunit) | `test_name`, `test_expect`, `hook`, `checks_failed`, `fresh`; class `pssvm_runner` | a pssc/pssunit layer |
| Bench failure attribution | `report`, `bench_failed`, `pssvm_report`, `pssvm_bench_fail`, `pssvm_uvm_pkg` | an optional layer (the mechanism is generic, but it is keyed on PSS action runs) |
| Debug daemon / DAP | `serve`, `poll`, `pending_sel`, `serve_test`, `serve_done`, `dbg_wait`, `trace`, `cur_op/file/line`, `pssvm_dbg_*` globals | an optional debug layer |
| PSS model queries | `obj_field` (an action's solved fields), `exec_id`/`exec_path` (executors, LRM 21.7), `event_id` (host-fed `channel_c`), `api_check` | partly generic (see 3.4) |
| Run model | the dozen in §2 | the generic package |

The generated `pssvm_hif_api_pkg.sv` mirrors the shim's whole method set.
Any method pssc adds to its shim lands in the SV API.

### 3.2 The import side is a fixed platform, not import-API instances

`pssvm_platform_if` is one class with `read8..read64`, `write8..write64`,
`access(req)`, `call_import(req)`, `message`, `wait_time`, `dbg_wait`,
`reset`/`can_reset`, and a `stim_id` member. In practice:

- dispatch is `if (r.api == 0) access(...) else plat.call_import(...)`
  (`pssvm_ctxt.serve`). User imports are told apart by
  `case (req.name)` on a **string** (`facade.py` `_import_case`);
- arguments arrive as untyped `longint unsigned args[$]`, and the
  generated case arm casts them back;
- the spec's API model (host-abi.md "The import interface": named APIs, an
  `API` image section, `pssvm_api_id`) is **not implemented**. `format/spec.py`
  has no `API` section and `IMPORT` rows carry no API id. `config` (1) and
  `seq` (2) are reserved only.

So one import-API instance per API cannot be bound yet. The engine does not
say which API a function belongs to; the host only gets a function name.

### 3.3 `pssvm_req` is a union of everything

One class carries memory fields (`write`, `addr`, `size`, `data`,
`reg_id`), import fields (`fn_id`, `name`, `args`, `nret`, `rets`,
`ret_s`), WAIT and STOP status (`on`, `delay`, `reason`), and PSS
provenance (`stim_id`, `src_ref`, `executor`). A generic interface would
give an API function typed arguments. The request record would then be the
run loop's private business.

### 3.4 Creation and init parameters are split across three places

- `pssvm_engine_dpi::new(path, root_type, opts)` loads and constructs, with
  no constructor arguments. `pssvm_dpi_construct` takes none, although
  `pssvm_construct` in C takes `args`.
- `pssvm_engine_hif::create(path, root_type, platform="fake")`: `platform`
  picks a **pssc Python fake** (register fake). That is a test-harness
  concern inside engine creation.
- The pssc facade passes constructor arguments by running the root's
  `initialize` as an ordinary call (`call_start("<root>::<ctor>")`) after
  construction.
- Seeds and other options come from plusargs read inside constructors
  (`+pss_seed`, `+pss_seed_mode`, `+pssvm_opts`), not from parameters.
- A process-wide `pssvm_set_default_engine` / `pssvm_default_engine()`
  singleton connects the facade and the UVM catcher to an engine.

### 3.5 Exports are names and words; the typed wrappers are PSS-generated

`call_start(entry, comp_path, args[$])` names an entry by string, an
instance by path, and passes untyped words. There are two typed layers, and
they do not agree:

- `sv_entries.py` (be-bc): **actions** only, as free tasks taking
  `pssvm_ctxt`;
- `facade.py` (pssc): **component functions** only, as classes implementing
  op-model-sv's `<type>_exp_if`. Exported actions are stubs that print
  "not run by the engine yet".

Both are generated from PSS-side models. `api_check(spec)` with a
text spec, plus `IDENT.api_hash`, is how the facade checks it matches the
image. The image's own `ENTRY` (signatures) and `IMPORT` (`arg_types`,
`ret_types`) metadata could generate both sides from the `.zbc` alone. That
is the property a generic package wants: any front end that writes a zbc
gets a typed SV API.

### 3.6 PSS concepts in the generic-looking parts

These are PSS by name but generic in shape. Decide for each whether it
stays in the generic API under a neutral name or moves to the PSS layer.

| Concept | Today | Generic reading |
|---|---|---|
| executor | `req.executor`, `exec_id/exec_path`, FIFO per executor | a request's *context* or *port*: the ordering domain the host routes on |
| host-fed channel | `notify(PSSVM_N_CHAN, event_id(path), v)` | an export-side input queue, or an import the engine polls |
| IRQ | `notify(PSSVM_N_IRQ, id)` + `pssvm_set_irq(entry)` | an asynchronous export call |
| stim_id | action run id on each request | an opaque provenance tag |
| `obj_field` | an action's solved fields after DONE | the struct result of an action entry |
| strings | indices into the model string table, `string_at` | a value-ABI string leaf the generated wrapper converts |
| `reg_id`, `src_ref` | on `mem` requests | debug provenance; optional |

### 3.7 Naming and package boundaries

- Every name is `pssvm_*` ("PSS VM"): the C ABI, the DPI functions, the SV
  package, the plusargs and the log prefixes (`PSSVM-ERROR`).
- The shim's pyvm side lives in be-bc, but the SV header says "pssc image
  (`pssc build --image`)". pssc's subclass reads pssc `META`
  (`build_cmd.PYVM`), pssc `Session`, pssunit imports and the daemon. The
  test bench (`pssvm_tb.sv`) is pssunit-driven (`+pssunit=`).
- `pssc sv-pssvm-path` is how users find be-bc's SV files.

## 4. What a generic `zsp_be_bc_pkg` needs

Ordered by dependency:

1. **The `API` section and API ids on `IMPORT` rows**, as host-abi.md
   already specifies. Without them the host cannot route a request to an
   import-API instance except by function name.
2. **A generic engine class with only the run model**: load,
   construct(init params), call, notify, time, error. Constructor arguments
   go through `pssvm_construct`'s `args`, exposed in DPI and in the shim.
   Options are a parameter, not plusargs inside `new`.
3. **Import-API base classes**, one per API. Requests are dispatched by
   `(api id, fn id)` to a typed adapter, generated from `IMPORT` metadata,
   that unpacks the leaves and calls the user's object. `mem` is one such
   API (memory: "import interface, not bus") and keeps its fixed-field fast
   path. A per-context (executor) binding is part of the registration, as
   the spec's "Hosts" paragraph already describes.
4. **An export-API class generated from `ENTRY`**, for functions and
   actions alike, holding the engine. This is the generic replacement for
   both `sv_entries.py` and the call-forwarding half of pssc's facade.
   pssc's `op-model-sv-vm` then becomes a thin adapter that makes the
   generated export class implement op-model-sv's `<root>_exp_if`, or it
   goes away.
5. **Split the layers out of `pssvm_pkg`**: `pssvm_runner` and the test
   methods go to pssc (pssunit); attribution and debug-daemon methods go to
   optional packages. The shim splits the same way, so the generated
   pyhdl-if API is the engine's alone.
6. **Rename** in place to a `zsp_bc` / `zbc` prefix: one ABI version, no
   shim of old names (memory: "one ABI version").

## 5. Questions to settle before designing

1. **Scope of "generic".** Is the bar "any front end that writes a zbc"
   (types from the image), or "PSS and later zuspec-dataclasses" (both
   could still generate from their own models)? The first argues for
   generating SV from `ENTRY`/`IMPORT` only.
2. **Executors.** Keep them as a neutral request "context" with per-context
   import-API binding, or leave them PSS-only?
3. **Notify kinds** (IRQ, channel put). Model them as export calls and
   input queues in the generic API, or keep `notify(kind, id, value)` as a
   low-level escape?
4. **Actions as exports.** A generic export of an action means a solve with
   fixed fields and solved fields as result (`call_start_obj`). Is that in
   the first cut, or functions only?
5. **C ABI prefix.** Rename `pssvm_*` in `pssvm.h` along with the SV
   package, or only the SV side now?
