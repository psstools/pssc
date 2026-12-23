# PSS VM in practice: the design against be-bc and the runtimes (2026-11-25)

This doc takes `pssvm-design.md` (repo root) and asks three things:

1. What the design looks like when it is made concrete.
2. How far today's code is from it.
3. Which open issues and missed opportunities it does not mention.

It builds on `docs/design/be-bc-sim-interface-review.md` (2026-11-24), which covers
the SV packaging in detail. That review is not repeated here.

How to read the paths:
- **be-bc** means `packages/zuspec-be-bc/`, the image format and the Python
  interpreter ("pyvm").
- **rt-eng** means `packages/zuspec-rt-eng/src/zuspec/rt/eng/`, the native C engine.
- **rt-core** means `packages/zuspec-rt-core/`, the shared C coroutine runtime.
- Paths starting with `src/pssc` are pssc.

MSB: Note that we want the interfaces to the two interpreters be identical. In other
words, we select the C interpreter implementation by compiling the 'C' version of zsp_bc_rt_pkg.

> Reply (2026-11-25): agreed, and taken as the frame for this doc. **rt-bc** is
> the *role*: an interpreter that complies with the `.zbc` format and the host
> ABI. pyvm and rt-eng are two implementations of it. §2.1 sets out what
> "identical interface, chosen at compile time" means concretely, and what it
> costs.

---

## 0. Summary

The design describes a general object VM with PSS layered on top:
- types with methods;
- host-constructed object instances;
- import linking;
- continuations;
- a step-level evaluation API.

What exists is a **PSS-scenario VM**. It is:
- coroutines over flat 64-bit slot arrays;
- one component tree per image;
- actions as coroutines with their whole lifecycle inlined;
- a request/complete host ABI that never blocks.

That ABI is already the design's "blocking call returns a continuation", in a
different shape. Several of the design's goals are met:
- loading from bytes;
- exported entries;
- non-blocking calls with out-of-order completion;
- Python as the canonical implementation;
- one abstract SV engine class over both interpreters (the selection still leaks into hosts; §2.1);
- a typed SV factory `create(imp, ctor args)`.

Five design ideas have no counterpart in the code:
- a type/method model in the image;
- object construction by the host;
- import linking;
- a step/pending evaluation API;
- native data layout.

None of them blocks today's flows. Two of them block things the design
clearly wants: interrupt handlers as exported function calls running
alongside the one active traversal (§4.1), and
generic (non-PSS) front ends.

My recommendations:
- **Keep** the request/complete ABI as the continuation mechanism.
- **Add** the missing *metadata* to the image: the `API` section, IMPORT
  signatures, and per-type method tables. Typed APIs in SV, Python and C can
  then be generated from the `.zbc` alone.
- **Make** a handle table, linked import handlers and a cross-call `step`
  the structural changes. At most one traversal is active, with any number of
  concurrent function calls
  (§4.1, ruled).
- **Do not build** refcounting or a native-layout interpreter now. §5 explains why.

---

## 1. Design claim by claim

The status column uses three marks: ✅ exists, ◐ partly exists, ✗ absent.

| # | Design says | Today | Status | Where |
|---|---|---|---|---|
| D1 | rt-bc interprets bytecode; Python is canonical; C later, maybe JIT | pyvm is the oracle. The rt-eng C engine is a "walking skeleton" with the oracle as its contract. No JIT or AOT code exists. | ◐ | be-bc `interp/`; rt-eng `README` |
| D2 | Same access API in SV and Python; C has its own | One abstract SV engine class (`pssvm_engine`) has two implementations, but the hosts still choose between them: a different package and factory for each, behind `` `ifdef PSSVM_DPI `` in user code (§2.1). Python has `HostCall` (pyvm) and `NativeCall` (C via ctypes), which mirror the C ABI. Neither is a *typed* API (§3). | ◐ | be-bc `share/sv/pssvm_pkg.sv`, `interp/host.py`; rt-eng `host.py` |
| D3 | Instance built from a `.zbc` file or byte stream | `ZbcModel.from_bytes`, `pssvm_load(img, len, opts)`. The image is copied. Only DPI takes a path. | ✅ | be-bc `format/model.py:2286`; rt-eng `pssvm_host.c:186` |
| D4 | Exposes exported global methods | `ENTRY` section: actions (all by default) and component functions (`entry_functions`, `pssc build --image --api`). Each row has a signature as JSON. | ✅ | be-bc `procedural.py:5159` |
| D5 | Exposes imported methods that must be *linked* before calling | Imports are answered *per request* by name or `fn_id`. There is no link step. `IMPORT` rows carry only `fn_id` and a name, with **no signature in the image**. The `API` section in `host-abi.md` is not implemented: all user imports share `api=16`. | ✗ | be-bc `model.py:830-840`, `interp/host.py:40` |
| D6 | Methods to construct object instances | The host can construct only *the* component tree, from its one root type, with no arguments (C: `pssvm_host.c:252`; Python: `session.py:84-92`). An action object can be host-owned slots (`pssvm_call_start_obj`). Nothing else. | ✗ | |
| D7 | Call global and object methods, marshal arguments and results | `call_start(entry, comp_path, u64 leaves, seed)`. "Object" means "component instance by path string". Results are one u64 or a list of leaves, plus `obj_field` for an action's solved fields (test and debug only; actions return nothing to the user, §3.0). | ◐ | `docs/spec/host-abi.md`, `value-abi.md` |
| D8 | Calls blocking or non-blocking; a blocking call returns a continuation | The engine never blocks. A call handle is driven by `run`/`take`/`complete(req_id)`, and a request's `blocking` flag says whether the host may use time. The call handle *is* the continuation. C allows only **one outstanding request per call** (M14). | ◐ | rt-eng `pssvm.h:11-12` |
| D9 | Evaluation API: anything pending? evaluate the next eligible thread | `run()` drains every ready thread to the next yield. There is no `pending()` or `step()`. `sched.has_work()` and `next_frame()` are internal. Each call has its own scheduler or timebase (C `pssvm_host.c:769`; pyvm a ready queue per `HostCall`). That is acceptable (one traversal plus concurrent function calls, §4.1, ruled), but nothing steps all live calls from one loop. | ✗ | |
| D10 | Like the Python C API; likely refcounts | No object handles exist, so there is nothing to count. Heap values (strings, collections) have value semantics: lowering inserts deep COPY/FREE (`docs/spec/heap.md`). | n/a | §5.2 |
| D11 | Native host-memory layout; interop with native snippets | Everything is u64 slots. LAYOUT/REGMAP/MEMMAP exist only for debuggers. The only native hook is `bind(qname, fn)`, which replaces a function with a host callable. | ✗ | §5.3 |
| D12 | Component: data object, target/solve methods, `do_init`, no-argument constructor | Component = slot range in one tree object. `$comp_init` runs initial values, `init_down`, then `init_up`. Functions are `<comp>::<fn>` entries. There is no per-type method table. The root's `initialize` with arguments is run by the SV facade as an ordinary call, after construction. | ◐ | `docs/spec/components.md`; `src/pssc/targets/sv_vm/facade.py:255-333` |
| D13 | Action: data object, constructor taking parent context, `traverse` method | Action = one coroutine with the lifecycle inlined: init → pre_solve → SOLVE/SOLVE_NODE → post_solve → cov → body/activity. "Parent context" is the frame's `(obj, base, comp, act, node)`. `INVOKE`+`INSTR_F_NODE` is the traversal, and `SOLVE_NODE` chooses context, resources and bindings *jointly*, with lookahead. To a host, traverse is a blocking call with fixed fields as parameters and no return value (§2, §3.0). | ◐ | ir-core `xf/pss_lower/lower.py:604`; be-bc `interp/activation.py` |
| D14 | A `pssc_vm_pkg` of PSS-level utilities | `pssvm_pkg` mixes the generic run model with PSS, pssunit, attribution and debug (review §3.1). | ◐ | |
| D15 | Generated SV interface: factory takes the import-API handle and root init params, returns a root interface that extends the export API, with action-traversal tasks | `<root>_root_vm #(Timp)::create(imp, ctor args)` returns `<root>_exp_if` for **functions**. **Exported actions are stubs** ("not run by the engine yet"). Typed action tasks exist separately (`pssc sv-entries`) and are not wired in. There is a generic `pssvm_ctxt.call(entry, path, args…)`. | ◐ | `facade.py:323-330`; be-bc `sv_entries.py` |
| D16 | Base import implementation with backstops, plus an adapter to the interface-class type | `<root>_vm_plat #(Timp) extends pssvm_platform_if` adapts the user's `imp_if`. Dispatch is `case (req.name)` on a string. Backstops: `pssvm_platform_if` defaults. | ✅ (by name) | `facade.py:198-252` |
| D17 | Executor context as an abstract interface type | The engine carries `req.executor`, has `exec_path(id)`, and keeps a FIFO per executor. The **generated `_vm_plat` drops it**. Routing means subclassing `_vm_plat` and overriding `access(req)`. | ◐ | `pssvm_pkg.sv:704-783` |
| D18 | Generic types in SV; `pss_pkg::chandle_if` | Nothing exists. A chandle crosses as an opaque u64 (`host-abi.md:228`). The facade refuses strings, struct results and chandles. Templates are specialized before lowering, so neither the image nor the facade sees generics. | ✗ | `facade.py:59-71` |
| D19 | Standalone: a custom Python environment for unit tests and Python device models | Strong. `pssc.testing.vm` ("pv"): `pv.load`, platforms `fake`/`py:mod:Cls`/`replay:`/`sim:`, doubles (`@pv.implements`/`mock`/`spy`), `--engine py|c|gen-py|gen-sv`. Imports are matched by **name** against the platform object, the same seam as op-model-py's generated `ImportApi` Protocol. | ✅ (untyped) | `src/pssc/testing/vm.py` |
| D20 | Python integration, SV integration (empty sections) | SV works end to end in Verilator: `test_sim_tb.py`, `test_sv_vm_target.py`, WB DMA UVM on pyvm (20/20) and on C (14/14), and the corpus sim lane (642 cases). | — | §3 |

---

## 2. The layers, as they should be named

"rt-bc" is not a package. It is the contract a bytecode interpreter
implements:
- the `.zbc` format (L0);
- the host ABI (L2);
- conformance to the oracle (L1's semantics).

Today there are two implementations, pyvm and rt-eng. The pieces are:

```
            ┌──────────── typed host APIs (generated) ─────────────┐
            │  SV: <root>_root_vm / exp_if / imp_if  (pssc today)  │
            │  Py: (none over the VM)   C: (none)                  │
            └──────────────────────────────────────────────────────┘
  L3 PSS    pssunit runner, attribution, pv doubles, facade      (pssc)
  L2 host   pssvm.h ABI · HostCall/NativeCall · pssvm_pkg.sv     (be-bc, rt-eng)
  L1 engine pyvm interp/ (oracle)  |  rt-eng zbc_engine/zbc_interp (C)
  L0 image  .zbc format/spec.py → zbc_format.h (generated)       (be-bc → rt-core)
            rt-core: zsp_timebase scheduler, also meant for be-sw AOT C
```

The design puts "PSS semantics on top of be-bc". In fact they are inside it.
The ISA carries PSS opcodes: `INVOKE`/NODE, `SOLVE_NODE`, `SELECT`,
`SCOPE_ENTER`, `EXEC_SET`, `COV_SAMPLE`, `LD/ST_COMP`. The ACT, COMP, EXEC,
EVENT and MEMMAP sections are PSS too, and `interp/activation.py` holds
pools, claims, inference and lookahead solving. This is the right call for
performance and for the joint solve.

MSB: Agree that 'traverse' is a single operation. The foreign-language caller
thinks of traverse as 'call a blocking method with paramters'. I do agree
that thinking of this as 'profiles' is good. But, it's better to have 
purpose-specific opcodes than trying to synthesize operations from multiple
generic opcodes.

> Reply (2026-11-25): agreed on both points; folded in below.

**Traverse is one operation, seen two ways.**
- **Inside the VM** it is an activation step. Choosing the context, binding
  flow objects and resources, and solving are one `SOLVE_NODE` in the cone,
  followed by the body. It is never a sequence of separate steps, because
  that would lose lookahead.
- **To a foreign-language caller** (SV, Python, C) it is a blocking method
  call with parameters:

  ```systemverilog
  dma.xfer_a(.sz(64))
  ```

  The fixed fields go in, and the call returns when the action completes.
  Actions return no values (owner, 2026-11-25). Choosing fields to return is
  future work (§3.0.5).
MSB: The calls returns when complete on platforms that support coroutines (Python, SV).
On a platform like C, a completion object is returned that can be used to determine
when the call completes (or, perhaps, the method accepts a callback for completion).

> Reply (2026-11-25): agreed; the calling convention is per host language, §3.5.

The host ABI already has this shape:
- `call_start_obj` takes host-owned slots with the fixed fields;
- `run`/`take`/`complete` serve the call until DONE;
- (`obj_field` can read solved fields. It is kept for tests and debug, and
  for the future ability to return chosen fields; it is not part of the user
  API now.)

So the typed facade generates exported actions with the same calling
convention as exported functions. What "blocking" means depends on the host
language:

| Host | An exported call is | Who drives the engine |
|---|---|---|
| SV | a `task` that returns at completion | the run loop (`ctxt`), inside the task |
| Python | an `async def` that returns at completion (a sync wrapper for scripts) | the run loop, on the event loop (asyncio or cocotb) |
| C | `*_start(...)` returns a **completion object** (the call handle); `done`/`status`, or an `on_done` callback | the host, by calling `step` (§3.5) |

The C completion object is today's `pssvm_call_t`. What C lacks is a way to
serve imports and advance the engine without hand-writing the
`run`/`take`/`complete` loop. That is what linked handlers and `step` give
it (§3.2, §3.5).

**Profiles, with purpose-specific opcodes.** A generic front end
(zuspec-dataclasses) gets a **profile**, not a separate layer:
- a core opcode and section set;
- extensions such as `pss`, which an image declares in its header flags;
- a loader that refuses an extension it does not implement, located, at
  `load`.

The C engine already works this way informally, through `zbc_image_check`
refusals. An extension carries **purpose-specific opcodes**, such as
`SOLVE_NODE`, `INVOKE`/NODE, `SCOPE_ENTER`, `EXEC_SET` and `COV_SAMPLE`.
Its operations are not synthesized from sequences of generic ones. There are
three reasons:
- the interpreter sees the whole operation, so it can do the joint solve,
  attribution and debug stops;
- each opcode states its semantics once, in the spec;
- a JIT or AOT tier (§6.2) gets a single point to specialize.

The cost is that every implementation of a profile implements each of its
opcodes. The C engine's M14 backlog is exactly that cost. A profile is
therefore also the unit of compliance (§2.1): an implementation claims
`core` + `pss`, and the conformance suite checks the claim.

**In practice the opcode space needs a range per profile.** Today PSS and
generic opcodes are interleaved in one block (`model.py:108-143`): `SPAWN`
0x40, `INVOKE` 0x41, `SOLVE_NODE` 0x4B, `CALL` 0x4C, `COV_SAMPLE` 0x4F,
`EXEC_SET` 0x50. Give each profile a range, for example:
- core 0x00–0x7F;
- `pss` 0x80–0xBF;
- the next front end above that.

Then a loader can refuse an extension by range, and two front ends' opcodes
cannot collide. Renumber once, in the same format version as §3.1, with no
compatibility layer (one ABI version).

### 2.1 rt-bc: one interface, two compliant implementations

The owner's direction:
- both interpreters present an **identical** interface;
- in SV, one package name, `zsp_rt_bc_pkg` ("runtime for bytecode", in the
  same word order as rt-bc), comes in two source variants;
- **the one you compile chooses the interpreter**;
- user code never names an implementation.

**Today it is halfway there.** The selection is already compile-time, but it
leaks into user code:
- `pssvm_pkg.sv:345` declares the DPI imports and `pssvm_engine_dpi` under
  `` `ifdef PSSVM_DPI ``.
- The pyvm engine is a *different* package (`pssvm_hif_pkg`) with a
  *different* factory: `pssvm_engine_hif::create(path, root_type, platform)`
  against `pssvm_engine_dpi::new(path, root_type, opts)`.
- So every host carries the switch itself:
  - `pssvm_tb.sv:26-46`;
  - `examples/fw_wb_dma_uvm/tests/uvm/env/wb_dma_pss_mem_adapter.svh:60-90`,
    which also has `+pss_impl=vm` versus `native` checks that fail at run time
    if they disagree with the build;
  - eleven `` `ifdef PSSVM_DPI `` sites in `tests/unit/test_sim_tb.py`.

**What it looks like:**

```
zsp_rt_bc_pkg.sv  (C variant, ships with rt-eng)       zsp_rt_bc_pkg.sv  (Python variant, ships with be-bc)
  `include "zsp_rt_bc_common.svh"                        `include "zsp_rt_bc_common.svh"
  import "DPI-C" ... (pssvm.h adapter)                   import pyhdl-if API (generated from the shim)
  class zsp_rt_bc implements zsp_rt_bc_if;              class zsp_rt_bc implements zsp_rt_bc_if;
    static function zsp_rt_bc load(string img,            static function zsp_rt_bc load(string img,
                                   string opts="");                                     string opts="");
```

- **One name, one signature.** A generic host writes
  `zsp_rt_bc_pkg::zsp_rt_bc::load(img, opts)` and nothing else; a PSS
  testbench writes `pssvm::load(img, opts)`, which wraps it (§3.0.3). Anything only
  one implementation understands goes in `opts`. That covers pyvm's
  `platform=fake` (a pssc test-harness concern, review §3.4, which belongs in
  L3 anyway), plus seeds and verbosity. An implementation ignores an option
  it doesn't know and reports it.
- **Share the common part by include, not by a second package.** The run
  loop (`pssvm_ctxt`), the request record and the import-interface base
  classes are the same code in both variants. A
  `zsp_rt_bc_common.svh` included by each variant keeps one package name with
  no duplicated source. (Decided 2026-11-25: include. The
  shared part is not something a user should think about separately.)
- **Each implementation ships its own variant.** Today the C engine's SV
  lives in be-bc. Under this scheme it moves to rt-eng, next to the library it
  binds. A C-only user then needs neither pyhdl-if nor pyvm, and a pyvm user
  links no `libpssvm`. The common `.svh` lives in **be-bc `share/sv`**, with
  the spec (owner, 2026-11-25), and rt-eng's variant includes it from
  there.
- **Python mirrors it at run time.** Python has no compile step, so the
  choice is a factory (`zsp_rt_bc.load(img, impl="py"|"c")`). The rule is
  the same: one Protocol, which `HostCall` and `NativeCall` both satisfy.
  pv's `--engine py|c` already selects this way.

**Identical interface is not identical capability.** The C engine refuses
heap, claims, join_select, inference, run hooks and wider pools (M14).
pyvm can do more and has extras: `fresh`, Python doubles through the
pickled `pssc.pyvm` META, and its trace path. Under one interface:

1. **Every method exists in both variants.** A method one implementation
   cannot serve returns a refusal through `error()`, never a missing symbol.
   Make this hold *by construction*: generate both variants' engine class
   from one method list. Today `pssvm_hif_api_pkg.sv` is generated from the
   Python shim while the DPI side is hand-written; generating both from
   `pssvm.h` or a small IDL would fix that. Back it with a test that diffs
   the two classes' signatures.
2. **An image an implementation cannot run is refused at `load`**, located,
   and never partly run. §4.4 is the counter-example to fix: the C engine
   drops INFER constraints at run time instead of refusing.
3. **Compliance is a test suite, not a claim.** "A compliant implementation"
   needs a definition anyone can run against a third engine, a future JIT,
   or an AOT mix (§6.2):
   - the corpus sim lane;
   - the oracle trace differential;
   - a host-ABI conformance set.

   Each implementation then has a strict `expected/<impl>.toml` of known
   gaps, as `bc.toml` and `bc-sim.toml` already are. This is the bc
   counterpart of `pssc.testing.conformance` for targets.

   **Owner direction (2026-11-25): likely its own deliverable, and aimed at
   assessing *any* PSS implementation, not just this one.** That splits it
   into two suites at two levels:

   | Suite | Assesses | Input | Exists today |
   |---|---|---|---|
   | **PSS conformance** | any PSS tool: pssc on bc, op-model-py/-sv, a commercial tool | PSS source plus checker; the verdict comes from the corpus, not the tool | yes: pss-corpus executable tier, its adapters, and the vendor hand-off (`packages/pss-corpus/HANDOFF.md`, `COMPLIANCE-DESIGN.md`) |
   | **rt-bc conformance** | any bytecode interpreter, whatever front end made the image | `.zbc` images plus expected host-request traces, and a host-ABI script | no |

   - The first is already implementation-neutral. What's needed is to
     present it as that: a runner and report anyone can use, with
     per-implementation expectation files.
   - The second must not need pssc to run. It needs checked-in images
     covering every opcode of each profile, with the oracle's trace for
     each. A profile claim (`core` + `pss`) is then checked opcode by
     opcode.
   - An interpreter is assessed by both: the corpus through a front end,
     and the image suite directly.

**What compile-time selection gives up:**
- both interpreters in *one* simulation, for an in-sim lockstep
  differential;
- choosing at run time with a plusarg.

The first has never been done; the differential runs across two runs
(`vm_cmp.sh`, the sim lane), and that still works. The second is what
`+pss_impl=vm|native` does today, and it is already constrained by the build.
Under this scheme it reduces to `vm|gen`: whichever interpreter was compiled,
or generated SV. That is simpler and removes a class of "wrong build"
errors. Nothing lost matters today.

**The facade gets simpler.** `<root>_root_vm::create` stops taking the
engine from `pssvm_default_engine()`. It calls `zsp_rt_bc::load` itself, or
takes the engine as an argument. That also removes the process-wide
singleton from §4.5.

---

## 3. What it looks like in practice

### 3.0 The user's view: from PSS to a running testbench

This section shows what a testbench author writes and sees, end to end. It
uses the decisions above:
- one `zsp_rt_bc_pkg`, whose variant picks the interpreter (§2.1);
- one traversal at a time, with concurrent function calls (§4.1);
- fixed field values only (§4.7);
- solve imports callable at construction (§4.3);
- the owner's review of the first draft (§3.0.6):
  - actions return nothing;
  - action tasks exist only for exported actions;
  - the VM is loaded first and passed to `create`;
  - `create` returns the root type's export interface;
  - several root candidates per image (option A);
  - PSS users see `pssvm_if`, in PSS terms, over the generic `zsp_rt_bc`;
  - failures reach a listener callback, and a fatal ends the simulation by
    default;
  - a second traversal queues (superseded 2026-12-23: it overlaps, §4.1);
  - only exported actions run by name (3.0.7).

Everything named here is **proposed**. Today's equivalents are noted where
they exist (`<root>_root_vm`, `<root>_imp_if`, `sv_entries.py`).

There are two ways to run a scenario, and both are first-class:

| | Fixed methods | By name |
|---|---|---|
| What the user writes | `dma.xfer_a(.sz(64))` | `vm.traverse("dma_c::xfer_a", '{'{"sz","64"}})` |
| Which actions | **Exported** actions: an `export` statement, or `--export-action` on the pssc command line, wildcards allowed (§3.0.7) | The same exported set (ruled) |
| Which fields | The export's parameters, typed | Any field of the action, by name, checked at run time |
| Lives on | The root's export interface (generated) | The VM handle, `pssvm_if` (not generated) |
| Checked | At SV compile time | When the call is made, with a located error |
| For | Directed tests, sequences, a stable API | Regression lists, plusargs, test-plan tables, `pssc test`-style catalogs |

#### 3.0.1 The PSS model

```pss
import addr_reg_pkg::*;

package dma_pkg {
    enum xfer_mode_e { MEM2MEM, MEM2PERIPH };

    // Imports: what the testbench provides.
    function bit[8] num_channels();
    import solve  function num_channels;    // non-blocking; may run at construction
    function void wait_done(bit[8] ch);
    import target function wait_done;       // blocking; the TB waits for the IRQ
}

component dma_c {
    import dma_pkg::*;

    resource chan_r { }
    pool [4] chan_r chan_p;
    bind chan_p *;

    addr_handle_t base;

    solve function void initialize(addr_handle_t base) {   // the constructor
        this.base = base;
    }

    // Exported function: the TB calls it at any time, e.g. from an IRQ monitor.
    export target function ack_irq;
    target function void ack_irq(bit[8] ch) {
        write32(make_handle_from_handle(base, 0x10), 1 << ch);
    }

    action xfer_a {
        lock chan_r     ch;
        rand bit[32]    src, dst;
        rand bit[16]    sz;
        rand xfer_mode_e mode;
        constraint { sz in [1..4096]; src % 4 == 0; dst % 4 == 0; }

        exec body {
            addr_handle_t r = make_handle_from_handle(comp.base, 0x100 + 0x20*ch.instance_id);
            write32(make_handle_from_handle(r, 0x0), src);
            write32(make_handle_from_handle(r, 0x4), dst);
            write32(make_handle_from_handle(r, 0x8), sz | (mode << 16) | (1 << 31));
            wait_done(ch.instance_id);
        }
    }

    action par_xfer_a {
        rand bit[16] total;
        xfer_a x1, x2;
        constraint { x1.sz + x2.sz == total; }
        activity { parallel { x1; x2; } }
    }
}

// Fixed-method exports: the testbench gets a typed task for each.
export target dma_c::xfer_a(bit[16] sz);
export target dma_c::par_xfer_a(bit[16] total);
```

This model passes `pssparser` (one PSS120 warning, the extension noted
above). `pssc build --api --image dma.zbc --root dma_c` builds it today, to
an image with four entries: `dma_c::xfer_a`, `dma_c::par_xfer_a`,
`dma_c::initialize` and `dma_c::ack_irq`.

A bit-select in a constraint (`src[1:0] == 0`) fails to lower on bc ("subscript
over slot 1, which is not a declared rand array"), so the example uses
`% 4`. It was logged as a bug (wpk inbox `68da22e035f1`) and is fixed in
zuspec-solver (2026-11-25, plan step 2); `src[1:0] == 0` now works.

The flow:

```
pssc build --api --image dma.zbc --root dma_c dma.pss
pssc sv-api dma.zbc -o dma_rt_pkg.sv          # NEW: generated from the image alone (§6.1)
```

The generator reads only the image:
- ENTRY rows (signatures, and which actions are exported);
- IMPORT signatures and the `API` section (§3.1);
- CLASS rows (enum, struct and component types).

It reads only the image, not the PSS sources. The generator lives in pssc,
because what it emits imports `pssvm_pkg`, which is pssc's (§3.0.6 note 7).
A front-end-neutral generator for the generic layer can come later in
be-bc, if another front end needs one. Today the equivalent comes from the
`pssc` target `op-model-sv-vm` plus `pssc sv-entries`.

#### 3.0.2 What is generated

```systemverilog
// dma_rt_pkg.sv -- generated from dma.zbc (api_hash 0x36ce...). Do not edit.
package dma_rt_pkg;
  import pssvm_pkg::*;         // the PSS layer (pssvm_if), over zsp_rt_bc_pkg: the C or
                               // Python variant, whichever was compiled

  // ---- Types: the image's enums and structs, under their PSS names --------
  typedef enum bit [0:0] { XFER_MODE_MEM2MEM = 0, XFER_MODE_MEM2PERIPH = 1 } xfer_mode_e;

  // ---- Import API: what the testbench implements ---------------------------
  // solve imports are functions (callable during create); target imports are
  // tasks (may consume time). Memory is the `mem` API, via pss_mem_if, the
  // same base op-model-sv's imp_if has, so one implementation serves vm and gen.
  interface class dma_c_imp_if extends pss_mem_if;
    pure virtual function bit [7:0] num_channels();
    pure virtual task              wait_done(input bit [7:0] ch);
  endclass

  // Backstops: every import reports "not implemented" with the caller's PSS
  // location. Extend it and override what you have. BaseT lets the
  // implementation also be, for example, a uvm_object (see 3.0.6 on
  // constructors).
  virtual class dma_c_imp_base #(type BaseT = pssvm_void) extends BaseT
      implements dma_c_imp_if;
    // read8..write64 and each import, as located errors
  endclass

  // ---- Export API: what the testbench calls ---------------------------------
  // Exported functions, and a task per EXPORTED action. A traversal returns
  // nothing (actions do not return values); its parameters fix fields, and the
  // rest is solved.
  interface class dma_c_exp_if;
    pure virtual task ack_irq   (input bit [7:0]  ch);
    pure virtual task xfer_a    (input bit [15:0] sz);
    pure virtual task par_xfer_a(input bit [15:0] total);
    pure virtual function pssvm_if vm();          // the VM it runs on, for the by-name API
  endclass

  // The factory: makes a dma_c the root of the given runtime.
  class dma_c_rt;
    // Construct dma_c as the root of `vm` (initialize + init_down/up) and
    // link `imp`. A function: construction calls only solve imports.
    // Returns null, with a located message on vm.error(), if dma_c is not
    // one of the image's root candidates (vm.roots()) or its API differs
    // from the one this package was generated from (api_hash per root type).
    static function dma_c_exp_if create(pssvm_if vm, dma_c_imp_if imp,
                                        longint unsigned base);   // initialize()'s parameters
  endclass
endpackage
```


**Owner ruling, 2026-11-26: the export interface holds only exported
actions and exported *global* functions** (`export target function f;` at
package scope, LRM 20.4.2). A context (component) function cannot be
exported yet, so `ack_irq` above, exported in `dma_c`'s body, is not on
`dma_c_exp_if` (`pssc sv-api` leaves it out; pssc still accepts the export
with pssparser's PSS120 warning).

**Owner ruling, 2026-11-26: the interrupt path is an exported global
function** that reaches the component tree in one of two ways:
- through `pss_top`, a meta-name meaning *the root component*, whatever
  the root's type is called (`pss_top.ack_irq(ch)` with root `dma_c`);
- through `executor()`, a handle on the active executor
  (`my_exec_c ex = executor(); ex.ack_irq(ch);`).

So 3.0.4's `dma.ack_irq(ch)` becomes a call of an exported global function,
`dma.irq(ctxt, ch)`, whose body is `pss_top.ack_irq(ch)`. In the generated SV
an exported function's first argument is the context it is called in (`input
chandle ctxt`, LRM 20.4.2): the value `executor().get_context()` gave the
testbench, or `null` for the scenario being served or the only one live.

**op-model-sv is not bound by these rulings.** Its output is projected as
plain SV and never treated as a full PSS test, so the rules differ: its
export API keeps the root's exported instance functions
(`targets/export_function.py`).

Both forms run on pyvm (pssvm-plan step 8e, 2026-11-26):

- pssparser leaves a path rooted at an undeclared `pss_top` unlinked
  (`TaskResolveRefs::isRootMetaName`); ast2ir writes `ir.TypeExprRefRoot`;
  bc resolves it against the root it lowers. Where the caller's instance
  is not known when lowering, the function is CALLed in the root
  (`INSTR_F_AT`, be-bc `docs/spec/calls.md`). A package function's entry
  runs in the root.
- A variable of an executor's component type holds `executor()`'s value;
  a call through it is made in the executor instance it names.

**Owner correction, 2026-11-26: a call the host starts does have an
executor.** It is identified by the *context* the exported function is
called on. The executor context is represented as an interface class on
which the export functions are defined, so the user passes no extra handle:
calling `irq(ch)` on core 1's context runs it with core 1 as `executor()`.

**Owner ruling, 2026-11-26: every model has at least one executor, if only
a default.** The handle `create()` returns is a composite of the engine API
for actions and the *default executor's* API: an export function called on
it runs on the default executor. PSS's `get_context()` returns a chandle
that can be passed to an import function, giving the environment an
executor's API; that comes later. For now, only `create()`'s handle.

**Owner ruling, 2026-12-23: the context is an explicit first argument.** This
replaces "the user passes no extra handle" of 2026-11-26 above. With several
scenarios running, the export interface alone no longer says which one a
call is for. A context is a `chandle` for one executor in one scenario.
PSS gets it from `executor().get_context()` (LRM 3.1, 21.7.1.1.1) and passes
it to an import; SV passes it back (D.5.8):

```systemverilog
e.irq(ctxt, ch);               // the scenario and executor ctxt names
e.irq(null, ch);               // see the rules below
e.get_count(ctxt, count, ch);  // context, then the return value, then arguments
```

- The argument is named `ctxt` (`context` is a reserved word in SV) and has
  no default. Exported actions take none: starting one creates it.
- An exported function that returns a value is a task with an `output`
  (D.5.2 b). The LRM does not say how that combines with the context; the
  order above is the owner's.
- `null`, from inside an import or bus access, is the context of that access.
  Elsewhere it is the one scenario running; with several it is an error that
  lists them; with none the function runs on a temporary copy of the initial
  tree, so an interrupt between actions leaves nothing behind.
- A context whose scenario has ended is an error. Handles are not reused, and
  `pssvm::is_live(ctxt)` says whether one can still be used.
- `pssvm::get_context()` gives the context inside an import or bus access. In a
  process that the task itself forked it is `null`: read it before forking.

**Owner ruling, 2026-11-26: a default executor is inferred when the model
defines none.** `executor()` returns it, and every component has it as its
default, as if `set_executor(executor())` were called. It gives memory a
default path (global `write32()` -> executor -> the imported `write32`) and
export functions a default context.

Implemented (8e): the default executor is the root's `set_executor`, else
an inferred EXEC row (path `""`, after the instances') recorded in
`zbc_exectab.default_exec`. Root frames start on it in both engines, an
action of a component with no executor sets it, and a host function call
on `create()`'s handle runs on it. `executor()` is null only in solve-time
exec blocks.

**Owner ruling, 2026-11-26: an executor multitasks; only its memory
accesses are ordered.** Concurrent work on one executor may interleave, so
imports carry the executor (routing, context) but are not ordered: a
thread blocked in one (an interrupt wait) never holds up another. An
executor's memory accesses, the inferred default's included, enter its
memory path in issue order; whether one finishes before the next starts is
the handler's choice (a simple bus serializes, a pipelined one need not).
The SV run loop had served every request of a declared executor one at a
time, imports included, which deadlocks that pattern
(`test_sim_tb.py -k multitask`; be-bc `host-abi.md`, Hosts).
- The C engine refuses both before running (`INSTR_F_AT`); the op-model
  targets refuse `pss_top`, located.

`test_sv_api.py` drives `dma.irq(null, 2)` (`pss_top.ack_irq(ch)`) from SV under
Verilator.

Notes:
- **One factory per root candidate.** It is not one factory per image.
  `create(vm, imp, <ctor args>)` makes that type the root of `vm`. With a sub-component's handle (`dma_c_exp_if` members on a
  parent's interface) generated the same way, a user who builds `pss_top`
  as root reaches `top.dma.xfer_a(...)`. §3.0.6 covers what choosing the
  root at run time needs from the image (option A, ruled: the image holds
  the tree and activation tables for each candidate).
- **`create` returns the export interface, not a class.** So the
  generated-SV implementation (op-model-sv) and the VM stay
  interchangeable behind one type (§6.3). op-model-sv's own `create` will
  have to take a `pssvm_if` argument that it ignores, or be wrapped by the
  selector (`<root>_root_sel`).
- **Failure is not a return value.** It goes to the VM's **listeners**
  (§3.0.3), as an *error* (the call failed, and the VM goes on) or a
  *fatal* (the VM cannot go on). The default listener prints a located
  message. The UVM layer's listener raises `uvm_error`/`uvm_fatal`,
  attributed to the action. `vm.status()`/`vm.error()` remain for code that
  polls. This replaces the draft's `output bit ok`.

#### 3.0.3 The VM handle: `pssvm_if` (PSS terms, not generated)

The PSS user's handle on a loaded image is **`pssvm_if`**, in `pssvm_pkg`.
It speaks PSS:
- root candidates, component instances, actions and fields;
- traversal with field overrides;
- executors;
- listeners.

It sits over the generic runtime `zsp_rt_bc` (§2.1), which speaks bytecode:
entries, objects, calls and requests. A PSS user never needs `zsp_rt_bc`;
`pssvm_if` has a `runtime()` accessor for the rare case. This keeps the
generic stem out of PSS users' code (owner, 2026-11-25, §3.0.6 note 7).

The by-name API lives here, not on the generated interfaces, so those stay
identical to op-model-sv's.

```systemverilog
// pssvm_pkg: the PSS layer. Imports zsp_rt_bc_pkg (whichever variant was compiled).
typedef struct { string name; string value; } pssvm_override_t;   // '{"sz","64"} / '{"mode","MEM2PERIPH"}
typedef pssvm_override_t pssvm_overrides_t[$];

class pssvm_action;                // an action type in the image
  string name;                     // qualified: "dma_c::xfer_a"
  function void   fields(output string paths[$]);   // dotted paths: "sz", "x1.sz"
  function string field_type(string path);          // "bit[16]", "enum xfer_mode_e", ...
  function void   roots(output string types[$]);    // root candidates it can run under
endclass

class pssvm_event;                 // what a listener receives
  pssvm_severity_e sev;            // PSSVM_ERROR (the call failed) or PSSVM_FATAL (the VM cannot go on)
  string action, comp_path;        // the action or function, and the instance it ran in
  string file;  int line;          // the PSS location
  string msg;                      // e.g. "unsat: sz in [1..4096] with override sz=8192"
  int    call_id;                  // which call, so concurrent function calls are told apart
endclass

interface class pssvm_listener;    // functions: a listener may not consume time
  pure virtual function void on_error(pssvm_event e);
  pure virtual function void on_fatal(pssvm_event e);
endclass

interface class pssvm_if;
  // ---- the image: what can be built from it -------------------------------
  pure virtual function void   roots(output string types[$]);  // root candidates: "dma_c", "pss_top"
  pure virtual function string root_type();                    // "" until <type>_rt::create

  // ---- the model: once a root exists --------------------------------------
  pure virtual function void   instances(output string paths[$]);   // "dma", "dma.ch[0]", ...
  pure virtual function void   executors(output string paths[$]);

  // ---- actions, by name ----------------------------------------------------
  // A name matches a qualified name or a unique suffix ("xfer_a" ->
  // "dma_c::xfer_a"); ambiguous or unknown is null plus error().
  pure virtual function pssvm_action find_action(string name);
  pure virtual function void         actions(output pssvm_action list[$]);

  // Traverse by name with field overrides, in the root's context. Overrides
  // are checked against the action's layout (unknown field, out-of-range
  // value, unknown enum item) before anything runs; a value the constraints
  // reject fails the solve with the override and the constraint named.
  // Returns nothing (actions do not return values).
  pure virtual task traverse(string action, pssvm_overrides_t ov = '{});

  // ---- outcomes --------------------------------------------------------------
  pure virtual function void   add_listener(pssvm_listener l);
  pure virtual function int    status();     // of the calling process's last call
  pure virtual function string error();      // its failure, located (file:line)

  pure virtual function zsp_rt_bc runtime();  // the generic runtime underneath
endclass

class pssvm;                       // the factory
  static function pssvm_if load(string img, string opts = "");   // null + load error on failure
  // Helpers for strings from plusargs and tables: "sz=64,mode=MEM2PERIPH",
  // and "xfer_a:sz=64,mode=MEM2PERIPH".
  static function pssvm_overrides_t parse_overrides(string s);
  static function void parse_run(string s, output string action, output pssvm_overrides_t ov);
endclass
```

Overrides fix values; they do not add constraints (§4.7, ruled). The path
form (`x1.sz`) reaches the fields of sub-action traversals; the activation
layout already names them that way (`docs/spec/activation.md`).

#### 3.0.4 The testbench

```systemverilog
// The testbench's import implementation.
class dma_imp extends dma_rt_pkg::dma_c_imp_base #(uvm_object);
  `uvm_object_utils(dma_imp)
  dma_bus_agent bus;  event done[8];
  function new(string name = "dma_imp"); super.new(name); endfunction
  virtual function bit [7:0] num_channels(); return 4; endfunction
  virtual task wait_done(input bit [7:0] ch); @(done[ch]); endtask
  virtual task read32 (longint unsigned a, output bit [31:0] d); bus.read (a, d); endtask
  virtual task write32(longint unsigned a, input  bit [31:0] d); bus.write(a, d); endtask
endclass

class dma_env extends uvm_env;
  pssvm_if                 vm;
  dma_rt_pkg::dma_c_exp_if dma;
  dma_imp                  imp;

  function void build_phase(uvm_phase phase);
    vm  = pssvm::load("", "seed=7");  // the image: +pssvm.img; +pssvm.seed wins over seed=7
    vm.add_listener(pssvm_uvm_listener::get());     // errors -> uvm_error, fatals -> uvm_fatal
    imp = dma_imp::type_id::create("imp");  /* connect bus */
    dma = dma_rt_pkg::dma_c_rt::create(vm, imp, .base(64'h4000_0000));
    if (dma == null) `uvm_fatal("PSS", vm.error())
  endfunction

  // Interrupts: an exported function call, concurrent with the traversal.
  task run_phase(uvm_phase phase);
    forever begin
      bit [7:0] ch; irq_mon.wait_irq(ch);
      dma.ack_irq(ch);              // a function call; runs while a traversal waits
      -> imp.done[ch];
    end
  endtask
endclass
```

A directed sequence uses the fixed methods:

```systemverilog
task body();
  env.dma.xfer_a(.sz(16'd64));      // a failure is a uvm_error attributed to xfer_a
  env.dma.par_xfer_a(.total(16'd256));
endtask
```

A regression sequence uses names and override lists:

```systemverilog
// +pssvm.dma_c.run='par_xfer_a:total=256;xfer_a:sz=4096,mode=MEM2PERIPH'
// (the engine's name: its root type unless the bench named it; with one
// engine loaded, +pssvm.run= works too -- docs/runtime-options.rst)
task body();
  pssvm_run_t runs[$];
  env.vm.runs(runs);                             // "name:f=v,f=v;..." -> runs
  foreach (runs[i])
    env.vm.traverse(runs[i].action, runs[i].ov);
endtask
```

Which interpreter runs is chosen by the compile file list only:

```
-f $(zuspec-bc sv-path --rt c)/files.f      # or --rt py (pyhdl-if)
dma_rt_pkg.sv  tb/*.sv
```

**Implemented (pssvm-plan 8d)** in the WB DMA bench
(`examples/fw_wb_dma_uvm`, README "The image's typed API"): its par_xfer
cells create `wb_dma_c_rt::create(vm, imp, .base(0))` and call the exported
actions as tasks, with an import object over `wb_dma_c_imp_base
#(uvm_object)`. Interrupts call the image's exported global function
`irq(ctxt)`, which reaches the device through `pss_top`, once for each
running scenario: each registered its context in `exec run_start`
(`src/pss-env/wb_dma_irq.pss`). Two additions came out
of it. `T_imp_base` takes `name` and passes it to `BaseT`, as the example
above needs. `pssvm::stim_id()` names the action run behind the request
the import object is serving. The bench's other cases call component
functions, which the typed API does not export, so they keep op-model-sv's
facade.

#### 3.0.5 What this view raises

- **One traversal at a time is visible here, and a second one queues**
  (ruled, §4.1; superseded 2026-12-23: they overlap, each on its own copy of
  the model). Two sequences calling `xfer_a` at once run one after the
  other, in the order they called. Parallel transfers are `par_xfer_a`,
  written in PSS.
- **Names** of actions and root candidates: §3.0.7.
- **Override values as strings or numbers.** Strings (`"64"`, `"0x40"`,
  `"MEM2PERIPH"`) suit plusargs and tables, and the field's type in the
  layout says how to parse them. Add a typed `set(path, longint unsigned)`
  builder for code that has numbers.
- **Fields wider than 64 bits and arrays** need a string form for override
  values, and path indexing (`buf[3]`).
- **Returning values later.** When the ability to choose returned fields
  arrives (owner: "in the future"), the mechanism is a tool directive or an
  annotation that selects fields. The export's task then gains `output`s
  for exactly those fields, and by name it is `get(path)` on a result. The
  ABI already has `obj_field`, so this is a front-end and generator change.
- **Python mirrors all of it.** `vm = pssvm.load(img)`, `vm.roots()`,
  `dma = dma_c_rt.create(vm, imp, base=...)`, `await dma.xfer_a(sz=64)`,
  `await vm.traverse("xfer_a", sz=64)`. In Python the by-name API is the
  natural one, and the typed facade is there for IDE help and checking
  (§3.4).
- **The catalog is the same data.** `pssc test --collect-only --json` and
  `pssvm_if::actions()` both list the image's entries. A test-plan tool can
  read one and drive the other.

#### 3.0.6 Owner review of the first draft (2026-11-25): assessment

Each note is quoted, then assessed. The code above already reflects them.

**1. Part selects.** *"I'd expect us to be able to specify part selects of
a vector. Track this as a bug."*

Agreed; it's a lowering defect, not a limit of the design. It is logged
(wpk inbox `68da22e035f1`) with the repro. The error names a "rand
array", so the bc constraint lowering treats any subscript as an array
index. The op-model targets already decide bit and part selects once, from
`ExprTypes` (`targets/bit_select.py`), and the constraint path should use
the same decision. The fix belongs in ir-core's constraint lowering for
dv-solve, where a part select becomes a shift and mask or a slice term.

**2. Choosing the root at run time.** *"It's worth considering whether we
could dynamically select the root component at runtime."*

Worth doing, and it combines with note 7 into one mechanism:
`<type>_rt::create(vm, imp, args)` picks the root, and `vm.roots()` lists
the candidates. What it needs from the
image:

- **Today an image is built for one root.** `--root dma_c` and
  `--root pss_top` give different images (4 entries against 5, and
  different hashes). The component tree (COMP, LAYOUT) is elaborated
  statically for that root (ir-core `comp_tree.py`, with pre-order slots and
  static offsets). The activation tables (ACT) depend on it as well, since
  which instances an action can run on comes from the tree.
- **Option A: an image carries several roots.** The builder elaborates the
  tree and the activation tables once per *candidate root*, and the image
  holds one COMP/ACT set per candidate. `create` picks one by type. Code
  (coroutines) is shared, because it addresses component state relative to
  the frame's instance. This costs build time and image size, linearly in
  the number of candidates. Candidates would be `--root` given several
  times, or every component type that nothing instantiates.
- **Option B: elaborate at `create`.** The runtime builds the tree from
  CLASS rows (§3.1) at run time. This is the general answer, because any
  component type can be a root. But it moves elaboration, and the cone and
  pool tables that depend on it, into both interpreters. That is a lot of
  pssc and ir-core logic to port to C.
- **Recommendation: A now, with CLASS rows designed so B stays possible.**
  A needs no runtime change beyond choosing a table by type, and the
  `api_hash` check becomes per root type.

**Ruled (owner, 2026-11-25): option A.** Still to settle: how candidates are
named (§8 Q9).

**3. Actions return nothing.** *"Actions don't return values. We'll add the
ability in the future to select which values are returned. For now, that's
none."*

Accepted. The action-field structs, the `r` output and the result class
are gone. One consequence the draft had hidden: the `ok` output was also
how failure reached the caller.

**Owner follow-up: "we should likely be able to get a callback on
fatal".** Agreed, and the doc extends it to errors: one listener interface,
two severities (§3.0.3, `pssvm_listener`).

| Severity | Meaning | The VM afterwards |
|---|---|---|
| `on_error` | This call failed: unsat solve, refused override, an import reported failure, a `pss` `error()` | Goes on; the next call runs normally |
| `on_fatal` | The VM cannot go on: an engine error (step limit, deadlock, a construct-time failure, a C-engine refusal hit at run time), or a host-ABI misuse | Refuses every later call, with the fatal named |

Points to hold to:
- **A fatal must release everything blocked in the VM.** Every task parked
  inside a VM call (a traversal waiting on an import, a function call on a
  channel) returns at once, with its status set to failed. Otherwise a
  fatal turns into a simulation hang, which is the one failure mode worse
  than the fatal.
- **By default, a fatal ends the simulation** (owner, 2026-11-25). With no
  listener registered, the default listener prints the located message and
  calls `$fatal`. A registered listener replaces that default. A listener
  that only records lets the testbench decide, and the release below then
  applies. The UVM listener calls `uvm_fatal`, which also ends the run.
  Only an error is "the VM goes on"; a fatal never silently continues.
- **Listeners are functions.** They are called synchronously, at the point
  of failure, before any blocked task returns. So a listener cannot consume
  time. A UVM listener that calls `uvm_fatal` ends the test there; one that
  only records lets the release above run.
- **The event names the call.** `call_id`, the action or function, the
  instance and the PSS location. That resolves the ambiguity the draft
  raised (with concurrent function calls, "last call" status was
  ambiguous): a listener knows exactly which call failed.
  `status()`/`error()` stay for polling, scoped to the calling process.
- **Two directions, not to be confused.** This listener carries the *VM's*
  failures out to the testbench. Today's UVM report catcher
  (`pssvm_uvm_pkg`) carries the *testbench's* `uvm_error`s in, to
  attribute them to the running action. Both belong in the UVM layer, and
  `pssvm_uvm_listener` is the first.
- **The generic layer has the same hook.** `zsp_rt_bc` reports
  severity-tagged events in bytecode terms (entry, object, `src_ref`).
  `pssvm_if` translates them to PSS terms. A C host gets a callback
  registered with `zsp_rt_bc_on_event(e, fn, ud)`.

**4. The backstop's base type.** *"Note how I've allowed the backstop to
specify its base type."*

Good (confirmed by the owner): it lets the import implementation also be a
`uvm_object` (factory, config, reporting) without a wrapper. Three points:
- **Order.** SV needs `extends BaseT implements dma_c_imp_if`, extends
  first. The draft had them reversed; this is fixed above.
- **Constructors.** A class that declares no `new` gets an implicit
  `new()` that calls `super.new()` with **no arguments**. That is fine
  for `uvm_object` (`new(string name = "")`), and for any base whose
  arguments all have defaults. It fails to compile for `uvm_component`,
  whose `new(name, parent)` has no defaults. Two ways round it:
  - IEEE 1800-2023's `function new(default)`, which forwards the
    constructor arguments, though tool support is uneven;
  - for a component-based implementation, composition: the component
    holds a `dma_imp` object.

  Document `uvm_object` as the supported case.
- **The default base** should be an empty class in `pssvm_pkg`
  (`pssvm_void`), so every generated package shares it. It should not be
  generated per package (the draft's `pss_void_t`).
- **Verify** a class extending a type parameter on Verilator before relying
  on it. It is legal SV, but it is the kind of construct Verilator lags on.

**5. Action tasks only for exported actions.** *"action tasks are only
provided for actions that are explicitly exported via an 'export action'
statement or a tool directive."*

Agreed; the table and the generated code now say so. The tool directive
already exists: pssc's `--export-action` (`cli.py:207`). By name, every
action entry stays reachable (3.0.5). So "exported" decides whether there
is a *typed method*, not whether the action can be run.

**6. `create` returns the export interface.** *"create must return a
dma_c_exp_if."*

Agreed; that is what keeps vm and gen interchangeable behind one type.
(The draft's `pss_top_rt` class was a mistake on this point.) The by-name
API therefore cannot live on the returned object, so it moved to the VM
handle, `pssvm_if`, which the user holds anyway (note 7). The export
interface gets a `vm()` accessor for code that only has the interface.

**7. Load first, pass the runtime to `create`.** *"for flexibility, we want
to create a pssvm_rt from the img and opts. We pass the pssvm_rt as the first
argument to create and omit img/opts. This gives us a way to construct any
component as the root component."*

Agreed; this is the better split:
- loading (image, options, tracing, debug, seed) is separate from
  construction (root type, imports, constructor arguments);
- the testbench can configure the runtime before anything runs;
- the singleton `pssvm_default_engine()` goes away (§4.5).

**Owner follow-up: be careful swapping in `zsp_rt_bc` as the stem for PSS
users. They should see a `pssvm_if`, with methods such as finding the
available root components.** Agreed, and the draft was wrong to put the
generic class in front of PSS users. The layering is now:

| Layer | SV | Speaks | Who sees it |
|---|---|---|---|
| Generic runtime (L2) | `zsp_rt_bc_pkg`: `zsp_rt_bc` | images, entries, objects, calls, requests, events | front-end authors, other front ends, C hosts |
| PSS VM (L3) | `pssvm_pkg`: `pssvm_if`, `pssvm::load`, `pssvm_listener`, `pss_mem_if` | root candidates, instances, actions, fields, executors | PSS testbench authors |
| Generated (per image) | `<image>_rt_pkg`: `<type>_imp_if`, `<type>_exp_if`, `<type>_rt::create(pssvm_if, …)` | the model's own API | PSS testbench authors |

So the stem split in §4.9 now has a precise meaning: `zsp_rt_bc` for the
generic runtime, and `pssvm` for the PSS face of it. Three rules to state:
- **one root per VM** (one tree, one traversal slot, §4.1), so a second
  `create` on the same `vm` is an error;
- **`create` takes `pssvm_if`, not `zsp_rt_bc`.** The generated-SV
  implementation's `create` takes it and ignores it, or the selector wraps
  it. Either keeps one signature for vm and gen;
- **`pssvm_if` is an interface class,** so generated SV can implement part
  of it: `roots()` is its one root, and `traverse` by name covers every
  exported action, since it has a task for each. Only exported actions are
  runnable by name (ruled, 3.0.7), so generated SV can offer the whole
  by-name API. It needs a name → task dispatch and a parser for override
  strings, and both can be generated. That closes the "gen refuses by-name"
  gap in 3.0.2.

**`pssvm_pkg` lives in pssc** (owner, 2026-11-25), with the generator of
the per-image package (`pssc sv-api`) and pssunit's runner. be-bc keeps the
generic layer: `zsp_rt_bc_pkg`'s common `.svh` and its Python variant.
rt-eng keeps the C variant. That refines the AGENTS.md layering rule
("code that runs, hosts or debugs an image belongs in be-bc"): the
*generic* host is be-bc's, and the *PSS face* of it is pssc's. AGENTS.md
should say so when this lands. The dependency still points one way, since
pssc's SV imports be-bc's and never the reverse. `test_layering.py` checks
only Python imports, so add an SV check (no `pssvm_` in be-bc's
`share/sv`) if this is meant to hold.

#### 3.0.7 Names: exported actions and root candidates (accepted 2026-11-25)

Owner rulings this builds on (2026-11-25):
- only exported actions can be run by name;
- an export can be a wildcard given on the pssc command line;
- an image carries several root candidates (option A).

The proposal below needs one rule set that serves plusargs, tables, the
`pssvm_if` API and the CLI alike.

**One name per thing: the qualified name the linker resolved.**
- An action type is named by its scope, as the linker resolved it:
  `dma_c::xfer_a`, and `dma_pkg::dma_c::xfer_a` if `dma_c` sits in a
  package.
- A component type is named the same way: `dma_c`, `dma_pkg::dma_c`.

This is already how ast2ir records an action's base
(`_linked_type_name`) and how the image's ENTRY rows are keyed. So
`actions()` and `roots()` return these strings, and the image needs no new
naming. Template specializations keep the name pssc gives them in C and SV
(`s_s<4>` → `s_s_4`, ruling R17) and are matched under that name.

**Choosing what is exported: patterns, at build time.** Patterns are not
allowed at lookup time.

```
pssc build --image dma.zbc --root dma_c \
     --export-action 'dma_c::*'            # every action of dma_c
     --export-action '*::xfer_*'           # any component's xfer_ actions
     --export-action '*'                   # everything (the "test everything" image)
```

- The pattern is a glob over qualified names. `*` matches within one
  `::` segment, and `**` matches across segments (`dma_pkg::**`).
- `export` statements in PSS and `--export-action` patterns add up.
- A pattern that matches nothing is an error. That catches a typo in a
  regression script at build time, not at run time.
- **Only actions that can be traversed are exported:** non-abstract, and
  in a component type that is instantiated under at least one root
  candidate. A pattern that matches an abstract action, or one with no
  candidate, is skipped. `pssc build --json` reports it (*matched, not
  exportable: abstract*) without failing. An explicit, non-pattern name that
  can't be exported is an error.
- A wildcard export gives each matched action a typed task too, with no
  parameters, since there is no parameter list to fix. It can be run by name
  with any field overrides. An `export` statement with a parameter list is
  still the way to get a typed signature.

Today `--export-action NAME` exists (`cli.py:207`), but it takes exact
names and is wired to the SV export targets. It needs glob matching and
to reach `pssc build --image`.

**Looking up an exported action by name, at run time:**

| Given | Resolves when | Example |
|---|---|---|
| The qualified name | always (exact match) | `dma_c::xfer_a` |
| A `::`-aligned suffix | exactly one exported action ends with it | `xfer_a`, `dma_c::xfer_a` under a package |
| Anything else (substring, glob, case variant) | never | `xfer`, `XFER_A`, `*xfer*` |

- **Ambiguity is an error, never a choice.** The message lists every
  candidate with its qualified name:
  `xfer_a is ambiguous: dma_c::xfer_a, uart_c::xfer_a`. Lookup never
  depends on declaration order or on which component comes first.
- **Case-sensitive,** because PSS is.
- **Not found** lists the exported actions with the closest names, so a
  typo in a plusarg answers itself.
- **Scope after `create`.** Lookup covers the exported actions runnable
  under the chosen root, meaning their component type has an instance in
  that root's tree. An exported action that exists in the image but not
  under this root is *not found, not under root `dma_c`*, which is
  different from not exported.
- **Stability advice, written in the user docs.** A suffix that is unique
  today can become ambiguous when the model grows. Interactive use and
  plusargs can rely on suffixes. Checked-in regression lists should use
  qualified names, and `pssc` can write them out (below).
- **Choosing the instance is an override, not part of the name.** Which
  `dma_c` instance runs `xfer_a` is normally solved. To fix it, use the
  reserved override `comp`, an instance path relative to the root:
  `xfer_a:comp=dma1,sz=64`. It is a fixed value like any other (§4.7,
  ruled), and maps to the existing `comp_path` argument of the call.

**Root candidates.**
- **Which types are candidates:**
  - every `--root` given (repeatable, patterns as above);
  - if none is given, every component type in the sources that no other
    component instantiates, excluding the standard library's and pssunit's
    own types. That default is what a model with one top
    (`pss_top`) or several independent tops wants with no flags.
- **Bound the cost.** Each candidate is a full elaboration (tree, activation
  tables, cones), so the build reports the candidates and their image size.
  More than a handful by default (8, say) is a warning that names them and
  suggests `--root`.
- **Lookup** uses the same rules as actions: the qualified name, or a
  unique `::`-aligned suffix, and an error listing candidates on ambiguity.
  The typed factory `<type>_rt::create` is matched by type identity, its
  per-type `api_hash`, never by spelling.
- **Generated factories** exist only for candidates, one `<type>_rt` per
  candidate. A type that isn't a candidate has no factory, so trying to make
  it a root fails at SV compile time, not at run time.

**One catalog for people and tools.** The image already holds everything
above. One command prints it:

```
$ pssc image ls dma.zbc
roots:
  dma_c                      (api 36ce83b6)   initialize(addr_handle_t base)
exported actions:
  dma_c::xfer_a              roots: dma_c     fixed: sz
  dma_c::par_xfer_a          roots: dma_c     fixed: total
$ pssc image ls dma.zbc --json      # pssc.image-catalog/1, for test-plan tools
```

In SV, `vm.roots()` and `vm.actions()` return the same lists, so a
testbench can print the catalog with `+pssvm_list` and exit. The command
fits the "fast CLI with `--json`" direction for agent access.
`pssc test --collect-only --json` should list the same names for the
actions it covers.

### 3.1 The image grows metadata, not semantics

To make D5, D6, D12 and D13 real and generate every typed API from the
`.zbc`, add the following:

| Addition | Contents | Unlocks |
|---|---|---|
| `API` section (already specified in `host-abi.md:114-131`) | `{id, name, kind}`. `mem`=0, `config`=1, `seq`=2, user APIs ≥16, grouped by package or component | Import routing by `(api, fn)`. One import-API object per API |
| IMPORT signatures | `api`, `arg_types`, `ret_types`, `blocking`, `target`/`solve` | Link-time checking (D5). Typed adapters generated from the image |
| `CLASS` (type) section | Per action, component or struct type: qname, layout ref, method table (`ctor`, `init_down`/`up`, functions, `traverse` = the action coroutine), base type | D6/D12/D13 as *names* over today's coroutines. Typed object APIs. The C vtable the C backend still lacks |
| ENTRY `obj` for every action entry (exists), plus an `exported` flag and the export's parameter list | Which fields an override or a typed parameter may fix | Typed tasks for exported actions; by-name traversal with field overrides (§3.0.3) |
| Several root candidates (COMP/ACT per candidate root) | The tree and activation tables per type that can be the root | Choosing the root at run time, `<type>_rt::create(rt, …)` (§3.0.6 note 2) |

None of these changes execution. Each is a table the loader validates and the
host-API generators read. That fits the "import interface serves APIs; one ABI
version" ruling: extend `pssvm.h` in place.

### 3.2 The host ABI, concretely (C; Python and SV mirror it)

```c
pssvm_t*     pssvm_load(img, len, opts);              /* exists */
int          pssvm_link(e, api_id, ctx_id, handler);  /* NEW: register an import-API impl per executor context */
int          pssvm_link_check(e);                     /* NEW: every IMPORT reachable from an entry has a handler, or a request backstop */
pssvm_obj_t  pssvm_new(e, type, parent, args, n);     /* NEW: handle-table object; root comp is pssvm_new(e, root, NULL, init args) */
void         pssvm_release(e, obj);                   /* NEW: explicit, no refcount */
pssvm_call_t*pssvm_call(e, obj, method, args, n);     /* = call_start / call_start_obj, keyed by object */
int          pssvm_pending(e);                        /* NEW: ready threads | outstanding reqs | next time */
int          pssvm_step(e, budget);                   /* NEW: run ≤budget slices across ALL calls; run() = step(∞) */
/* take / complete / notify / set_time / result / end: unchanged */
```

Notes on these calls:
- **`pssvm_link` is optional sugar over the request loop.** A host that keeps
  serving requests by hand still works. `link` gives the generated adapters a
  place to register, and gives `link_check` a place to fail *before* sim time 0
  instead of at the first call of a missing import.
- **`pssvm_new` with a handle table** is the design's "construct object
  instances". Inside, an object is still a slot range. The handle maps to
  `(cobj|obj, base)`. The root component is just the first `new`. The SV
  facade's two-step (construct, then `initialize`) becomes one call, and it
  matches LRM 20.1.2 and op-model-c's `<p>_init` = `_pss_construct` +
  `_pss_ctor`. A sub-component handle is `(tree, cbase)`, and that replaces
  the `comp_path` string.
- **A linked handler for a non-blocking (solve-context) import is called
  synchronously.** The engine calls the handler and continues, with no
  request round trip. That makes construction able to call solve functions
  (§4.3), and saves a host transition on every such call. A blocking
  (target) import is still a request, completed later by `req_id`.
- **`pssvm_step`/`pending` advance every live call:** the one active
  traversal plus any exported function calls (§4.1, ruled). `step` exists so
  a host with no coroutines (C, §3.5) or a foreign scheduler (cocotb, §6.5)
  can drive all of them from one loop. This needs one place that iterates
  the live calls, not a shared *semantic* scheduler.

### 3.3 SystemVerilog

`<root>_root_vm::create` is already the design's factory. To finish it:

1. **Exported actions run.** Generate a task per *exported* action from
   ENTRY (absorbing `sv_entries.py`) on the export interface, replacing the
   stubs. Traverse is a blocking method with parameters (§2). The task
   takes the fixed fields as inputs, returns nothing, and runs
   `call_start_obj` then serves the call. Exported actions and exported
   functions then share one calling convention. Every action is also
   runnable by name with field overrides on the runtime object (§3.0.3).
2. **The executor context is a parameter of the binding, not of each
   call.** Bind an import-API object per context:

   ```systemverilog
   root = wb_dma_c_root_vm#(my_imp)::create(.imp(default_imp), .base(32'h1000));
   root.bind_exec("pss_top.core[1]", core1_imp);   // NEW; per-executor FIFO already exists
   ```

   This is the `pssvm_link(e, api, ctx, handler)` row. It keeps `<root>_imp_if`
   identical to op-model-sv, which is what lets `+pss_impl=vm|gen` swap. Adding
   an executor argument to every import would break that.
3. **Generic types.** Add `pss_pkg` (shared by op-model-sv and the VM facade)
   with:

   ```systemverilog
   interface class pss_chandle_if; endclass         // marker
   class pss_handle_table;                          // u64 <-> object
     static function longint unsigned put(pss_chandle_if o); …
     static function pss_chandle_if get(longint unsigned h); …
   endclass
   ```

   A PSS `chandle` crosses the engine as the table index. The user `$cast`s
   to their own interface class, which is the "cast to a derived interface
   type" in the design. The same table also carries:
   - strings returned by the host (today a `string_ret` special case);
   - L2 object handles (`pssvm_obj_t`), so a component handle in SV is a
     class object, not a path string.
4. **Split `pssvm_pkg`** as in review §4.5. The generic run model goes to
   `zsp_rt_bc_pkg`. `pssvm_pkg` keeps the PSS face (`pssvm_if`, listeners,
   §3.0.3) and stays in be-bc. pssunit's runner moves to pssc, and
   attribution and the debug daemon become optional packages. (The design's
   `pssc_vm_pkg` is this `pssvm_pkg`.)

### 3.4 Python

Today Python is the best host for *running* (pv, doubles, platforms) and the
worst for *typed API* use: no facade over the VM, and be-py is frozen. The
design's "custom Python environment" is pv. What it lacks:

- **Generate a typed Python facade from the image** (ENTRY plus the new IMPORT
  signatures and CLASS tables), with the same shape as the SV facade. Pass in
  an object implementing op-model-py's `<Root>ImportApi` Protocol and get back
  an object with the export methods. It should be async under
  `--py-await async` and sync otherwise. Then `--engine py|c|gen-py` swap
  behind one Python API, as `+pss_impl` does in SV. That gives the same
  differential guarantee (`vm_cmp.sh`) in pure Python, with no simulator.
- **The import seam stays duck-typed by PSS name.** It already matches the
  Protocol. Add the link check: a missing method is reported at load, not at
  the first call (`vm.py:253-305` raises at call time).

### 3.5 C

C has no coroutines, so an exported call cannot block. Every call returns a
**completion object**:

```c
zsp_rt_bc_call_t *c = dma_c_xfer_a_start(dma, &(dma_c_xfer_a_in){ .sz = 64 });  /* exported action */
zsp_rt_bc_on_done(c, my_done_cb, ud);         /* optional: callback at completion */
while (!zsp_rt_bc_done(c)) zsp_rt_bc_step(e, 0);  /* or: the host's own event loop calls step */
if (zsp_rt_bc_status(c)) fprintf(stderr, "%s\n", zsp_rt_bc_error(c));  /* actions return nothing */
zsp_rt_bc_call_end(c);
```

- **Imports are linked callbacks.** A non-blocking import returns its value
  directly. A blocking one receives a request token, which it completes
  later, from the host's own timing (`zsp_rt_bc_complete(tok, …)`). That
  also covers an interrupt-driven handler that waits on hardware.
- **Polling and the callback are both cheap.** Polling suits a firmware or
  bare-metal loop; the callback suits an event-driven host. Offer both; the
  callback is a few lines over `done`.
- **The typed layer is generated from the image** (`<root>_rt_bc.h`): an
  `_in` struct and a `*_start` per exported entry (an `_out` only for a
  function's result; actions return nothing), and an
  import vtable struct the host fills in and passes to `link`. That is the
  C counterpart of the SV `imp_if` class.

Its main users would be a C or C++ testbench, a host-side driver, or
firmware-in-the-loop. Priority is lower than SV and Python, but the
completion-object convention should be fixed now, because it determines the
shape of `step` and `link`.

---

## 4. Open issues

### 4.1 Concurrent exported calls: one traversal, many function calls (ruled)
**Ruling (owner, 2026-12-23): each root action runs as its own scenario.**
This replaces the ruling of 2026-11-25 below that at most one traversal is
active, and its queue. The engines take it up with host ABI version 3; the
contract is be-bc `docs/spec/host-abi.md`, "Scenario lifecycle".
- **`create()` builds the component tree,** and its result is the *initial
  tree*. Actions never change it.
- **Each exported action called from SV gets its own copy** of that tree,
  with its own pools, resources, flow objects, solver state, channels and
  executor contexts (LRM 3.1, 20.10.1 b, c). Calls made at the same time
  overlap. Calls made one after another each start from what `create()` left.
- **`exec run_start` and `exec run_end` belong to the scenario** (20.1.2), so
  they run for every root action, before its first body and after its last.
  The reserved `$run_end` entry goes. One-time setup belongs in `create()`
  or in the bench.
- **Component fields are immutable after construction** (9.1.4.1 e, 9.1.6),
  so target code that writes one is to be refused. Only `mutable` fields
  change, from solve-time code, and only in the scenario's copy.
- **Pool and lock exclusion ends at the scenario.** Two scenarios may pick the
  same DMA channel; share one PSS `parallel`, or arbitrate in the bench.
- **An interrupt handler names its scenario** with a context: §3.0.2.
- **No backward compatibility:** no option brings back turns, the queue or
  the old signatures.

Each call gets its own timebase in C (`pssvm_host.c:769`), and each `HostCall`
has its own ready queue in pyvm. Several live calls therefore run in
**separate schedulers over one shared component tree**. That left their
ordering, their channel interaction and their deadlock detection undefined.

**Ruling (owner, 2026-11-25), refined the same day; its rules on traversals are
superseded by the one of 2026-12-23 above:** exported *functions*
and exported *action traversals* are separate cases.
- **At most one action traversal is active at any time.** It is the root
  activation: pools, resources, claims and the cone solve belong to it.
- **Several exported function calls may be active concurrently,** alongside
  the traversal or with none running. An interrupt is signalled by the host
  calling an exported function, which may call blocking imports.

(The owner's message broke off after "Multiple function calls may be"; I
have read it as "may be active concurrently". Correct this if it meant
something else.)

What this settles:
- **PSS scenario semantics stay whole.** There is one activation, so pool,
  resource, claim and lock semantics are the LRM's, with no cross-activation
  exclusion question. Concurrency *between* scenarios is written in PSS
  (`parallel`, `schedule` inside one compound action), which is where PSS
  wants it. The WB DMA `par_xfer_a` already works this way: one action, with
  parallel channels inside.
- **Function calls do not affect pools or resources** (owner, 2026-11-25).
  A function call has a frame, a component instance and an executor. It
  claims, locks, shares, produces and consumes nothing, and it does not
  touch the traversal's solve. Running many at once alongside the traversal
  therefore raises no resource questions. Their only interaction with the
  traversal is through component state and channels (below).
- **Engine state splits accordingly:**
  - one activation slot per engine (activation tables, claim ledger,
    cone-reuse state);
  - any number of function frames.

  In C the activation's state can become per-engine rather than per-call.
- **Interrupts are exported function calls.** `notify(IRQ)` and
  `pssvm_set_irq(entry)` are a special case ("on IRQ, run entry"). Fold
  them into the general mechanism: the host calls the handler function.
  `set_irq` would then accept only a function entry, and one notify kind
  goes away (review §3.6, Q3).
- **One timebase per call is acceptable.** The engine does not own time
  (WAIT TIME is the host's). `step`/`pending` iterate the traversal and the
  live function calls (§3.2).

What it leaves to decide:
- **A second traversal queues** (owner, 2026-11-25). It waits until the
  active one ends, in FIFO order of the calls. Where the queue lives:
  - **in the runtime, not the facade,** so every host gets the same
    behaviour: the common `.svh` run loop in SV, the Python Protocol's
    implementation, and the C ABI. In C, `*_start` on a busy VM returns a
    completion object in a *queued* state, which starts when its turn
    comes. No host sees "busy" as an error;
  - function calls never queue (§4.1 ruling).

  Two edge cases to state and test:
  - **A traversal started from inside the active traversal's own import
    handler** (an import's SV task calls `vm.traverse`) would wait on
    itself. The runtime detects that the caller is inside a request of the
    active traversal and reports it as an error, not a hang.
  - **A fatal releases the queue too:** every queued call completes with a
    failed status (§3.0.6 note 3).
- **Can a traversal start from inside an exported function call?** (An
  interrupt handler that starts a recovery scenario, say.) PSS functions
  cannot traverse actions, so the answer is no, unless the host starts it
  after the handler returns. State this in `host-abi.md`.

What it leaves to fix:
- **A function call must start and run while the traversal is parked on a
  blocking import.** This is the interrupt case. Both engines allow several
  live calls, but it needs a test with the handler itself making blocking
  imports, on both engines and in SV.
- **Cross-call waits.** In the typical interrupt model the handler writes
  component state or `put`s into a channel, and the traversal waits on it.
  Deadlock detection is per call today (SPIN), so a traversal waiting on
  something only a function call (or the host) can provide may be declared
  dead. The rule should be: a wait is dead only if *no* live call can run
  and the host has nothing outstanding. That is a check across calls, not a
  shared scheduler.
- **Component state is shared, and calls interleave only at yields.** Calls
  are cooperative, so a call's updates between two yields are atomic with
  respect to the others. State this as the guarantee.

### 4.2 One outstanding request per call in C
Parallel branches on different executors serialize at the host boundary on the
C engine (M14). The SV side orders only each executor's memory accesses, so pyvm overlaps
them and C does not. This is a performance difference, and a *trace* difference
whenever the bench's timing depends on overlap.

### 4.3 Construction cannot yield
`$comp_init` and the root constructor must not touch the import interface
(`construct-yield`).

**Ruling (owner, 2026-11-25): construction (for PSS, the component-tree init
phase) may call non-blocking (solve) functions, including imports.** Blocking
(target) imports stay illegal there.

What it looks like:
- **The gate** refuses a target-import call reachable from `init_down`,
  `init_up` or the root constructor, with its location. That is a
  compile-time rule, not a run-time `construct-yield`.
- **The engine** serves a solve import during construction through its
  linked handler, synchronously (§3.2). Construction stays a plain function
  call with no request loop. In SV, `create` stays a `function`: solve
  imports are SV functions on `imp_if`, and target imports are tasks. The
  same split appears in the generated interface classes.
- **A host that doesn't link handlers** gets REQS with `blocking=0` from
  `construct`, as from any call. `construct` becomes a call handle like the
  others, and the request must be completed before any other call starts.
- **The `config` API (id 1)** is the natural home for testbench-supplied
  values read at construction.

### 4.4 The C engine has silent gaps, not just refusals
`act_in_force` drops INFER constraints (`zbc_interp.c:861`, "runs no inferred
node"). Whether every image that needs inference is refused up front by
`zbc_image_check` or `build --native` should be **verified**. A silent drop
turns into wrong stimulus, not an error. The same applies to `BIND` as a
no-op. The 13 open rt-eng test failures (pssc-debug packet log) may be in
this area.

### 4.5 Process-global state
- the C file table (`zbc_interp.c:2066`), closed by *any* `pssvm_free`;
- `g_load_err`;
- all DPI staging (`g_args`, `g_seed`, the message queue);
- `pssvm_set_default_engine()` in SV.

Together these prevent two VMs in one simulation, for example two
independently compiled models for two DUT blocks. The design's "an instance
of rt-bc" implies several. The fix is to make the DPI staging per engine; the
Verilator open-array workaround can stay keyed by handle.

### 4.6 Where an import's signature lives
Import signatures are not in the image (`model.py:833-840`). Only `api_hash`
covers them. So the SV facade is generated from the *PSS model* and checked
against the image by hash. That blocks review §5 Q1 ("any front end that
writes a zbc"). Adding signatures (§3.1) is a format change with a version
bump. Do it once, together with `API` and `CLASS`.

### 4.7 Exported actions from the host: how much control?
`call_start_obj` lets the host fix fields. A typed `traverse` from SV will
want three things beyond that:
- in-line constraints (`with`);
- choosing the component context (`comp_path` exists but is a string);
- receiving solved fields as a struct.

Constraints from the host need a constraint encoding in the ABI. Options:
- (a) fixed fields only (today);
- (b) per-field ranges or pins (`SOLVE_PIN` already exists);
- (c) a compiled `with` as an extra entry.

**Ruling (owner, 2026-11-25): fixed field values for now; constraints
later.** In the first cut, the typed `traverse` takes fixed fields only,
uses `comp_path` (later a handle) for context, and returns nothing
(actions return no values; choosing returned fields comes later, §3.0.5).
Leave room so (b) or (c) can be added without a second ABI: the
action-start call should take an optional constraint argument, null today,
whose encoding is defined when constraints arrive.

### 4.8 Value ABI and types that can't cross
Strings, struct results, chandles and arrays do not cross the SV facade. The
handle table (§3.3) solves chandles and host strings. Struct *results* need
`set_ret` of n leaves on the export side, which the import side already has.
Arrays are passed by handle in PSS (20.3.2), so they belong in the same table.

### 4.9 Naming
Settled: two stems, by audience (owner, 2026-11-25; §3.0.6 note 7).
- **`zsp_rt_bc`** ("runtime for bytecode") is the generic runtime, L0–L2.
  It matches the role name rt-bc, and supersedes review §4.6's `zsp_bc`.
- **`pssvm`** is everything a PSS user sees, L3: `pssvm_if`, `pssvm::load`,
  listeners, the plusargs and log tags they type and read.

Today's `pssvm_*` names split along that line:

| Today | After |
|---|---|
| `pssvm_pkg` (one package, both concerns) | generic half → `zsp_rt_bc_pkg` (two variants, §2.1); PSS half stays **`pssvm_pkg`** (`pssvm_if`, §3.0.3) |
| `pssvm_hif_pkg` | the Python variant of `zsp_rt_bc_pkg` |
| `pssvm_engine`, `pssvm_ctxt`, `pssvm_req` | `zsp_rt_bc`, `zsp_rt_bc_ctxt`, `zsp_rt_bc_req` |
| `pssvm_platform_if` | the generated `<type>_imp_if` over `pss_mem_if` (PSS); import-API base classes in `zsp_rt_bc_pkg` (generic) |
| `pssvm_set_default_engine`/`pssvm_default_engine` | gone: `pssvm::load` returns the handle |
| C ABI `pssvm_*`, `pssvm.h`, `libpssvm.so` | `zbrt_*`, `zbrt.h`, `libzbrt.so` ("zuspec bytecode runtime"; owner, 2026-11-25) |
| DPI `pssvm_dpi_*` | `zbrt_dpi_*` |
| `+pssvm_*` plusargs, `PSSVM-ERROR` | **unchanged** where a PSS user types or reads them; generic-layer messages get their own tag |

Open details:
- ~~C ABI prefix~~: `zbrt_` (owner, 2026-11-25). It is short, and it appears
  in every DPI function name. Should the SV package take it too (`zbrt_pkg`,
  class `zbrt`)? One stem across C and SV reads better than two. It is only
  a question for the generic layer; PSS users see `pssvm`.
- `zbc_*` stays as the name of the *format* (`zbc_format.h`, `.zbc`) and the
  C engine's internals. Format and runtime are different things.

`pssvm` remains for L3, the PSS layer: `pssvm_pkg` in pssc, with the
per-image generator and pssunit's runner (§3.0.6 note 7). Rename once, with no alias
layer, per the one-ABI-version rule.

### 4.10 Ownership of the PSS lifecycle
The design assigns component and action lifecycle methods to "PSS on be-bc".
In the code, lowering (ir-core `lower.py`) inlines the lifecycle into
coroutines, and pyvm's `activation.py` implements pools and claims. So the
PSS semantics live in ir-core (lowering), be-bc (runtime) and the C engine
(port). That is three places. The CLASS section (§3.1) would make the
*interface* explicit but not reduce the count. Accept it, and keep the
oracle-differential tests (sim lane S1/S2) as the guard.

---

## 5. Things to decide against, or defer

### 5.1 A JIT
There is no JIT code, and the rt-core design note it refers to
(`docs/interp-as-coroutine.md`) does not exist. The realistic native path is
already in the tree: **be-sw AOT C running under the same `zsp_timebase` as
the interpreter**. The interpreter is itself a `zsp_task_func`, so a compiled
coroutine and an interpreted one can call each other under one scheduler.
That is mixed-mode execution without writing a JIT. See §6.2.

### 5.2 Refcounts
The design guesses refcounts "like the Python C API". There is nothing to
count:
- bytecode objects are slot ranges in an activation or the component tree,
  with frame-scoped lifetimes;
- heap values have value semantics with compiler-inserted COPY/FREE.

The only host-visible lifetime is host-created objects and handles (§3.2).
Explicit `release`, with generation-tagged handles to catch use-after-release,
is enough and much simpler to get right across DPI. Revisit only if bytecode
ever gets reference-typed objects (PSS doesn't have them).

### 5.3 Native data layout (deferred; the goal is set)
Bytecode working on C-laid-out structs would allow zero-copy interop. The
costs:
- it forks the Python oracle's representation from C's;
- it needs bit-exact packing rules in the VM. The value ABI is byte-granular
  today, and tight packing is deferred (`value-abi.md` §2).

**Owner direction (2026-11-25): defer, but the goal is for the VM to use
an optimal memory layout,** so that AOT native-compiled implementations can
follow.

The layout itself is deferred. What should not be deferred is anything that
bakes slots into the format:
- **Make the layout normative.** LAYOUT today is debug-only; it becomes
  part of the contract, with width, alignment and offset per field, and the
  same rules op-model-c already follows (`reg_layout`). An AOT
  implementation and the interpreter must agree on it byte for byte, so it
  belongs in `value-abi.md`, not in an implementation.
- **Field addressing.** `LD_FIELD`/`ST_FIELD`/`LD_COMP`/`ST_COMP` address by
  *slot index* (`imm`). Under a native layout they need a byte offset plus a
  width. Changing operand meaning is a format change. Either do it in the one
  format bump of §3.1/§2 (operands carry offset and width; the interpreters
  may still map to slots internally), or accept a second bump later. Doing it
  now is cheaper and keeps to "one ABI version".
- **The Python oracle** can stay on slots internally, as long as everything
  it shows a host (value ABI, `obj_field`, `comp_read`) uses the normative
  layout. The C engine moves to native objects when the AOT work starts.
  That is when §6.2's mixed-mode becomes zero-copy.

Until then, boundary packing from LAYOUT is the stopgap.

---

## 6. Overlooked opportunities

### 6.1 The image as the single source for every typed host API
With §3.1 in place, one generator reads the `.zbc` and emits:
- the SV root, export, import and adapter classes;
- the Python facade;
- the C header.

Today the SV facade is generated from the PSS model (pssc), the action tasks
from the image (be-bc), and Python has neither. Making the image the source:
- makes the VM usable from any front end;
- removes the `api_check` text-spec workaround;
- makes `pssc` optional for hosting an image.

That matches the AGENTS.md layering rule: code that hosts an image belongs in
be-bc.

### 6.2 Mixed-mode: compiled hot paths in the interpreter's scheduler
Because rt-core's `zsp_timebase` is shared by the C engine and by be-sw's
generated C, a function or action can be AOT-compiled and still run inside a
bytecode activation. The way to do it is to extend `bind(qname, fn)`, which
already replaces a called function with a host callable, to take a
`zsp_task_func`. This is the design's "interop with native code snippets",
using parts that exist. It is also how op-model-c output could serve as the
VM's register layer.

### 6.3 Interchangeability as a stated contract
`+pss_impl=vm|native|gen` (SV) and `--engine py|c|gen-py|gen-sv` (pv) already
make generated code and the VM swappable behind one API. `vm_cmp.sh` and
`trace_cmp.py` diff their bus traces. The design does not mention this, and it
is the VM's strongest testing property. Make it a requirement: **every typed
host API has a VM implementation and a generated implementation with the same
interface, and the differential trace is a test.** §3.4 extends this to Python.

### 6.4 Hot reload, generations and debugging are VM-only features
The design doesn't mention any of these:
- `pssvm_reload` with API-hash-checked state migration (`docs/spec/generations.md`);
- the debug stub and DAP through `pssd`;
- the event trace;
- UVM failure attribution.

They are the reason to run a VM in simulation instead of generated SV. Keep
them as named, optional L2/L3 packages in the split (review §4.5), so a
minimal host does not carry them and a full one can rely on them. The
image-is-a-stream idea in the design pays off here: `pssc sim reload` already
pushes a new image into a running sim.

### 6.5 cocotb, Python-hosted simulation
Running pyvm *in the cocotb process* drives a simulation with no DPI and no
pyhdl-if shim. pv's `Platform` seam is already the right import side, and
cocotb gives the memory transactions and time. That is the M12 spike, and it
is mostly wiring once a single scheduler (§4.1) exists, because cocotb
coroutines map onto `pssvm_step`.

### 6.6 The CLASS table gives the C backend its vtable
`AGENTS.md` notes "C is to get a vtable" for component inheritance. A per-type
method table in the image (§3.1) and op-model-c's vtable describe the same
thing. Design them together, so the manifest, the image and the C ABI name
methods the same way.

### 6.7 Executors as the general concurrency domain
review §5 Q2 asks whether executors stay PSS-only. They map onto L2 as
**ordering contexts with their own import-API bindings**, which is exactly
`pssvm_link(e, api, ctx, handler)`. Making them generic costs nothing and
gives non-PSS front ends multi-core or multi-port hosts for free.

---

## 7. Suggested order

Each step stands alone and is testable on the existing lanes: `test_sim_tb.py`,
`test_sv_vm_target.py`, the WB DMA UVM bench and the compliance sim lane.

0. **One interface, chosen at compile time** (§2.1):
   - a single `load(img, opts)` factory;
   - DPI imports out of the common file;
   - each implementation ships its `zsp_rt_bc_pkg` variant;
   - both engine classes generated from one method list, with a signature
     diff test.

   This removes the `` `ifdef PSSVM_DPI `` from hosts and makes the later
   steps land in both engines at once. It can ride on the rename (step 7) if
   that is done first.
1. **Verify the C engine's silent gaps** (§4.4): inference and BIND. Turn each
   into a load-time refusal. This is cheap and only removes a correctness risk.
   Do it together with triaging the 13 rt-eng failures.
2. **Image metadata**: `API`, IMPORT signatures, `CLASS`, profile flags,
   per-profile opcode ranges (§2), a normative LAYOUT, and field operands
   as offset plus width (§5.3), in one format version. Update `spec.py`, `zbc_format.h`, `host-abi.md` and both loaders.
3. **One traversal, concurrent function calls** (§4.1):
   - one activation slot per engine, and the refusal of a second traversal;
     the facades serialize traversals;
   - a test of an interrupt handler (an exported function that makes
     blocking imports) running while the traversal is parked;
   - deadlock checks that consider every live call;
   - `pending`/`step` over the live calls;
   - IRQ notify folded into exported function calls.

   pyvm first, then C.
4. **Handle table, `pssvm_new`, `pssvm_link`, `link_check`** (§3.2), with
   synchronous non-blocking imports, which enables solve imports during
   construction (§4.3). The C completion object and `on_done` (§3.5). Make
   the DPI staging per engine (§4.5).
5. **Typed host-API generator from the image** (§6.1): SV first, replacing
   `facade.py`'s call half and `sv_entries.py`, with exported actions live;
   then Python (§3.4).
6. **`pss_pkg` handle table and chandle/string crossing** (§3.3, §4.8).
7. **`pssvm_pkg` split and rename to `zsp_rt_bc`** (§2.1, §4.9, review §4.5).
8. **rt-bc conformance suite** (§2.1): image-level, independent of pssc;
   and the corpus runner presented as implementation-neutral.
9. Later: constraints on traversed actions from the host (§4.7), native
   object layout in the C engine and AOT (§5.3, §6.2), multiple outstanding
   requests in C (M14), cocotb (§6.5).

## 8. Questions for the owner

1. §4.1: is an exported call an independent root activation, or a thread of
   one VM-wide scenario? This determines scheduler and pool scope.
MSB: Independent root activation. An interrupt might be signaled by calling
an exported task. The handler might need to call blocking import functions.
> Reply (2026-11-25): folded into §4.1, §3.2, step 3. Refined the same day:
> at most one action traversal is active; several exported function calls
> may run concurrently (interrupt handlers are functions), and function
> calls do not affect pools or resources. Open in §4.1:
> whether a second traversal is refused, queued by the facade, or both.
2. §4.3: may construction issue `config` API requests?
MSB: If you're asking about non-blocking (solve) functions, then yet. 
In the case of PSS, construction covers the component-tree init phase.
> Reply (2026-11-25): read as "yes" for non-blocking (solve) functions; §4.3, §3.2.
3. §4.7: how much host control over a traversed action's solve in the first
   cut: fixed fields only, or pins and ranges?
MSB: Fixed field values for now. We will want to support constraints later
> Reply (2026-11-25): §4.7; the start call keeps an optional constraint argument, null for now.
4. ~~Profiles and rename~~ (settled 2026-11-25): profiles with
   purpose-specific opcodes; the stem is `zsp_rt_bc`, the C prefix `zbrt_`
   (2026-11-25). Still open (§4.9): `zbrt` for the SV package too, and
   whether to do the rename before or with step 0.
5. §5.3: confirm that boundary packing is the answer to "native layout" for
   now.
MSB: Possibly. We can defer for now, but the goal is for the VM to use optimal
memory layout -- with the goal of being able to native-compile AOT implementations in the future.
> Reply (2026-11-25): §5.3. Defer the layout, but make it normative and move field operands
> to offset plus width in the coming format bump, so AOT needs no second ABI.
6. §2.1: share the common SV by an included `.svh`, or by a separate package
   that each variant imports? Where does the common part live: be-bc
   `share/sv` or rt-core?
MSB: Either is fine. common 'include' is perfectly fine -- perhaps preferrable, since
the shared package isn't something the user should think about independently
> Reply (2026-11-25): include it is (§2.1). Home: be-bc `share/sv` (owner, 2026-11-25).
7. §2.1: is a compliance suite for rt-bc implementations (corpus sim lane,
   oracle differential and host-ABI conformance) a deliverable of its own?
MSB: Likely yes. We should think about how to use the compliance suite to assess
any PSS implementation -- not just this one
> Reply (2026-11-25): §2.1 point 3: two suites, PSS conformance (the corpus, already
> implementation-neutral) and rt-bc conformance (images, new); step 8.
8. ~~Per-call status~~ (settled 2026-11-25): failures go to listeners
   (`on_error`/`on_fatal`), and each event names its call. By default a
   fatal ends the simulation (owner, 2026-11-25; §3.0.6 note 3).
9. ~~Run-time root~~ (settled 2026-11-25: option A; candidate naming as in
   §3.0.7, accepted).
10. ~~Which actions by name~~ (settled 2026-11-25): exported only, with
    wildcard exports on the pssc command line; lookup rules as in §3.0.7,
    accepted.
11. ~~Second traversal~~ (settled 2026-11-25): it queues (§4.1).
12. ~~Homes~~ (settled 2026-11-25): the common `.svh` in be-bc `share/sv`;
    `pssvm_pkg` in pssc.
