// ---- par_xfer with a bench error raised inside the PSS action ------------
//
// pssc-debug (F2.10c): the platform raises one uvm_error on the first write
// to channel 1's CSR, while the action that programs it is running. The
// message carries the action run's id (`pss#<stim_id>`), as a bench check
// that knows the transaction's stimulus would; the report catcher forwards
// it to the engine, which names the action in the simulation log.

class wb_dma_par_xfer_err_plat extends wb_dma_par_xfer_plat;
    longint unsigned err_addr;
    static int       n_injected;
    static string    injected_stim;

    function new(wb_dma_c_pkg::wb_dma_c_imp_if imp); super.new(imp); endfunction

    virtual task write32(longint unsigned addr, bit [31:0] data);
        if (addr == err_addr && n_injected == 0) begin
            n_injected++;
            injected_stim = stim_id;
            `uvm_error("PARXFER_ERR", $sformatf(
                "injected: write 0x%08h to 0x%0h rejected pss#%s",
                data, addr, stim_id))
        end
        super.write32(addr, data);
    endtask
endclass

class wb_dma_par_xfer_err_seq extends wb_dma_par_xfer_seq;
    `uvm_object_utils(wb_dma_par_xfer_err_seq)

    function new(string name = "wb_dma_par_xfer_err_seq"); super.new(name); endfunction

    virtual function wb_dma_par_xfer_plat new_plat();
        wb_dma_par_xfer_err_plat     p = new(pss);
        wb_dma_c_pkg::wb_dma_regs_c probe = new(pss, 0);
        p.err_addr = probe.bank[1].csr.addr();
        return p;
    endfunction
endclass
