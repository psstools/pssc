# Runtime options (plusargs): one scheme — proposal and plan

Status: **ruled 2026-11-28 (§6); implementing (§7)**.
Prompt (owner): "We need to make runtime options (plusargs) more consistent;
`+pss_run` is very global and inspecific."

## 1. What exists today

| Plusarg | Read by | Meaning |
|---|---|---|
| `+pss_seed=N`, `+pss_seed_mode=keyed\|stream` | be-bc `zsp_rt_bc_common.svh` (`zsp_rt_bc_plusarg_opts`) | the VM's seed; how child seeds fork |
| `+pssvm_dbgsig`, `+pssvm_dbg_start` | **be-bc** `zsp_rt_bc_common.svh` | debugger signal; hold at start |
| `+pssunit=LIST` | pssc `pssvm_pkg.sv` (runner) | which pssunit tests run |
| `+pssvm_serve[=NAME]` | pssc `pssvm_pkg.sv` | server mode |
| `+pssvm_dbg_on_fail` | pssc `pssvm_pkg.sv` | hold for the debugger on a failure |
| `+pssvm_trace=DIR` | pssc `pssvm_pkg.sv`, `tb/pssvm_tb.sv`, example | write traces |
| `+img=FILE` | pssc `tb/pssvm_tb.sv` | the image |
| `+pssvm_opts=`, `+pssvm_platform=`, `+pssvm_entry[=]`, `+pssvm_args=` | pssc `tb/pssvm_tb.sv` | the generic bench's load options and entry |
| `+pssvm_mem=`, `+pssvm_reg=`, `+pssvm_irq=`, `+pssvm_lat=`, `+pssvm_str=`, `+pssvm_win=`, `+pssvm_fuzz=`, `+pssvm_out=` | pssc `tb/pssvm_tb_pkg.sv` | the generic bench's memory, registers, interrupts, latency, timing fuzz, output |
| `+pss_impl=vm\|gen` | op-model-sv facade (`targets/sv_vm/facade.py`) | VM or generated code |
| `+zsp_seed=N`, `+zsp_verbosity=N` | op-model-sv top (`targets/sv/lower_top.py`) | generated code's seed, verbosity |
| `+test=`, `+served=` | `testing/gen_sv.py` harness | gen-sv test and its served file |
| `+pss_img=`, `+pss_bus_log` | example `wb_dma_pss_mem_adapter.svh` | the bench's image; bus log |
| `+trace[=]`, `+NO_REF`, `+NO_TEE`, `+NO_CMP`, `+CMP_*`, `+PARXFER_*`, `+PERF*`, `+PAUSE_ARM_MODE=`, `+wb_dma_fuzz=` | example bench | bench knobs |
| `+pss_run=ACTION:OVERRIDES` | nobody (design example, `pssvm-in-practice.md` §3.0.4) | run an action by name |

Defects, beyond the spelling:

- **Two names for one knob.** `+pss_impl=vm|gen` swaps the VM for
  generated code under one testbench, but the VM's seed is `+pss_seed` and
  generated code's is `+zsp_seed`; a swap silently changes the seed.
- **Prefix matching.** `$test$plusargs("pssvm_entry")` is also true for
  `+pssvm_entry=foo`, and any flag is true for every longer plusarg that
  starts with it. `+pssvm_serve` vs `+pssvm_serve=NAME` already relies on
  the order of two checks.
- **Layering.** be-bc's generic runtime reads `pssvm_*` and `pss_*`
  names: the PSS face's vocabulary in the layer that must not name it
  (AGENTS.md; `test_sv_runtime_names_no_pss_face` checks identifiers, not
  plusarg strings).
- **No scope.** `+pss_seed`, `+pssvm_trace` and a future `+pss_run` apply to
  every VM in the simulation. A bench with two images (two devices, or a
  VM beside generated code) cannot give them different seeds, traces or
  run lists, and a run list cannot say which VM, sequence or agent it is
  for.

## 2. Proposal

**R1. One prefix and a dotted path: `+pssvm.<scope>.<key>=<value>`.**
Everything pssc and its runtimes read starts `+pssvm.`. Keys are lower_snake.
Dots, not underscores, separate the levels, so a key never starts another
key (`pssvm.seed` and `pssvm.seed_mode` stay distinct even under a prefix
match), and the scope is visible.

**R2. Every option has a value: `+pssvm.x=1`, never bare `+pssvm.x`.** All reads
are `$value$plusargs("pssvm.x=%s")`, which needs the `=`; that ends prefix
matching. A flag is `=1`/`=0`.

**R3. A load option and its plusarg are one name.** `pssvm::load(img, opts)`
takes `seed=7,trace=out/`; the plusarg for the same option is `+pssvm.seed=7`,
`+pssvm.trace=out/`. One table (§3) lists every option once, with its
plusarg spelling derived from it — the same rule as `pssc test`'s flags.

**R4. Scoped by VM name, global as the fallback.** A VM gets a name at load
(`pssvm::load(img, "name=dma")`; default: the image's root type, e.g.
`wb_dma_c`). It reads `+pssvm.<name>.<key>` first, then `+pssvm.<key>`. So
`+pssvm.seed=7` seeds every VM and `+pssvm.dma.seed=9` overrides it for one.
Scope words the library uses (`tb`) cannot be VM names.

**R5. Run lists belong to a VM and a reader, not the simulation.**
`+pss_run` becomes `+pssvm.<vm>.run=ACTION:OVERRIDES[;ACTION:OVERRIDES...]`,
read by a library call (`vm.runs()` returning the parsed list) that a
sequence or test calls — so the bench decides where runs happen, and two
VMs or two sequences have two lists. Several runs go in one value, separated
by `;` (quote it in the shell): SV's `$value$plusargs` returns only the
first of a repeated plusarg.

**R6. Plusargs are read in the PSS face only.** be-bc's generic runtime
(`zsp_rt_bc_pkg`) reads no plusargs: `pssvm_pkg` reads them and passes them
on as load options. That fixes the layering and gives a non-pssc host of
`zsp_rt_bc_pkg` a runtime with no hidden global inputs. (Q2 has the
alternative.)

**R7. Benches own their own scope.** pssc's generic bench reads
`+pssvm.tb.*` (`+pssvm.tb.mem=`, `+pssvm.tb.irq=`...). An application bench uses
its own prefix, not `+pssvm.` (`+wb_dma.cmp=0`, `+wb_dma.par_xfer=infer`);
the WB DMA example is moved over as the worked example. UVM's own
(`+UVM_TESTNAME`) stay as they are.

## 3. The table (after R1–R7)

| Old | New | Scope |
|---|---|---|
| `+pss_seed`, `+zsp_seed` | `+pssvm.seed` | per VM, and generated code |
| `+pss_seed_mode` | `+pssvm.seed_mode` | per VM |
| `+zsp_verbosity` | `+pssvm.verbosity` | per VM, and generated code |
| `+pss_impl` | `+pssvm.impl=vm\|gen` | per root |
| `+pssvm_trace`, `+trace` (generic) | `+pssvm.trace=DIR` | per VM |
| `+pssvm_dbgsig` | `+pssvm.dbg_signal=1` | per VM |
| `+pssvm_dbg_start` | `+pssvm.dbg_start=1` | per VM |
| `+pssvm_dbg_on_fail` | `+pssvm.dbg_on_fail=1` | per VM |
| `+pssvm_serve[=NAME]` | `+pssvm.serve=NAME` (`=1`: the default name) | per VM |
| `+pssunit=LIST` | `+pssunit.tests=LIST` | the pssunit runner |
| `+pss_run` (design) | `+pssvm.<vm>.run=A:ov;A:ov` | per VM, read by `vm.runs()` |
| `+img`, `+pss_img` | `+pssvm.img=FILE` | the bench's VM |
| `+pssvm_opts/platform/entry/args` | `+pssvm.tb.opts/platform/entry/args` | generic bench |
| `+pssvm_mem/reg/irq/lat/str/win/fuzz/out` | `+pssvm.tb.<same>` | generic bench |
| `+test`, `+served` (gen-sv harness) | `+pssvm.tb.test`, `+pssvm.tb.served` | test harness |
| example `+NO_CMP`, `+PARXFER_*`, `+PERF*`, ... | `+wb_dma.<key>` | the example |

## 4. Plan (after the rulings)

One ABI version: rename in place, no aliases for the old spellings (owner
rule). A stale plusarg is the failure to guard against, so:

1. `pssvm_pkg`: one reader, `pssvm_opt(vm, key, out)` (instance, then
   global), and the option table (R3); a warning for any `+pssvm.` plusarg
   the table does not know — that is what catches a stale spelling. (SV
   cannot list plusargs; the warning needs a DPI/VPI `vpi_get_vlog_info`
   scan, in the pyvm and C variants alike.)
2. be-bc: `zsp_rt_bc_plusarg_opts`, `dbgsig`, `dbg_start` removed (R6);
   their values arrive as load options.
3. Generated code: op-model-sv top and facade (`+pssvm.seed`,
   `+pssvm.verbosity`, `+pssvm.impl`).
4. Generic bench, runner, gen-sv harness, `vm.runs()`.
5. WB DMA example (`+wb_dma.*`), its flow.yaml cells and README.
6. Docs: one "Runtime options" page generated from the table, as
   `cli-reference.rst` is from `pssc help`, and a doc test that every
   plusarg read in the tree is in it (grep for `$value$plusargs`/
   `$test$plusargs`), and that none uses `$test$plusargs` (R2).
7. Tests: the sim tests that pass plusargs today (`test_sim_tb.py`,
   `test_pssvm_pkg.py`, `test_sv_vm_target.py`, the compliance sim
   adapter) move to the new names; new: instance beats global, two VMs
   with two seeds, an unknown `+pssvm.` plusarg warns.

## 5. Questions for the owner

- **Q1. Spelling:** `+pss.seed` (dotted, as proposed) or `+pss_seed`
  (underscores, today's mostly)? Dots make scopes readable and end prefix
  clashes; underscores match what users already type.
- **Q2. Who reads plusargs:** only the PSS face (R6), or also be-bc's
  generic runtime under its own prefix (`+zsp_rt_bc.seed`), for hosts of
  `zsp_rt_bc_pkg` with no `pssvm_pkg`?
- **Q3. VM names:** default to the image's root type (`wb_dma_c`), or
  require a name when a bench loads more than one image?
- **Q4. Run lists:** `;`-separated in one plusarg (works on every
  simulator), or repeated `+pss.<vm>.run=` read through a DPI argv scan
  (nicer to type, one more native piece)?

## 6. Rulings (owner, 2026-11-28)

- **Q1 — dotted.** `+<prefix>.<scope>.<key>=<value>`.
- **Prefix: `pssvm`, not `pss`** ("PSS is a standards name"). Every
  `+pss.` in §2–§3 reads `+pssvm.`.
- **Q2 — the PSS face only** reads plusargs (R6); be-bc's generic runtime
  reads none.
- **Q3 — every engine has a name**: by default the type name of its root
  component; a bench may give another, often an instance path
  (`top.env.dma`). The global form `+pssvm.<key>` still works when only
  one engine is present. There is a built-in plusarg for the image to load.
- **Q4 — one plusarg, `;`-separated** run lists.

Consequences, decided here:

- **A key is one segment** (`dbg_start`, not `dbg.start`): an engine name
  may hold dots, so `+pssvm.<name>.<key>` is read as an exact string by the
  engine that knows its name, and a key never has a dot.
- **Several engines:** an engine reads `+pssvm.<name>.<key>`, then
  `+pssvm.<key>` only while it is the only engine loaded; with two or more,
  a global `+pssvm.<key>` that one of them would have read is an error
  naming the engines and the scoped spelling.
- **The image:** `pssvm::load()` with no image reads `+pssvm.img=FILE`
  (one engine), and `pssvm::load_as(name)` reads `+pssvm.<name>.img=FILE`
  then the global one under the same one-engine rule. An image named in
  code is not overridden by a plusarg.
- **Reserved scopes:** `tb` (the generic bench, `+pssvm.tb.<key>`). pssunit's
  runner uses its own prefix, `+pssunit.<key>` (`+pssunit.tests=`), since
  pssunit is its own name, as an application bench uses its own (R7).

Implementation decisions (2026-11-28, within the rulings):

- **Load options are plusargs, one table.** The keys `pssvm_pkg` reads for
  an engine are its load options plus the face's own: `img`, `root`,
  `platform`, `seed`, `seed_mode`, `trace`, `verbosity`, `dbg_signal`,
  `dbg_start`, `dbg_on_fail`, `serve`, `impl`, `run`. A load option given as
  a plusarg wins over the bench's code (a re-seeded run needs no rebuild);
  `img` is the exception (a plusarg only supplies a missing image).
- **The default name needs the image's root before the load**, because
  `seed` is a load option and neither runtime re-seeds. The generic runtime
  gains `zsp_rt_bc::image_root(path)` (pyvm: read from the image; the C
  variant returns "" and a C engine then needs `name=` -- it lags, owner
  direction 2026-11-25). `root=` in the options names the root without a
  peek.
- **An engine the runtime cannot name** (the C variant, no `name=`, no
  `root=`) loads unnamed while it is the only engine, so the generic bench
  runs on it with the global options; a second engine, or a scoped option,
  needs a name. (Found when the generic bench ran on the C engine.)
- **One engine or several:** an engine records which global
  `+pssvm.<key>` it consumed. Loading a second engine while a global
  `+pssvm.<key>` that applies to engines is present is a load error that
  names both engines and the scoped spelling.
- **Benches that need the raw runtime** (the generic bench, test benches)
  get it through the face: `pssvm::load(...).runtime()`, so they read the
  same plusargs; nothing calls `zsp_rt_bc::load` with plusargs in mind.
- `+pssvm.tb.<key>` is the generic bench's (reserved scope `tb`); the bench
  has one engine and reads its engine options through the face.

## 7. Status

| # | Step | Status |
|---|---|---|
| 1 | `pssvm_pkg`: option table, scoped reader, engine names, `load()`/`load_as()` from `+pssvm.img`, `runs()`; refuse global-with-several | done: `pssvm_plusargs` (reader, names, refusal), `pssvm::load`/`load_as`, `pssvm_if::name/option/runs`, runner on `+pssvm.serve/dbg_on_fail/trace`, `+pssunit.tests` |
| 2 | be-bc: no plusargs in `zsp_rt_bc_pkg`; seed, seed_mode, dbg_signal, dbg_start as load options | done: `zsp_rt_bc_sv_opts`/`zsp_rt_bc_take_opt`, static `image_root` (pyvm peek cached for the load; C ""), layering tests in be-bc and pssc |
| 3 | generated code: op-model-sv top, sv_vm facade | done: `sv` top `+pssvm.seed`/`+pssvm.verbosity` (one model: global only); facade `+pssvm.<root>.impl`, else `+pssvm.impl` |
| 4 | generic bench, runner, gen-sv harness | done: `pssvm_tb` loads through `pssvm::load` (`+pssvm.tb.{opts,entry,args,mem,reg,irq,lat,str,win,fuzz,out}`; `+pssvm.tb.entry=.` is the image's own entry), gen-sv `+pssvm.tb.test/served`, every Python producer and test bench |
| 5 | WB DMA example (`+wb_dma.*`) | done: `wb_dma_flag()`, `+wb_dma.{cmp,cmp_by_channel,cmp_order,ref,tee,perf,perf_words,perf_secs,perf_label,par_xfer,pause_arm_mode,fuzz,bus_log}`; `+trace` (waves) stays: dv-flow hdlsim passes it |
| 6 | doc page from the table; doc test over every plusarg read | done: `docs/runtime-options.rst` (index), `tests/unit/test_doc_runtime_options.py`; user docs, be-bc spec, AGENTS.md, pssvm-in-practice §3.0.4 updated |
| 7 | tests moved; new scoped/multi-engine tests | done: `tests/unit/test_pssvm_plusargs.py` (6, Verilator + pyvm), `test_doc_runtime_options.py` (5), layering checks; see the log |

Log:
- 2026-11-28: steps 1-7 done, uncommitted. pssc tests/unit 5110 passed
  (the one failure, the archived-note allow-list for this plan, fixed and
  re-run green); be-bc 646; rt-eng 375; compliance bc-sim 1107 passed +
  175 xfailed; WB DMA `uvm.tests-vm` 41/41. dfm does not notice changed
  pssc share files or pssvm_gen plusargs: the rundir tasks
  `fw-wb-dma.pss.op-model-sv*` and `fw-wb-dma.pss.op-model-vm-img*` had to
  be deleted to rebuild (a pre-existing flow caching gap, not fixed here).
