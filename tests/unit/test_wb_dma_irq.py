"""The WB DMA example's interrupt path (examples/fw_wb_dma_uvm): each scenario
registers its context as it starts, and the bench's `wb_dma_scenario_irqs`
calls the image's `irq()` in every scenario still running. The example's own
PSS and that SV class, against a register-level stub of the device; its UVM
bench needs packages this repo does not have."""
import re
from pathlib import Path

import pytest

from pssc import cli, sv_api
from .test_sv_api import VERILATOR, _simulate, hdl_if

EX = Path(__file__).resolve().parents[2] / "examples" / "fw_wb_dma_uvm"

# A second scenario, on channels par_xfer_a does not use.
OTHER = """\
import wb_dma_types_pkg::*;
extend component wb_dma_c {
    action other_a {
        activity {
            do configure_interrupt_routing_a;
            do wb_dma_ch_c::transfer_single_a with {
                comp == this.comp.ch[2]; cfg.tot_sz == 8;
            };
        }
    }
}
"""

# Channel n's CSR is at 0x20 + 0x20*n: CH_EN is bit 0, DONE bit 11, cleared
# by the read. The line changes when a channel is done and when a read clears
# it, and the pump calls on every change, as wb_dma_env does.
TB = """\
`timescale 1ns/1ns
package bench_pkg;
  import pssvm_pkg::*;
  import pssc_reg_pkg::*;
  import wb_dma_c_rt_pkg::*;
`include "wb_dma_scenario_irqs.svh"

  class bench extends wb_dma_c_imp_base;
    event      line;
    bit        done[4];
    int        delay[4] = '{300, 100, 200, 0};
    int        n_reg;
    bit [31:0] mem[longint unsigned];
    virtual task irq_register(input chandle ctxt);
      n_reg++;
      wb_dma_scenario_irqs::add(ctxt);
    endtask
    virtual task write32(addr_handle_t addr, bit [31:0] data);
      #1;
      mem[addr] = data;
      if (addr >= 'h20 && addr[4:0] == 0 && data[0])
        fork
          automatic int c = int'(addr - 'h20) / 'h20;
          begin
            #(delay[c]);
            done[c] = 1;
            $display("DEVICE %0d @%0t", c, $time);
            -> line;
          end
        join_none
    endtask
    virtual task read32(addr_handle_t addr, output bit [31:0] data);
      #1;
      data = mem.exists(addr) ? mem[addr] : 0;
      if (addr >= 'h20 && addr[4:0] == 0) begin
        int c = int'(addr - 'h20) / 'h20;
        data[11] = done[c];
        if (done[c]) begin
          done[c] = 0;
          data[0] = 0;
          mem[addr] = data & ~32'h800;
          $display("SEEN %0d @%0t", c, $time);
          -> line;
        end
      end
    endtask
  endclass
endpackage

module tb;
  import pssvm_pkg::*;
  import wb_dma_c_rt_pkg::*;
  import bench_pkg::*;

  initial begin
    string          img;
    pssvm_if        vm;
    wb_dma_c_exp_if e;
    bench           b = new;
    void'($value$plusargs("pssvm.img=%s", img));
    vm = pssvm::load(img);
    e = wb_dma_c_rt::create(vm, b, .base(0));
    fork
      forever begin
        @(b.line);
        wb_dma_scenario_irqs::notify(e);
        if (!vm.status()) $display("IRQ-FAIL %s", vm.error());
      end
      begin #5000; $display("HANG"); $finish; end
    join_none
    fork
      begin e.par_xfer_a(); $display("PAR %0d @%0t", vm.status(), $time); end
      begin
        #10; e.other_a(); $display("OTHER %0d @%0t", vm.status(), $time);
        #10; $display("LIVE %0d", wb_dma_scenario_irqs::n_live());
      end
    join
    #10;
    $display("END reg=%0d live=%0d", b.n_reg, wb_dma_scenario_irqs::n_live());
    $finish;
  end
endmodule
"""


def _run(tmp_path, impl):
    model = [EX / "tests/pss" / ln for ln in
             (EX / "tests/pss/model.f").read_text().split("\n")
             if ln.startswith("../../")]
    (tmp_path / "other.pss").write_text(OTHER)
    img = tmp_path / "wb.zbc"
    assert cli.main(["build", "--api", "-o", str(img), *map(str, model),
                     str(EX / "src/pss-env/wb_dma_irq.pss"),
                     str(tmp_path / "other.pss"), "--root", "wb_dma_c",
                     "--export-action", "wb_dma_c::par_xfer_a",
                     "--export-action", "wb_dma_c::other_a"]) == 0
    # `_simulate` compiles dma_rt_pkg.sv, then tb.sv, in tmp_path
    sv_api.write(str(img), str(tmp_path / "dma_rt_pkg.sv"), "wb_dma_c_rt_pkg")
    inc = (EX / "tests/uvm/env/wb_dma_scenario_irqs.svh").read_text()
    (tmp_path / "wb_dma_scenario_irqs.svh").write_text(inc)
    (tmp_path / "tb.sv").write_text(TB)
    out = _simulate(img, tmp_path, impl)
    assert "HANG" not in out and "IRQ-FAIL" not in out, out
    # each channel's waiter saw its own completion as soon as the line changed
    device = dict(re.findall(r"DEVICE (\d) @(\d+)", out))
    seen = dict(re.findall(r"SEEN (\d) @(\d+)", out))
    assert sorted(device) == sorted(seen) == ["0", "1", "2"], out
    assert all(0 <= int(seen[c]) - int(device[c]) <= 5 for c in device), out
    # the scenarios overlap: other_a ends first, and is forgotten then
    par, other = (re.search(rf"{n} 1 @(\d+)", out) for n in ("PAR", "OTHER"))
    assert par and other and int(other[1]) < int(par[1]), out
    assert "LIVE 1" in out and "END reg=2 live=0" in out, out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_interrupts_reach_every_running_scenario_native(tmp_path):
    _run(tmp_path, "c")


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_interrupts_reach_every_running_scenario(tmp_path):
    _run(tmp_path, "py")
