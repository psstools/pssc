// ---- a bench error inside a PSS action names the action ------------------
// pssc-debug (F2.10c): par_xfer with wb_dma_par_xfer_err_seq. Installs
// pssvm_uvm_pkg's report catcher, which forwards every uvm_error to the PSS
// engine; the engine attributes it and logs
//   PSSVM: uvm error PARXFER_ERR: action <type> pss#<id> (tag,...); in flight: ...
// The injected error is expected: a second catcher (after the forwarder)
// turns it into UVM_INFO, and the test checks the engine counted it.

class wb_dma_expect_err_catcher extends uvm_report_catcher;
    string id;
    int    n_caught;

    function new(string name = "wb_dma_expect_err_catcher"); super.new(name); endfunction

    virtual function action_e catch();
        if (get_severity() == UVM_ERROR && get_id() == id) begin
            n_caught++;
            set_severity(UVM_INFO);
        end
        return THROW;
    endfunction
endclass

class wb_dma_par_xfer_err_test extends wb_dma_par_xfer_test;
    `uvm_component_utils(wb_dma_par_xfer_err_test)
    wb_dma_expect_err_catcher expect_err;

    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    function void build_phase(uvm_phase phase);
        super.build_phase(phase);
        set_type_override_by_type(wb_dma_par_xfer_seq::get_type(),
                                  wb_dma_par_xfer_err_seq::get_type());
        void'(pssvm_uvm_pkg::pssvm_report_catcher::install());
        expect_err = new("expect_err");
        expect_err.id = "PARXFER_ERR";
        uvm_report_cb::add(null, expect_err);    // after the forwarder
    endfunction

    function void check_phase(uvm_phase phase);
        pssvm_pkg::pssvm_engine eng = pssvm_pkg::pssvm_default_engine();
        super.check_phase(phase);
        if (wb_dma_par_xfer_err_plat::n_injected != 1 || expect_err.n_caught != 1)
            `uvm_error("PARXFER_ERR_T", $sformatf("injected %0d error(s), caught %0d",
                wb_dma_par_xfer_err_plat::n_injected, expect_err.n_caught))
        else if (eng == null || eng.bench_failed() != 1)
            `uvm_error("PARXFER_ERR_T", $sformatf("the PSS engine took %0d bench error(s), not 1",
                eng == null ? 0 : eng.bench_failed()))
        else
            `uvm_info("PARXFER_ERR_T", $sformatf(
                "the engine took the bench error raised in pss#%s",
                wb_dma_par_xfer_err_plat::injected_stim), UVM_LOW)
    endfunction
endclass
