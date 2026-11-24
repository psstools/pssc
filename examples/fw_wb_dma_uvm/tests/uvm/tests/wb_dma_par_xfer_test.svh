// ---- two channels copy in parallel, the PSS scenario par_xfer_a ------------
// pssc-debug (F2.9c): the lane-S3 scenario against this bench's DUT. Needs a
// PSS engine (`uvm.tests-vm`); the engine's seed picks the copies.
class wb_dma_par_xfer_test extends wb_dma_base_test;
    `uvm_component_utils(wb_dma_par_xfer_test)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    task run_phase(uvm_phase phase);
        wb_dma_par_xfer_seq seq;
        phase.raise_objection(this);

        seq = wb_dma_par_xfer_seq::type_id::create("seq");
        seq.model = model;
        seq.start(env.m_init.m_seqr);

        if (seq.n_errors != 0)
            `uvm_error("PARXFER", $sformatf("%0d PSS error(s)", seq.n_errors))
        for (int i = 0; i < 2; i++) begin
            if (seq.tot[i] == 0)
                `uvm_error("PARXFER", $sformatf("channel %0d was not programmed", i))
            env.sb.check_copy(seq.src_sel[i], seq.src[i],
                              seq.dst_sel[i], seq.dst[i], seq.tot[i]);
        end
        env.sb.check_done_count(2);

        phase.drop_objection(this);
    endtask
endclass
