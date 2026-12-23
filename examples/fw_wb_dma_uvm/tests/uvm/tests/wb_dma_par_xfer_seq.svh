// ---- two-channel parallel copy, driven by a PSS scenario -------------------
//
// pssc-debug (F2.9c): runs the PSS action `wb_dma_c::par_xfer_a`
// (src/pss/wb_dma_c/actions/par_xfer_a.pss) in the engine behind
// `+pssvm.impl=vm`. The engine picks each channel's cfg (addresses,
// size, interfaces); this sequence only preloads the source windows and
// remembers what the engine programmed, so the test can check both copies.
//
// pssvm-plan 8d: through the image's typed API (`pssc sv-api`,
// `wb_dma_c_rt_pkg`): `wb_dma_c_rt::create(vm, imp, base)` makes wb_dma_c the
// root of the VM the adapter loaded, and each exported action is a task. The
// env's interrupt pump calls the image's exported `irq()`, with the context
// the scenario registered (`irq_register`), while the traversal waits.

// The import object: CSR accesses go to the bench's adapter (the running
// sequence's reg_write/reg_read), RAM accesses through the back door. It
// records the last value written to each address.
class wb_dma_par_xfer_imp extends wb_dma_c_rt_pkg::wb_dma_c_imp_base #(uvm_object);
    wb_dma_pss_mem_adapter pss;
    bit [31:0] last_w[longint unsigned];

    function new(wb_dma_pss_mem_adapter pss);
        super.new("par_xfer_imp");
        this.pss = pss;
    endfunction

    // pssc-debug (F7.6e3): the data RAMs sit at 0x10000 and up (the memory
    // map, src/pss-env/wb_dma_mem_map.pss), above the register block, so a
    // write32/read32 there is a memory access, not a CSR one. The bench has
    // no host master on the RAMs, so it goes through the back door, like
    // mem_poke, in zero time. `ram_order` keeps the words in write order.
    bit [31:0]       ram_w[longint unsigned];
    longint unsigned ram_order[$];

    // A scenario starts: the env's interrupt pump calls `irq()` in it.
    virtual task irq_register(input chandle ctxt);
        wb_dma_scenario_irqs::add(ctxt);
    endtask

    virtual task write32(addr_handle_t addr, bit [31:0] data);
        if (addr >= 'h10000) begin
            ram_w[addr] = data;
            ram_order.push_back(addr);
            for (int b = 0; b < 4; b++)
                foreach (mems[sel(addr + b)][k])
                    poke_byte(mems[sel(addr + b)][k], addr + b, data >> (8*b));
            return;
        end
        last_w[addr] = data;
        pss.write32(addr, data);
    endtask

    virtual task read32(addr_handle_t addr, output bit [31:0] data);
        if (addr >= 'h10000) begin
            for (int b = 0; b < 4; b++) data[8*b +: 8] = peek_byte(addr + b);
            return;
        end
        pss.read32(addr, data);
    endtask

    function bit [31:0] last(longint unsigned addr);
        return last_w.exists(addr) ? last_w[addr] : 32'h0;
    endfunction

    // pssc-debug (F7.6d2): pssunit_pkg's back door, mem_poke(addr, data, size)
    // (size in bytes: 1, 2, 4 or 8), on the bench's data RAMs. The memory map
    // (src/pss-env/wb_dma_mem_map.pss) puts RAM m0 at 0x10000 and m1 at
    // 0x18000, so address bit 15 picks the RAM; each RAM keeps the full
    // address (the RTL RAM decodes its low bits). A poke goes to the DUT's
    // memory and the reference's (`mems[sel]`), like the seq's preload.
    wb_dma_mem mems[2][$];
    int        n_poke;      // mem_poke calls served

    virtual task mem_poke(input bit [63:0] addr, input bit [63:0] data, input int size);
        n_poke++;
        for (int b = 0; b < size; b++) begin
            longint unsigned a = addr + b;
            foreach (mems[sel(a)][k])
                poke_byte(mems[sel(a)][k], a, data >> (8*b));
        end
    endtask

    // The RAM an address is in: bit 15 (m0 0x10000.., m1 0x18000..).
    local function bit sel(longint unsigned a); return a[15]; endfunction

    local function void poke_byte(wb_dma_mem m, longint unsigned a, bit [7:0] d);
        logic [31:0] w = m.peek(a & ~64'h3);
        if ($isunknown(w)) w = 0;
        w[8*(a & 3) +: 8] = d;
        m.poke(a & ~64'h3, w);
    endfunction

    local function bit [7:0] peek_byte(longint unsigned a);
        logic [31:0] w;
        if (mems[sel(a)].size() == 0) return 0;
        w = mems[sel(a)][0].peek(a & ~64'h3);
        return $isunknown(w) ? 8'h0 : w[8*(a & 3) +: 8];
    endfunction
endclass

class wb_dma_par_xfer_seq extends wb_dma_base_seq;
    `uvm_object_utils(wb_dma_par_xfer_seq)
    string     entry = "wb_dma_c::par_xfer_a";
    bit        ok;
    int        n_errors;

    // What the engine programmed on channels 0 and 1 (after body()).
    bit        src_sel[2];
    bit        dst_sel[2];
    bit [31:0] src[2];
    bit [31:0] dst[2];
    int        tot[2];

    function new(string name = "wb_dma_par_xfer_seq"); super.new(name); endfunction

    // The import object the engine's requests reach (a subclass may inject
    // faults).
    virtual function wb_dma_par_xfer_imp new_imp();
        wb_dma_par_xfer_imp p = new(pss);
        return p;
    endfunction

    task body();
        pssvm_pkg::pssvm_if              vm = wb_dma_pss_mem_adapter::vm;
        wb_dma_c_rt_pkg::wb_dma_c_exp_if dma;
        wb_dma_par_xfer_imp              imp;

        if (vm == null)
            `uvm_fatal("PARXFER", "no PSS VM: run with +pssvm.impl=vm +pssvm.img=<image>")
        model.irqc.reset();
        // +wb_dma.par_xfer=claimed: the claimed variant (src/pss-env), whose buffers
        // the engine places and whose sources it fills itself (mem_poke).
        // +wb_dma.par_xfer=desc: claimed copies on channels 0 and 1 beside a claimed
        // descriptor list (written, not run: the RTL has no ED).
        // +wb_dma.par_xfer=infer: the source fills are inferred (src/pss-env), one
        // per transfer, and poke their sources like the claimed variant.
        begin : variant_sel   // +wb_dma.par_xfer=claimed|desc|infer
            string variant = "";
            void'($value$plusargs("wb_dma.par_xfer=%s", variant));
            if (variant == "claimed")
                entry = "wb_dma_c::par_xfer_claimed_a";
            else if (variant == "desc")
                entry = "wb_dma_c::desc_claimed_a";
            else if (variant == "infer")
                entry = "wb_dma_c::par_xfer_infer_a";
            else begin
                // The scenario's source windows (0x0000.. and 0x1000.., < 0x0f00 +
                // 64 words each), in both memories: src_if is the engine's choice.
                preload(0, 32'h0000_0000, 'h2000 / 4, 16'hC0DE);
                preload(1, 32'h0000_0000, 'h2000 / 4, 16'hBEEF);
            end
        end

        imp = new_imp();
        ensure_ref();
        for (int sel = 0; sel < 2; sel++) begin
            imp.mems[sel].push_back(model.mem(sel));
            if (ref_model != null) imp.mems[sel].push_back(ref_model.mem(sel));
        end
        // The registers at 0 (the bench's map); construction makes no access.
        dma = wb_dma_c_rt_pkg::wb_dma_c_rt::create(vm, imp, .base(0));
        if (dma == null)
            `uvm_fatal("PARXFER", {"wb_dma_c_rt::create: ", vm.error()})
        wb_dma_pss_mem_adapter::rt = dma;       // the env's pump: dma.irq(ctxt)
        // A failure is reported by the VM's listener (uvm_error, id PSSVM).
        case (entry)
            "wb_dma_c::par_xfer_a":         dma.par_xfer_a();
            "wb_dma_c::par_xfer_claimed_a": dma.par_xfer_claimed_a();
            "wb_dma_c::desc_claimed_a":     dma.desc_claimed_a();
            "wb_dma_c::par_xfer_infer_a":   dma.par_xfer_infer_a();
        endcase
        wb_dma_pss_mem_adapter::rt = null;
        ok       = vm.status();
        n_errors = ok ? 0 : 1;

        begin
            wb_dma_c_pkg::wb_dma_regs_c probe = new(pss, 0);
            for (int i = 0; i < 2; i++) begin
                bit [31:0] csr = imp.last(probe.bank[i].csr.addr());
                src_sel[i] = csr[2];
                dst_sel[i] = csr[1];
                src[i]     = imp.last(probe.bank[i].adr0.addr());
                dst[i]     = imp.last(probe.bank[i].adr1.addr());
                tot[i]     = imp.last(probe.bank[i].sz.addr()) & 'hfff;
                `uvm_info("PARXFER", $sformatf(
                    "ch%0d: %0d words if%0d:0x%08h -> if%0d:0x%08h",
                    i, tot[i], src_sel[i], src[i], dst_sel[i], dst[i]), UVM_LOW)
            end
        end
        // The claimed variant fills each source word with one mem_poke; an
        // unfilled source would copy as unknown words and still compare equal.
        if (entry != "wb_dma_c::par_xfer_a" && imp.n_poke != tot[0] + tot[1])
            `uvm_error("PARXFER", $sformatf("%0d mem_poke call(s), expected %0d",
                                            imp.n_poke, tot[0] + tot[1]))
        if (entry == "wb_dma_c::desc_claimed_a") check_descs(imp);
    endtask

    // The descriptor list the engine wrote (wb_dma.par_xfer=desc): two descriptors
    // from the first word written, linked by `next`, the last with EOL, every
    // word in the DUT's RAM as written, and none of the list, its two pieces
    // of source and destination, or the channels' copies overlapping another.
    function void check_descs(wb_dma_par_xfer_imp imp);
        longint unsigned lo[$], hi[$];
        longint unsigned d;
        int              n;
        if (imp.ram_order.size() == 0) begin
            `uvm_error("PARXFER", "no descriptor written")
            return;
        end
        foreach (imp.ram_w[a]) begin
            bit [31:0] w = model.mem(a[15]).peek(a);
            if (w !== imp.ram_w[a])
                `uvm_error("PARXFER", $sformatf("RAM word 0x%0h is 0x%08h, written 0x%08h",
                                                a, w, imp.ram_w[a]))
        end
        d = imp.ram_order[0];
        while (d != 0 && n < 4) begin
            bit [31:0] csr = imp.ram_w[d];
            int        nw  = csr[11:0];
            lo.push_back(d);                 hi.push_back(d + 16);
            lo.push_back(imp.ram_w[d + 4]); hi.push_back(imp.ram_w[d + 4] + 4*nw);
            lo.push_back(imp.ram_w[d + 8]); hi.push_back(imp.ram_w[d + 8] + 4*nw);
            `uvm_info("PARXFER", $sformatf("desc 0x%0h: %0d words 0x%0h -> 0x%0h eol=%0d next=0x%0h",
                d, nw, imp.ram_w[d + 4], imp.ram_w[d + 8], csr[20], imp.ram_w[d + 12]), UVM_LOW)
            n++;
            if (csr[20]) break;
            d = imp.ram_w[d + 12];
        end
        if (n != 2 || !imp.ram_w[d][20])
            `uvm_error("PARXFER", $sformatf("descriptor list: %0d descriptor(s), last EOL=%0d",
                                            n, imp.ram_w[d][20]))
        // Each descriptor's 16 bytes are one range; each channel's copy adds two.
        for (int i = 0; i < 2; i++) begin
            lo.push_back(src[i]); hi.push_back(src[i] + 4*tot[i]);
            lo.push_back(dst[i]); hi.push_back(dst[i] + 4*tot[i]);
        end
        // The two pieces of one buffer are adjacent, not overlapping, and the
        // two descriptors are adjacent in one claim.
        foreach (lo[i]) for (int j = i + 1; j < lo.size(); j++)
            if (lo[i] < hi[j] && lo[j] < hi[i])
                `uvm_error("PARXFER", $sformatf("overlap: [0x%0h,0x%0h) and [0x%0h,0x%0h)",
                                                lo[i], hi[i], lo[j], hi[j]))
    endfunction
endclass
