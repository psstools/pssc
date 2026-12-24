# pssc release notes

## Unreleased

### Changed

- **An image refuses target code that writes a component field** (LRM
  9.1.4.1, 9.1.6, 20.7.3 b), as the operation-model targets do: an action's
  `exec body`, `run_start`/`run_end`, a `target` or exported function, or a
  function one of them calls. `pssc build`, `run` and `test` give the place
  of each write. Each scenario has its own copy of the tree, so such a write
  was lost when the scenario ended. Keep run-time state in a local, a
  parameter or a channel (`try_get`, then `try_put`). Components derived from
  `pssunit_pkg`'s (`fixture_c`, `mock_c`, `rt_c`) are test code and may write
  their own fields.
- **`pssc sv-api`: an exported function takes the context first.** It is
  `task f(input chandle ctxt, output T status, input ...)` (LRM 20.4.2).
  Pass the value `executor().get_context()` gave the bench to call into that
  scenario, or `null` for the scenario being served or the only one live;
  `null` from elsewhere is refused while several are live. Exported actions
  take no context. Benches must add the argument.
- **An import or bus access can ask who called it.** `pssvm::get_context()` is
  the context to pass to an exported function, and `pssvm::stim_id()` the
  action run; both hold until the task returns, where `stim_id()` had to be
  copied before time passed. In a process the task forks they are `null` and
  `""`. `pssvm::is_live(ctxt)` says whether a kept context can still be used.
  `pssvm::set_stim_id` is gone: generate `pssc sv-api` packages again.
- **`pssc sv-api`: a PSS `chandle` is an SV `chandle`**, where it was
  `addr_handle_t`. A parameter declared `addr_handle_t` stays one. Rebuild
  the image, then generate the package again.
- **An `import target` function with a result may take simulation time.**
  `pssc sv-api` writes it as `task f(output T status, input ...)`, where it
  wrote a function; pssvm runs it on its own thread and completes the call
  with the value. A bench that implements one (`mem_peek` included) must
  change it from a function to a task. It is no longer called synchronously
  through a linked handler, so it cannot run during construction; use
  an import that is not `target` for a value needed there. An image built by
  an older pssc keeps the function until it is rebuilt.
- **`<root>_rt::create` calls the bench's solve imports while it builds the
  component tree.** A model may call an import that is not `target` in
  `init_down` or `init_up`; the C engine under SV used to refuse it, as no
  handler was linked. The imports object passed to `create` answers. Generate
  the package again with `pssc sv-api` to use it. Not on the Python engine.
- **An import may return a `string` on the C engine and in `pssc sv-api`.**
  The engine used to refuse the image. The text can be stored, compared with
  `==` and `!=`, printed and passed to an import. Other string methods
  (`size()`, `upper()`, ...) are still refused when the image is loaded.

- **PSS `print()`, `message()` and `fatal()` reach the bench's imports
  object under `pssc sv-api`.** `<root>_imp_if` now extends `pss_out_if` too:
  `pss_print(text)`, `pss_message(level, text)` and `pss_fatal(status, text)`.
  `<root>_imp_base` has defaults, so a class that extends it needs no change; a
  class that implements `<root>_imp_if` itself must add the three. Generate the
  package again to use it.
  - The default text has no `PSSVM-MSG:` prefix any more.
  - **`fatal()` ends the simulation by default** (`$finish`). Override
    `pss_fatal` to go on; the action has failed either way.
  - A listener still hears a `fatal()`, with `pssvm_event::reported` set;
    `pssvm_uvm_listener` then reports nothing. `error()` is unchanged.
  - `pssvm_report_catcher` leaves out a `uvm_fatal` with id `PSS`, for a bench
    that reports `fatal()` that way.
  - A user's import with one of these three names becomes a method with `_`
    after it (`pss_print_`).
  - What `init_down` and `init_up` print appears once, during `create()`.

### Fixed

- **A load that fails while it builds the component tree says why.** What
  `init_down` and `init_up` printed, and the text of the `fatal()` (with its
  status) or `error()` that stopped them, were lost; they are now printed
  before the `PSSVM-ERROR: load` line. Needs the matching `zuspec-be-bc` and
  `zuspec-rt-eng`.
- **`add_listener` of a listener the VM already has does nothing.** It used
  to report each failure once more.
- **A user's import named as one of `pssunit_pkg`'s (`check`, `require`,
  `fail`, ...) reaches the bench on the Python engine.** The engine answered
  its requests as the library's, with no error.
- **A call of a user's import `check`, `require` or `fail` is no longer
  compiled as `pssunit_pkg`'s.** One such as `check(x)` became the library's
  `check_capture`, on every engine. The package the call resolves to now
  decides, so a model may use both.

## 0.8.0

Language extensions for models written for other tools, and `replicate`
complete on bc. The `--py-layout module` escape hatch is still there; it
goes in 0.9.

Needs pssparser 3.9.0, zuspec-ir-core 0.6.0, zuspec-be-bc 0.4.0 and
zuspec-be-sv 0.3.1.

### Added

- **`--allow NAME`** accepts a pssparser language extension in every source
  (repeatable): non-standard PSS that pssparser otherwise rejects, such as
  `semicolon-optional`, `do-while` or `override-fewer-params`. Each use is
  reported as a warning or note. See [the CLI reference](cli.md).
- **`[tool.pssc.language] allow = [...]`** in `pyproject.toml` enables
  extensions for a whole project; `--allow` adds to the list.
- **Executor overrides without `mem_access_desc_s`.** Under
  `override-fewer-params`, an executor may override `read32(hndl)` (the
  pre-3.x signature). A call written with a descriptor, `read32(h, d)`,
  reaches it with the descriptor dropped, on op-model-py and on bc alike.
  op-model-c, op-model-cpp and op-model-sv refuse such an override, located.
- **`replicate` (LRM 11.5.1) on bc**: illegal uses refused with their
  location; copies referenced by index, `size()` and `foreach`; rand counts
  with label arrays and lookahead; a bounded rand count runs its copies
  concurrently under `parallel`/`schedule`/`select` and the counting joins,
  limited by the resources they lock. sv-pure forks each copy as its own
  process; sv-native runs a constant count under `parallel` as N branches.

## 0.7.0

The `pssc build` output flag. Nothing else changes; the
`--py-layout module` escape hatch is still there and goes in 0.8.

### CLI changes

- **`pssc build` writes its image with `-o OUT` (`--output`).** `--image`
  named the output here but an input image in `pssc test`, `pssc trace` and
  `pssc cov`. `pssc build --image OUT` still works, with a deprecation
  warning, and will be removed in a later release. The dv-flow `pssc.Image`
  task passes `-o`.

## 0.6.0

op-model-py now writes a Python **package** with register objects, instead
of one module with a flat accessor method per register. The runtime is
vendored inside the package, so the output still needs nothing installed.
The 0.5.0 single-module output stays available for one release behind
`--py-layout module --py-reg-api methods`. Other targets are unchanged.

### Output changes

- **op-model-py writes a package.** For a root `pss_top`, `-o out` gives:

  ```text
  out/pss_top/
      __init__.py      re-exports the root class (and the other public names)
      pss_top.py       one module per component, importing only what it uses
      api.py           the import Protocol (`<Root>ImportApi`)
      types.py         register value classes, structs, enums
      regs/            the register group classes, one module per PSS package
      _rt/             the runtime: MemoryBus, register objects, errors, fmt
      py.typed
  ```

  The package name is the root component's name with a trailing `_c`
  stripped, or `--py-module NAME`. A name that would shadow the standard
  library or a keyword is changed, and two components that would map to one
  module are refused before anything is written. Files an earlier run left
  inside the package folder are removed.

- **Registers are objects.** A component holds one object per register
  group; a body reaches a register through it:

  | 0.5.0 | 0.6.0 |
  |---|---|
  | `dut.g_R_read()` | `dut.g.R.read()` |
  | `dut.g_R_write(v)` | `dut.g.R.write(v)` |
  | `dut.g_R_addr(i)` | `dut.g.R[i].addr` |
  | `dut.g_sub_R_read(i)` | `dut.g.sub.R[i].read()` |
  | `from pssc_rt import MemoryBus` | `from pss_top._rt import MemoryBus` |
  | `import wb_dma` (a module) | `import wb_dma` (a package; `from wb_dma import WbDma`) |

  A register array has `len()` and can be iterated; an index out of range
  raises `IndexError` (the 0.5.0 accessors did not check). A read-only
  register has no `write` and a write-only one no `read`: calling it raises
  `AttributeError` naming the register's access. In the async form every
  `read`/`write` is awaited; `addr` is a plain property. A `set_handle` in
  PSS moves the group object's base. Implicit binding is unchanged and
  decided per component type: a component's only group, when its constructor
  binds none, takes the constructor's address parameter.

- **The import Protocol** lists exactly the primitives the code calls,
  recorded while it is generated rather than read back off the text. Its
  docstring names `<pkg>._rt.MemoryBus` and `<pkg>._rt.check_import_api`.

- **The escape hatch.** `--py-layout module` (implies `--py-reg-api
  methods`) writes the 0.5.0 module beside `pssc_rt.py`, byte for byte.
  It will be removed in 0.9 (the 0.6.0 notes said 0.7, the 0.7.0 notes 0.8). `--py-layout package --py-reg-api methods` and
  `--py-layout module --py-reg-api objects` are refused.

- **`--no-core-copy` is refused under the package layout**: the runtime
  (`_rt`) is part of the package. Use `--py-layout module` to share one
  `pssc_rt.py` between models.

- **Manifest:** `files[].name` is a path relative to the output folder
  (`pss_top/regs/dma.py`), not a bare file name.

Bus traffic is identical between the two forms for every model in the
test suite, sync and async, with and without executors. The package form
costs about 90 ns more per scalar register access and 200 ns more per
indexed access than the flat methods; the generated root module drops from
3,751 lines to 36 and imports faster (see
[the benchmark](https://github.com/psstools/pssc/blob/main/docs/design/py-package-reg-objects-bench.md)).

### Additions

- `_rt` register objects: `Reg`, `RegArray`, `Group`, `GroupArray`,
  `RegGroup` (and their async forms in `_rt.aio`). A bound register is kept
  per group instance, so `g.R` is the same object each time.
- Register arrays support `len()` and iteration.
- A derived target can add a module to the generated package and re-export
  names from it (`PyOpModelBackend.insert_module`, `package_modules`,
  `init_exports`); see `docs/custom-generator-styles.md`.
- `pssc.testing.load_py_model(out_dir)` imports what op-model-py wrote,
  package or module, as a fresh copy.
- The compliance adapter for op-model-py takes `layout=` and the suite runs
  in both layouts.

pssc 0.6.0 needs the same toolchain as 0.5.0 (pssparser 3.7.2,
zuspec-ir-core 0.5.0, zuspec-be-bc 0.3.0, zuspec-be-sv 0.3.0, zuspec-rt-core
0.3.0, zuspec-rt-eng 0.3.0, zuspec-solver 0.2.1, dv-solve 0.7.0).

## 0.5.0

pssc 0.5.0 needs pssparser 3.7.2, zuspec-ir-core 0.5.0, zuspec-be-sv 0.3.0,
zuspec-be-bc 0.3.0, zuspec-rt-core 0.3.0, zuspec-rt-eng 0.3.0,
zuspec-solver 0.2.1 and dv-solve 0.7.0; zuspec-be-py 0.3.0 and zuspec-be-sw
0.2.2 are unchanged. This release brings the C engine (zuspec-rt-eng) to
parity with the Python VM (pyvm), runs the UVM register bench on it over
DPI-C, and adds cut points, scenario shapes and a chain planner for
inference, with a report of why an inference fails. The op-model and
generated-C targets are unchanged.

### Output changes

- **Repeated traversals get distinct seeds.** On one engine, the first
  traversal keeps the root seed and the n-th after it uses
  `fork_seed(root, n)`, on pyvm (the SV shim) and on `pssvm.load`'s Python
  and C engines. Before, every traversal reused the root seed.
  `+pssvm.traverse_seed=root` keeps the old behaviour
  (docs/runtime-options.rst).
- **`pssvm_plusargs::global` is now `global_opt`** (`global` is an SV
  keyword). SV code that reads the field must be renamed.
- **Model images (.zbc) carry scenario shapes and constraint text as
  written.** Release image hashes move; an image built by 0.4.1 should be
  rebuilt.

### Additions

- **The C engine runs what pyvm runs.** Buffer and state inference
  (inferred producers and writers), select and parallel lookahead past
  branches whose constraints cannot hold, `ctx.raise_irq` returning the
  handler call, claim lifetimes and escaped memory handles. Unsat
  activations and inference errors are explained in pyvm's words, and
  `message()`/`print()` text matches pyvm's.
- **The UVM bench on the C engine.** `pssc sv-pssvm-path --rt-bc c` selects
  the C-engine `zsp_rt_bc_pkg`; a UVM bench runs the same plusargs either
  way. `+pssvm.trace` writes per-run traces on the C engine that feed
  `cov from-trace`.
- **`pssc cuts`.** Reports the pieces each export is solved in, their size
  and scaling class, and per cause the actions tied, the LRM clause and
  where the constraint is written; `--strict` exits 1 when a piece grows
  with a count.
- **Faster, explained inference.** Per-signature solve caching, commit
  slicing, flow ties and a witness fast path, and scenario shapes for
  buffer and stream inference (from memory and from an image). An
  inference failure says why: unsat cores, chains and reachability.
- **Examples.** `examples/inference`: fifteen inference models with a
  README and `run_all.sh`.

## 0.4.1

0.4.1 is 0.4.0, published: the v0.4.0 tag failed CI's version check
(the version line was written in a form the check does not read) before
anything was published. The notes below are its changes.

pssc 0.4.1 needs pssparser 3.7, zuspec-ir-core 0.4.0, zuspec-be-bc 0.2.0,
zuspec-be-sw 0.2.2, dv-solve 0.6.2 and zuspec-be-py 0.3.0; zuspec-be-sv
stays at 0.2.0. This release adds a test and debug environment that runs PSS
on the bytecode (bc) backend (`pssc test` and the commands around it), and a
way to run a compiled model image inside a SystemVerilog simulation or from
Python. The op-model targets gain floats, line directives and action
functions, and the generated-C scenario targets now run exec bodies through
op-model-c. Default op-model output is unchanged except where noted below.

### Output changes

- **`%d` prints an unsigned value as non-negative.** An unsigned value is
  converted to a signed type wide enough to hold it, as SystemVerilog's `%d`
  does: a `bit[3]` holding 7 prints `7`, and a `bit[32]` holding
  `0xFFFFFFFF` prints `4294967295`. Before, it was read as signed at its own
  width and printed negative. This changes op-model-py, op-model-sv (no more
  `$signed`) and the C/C++ seam (`PSSC_FMT_UNSIGNED` in `pssc_env.h` /
  `pssc_env.hpp`; a vendored copy of the header must be updated).
- **c-embedded is freestanding, pre-solved and has no `main`.** The platform
  calls `pssc_run(seed)` and supplies `pssc_message`, `pssc_fatal` and the
  bus. The runtime allocates from a static arena (`PSSC_HEAP_SIZE`) and the
  op-model-c code it includes uses `--lifecycle static`. Values are now
  pre-solved by default; `--runtime-solve` links dv-solve as before.
- **c-host, c-host-presolved, c-embedded and sv-dpi run exec bodies through
  op-model-c.** Each traversed action's exec body becomes a function of its
  context component (`<pfx>_<A>__body`, taking a `<A>__f_s` struct of the
  action's fields), written by op-model-c into the same output directory, and
  a new `pssc_bodies.c` calls it. Bodies can now call component functions and
  access registers (the `--mem-access functions` seam; `pssc_bodies.c` gives
  weak `pssc_mem_read<N>`/`pssc_mem_write<N>` over a sparse memory, which a
  device model replaces by name). An atomic root action's body runs too. A
  context component with more than one instance is refused.
- **Refusals name the file.** A refusal from the IR translator now starts
  `file:line:col: `, as other located diagnostics do, instead of `line N: `.

### Additions

- **Floats on the op-model targets.** `float32` and `float64` are C/C++
  `float`/`double`, Python floats (a `float32` rounded on store) and SV
  `shortreal`/`real`, with PSS truncation toward zero on conversion to an
  integer (`pssc_rtol`, `pssc_f32` in `pssc_reg_pkg`). The float math
  library and `%f %e %E %g %G` formats are supported. Before, a float was
  refused.
- **`--line-directives`.** The op-model targets precede each generated
  statement with a line directive naming its PSS source line: `#line` in C
  and C++, `` `line `` in SV, a `# file:line` comment in Python. A debugger,
  gcov or a simulator then reports PSS lines. Off by default.
- **`--export-action` takes patterns.** Besides a qualified name or a unique
  `::`-aligned suffix, it accepts a glob over qualified names: `*` within one
  `::` segment, `**` across (`dma_c::*`, `dma_pkg::**`). Abstract matches are
  skipped and reported; a pattern that matches nothing, or only abstract
  actions, is an error that names it.
- **Action functions (a pssc extension).** A function declared in an action
  can be called from its exec body and overridden by a derived action, with
  `super.f()` reaching the base's. bc inlines them; op-model-py and
  op-model-sv render each as a private helper of the exported entry
  (`_pss_af_<entry>_<function>`). pssparser warns on each (`LINT412`): other
  tools reject them. See `docs/action-functions.rst`.
- **op-model-c runs `exec init_down` / `init_up`.** `<pfx>_init` calls the
  component's init blocks after the constructor: its `init_down` blocks,
  each sub-component's, then its `init_up` blocks (LRM 20.1.2), with
  `super;` reaching the base's. They were refused before. A transparent
  region's `add_region(r)` renders as `(r).addr`. C++ still refuses init
  blocks.
- **Target-template exec bodies in the C scenario targets.** `exec body C =
  """..."""` is emitted verbatim into the lifted body function, each `{{e}}`
  rendered as C. A template in another language is refused at its line; bc
  skips a C template with a note at its line.
- **Interrupts in generated C.** `pssc_bodies.c` provides
  `pssc_raise_irq(line)` for the platform's ISR or device model, and a weak
  `pssc_platform_poll()`. A blocked `get()` polls the platform and serves
  each pending line through the root component's `notify_irq`, with or
  without an `irq` parameter.
- **Inline `with` constraints in the C scenario targets.** A traversal's
  inline constraints are added to the sub-action's solve, pre-solved and
  runtime-solved. They were dropped before, so the values were looser than
  the model.
- **Covergroups on `sv-native`.** Each covergroup of an action or struct is
  an embedded SV `covergroup` with its coverpoints, `iff` guards, bins
  (arrays, ranges, `default`, `with`, ignore and illegal bins), crosses and
  options. An action's covergroups are sampled in `post_solve()`, a struct's
  in `post_randomize()`.
- **The manifest describes pools and register arrays.** `--emit-manifest`
  adds `pools`, `bindings` and `icl` (the pool-binding and inference
  candidate tables, LRM 12.3 and Annex E) and, per register accessor,
  `counts` and `array_at`, so a reader can enumerate every array instance.
  Adding fields is not a version bump.
- **Activities and inheritance.** A derived compound action with no activity
  runs its base's, and `super;` in an activity runs the base's inline
  (LRM 17.1). `do Base::act` on a component whose type overrides `act` now
  runs the override (LRM 9.2.2), and `override { type ...; instance ...; }`
  blocks are applied in the front end, so every consumer sees plain types.
- **`pss_top` names the root.** Where nothing called `pss_top` is declared, a
  path that starts with it is the root component instance (bc). The op-model
  targets refuse it in the gate.

### Testing and debugging on bc

- **`pssc test` runs pssunit tests.** It discovers tests from files,
  directories, globs or `@filelist` (default `.`), runs them on the bc
  backend and writes a CTRF report (`--ctrf`, `--junit`, `--json` NDJSON
  events). The bundled `pssunit_pkg` library gives tests, fixtures, checks,
  set-up and tear-down, skip and xfail, expected access sequences and
  property tests (`docs/writing-tests.rst`; `--pssunit-lib` replaces it).
  Exit codes: 0 pass, 1 a test failed, 2 the model did not compile, 3
  internal error, 5 nothing selected.
- **Test selection and scheduling.** `-k`, `--fixture`, `--group`,
  `--collect-only`, `--lf`, `--changed [--base REV]` (only tests whose
  reachable code changed), `--watch`, `--seed`/`--seeds N`, `-j N` and `-x`.
  `--targets` names the op-model targets whose gate the code under test must
  pass first (default op-model-c). `--image FILE` runs a built image instead
  of sources.
- **Engines and platforms.** `--engine py|c|gen-py|gen-sv` runs on the
  Python VM, the C engine, or as op-model-py / op-model-sv generated code
  (under Verilator) checked bus access by bus access against the Python VM.
  `--platform fake|py:MOD[:CLASS]|sim:S|replay:TRACE` picks a register fake,
  Python platform doubles (`docs/platform-doubles.rst`), a simulation or a
  recorded run. `--reg-semantics FILE` reads field kinds from IP-XACT,
  SystemRDL (the `rdl` extra) or JSON.
- **Coverage.** `pssc test --cov PATH` writes statement, branch-arm,
  register, field-bin and covergroup coverage as a UCIS database (`.cdb`) or
  JSON; `--cov-scope` limits it. `pssc cov` reports it (`report`, `gaps`,
  `diff`, `lcov`, `cobertura`, `merge`) and `pssc cov from-trace` builds it
  from recorded simulation or C-engine runs.
- **Traces, mutation and plans.** `--trace off|fail|all` records runs, which
  `pssc trace show|why|slice|diff` reads. `--mutate` runs mutants of the
  model (flipped operator, constant off by one, moved register offset,
  swapped field) and lists those no test kills. `--plan-out`, `--reduce` and
  `--drop` write, shrink and replay a test's realised plan.
- **`pssc run`.** Runs one root action once with a seed
  (`--root COMP::ACTION`), prints a `PASS`/`FAIL` verdict line, and with
  `--cov PATH` writes its coverage in `pssc test --cov`'s formats.
- **Debugging.** `pssc dbg` debugs one test from the command line
  (breakpoints, register watches, step, step back and reverse-continue on the
  Python engine, `eval`, register and bus views) and `pssc dap` serves the
  Debug Adapter Protocol to an editor. `pssc dbg reload` and `pssc sim
  reload` hot-reload rebuilt sources (`docs/debugging.rst`,
  `docs/hot-reload.rst`).
- **Model queries.** `pssc model api|regs|explain|tests` answers from the
  op-model manifest: the API, every register instance and its address, the
  register at an address or path and the operations that touch it, and the
  test catalog (`--json`, schema `pssc.model/1`).
- **A workspace daemon.** `pssc test`, `pssc model` and `pssc dbg` are
  served by a per-workspace daemon that keeps the compiler loaded and caches
  the translated model, so a warm command starts in tens of milliseconds.
  `pssc daemon status|stop`; `PSSC_NO_DAEMON=1` runs in-process.
- **`pssc help --json`** describes every command, argument and
  machine-readable output (schema `pssc.help/1`); `pssc help --rst` writes
  `docs/cli-reference.rst`.
- **pytest and dv-flow.** An installed pssc registers a pytest plugin that
  is inert until `pssunit_paths` is set; it then collects PSS tests as pytest
  items and provides a `pss` fixture. dv-flow gains `pssc.Image` and
  `pssc.Test` tasks.

### Running an image in simulation and from Python

- **`pssc build --image` and `pssc image ls`.** `build` writes a model image
  (`.zbc`) with one or more root candidates (`--root`, repeatable or a glob)
  and exported actions (`--export-action PATTERN`); `--api` keeps every
  function of the root. `image ls` prints its catalog: roots with API hash
  and constructor, exported actions with their roots and fixed parameters.
- **The pssvm SystemVerilog runtime.** `pssvm_pkg` (`pssvm::load`,
  `pssvm_if`, the test runner `pssvm_runner`, `pssvm_uvm_pkg` and a generic
  bench `tb/`) runs an image in a simulation, on the Python VM through
  pyhdl-if or on the C engine over DPI-C. The generic layer, `zsp_rt_bc_pkg`,
  ships with zuspec-be-bc. `pssc sv-pssvm-path` prints the paths
  (`--file`, `--rt-bc py|c`, `--rt-bc-incdir`, `--py`, `--lib`). `message()`
  lines print from SV as `PSSVM-MSG: <text>`, in time order with the bench.
- **`pssc sv-api IMAGE`** writes a typed SV package from the image alone:
  per root `T`, `T_imp_if`, `T_imp_base`, `T_exp_if` (exported actions and
  exported global functions) and `T_rt::create`. `create` refuses an image
  only for an import the package does not serve or serves with another
  signature, or a typed entry that is missing or changed, naming each one.
- **`op-model-sv-vm`.** A new target: op-model-sv's API with a facade that
  calls into an engine running the image. `--with-gen` adds the generated
  classes too, and `+pssvm.impl=gen|vm` picks one at run time.
- **`pssc.pssvm` and `pssc py-api`.** `pssc.pssvm.load(image, engine=...)`
  runs an image from Python with a duck-typed platform; exported functions
  and actions are methods found by name. `pssc py-api IMAGE` writes a
  typing-only module (Protocols, IntEnums, `create_<t>`) for a type checker;
  nothing needs it to run (`docs/python-host.rst`).
- **Runtime options are plusargs of one shape**, `+pssvm.[<engine>.]<key>=
  <value>`, always valued: `+pssvm.seed`, `+pssvm.verbosity`,
  `+pssvm.impl`, `+pssvm.trace` (each traverse and typed action run writes a
  trace for `pssc cov from-trace`), `+pssvm.dbg_on_fail`, the bench's
  `+pssvm.tb.*` and `+pssunit.tests`. Every one is listed in
  `docs/runtime-options.rst`.
- **Interrupts reach the handler with their line.** `raise_irq(n)` calls
  `notify_irq(int irq)` with `n` on the Python VM and in SV
  (`vm.call_irq`); a handler with no parameter still works.

### Refusals

- **The C scenario targets refuse what C cannot run, at file:line.** On
  c-host, c-host-presolved, c-embedded and sv-dpi, a `select` of more than
  one branch, a non-constant `repeat`, `match`/`if`/`foreach` and other
  activity nodes, and a constraint that translates to nothing are refused.
  Before, `select` took its first branch and the others lowered to nothing
  or were dropped. `parallel` and `schedule` still run in order.
- **An `exec body` in a compound action is refused** (LRM 9.2.1 a) on every
  target. It used to be dropped silently.
- **`executor()` on a target without executor delegation.** op-model-c,
  op-model-cpp and op-model-sv refuse a call to `executor()` in a model
  with executors, which they rendered as null.
- **Component references** (`ref` to a component) are refused on the
  op-model targets with a location; they run on bc only.
- **`this.x` where a parameter is also named `x`** is refused: the IR cannot
  tell the two apart.

### Fixes

- **A detached comment at the end of a block no longer changes an
  analysis.** With `--keep-detached-comments` (or a target that sets
  `keep_detached_comments`), a comment after a block's last statement is a
  comment-only statement in the IR, and several analyses counted it as code:
  a constructor ending in one was not `Binding.pure_bindings`; an offset
  function holding only one counted as implemented (a note-only
  `get_offset_of_instance` was refused instead of taking the dense layout,
  and a note-only `get_offset_of_path` was refused as unsupported); a
  note-only `exec pre_solve` refused an `--export-action`, and a marker
  action with a note stopped being a marker; op-model-sv left the register
  group of a note-only constructor unbound (a wrong address); op-model-py
  wrote a note-only constructor with no `pass` (a syntax error). Each now
  answers as it does without the comment (`comments.executable`). SV no
  longer hoists the declarations after a merged note, and in the statement
  read form a `repeat ... while` body's note stays its last line. Compiles
  that do not keep detached comments are unaffected: default output is
  unchanged.
- **op-model-py: an empty `exec init_down` / `init_up` imports.** In a
  component that is not a derived class, an empty init block (or one
  holding only a detached comment) rendered `_pss_init` as a comment alone,
  a syntax error. It now gets `pass`.
- **op-model-c: a channel in a sub-component.** A call such as
  `c.done.try_put(1)` or `chs[n].done.get()` on a sub-component's channel
  was an internal error. It now renders `&_self->sub[i].chan[j]`.
- **op-model-sv: string literals are escaped.** A newline, quote or other
  control character from a triple-quoted PSS string no longer ends or breaks
  the SV literal.
- **C scenario targets: constraint functions no longer reach the C output**
  as bare expression statements.
- **bc: `select` and claims.** `select` takes only a branch whose guard and
  inline constraints can hold (LRM 13.4.4), chooses with a seeded draw
  instead of a fixed rotation, and looks ahead inside `parallel` so no
  sibling is left with nothing to run; a given seed may therefore pick
  differently than before. A memory claim carried by a buffer lives until the
  buffer's last consumer ends (LRM 24.8.5), and one in a state output while
  the state is current or previous.

### Packaging

- **The `pssc` console script is `pssc._entry:main`**, a thin entry that
  routes to the workspace daemon; `pssc.cli.main` still runs in-process.
  `import pssc` no longer imports the front end until it is used.
- **New optional extra `rdl`** (`systemrdl-compiler`) for
  `pssc test --reg-semantics FILE.rdl`.

## 0.3.0

pssc now needs pssparser 3.6. 0.2.0 was never tagged or published, so
0.3.0 is the first release after 0.1.0 on PyPI and also carries the 0.2.0
changes below.

### Output changes

- **op-model-c: named constants are macros.** A body's reference to a
  `static const` or package `const` is written by name, as a macro, instead
  of its value. The macros are defined `#ifndef N` / `#define N (v)` in a new
  `constants` header section, so a `-D` or a header included first can change
  the value. pssc decides nothing from that value: each use is cast to its
  declared type. pssc also uses some values at generation time (an array
  size, a width, a register offset, a template argument, another constant's
  initializer). Such a "pinned" constant is checked with
  `PSSC_PINNED_CONSTANT`, so overriding it is a compile error, never a silent
  half-change. Generated C changes wherever a body names a constant.
  `--fold-constants` restores the old output. C++ still folds; so do `bool`
  constants.
- **A package `const` without `static` folds to its own value.** pssparser
  links an unqualified reference to the constant, but pssc folded only a
  `static const` that way. It then found an enum item of the same name by
  name and folded the item's ordinal: wrong code, with no diagnostic. A
  reference the linker resolved is now folded from its declaration, never
  by name. A non-static package constant now also keeps its name, so SV
  writes it as a `localparam`.

### Additions

- **Detached comments in bodies, opt-in.** Turn it on with
  `--keep-detached-comments`, `driver.compile(keep_detached_comments=True)`,
  or `keep_detached_comments = True` on an `OpModelTarget` subclass. Comments
  that a blank line detaches from a statement in a function or exec body are
  kept: above the statement, each separate block as its own comment, and at
  the end of a block as a comment-only statement. File-scope and declaration
  comments are still dropped. Off by default, so the default output is
  unchanged.
- **A target's prelude sees the sources.** `compile()` sets `opts.sources`
  (the compile's source paths, a list of strings) before it calls
  `Target.prelude(opts)`. The driver drops any prelude unit whose text is
  byte-identical to a source file or to an earlier unit. Passing a package
  explicitly that a prelude also supplies therefore no longer gives a
  duplicate declaration. A modified copy is still a clash: units are matched
  by content, never by name.
- **`pssc.preludes` entry points.** An installed plug-in can put PSS source
  in scope on every target with a callable `(target_name, opts) ->
  list[(name, text)]`. A typical use is a package of annotation types, so an
  annotated model compiles on `op-model-c` and `op-model-sv` without passing
  the library by hand. Contributions follow the target's own prelude, in
  entry-point name order, and are deduplicated the same way.
  - A failing contributor is skipped. `pssc targets` reports it, and
    `pssc compile` warns about it.
  - `pssc parse` takes the contributions too.
  - `PSSC_NO_PLUGINS=1` skips the group.
- **New published members (provisional):** `CStylePolicy.constant_name`,
  `COpModelBackend.emit_constants`, and the manifest's `constants` list and
  `settings.fold_constants`.

### Fixes

- **op-model-cpp and op-model-sv: a parent binding a child's register
  group.** `ch0.regs.set_handle(b)` in the root raised an internal error in
  C++, and SV printed a call that Verilator rejects. Both now bind the
  child's group, as C and Python already did.
- **Packaging:** the pssparser floor is 3.6. 3.5 lacks `FunctionAccess`,
  which the op-model API reads.

## 0.2.0 (not published)

pssc 0.2.0 includes the bc backend and needs pssparser 3.5 and
zuspec-ir-core 0.3. The entries below are the changes a user of 0.1.0's
op-model targets will notice first; the design notes under `docs/design/`
record the rest.

### For target plugins

- **Source annotations reach the IR.** A PSS annotation on a component,
  action, struct, enum, field, function or exec block is on the IR node as
  `annotations`, with its values computed by pssparser. A plugin reads it with
  `pssc.annotations.of(node, "pkg::ann_s")`, by the qualified name the front
  end resolved. `--emit-manifest` reports annotations on components,
  functions and enums.
- **Model queries for a different API shape.** `OpModel.bindings` gives the
  constructor parameter that binds each register group, computed once over
  the whole model. `OpModel.state_uses(fn)` gives what an operation touches,
  transitively: register groups and registers, component fields, imports,
  memory and unbounded loops. `OpModel.unpacked_signature(fn)` gives the
  group bases a stateless API takes in place of the component handle. A
  reduced masked write carries the fields its source named
  (`reg_rmw.RegWriteProvenance`).
- **op-model-c: an operation's C API is three hooks.** `signature`,
  `handle_param` and `linkage` are asked wherever an operation is declared,
  defined, called or named, so they cannot disagree. `handle_param` returning
  None gives a function with no component handle, and a body that then reaches
  component state is a located error. The lifecycle can be left out
  (`emit_lifecycle_decls`/`emit_lifecycle` returning `[]`).
- **op-model-c: register accesses and calls through `CBodyEmitter`.**
  `reg_access`, `reg_masked_write_inline`, `reg_value_local`,
  `reg_value_field_set`/`_get` and `model_call` are published hooks
  (provisional). A masked write's shape stays pssc's: read, set each field,
  write.
- **op-model-c: external types.** A type the style policy marks external
  (`CStylePolicy.is_extern_type`) is not declared in the generated header,
  and its enum items are checked for clashes with the model's own.
- **New published members:** `COpModelBackend.op_ctx`,
  `reg_layout.RegAccessor.fields`, and `pssc.diag.Refusal` for a located
  refusal raised from a plugin. All are listed in
  `docs/extension-stability.md`.
- **A second worked example.** `tests/plugins/pssc_hal_fixture` turns an
  op-model component into plain C functions that take the register-window
  bases they use. It is held to op-model-c's bus trace, and the extension
  guide's Level 2 walks through it (`docs/custom-generator-styles.md`).

### Register maps and accessors


- **Register members named `_0`, `_1`, ... are ordinary registers.** A
  register-group member is a reserved placeholder only when its name is `_`
  followed by a non-digit (`_reserved0`, `_rsvd`, `_pad`, `_`); an
  underscore before a digit is a name escape, which register generators use
  for indexed series. Such members used to be dropped from every target's
  API while bodies still named them: C on the reg-map seams lost a value
  struct's `.raw`, the vtable seam called undeclared accessors, and SV
  failed only at elaboration. They now get accessors, layout members, SV and
  C++ class members, and manifest entries. The rule has one home,
  `reg_layout.is_reserved_name`.
- **An access to a reserved register member is a compile error** on every
  op-model target, located and naming the path
  (`targets/reserved_access.py`). The C backend no longer guesses an untyped
  access for a register the register walk did not surface.
- **op-model-c: strided register arrays in the register map.** A register
  array whose stride exceeds its width (`FILT[4]` at stride 8) was declared
  `uint32_t FILT[4]`, misplacing every later member. Each element is now a
  struct spanning the stride (`struct { uint32_t v; uint32_t _rsvd[1]; }
  FILT[4];`, `const v` for a READONLY register), with an element-size
  assertion, and the access is `FILT[i].v`. A stride that is not a multiple
  of the width is refused with a location. Packed arrays are unchanged.

- **op-model-c: overlapping register views compile.** A register map whose
  members overlap -- two views of one register block, both at offset 0, two
  widths of one register, a 64-bit register and its halves -- used to fail with `RegMapError: ... a struct
  cannot place two instances at one address`. The C layout struct now
  declares each connected set of overlapping members as an anonymous union
  (`reg_layout.build_reg_map`, `UNION` members), preserving every register's
  name, PSS access path and address, with an `offsetof` assertion per alias.
  The layout walk models C alignment: a union or group that C rounds up gets
  an explicit span or tail pad, so its size is the same on every ABI, and a
  view C would move is refused with a located error naming it. A layout
  refusal is now a `CompileError`, not a traceback. Maps without overlap
  generate byte-identical output (the golden snapshots are unchanged), except
  a group holding a 64-bit register whose size C rounds up: it gains a tail
  pad, where before it failed its own `sizeof` assertion.
