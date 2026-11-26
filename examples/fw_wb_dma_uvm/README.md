# UVM bench: WB DMA (copy of fw-wb-dma)

A copy of the fw-wb-dma project's UVM testbench, used to run the bench's
tests over pssc's pyvm (`+pss_impl=vm`). The original lives in
`~/projects/featherweight-ip/fw-wb-dma` and is not edited from here.

## What was copied

| here | from fw-wb-dma | changed |
|---|---|---|
| `tests/uvm/` | `tests/uvm/` | see below |
| `src/` | `src/` (rdl, pss, spl, spl-rtl, rtl) | no |
| `flow.yaml` | `flow.yaml` | `tests/perf`, `tests/bench`, `tests/fw` fragments dropped |
| `uvm-dv-project.yaml`, `uvm-dv-project/` | same | no |

Changes in `tests/uvm/`: fw-proto-wb moved the TLM memory adapters
(`wb_proto_client_export`, `wb_mem_*`) into `fw_proto_wb_spl_pkg`, which it
exports only under a config. The copy compiles that package itself (task
`fw-proto-wb-spl` in `tests/uvm/flow.yaml`) and imports it in
`env/wb_dma_env_pkg.sv`. Without this the original does not compile against
its current packages.

## Build and run

```sh
cd examples/fw_wb_dma_uvm
. ./env.sh                       # packages symlink, UVM_HOME, Verilator 5.052
dfm run tests -D images=tlm      # 6 tests on the class-model view (~40 s)
dfm run tests                    # 14 tests on the tlm, wb and rtl views
```

Results land in `rundir/` (gitignored). One test by hand:

```sh
cd rundir/fw-wb-dma.uvm.sim-img.tlm.opt/dv.uvm.tb-img.sim-img
./obj_dir/simv +UVM_TESTNAME=wb_dma_sw_copy_test
```

## The PSS model API

`pss.op-model-sv` (`src/pss/pssvm_gen.py`) compiles the PSS model with the
pssc of this repository, not the one in the fw-wb-dma packages: `env.sh` sets
`PSSC_ROOT` (this repo) and `PSSC_PYTHON` (its Python). The target is
`op-model-sv-vm --with-gen`, so the package holds both the generated model and
the pyvm facade; the env creates the model with `wb_dma_c_root_sel::create`,
which picks one at run time from `+pss_impl=gen|vm` (default `gen`).

The image also compiles pyhdl-if's `pyhdl_if.sv` and be-bc's pyvm variant of
`zsp_rt_bc_pkg.sv`, and links `libpyhdl_if.so`, so the VM path can start
(task parameter `dpi`, default on). dv-flow does not rerun that task when only
`pssvm_gen.py` changes: remove `rundir/fw-wb-dma.pss.op-model-sv` after editing it.

## Running the model in pyvm

`+pss_impl=vm +pss_img=<image.zbc>` runs the same tests with the model in
pssc's Python VM, embedded through pyhdl-if (the simulator needs
`PYHDL_IF_PYTHON=$PSSC_PYTHON` and `PYTHONPATH=$(pssc sv-pssvm-path --py)`).
`+pss_bus_log` prints each model register access as `PSSBUS <time> R|W addr data`.

`./vm_cmp.sh [tlm|wb|rtl ...]` builds the image (`pssc build --api`), runs each
test both ways and checks that both make the same accesses at the same times;
logs go to `rundir/vm_cmp/`. `VM_CMP_TIMEOUT` (seconds, default 300) bounds
each run. All 14 tests match.

`./trace_cmp.py [--seed N] [tlm|wb|rtl ...]` runs the two-channel copy scenario
`wb_dma_c::par_xfer_a` on the register fake, the PSS mock and a Python model
of the DMA (`tests/pss`, `pssc test --trace`; the model is `wb_dma_model.py`,
run alone with `pssc test @model.f . --platform py:wb_dma_model:WbDmaModel -m model`
from `tests/pss`) and in the bench (`wb_dma_par_xfer_test`, `+pss_bus_log`),
and checks every column makes the same accesses per channel: register order,
status polls collapsed to one read (their count differs), and the values the
scenario fixes (masks, address windows, the enable write). One seed draws
different values standalone and in the bench, so values are not compared.
Run `dfm run uvm.tests-vm --tests par_xfer` first; logs go to `rundir/trace_cmp/`.

`./cov_merge.py [--seeds N] [tlm|wb|rtl ...]` collects the coverage of
`transfer_single_a`'s covergroup `cfg_cg` (the channel configuration) on all
four platforms and merges it into `rundir/cov_merge/wb_dma.cdb`: `pssc test
--cov` on the fake and mock (`fake.cdb`) and on the Python model
(`model.cdb`); in the bench, `wb_dma_par_xfer_test` once per image and seed
with `+pssvm_trace=DIR` (pyvm images: the whole run's events, coverage
samples too, go to `DIR/<UVM_TESTNAME>.ndjson`), binned by `pssc cov
from-trace` (`sim.cdb`); then `pssc cov merge`. It prints cfg_cg's samples
per database and the merged bins, and fails when one has none. Run `dfm run
uvm.tests-vm --tests par_xfer` first.

A bench error names the PSS action behind it: `wb_dma_par_xfer_err_test`
(`dfm run uvm.tests-vm --tests par_xfer_err`) installs
`pssvm_uvm_pkg::pssvm_report_catcher`, raises one `uvm_error` on channel 1's
CSR write, and the engine logs which action run it blames:

    PSSVM: uvm error PARXFER_ERR: action wb_dma_ch_c::transfer_single_a pss#par_xfer_a#0.#2#0 (tag,temporal); in flight: ...

The test expects that error (it turns it into UVM_INFO after forwarding) and
checks the engine counted it.

The tutorial `docs/first-scenario-in-simulation.md` walks through this scenario
on every platform.

`dfm run uvm.tests-vm` runs the regression's 14 cases in pyvm (`-D images=`
subsets it as for `tests`); `dfm run tests` stays on the generated model. The
image comes from task `pss.op-model-vm-img` (`src/pss/pssvm_gen.py`
`PssvmImage`), and the cells run through `tests/uvm/pssvm_case.py`, the stock
Verilator UVM case with the environment above.
