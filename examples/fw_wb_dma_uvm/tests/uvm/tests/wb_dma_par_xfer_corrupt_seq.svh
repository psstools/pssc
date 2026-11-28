// ---- claimed par_xfer whose destination is corrupted after the copy ------
//
// pssc-debug (F7.7b): runs the claimed variant (wb_dma.par_xfer=claimed), then, after
// both copies are done, flips one word of channel 0's destination through the
// RAM back door. A dst==src word check sees it and reports it to the PSS
// engine with the address (`pssvm_bench_fail("mem.corrupt", keys{addr})`); no
// action is in flight then, so the engine can only blame the action whose
// (released) claim holds that address: the copy that programmed channel 0.
// The word is put back, so the scoreboard's copy check still passes.

class wb_dma_par_xfer_corrupt_imp extends wb_dma_par_xfer_imp;
    longint unsigned dst_addr;      // channel 0's ADR1 (destination) register
    string           dst_stim;      // the action run that programmed it

    function new(wb_dma_pss_mem_adapter pss); super.new(pss); endfunction

    virtual task write32(addr_handle_t addr, bit [31:0] data);
        if (addr == dst_addr) dst_stim = pssvm_pkg::pssvm::stim_id();
        super.write32(addr, data);
    endtask
endclass

class wb_dma_par_xfer_corrupt_seq extends wb_dma_par_xfer_seq;
    `uvm_object_utils(wb_dma_par_xfer_corrupt_seq)
    wb_dma_par_xfer_corrupt_imp cplat;
    bit [31:0]                   bad_addr;
    int                          n_reported;

    function new(string name = "wb_dma_par_xfer_corrupt_seq"); super.new(name); endfunction

    virtual function wb_dma_par_xfer_imp new_imp();
        wb_dma_c_pkg::wb_dma_regs_c probe = new(pss, 0);
        cplat = new(pss);
        cplat.dst_addr = probe.bank[0].adr1.addr();
        return cplat;
    endfunction

    task body();
        wb_dma_mem   m;
        logic [31:0] good;
        super.body();
        if (tot[0] == 0) return;            // the test reports the unprogrammed channel
        // The middle word of channel 0's destination.
        bad_addr = dst[0] + 4 * (tot[0] / 2);
        m        = model.mem(dst_sel[0]);
        good     = m.peek(bad_addr);
        m.poke(bad_addr, ~good);
        // The bench's check: every destination word equals its source word.
        for (int w = 0; w < tot[0]; w++) begin
            logic [31:0] d = m.peek(dst[0] + 4*w);
            logic [31:0] s = model.mem(src_sel[0]).peek(src[0] + 4*w);
            if (d !== s) begin
                string keys[string];
                keys["addr"] = $sformatf("'h%0h", dst[0] + 4*w);
                keys["size"] = "4";
                void'(pssvm_pkg::pssvm_bench_fail("mem.corrupt", keys, $sformatf(
                    "word 0x%0h is 0x%08h, source 0x%0h is 0x%08h",
                    dst[0] + 4*w, d, src[0] + 4*w, s)));
                n_reported++;
            end
        end
        // What the engine must log for it (the case runner, pssvm_case.py,
        // fails the run when no "PSSVM: " line matches).
        $display("PSSVM-EXPECT: bench error mem.corrupt: action claimed_xfer_a pss#%s \\(ownership of \\S+ \\[0x%0h, 0x%0h\\), released\\)",
                 cplat.dst_stim, dst[0], dst[0] + 4*tot[0]);
        m.poke(bad_addr, good);
    endtask
endclass
