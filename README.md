# pssc — the PSS compiler

**Documentation: <https://psstools.github.io/pssc/>**

`pssc` compiles [Portable Test and Stimulus Standard](https://www.accellera.org/downloads/standards/portable-stimulus)
(PSS) source into executable artifacts. It parses PSS with
[`pssparser`](https://github.com/psstools/pssparser), maps the AST to the
[Zuspec IR](https://github.com/zuspec/zuspec-ir-core), and lowers that IR to a
selected **target** via the Zuspec backends.

> `pssc` is the successor to `zuspec-fe-pss`. To migrate, import from `pssc`
> instead of `zuspec.fe.pss`.

## Install

```sh
pip install pssc        # or: ivpm update   (for a source/dev checkout)
```

## Quickstart

```sh
# list available targets
pssc targets

# generate live Python classes for early evaluation (writes a class manifest)
pssc compile model.pss --target python --emit repr -o out/

# generate SystemVerilog (classes solved by the SV solver)
pssc compile model.pss --target sv -o out/

# front-end only: dump the canonical IR as YAML for inspection
pssc parse model.pss --dump-ir model.ir.yaml
```

Programmatic use:

```python
import pssc

result = pssc.compile("model.pss", target="python")
Top = result.value["pss_top"]          # live zdc class

pssc.compile("model.pss", target="sv", output_dir="out/")
```

## Output styles

`pssc` is designed to drive PSS to the full set of Zuspec implementation styles
(`pssc targets` lists them):

| # | Style | `--target` | Status |
|---|---|---|---|
| 1 | SystemVerilog classes, solved by the SV solver | `sv-native` (alias `sv`) | available |
| 2 | SV facade calling the C runtime via DPI | `sv-dpi` | available (co-sim needs a simulator) |
| 3 | Host C coroutine runtime (dv-solve) | `c-host`, `c-host-presolved` | available |
| 4 | Embedded C coroutine runtime, runtime solve | `c-embedded --runtime-solve` | available |
| 5 | Embedded C, pre-solved constraints; no libc or `main` (the platform calls `pssc_run(seed)` and supplies `pssc_message`, `pssc_fatal` and the bus) | `c-embedded` (alias `c-embedded-presolved`) | available |
| 6 | Python objects for early evaluation/testing | `python` | available |

The C targets solve rand-field constraints with **dv-solve** — at runtime by
default, or at compile time (baked) with `--presolve` / the `*-presolved` targets.

## Choosing the engine

A compiled image (`pssc build`) runs on pssc's Python VM (pyvm, the
reference) or on its C engine (zuspec-rt-eng), with the same results:

- `pssc test ... --engine c` (or `PSSC_ENGINE=c`) runs tests on the C engine;
  the default is `py`.
- In a simulator, the `zsp_rt_bc_pkg.sv` variant you compile picks the engine:
  `pssc sv-pssvm-path --rt-bc py` (pyvm over pyhdl-if) or `--rt-bc c` (the C
  engine over DPI-C, no Python in the simulator). The plusargs
  (`+pssvm.impl=vm +pssvm.img=...`, [docs/runtime-options.rst](docs/runtime-options.rst))
  are the same for both. [examples/fw_wb_dma_uvm](examples/fw_wb_dma_uvm/README.md)
  runs its UVM regression both ways.

Not yet on the C engine: claims carried in buffers and heap operations (the
image is refused at load).

## DV Flow integration

`pssc` ships a [DV Flow Manager](https://dv-flow.github.io/) task package
(always installed) so PSS compilation is a node in a DFM task graph — one build
task per output style, plus tasks that reference the bundled SV/C/C++ core
source. Each task documents its own parameters in
[`src/pssc/dvflow/flow.yaml`](src/pssc/dvflow/flow.yaml).

## Documentation

The documentation is at <https://psstools.github.io/pssc/>; start with the
[quickstart](https://psstools.github.io/pssc/quickstart.html). Its sources are
in `docs/`:

- [docs/cli.md](docs/cli.md) — CLI reference: every option of every target
- [docs/custom-generator-styles.md](docs/custom-generator-styles.md) — writing a
  style, a backend extension or a target of your own, without forking pssc
- [docs/extension-stability.md](docs/extension-stability.md) — what the
  published surfaces promise, and the deprecation window
- [docs/op-model-manifest.md](docs/op-model-manifest.md) — the `--emit-manifest`
  schema
- [docs/design/lowering-call-legality.md](docs/design/lowering-call-legality.md) — which PSS
  calls each target may lower, and what the gate refuses
- [docs/op-model-c-embedded.md](docs/op-model-c-embedded.md) — the C
  operation-model API on a target with no heap
- [docs/design/generator-style-extensions-design.md](docs/design/generator-style-extensions-design.md)
  — why the extension seams are where they are
- [AGENTS.md](AGENTS.md) — working rules for this repository
