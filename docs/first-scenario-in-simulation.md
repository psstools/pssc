# Your first scenario in simulation

This tutorial follows one PSS scenario from a standalone test to a UVM bench
around RTL. The example is the Wishbone DMA bench in
`examples/fw_wb_dma_uvm`: a two-channel parallel copy that runs, unchanged,

1. on the **register fake** (no DMA at all; a script answers the status reads),
2. against a **PSS mock** of the DMA,
3. against a **Python model** of the DMA,
4. in the **UVM bench**, on the transaction-level model, the Wishbone model
   and the RTL.

At the end, the six runs' bus traces are compared, and an error raised by the
bench is traced back to the PSS action that caused it.

Every PSS and Python block below is quoted from the example; the docs test
(`tests/unit/test_doc_examples.py`) fails if the example changes and this page
does not, and runs the standalone columns.

Columns 1 to 3 need only pssc and a copy of its repository, which holds the
example. The UVM bench also needs a simulator; the example's `README.md` lists
what to install.

```bash
pip install pssc
git clone https://github.com/psstools/pssc
cd pssc
```

## The scenario

`wb_dma_c::par_xfer_a` configures the interrupt routing, then runs two single
transfers at once, one on channel 0 and one on channel 1. The constraints give
each channel its own source and destination window, so the copies never
overlap and every platform sees the same bus accesses whatever the seed:

```pss
# examples/fw_wb_dma_uvm/src/pss/wb_dma_c/actions/par_xfer_a.pss
    action par_xfer_a {
        activity {
            do configure_interrupt_routing_a;
            parallel {
                do wb_dma_ch_c::transfer_single_a with {
                    comp == this.comp.ch[0];
                    cfg.tot_sz <= 64;
                    cfg.src >= 0x0000; cfg.src < 0x0f00; cfg.src % 4 == 0;
                    cfg.dst >= 0x4000; cfg.dst < 0x4f00; cfg.dst % 4 == 0;
                };
                do wb_dma_ch_c::transfer_single_a with {
                    comp == this.comp.ch[1];
                    cfg.tot_sz <= 64;
                    cfg.src >= 0x1000; cfg.src < 0x1f00; cfg.src % 4 == 0;
                    cfg.dst >= 0x5000; cfg.dst < 0x5f00; cfg.dst % 4 == 0;
                };
            }
        }
    }
```

The action lives in the bench's model (`src/pss`); nothing in it knows which
platform runs it. The standalone tests are in `tests/pss`, and `model.f`
lists the model's files and the tests.

## 1. On the register fake

The fake has no DMA behind the registers, so nothing would ever set a
channel's DONE bit. The test scripts it: each channel's first status read
reports DONE, then the scenario runs.

```pss
# examples/fw_wb_dma_uvm/tests/pss/par_xfer_fake_a.pss
extend component wb_dma_s3_fx_c {

    action done_script_a {
        exec body {
            status_sequence("dma.ch[0].regs.csr", "done", 1);
            status_sequence("dma.ch[1].regs.csr", "done", 1);
        }
    }

    @pssunit_pkg::tag {.name = "fake"}
    action par_xfer_fake_a : test_a {
        activity {
            do done_script_a;
            do wb_dma_c::par_xfer_a;
        }
    }
}
```

## 2. Against a PSS mock

A mock replaces the script with behaviour: when a channel's CSR `ch_en` field
is written, the mock sets that channel's `done`.

```pss
# examples/fw_wb_dma_uvm/tests/pss/wb_dma_mock_c.pss
component wb_dma_mock_c : pssunit_pkg::mock_c {
    @pssunit_pkg::on_write {.reg = "wb_dma_ch_regs_c.csr", .field = "ch_en"}
    target function void armed(pssunit_pkg::access_s a) {
        pssunit_pkg::poke_field_at(a.index, "wb_dma_ch_regs_c.csr", "done", 1);
    }
}
```

The fake and mock tests are both tagged `fake`, so one command runs both, ten
seeds each. Run it from `examples/fw_wb_dma_uvm/tests/pss`:

```bash
pssc test @model.f . --platform fake -m fake --engine py --targets none --no-ctrf --seeds 10
```

```text
wb_dma_s3_fx_c
  par_xfer_fake_a ............................. PASS    0.03s  10 runs
  par_xfer_claimed_fake_a ..................... PASS    0.06s  10 runs
wb_dma_s3_mock_fx_c
  par_xfer_mock_a ............................. PASS    0.02s  10 runs
  par_xfer_claimed_mock_a ..................... PASS    0.07s  10 runs
```

## 3. Against a Python model

`tests/pss/wb_dma_model.py` is a register-level model of the DMA core, a
`pssc.testing.vm.Platform`. A CSR write with CH_EN set runs the copy at once
and sets DONE, as the RTL does at the end of a single transfer:

```python
# examples/fw_wb_dma_uvm/tests/pss/wb_dma_model.py
        old = self.regs.get(off, 0)
        csr = (data & ~(HW_BITS | STOP)) | (old & HW_BITS)
        if data & CH_EN:
            csr = self._transfer(ch, csr)
        self.regs[off] = csr
```

`--platform py:MODULE:CLASS` puts it behind the registers; the test tagged
`model` is the scenario with no script:

```bash
pssc test @model.f . --platform py:wb_dma_model:WbDmaModel -m model --engine py --targets none --no-ctrf --seeds 10
```

## 4. In the UVM bench

The bench (`examples/fw_wb_dma_uvm`, see its `README.md`) builds the same PSS
model into a bytecode image and runs it in the simulator through the PSS
engine. The UVM sequence `wb_dma_par_xfer_seq` calls the action as an entry,
by name, and the engine picks each channel's addresses and size:

```text
c.call("wb_dma_c::par_xfer_a", "", args, ret, ok);
```

The test `par_xfer` runs it on the transaction-level model (tlm), the
Wishbone model (wb) and the RTL:

```bash
. ./env.sh
dfm run uvm.tests-vm --tests par_xfer
```

`+pssvm.seed=<n>` picks the seed, as `--seed` does for `pssc test`.

## Compare the traces

Every column records its register accesses. `trace_cmp.py` reduces each trace
to the shape of each channel's accesses (the trailing status polls collapsed
to one read: the columns poll a different number of times) and checks they
agree:

```bash
./trace_cmp.py tlm wb rtl
```

It runs the fake, mock and model columns itself, reads the bench's traces for
tlm, wb and rtl, and exits 0 when all six are the same.

## When the bench reports an error

A bench error raised while an action runs names that action. Install the
report catcher from `pssvm_uvm_pkg` in the test:

```text
void'(pssvm_uvm_pkg::pssvm_report_catcher::install());
```

It forwards every `uvm_error` to the PSS engine, which blames the action run
that was in flight, or the one whose id (`pss#<id>`) the message carries. The
test `par_xfer_err` raises one error on channel 1's CSR write and finds this
in the simulation log:

```text
PSSVM: uvm error PARXFER_ERR: action wb_dma_ch_c::transfer_single_a pss#par_xfer_a#0.#2#0 (tag,temporal); in flight: ...
```

`pss#par_xfer_a#0.#2#0` is the stimulus id of the channel 1 transfer inside
`par_xfer_a`; ids are the same for every seed, so a failure can be found again.
`(tag,temporal)` says how the engine found it: by the id in the message, and
because that action was running at the time. When the engine added an action
the scenario did not name (inference, e.g. a setup action that produces a
buffer the transfer needs), the line says so: `..., inferred for pss#<id>`
names the action it was added for.

## Next

- [cli.md](cli.md): every `pssc` command and option.
- [Running in a simulator](simulation.rst): the engine in a simulator, entries, seeds, coverage
  from simulation traces.
