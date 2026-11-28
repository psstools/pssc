// ---- a corrupted claimed buffer is blamed on the action that owned it -----
// pssc-debug (F7.7b): claimed par_xfer (wb_dma.par_xfer=claimed) with
// wb_dma_par_xfer_corrupt_seq, which corrupts one word of channel 0's
// destination after the copies and reports it with its address. The engine
// logs
//   PSSVM: bench error mem.corrupt: action claimed_xfer_a pss#<id> (ownership of <space> [lo, hi), released); ...
// and the case runner checks that line (PSSVM-EXPECT). The report is
// expected: the test passes when the engine took exactly that one.

class wb_dma_par_xfer_corrupt_test extends wb_dma_par_xfer_test;
    `uvm_component_utils(wb_dma_par_xfer_corrupt_test)

    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    function void build_phase(uvm_phase phase);
        super.build_phase(phase);
        set_type_override_by_type(wb_dma_par_xfer_seq::get_type(),
                                  wb_dma_par_xfer_corrupt_seq::get_type());
    endfunction

    function void check_phase(uvm_phase phase);
        zsp_rt_bc_pkg::zsp_rt_bc eng = wb_dma_pss_mem_adapter::engine;
        super.check_phase(phase);
        if (eng == null || eng.bench_failed() != 1)
            `uvm_error("PARXFER_CORRUPT", $sformatf("the PSS engine took %0d bench error(s), not 1",
                eng == null ? 0 : eng.bench_failed()))
    endfunction
endclass
