// ---- which scenarios the interrupt line wakes -----------------------------
//
// Each PSS scenario (root action) runs on its own copy of the model and hands
// the bench its context as it starts: the import `irq_register`
// (src/pss-env/wb_dma_irq.pss), served by `add()`. The device has one
// interrupt line for all of them, so `notify()` calls the image's exported
// `irq()` once in each scenario that is still running.
//
// Plain SV over the image's typed API, no UVM: pssc's
// tests/unit/test_wb_dma_irq.py compiles this file against a device stub.
class wb_dma_scenario_irqs;
    protected static chandle ctxts[$];

    static function void add(chandle ctxt);
        ctxts.push_back(ctxt);
    endfunction

    // Scenarios registered and still running; forgets the ended ones.
    static function int n_live();
        chandle live[$];
        foreach (ctxts[i])
            if (pssvm_pkg::pssvm::is_live(ctxts[i])) live.push_back(ctxts[i]);
        ctxts = live;
        return ctxts.size();
    endfunction

    static task notify(wb_dma_c_rt_pkg::wb_dma_c_exp_if rt);
        chandle now[$];
        void'(n_live());
        now = ctxts;                    // `irq` takes time: `ctxts` may change
        foreach (now[i])
            // one may have ended while an earlier one was served
            if (pssvm_pkg::pssvm::is_live(now[i])) rt.irq(now[i]);
    endtask
endclass
