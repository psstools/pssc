"""Component `wb_dma_c`."""


from __future__ import annotations

from ._rt import pss_error as _pss_error
from .types import wb_dma_int_bank_e, wb_dma_desc_s
from .regs.wb_dma_regs_pkg import (
    wb_dma_csr_s,
    wb_dma_sz_s,
    wb_dma_addr_s,
    wb_dma_amask_s,
    wb_dma_descptr_s,
    wb_dma_swptr_s,
    wb_dma_gcsr_s,
    wb_dma_intmsk_s,
    wb_dma_intsrc_s,
    wb_dma_regs_c,
)
from .api import WbDmaImportApi
from .wb_dma_ch import WbDmaCh


class WbDma(object):
    """The MMIO operation model for the WISHBONE DMA/Bridge core (§3,
    ``dma_mmio_c`` in the operation-model document).

    This component holds the engine-GLOBAL operations -- PAUSE, interrupt
    routing, descriptor authoring. Everything per-channel is on
    :pss:comp:`wb_dma_ch_c`, an array of which it owns.

    Scope (§1): everything the processor reaches by load/store. The per-channel
    hardware handshake's participant is the PERIPHERAL, so its model sits with
    the environment (``tests/pss/wb_dma_hs_c.pss``). The WISHBONE masters are
    device-driven and out of scope; so is descriptor FETCHING, though descriptor
    AUTHORING is here, because the processor initiates it.

    Deliberately absent:

    * **bulk buffer access** -- the test writer already has a path to memory
      (``read32``/``write32``); filling a source region and checking a
      destination region are not operations of this model.
    * **bus-error injection** -- it belongs to whatever component can drive
      ``err_i``. A DMA-error-reaction test is a composition of two operation
      models, not a wider version of this one (§5.1).
    * **bridge_access** -- the pass-through path is reachable only with a target
      on the far interface; omitted by review decision.
    """

    def __init__(self, imports: WbDmaImportApi, base):
        self._imports = imports
        self._pss_base_regs = 0
        self.regs = wb_dma_regs_c(self._imports, self._pss_base_regs)
        self.num_ch = 4
        self.pri_levels = 4
        self.ch = [None] * 4
        self._pss_base_regs = base; self.regs.set_handle(self._pss_base_regs)
        for i in range(4):
            self.ch[i] = WbDmaCh(self._imports, i, (base + (0x20 + 0x20 * i)))

    # ----- Register accessors, offsets folded. -----
    def regs_csr_addr(self):
        """Address of `regs.csr`."""
        return self._pss_base_regs + 0x0
    async def regs_csr_read_val(self):
        return await self._imports.read32(self.regs_csr_addr())
    async def regs_csr_write_val(self, value):
        await self._imports.write32(self.regs_csr_addr(), value)
    async def regs_csr_read(self):
        raw = await self.regs_csr_read_val()
        return wb_dma_gcsr_s.unpack(raw)
    async def regs_csr_write(self, value):
        await self.regs_csr_write_val(value.pack())
    async def regs_csr_write_val_masked(self, mask, val):
        cur = await self.regs_csr_read_val()
        await self.regs_csr_write_val((cur & ~mask) | (val & mask))
    def regs_int_msk_a_addr(self):
        """Address of `regs.int_msk_a`."""
        return self._pss_base_regs + 0x4
    async def regs_int_msk_a_read_val(self):
        return await self._imports.read32(self.regs_int_msk_a_addr())
    async def regs_int_msk_a_write_val(self, value):
        await self._imports.write32(self.regs_int_msk_a_addr(), value)
    async def regs_int_msk_a_read(self):
        raw = await self.regs_int_msk_a_read_val()
        return wb_dma_intmsk_s.unpack(raw)
    async def regs_int_msk_a_write(self, value):
        await self.regs_int_msk_a_write_val(value.pack())
    async def regs_int_msk_a_write_val_masked(self, mask, val):
        cur = await self.regs_int_msk_a_read_val()
        await self.regs_int_msk_a_write_val((cur & ~mask) | (val & mask))
    def regs_int_msk_b_addr(self):
        """Address of `regs.int_msk_b`."""
        return self._pss_base_regs + 0x8
    async def regs_int_msk_b_read_val(self):
        return await self._imports.read32(self.regs_int_msk_b_addr())
    async def regs_int_msk_b_write_val(self, value):
        await self._imports.write32(self.regs_int_msk_b_addr(), value)
    async def regs_int_msk_b_read(self):
        raw = await self.regs_int_msk_b_read_val()
        return wb_dma_intmsk_s.unpack(raw)
    async def regs_int_msk_b_write(self, value):
        await self.regs_int_msk_b_write_val(value.pack())
    async def regs_int_msk_b_write_val_masked(self, mask, val):
        cur = await self.regs_int_msk_b_read_val()
        await self.regs_int_msk_b_write_val((cur & ~mask) | (val & mask))
    def regs_int_src_a_addr(self):
        """Address of `regs.int_src_a`."""
        return self._pss_base_regs + 0xc
    async def regs_int_src_a_read_val(self):
        return await self._imports.read32(self.regs_int_src_a_addr())
    async def regs_int_src_a_read(self):
        raw = await self.regs_int_src_a_read_val()
        return wb_dma_intsrc_s.unpack(raw)
    def regs_int_src_b_addr(self):
        """Address of `regs.int_src_b`."""
        return self._pss_base_regs + 0x10
    async def regs_int_src_b_read_val(self):
        return await self._imports.read32(self.regs_int_src_b_addr())
    async def regs_int_src_b_read(self):
        raw = await self.regs_int_src_b_read_val()
        return wb_dma_intsrc_s.unpack(raw)
    def regs_bank_csr_addr(self, i0):
        """Address of `regs.bank.csr`."""
        return self._pss_base_regs + 0x20 + i0 * 0x20
    async def regs_bank_csr_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_csr_addr(i0))
    async def regs_bank_csr_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_csr_addr(i0), value)
    async def regs_bank_csr_read(self, i0):
        raw = await self.regs_bank_csr_read_val(i0)
        return wb_dma_csr_s.unpack(raw)
    async def regs_bank_csr_write(self, i0, value):
        await self.regs_bank_csr_write_val(i0, value.pack())
    async def regs_bank_csr_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_csr_read_val(i0)
        await self.regs_bank_csr_write_val(i0, (cur & ~mask) | (val & mask))
    def regs_bank_sz_addr(self, i0):
        """Address of `regs.bank.sz`."""
        return self._pss_base_regs + 0x24 + i0 * 0x20
    async def regs_bank_sz_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_sz_addr(i0))
    async def regs_bank_sz_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_sz_addr(i0), value)
    async def regs_bank_sz_read(self, i0):
        raw = await self.regs_bank_sz_read_val(i0)
        return wb_dma_sz_s.unpack(raw)
    async def regs_bank_sz_write(self, i0, value):
        await self.regs_bank_sz_write_val(i0, value.pack())
    async def regs_bank_sz_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_sz_read_val(i0)
        await self.regs_bank_sz_write_val(i0, (cur & ~mask) | (val & mask))
    def regs_bank_adr0_addr(self, i0):
        """Address of `regs.bank.adr0`."""
        return self._pss_base_regs + 0x28 + i0 * 0x20
    async def regs_bank_adr0_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_adr0_addr(i0))
    async def regs_bank_adr0_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_adr0_addr(i0), value)
    async def regs_bank_adr0_read(self, i0):
        raw = await self.regs_bank_adr0_read_val(i0)
        return wb_dma_addr_s.unpack(raw)
    async def regs_bank_adr0_write(self, i0, value):
        await self.regs_bank_adr0_write_val(i0, value.pack())
    async def regs_bank_adr0_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_adr0_read_val(i0)
        await self.regs_bank_adr0_write_val(i0, (cur & ~mask) | (val & mask))
    def regs_bank_am0_addr(self, i0):
        """Address of `regs.bank.am0`."""
        return self._pss_base_regs + 0x2c + i0 * 0x20
    async def regs_bank_am0_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_am0_addr(i0))
    async def regs_bank_am0_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_am0_addr(i0), value)
    async def regs_bank_am0_read(self, i0):
        raw = await self.regs_bank_am0_read_val(i0)
        return wb_dma_amask_s.unpack(raw)
    async def regs_bank_am0_write(self, i0, value):
        await self.regs_bank_am0_write_val(i0, value.pack())
    async def regs_bank_am0_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_am0_read_val(i0)
        await self.regs_bank_am0_write_val(i0, (cur & ~mask) | (val & mask))
    def regs_bank_adr1_addr(self, i0):
        """Address of `regs.bank.adr1`."""
        return self._pss_base_regs + 0x30 + i0 * 0x20
    async def regs_bank_adr1_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_adr1_addr(i0))
    async def regs_bank_adr1_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_adr1_addr(i0), value)
    async def regs_bank_adr1_read(self, i0):
        raw = await self.regs_bank_adr1_read_val(i0)
        return wb_dma_addr_s.unpack(raw)
    async def regs_bank_adr1_write(self, i0, value):
        await self.regs_bank_adr1_write_val(i0, value.pack())
    async def regs_bank_adr1_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_adr1_read_val(i0)
        await self.regs_bank_adr1_write_val(i0, (cur & ~mask) | (val & mask))
    def regs_bank_am1_addr(self, i0):
        """Address of `regs.bank.am1`."""
        return self._pss_base_regs + 0x34 + i0 * 0x20
    async def regs_bank_am1_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_am1_addr(i0))
    async def regs_bank_am1_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_am1_addr(i0), value)
    async def regs_bank_am1_read(self, i0):
        raw = await self.regs_bank_am1_read_val(i0)
        return wb_dma_amask_s.unpack(raw)
    async def regs_bank_am1_write(self, i0, value):
        await self.regs_bank_am1_write_val(i0, value.pack())
    async def regs_bank_am1_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_am1_read_val(i0)
        await self.regs_bank_am1_write_val(i0, (cur & ~mask) | (val & mask))
    def regs_bank_desc_addr(self, i0):
        """Address of `regs.bank.desc`."""
        return self._pss_base_regs + 0x38 + i0 * 0x20
    async def regs_bank_desc_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_desc_addr(i0))
    async def regs_bank_desc_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_desc_addr(i0), value)
    async def regs_bank_desc_read(self, i0):
        raw = await self.regs_bank_desc_read_val(i0)
        return wb_dma_descptr_s.unpack(raw)
    async def regs_bank_desc_write(self, i0, value):
        await self.regs_bank_desc_write_val(i0, value.pack())
    async def regs_bank_desc_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_desc_read_val(i0)
        await self.regs_bank_desc_write_val(i0, (cur & ~mask) | (val & mask))
    def regs_bank_swptr_addr(self, i0):
        """Address of `regs.bank.swptr`."""
        return self._pss_base_regs + 0x3c + i0 * 0x20
    async def regs_bank_swptr_read_val(self, i0):
        return await self._imports.read32(self.regs_bank_swptr_addr(i0))
    async def regs_bank_swptr_write_val(self, i0, value):
        await self._imports.write32(self.regs_bank_swptr_addr(i0), value)
    async def regs_bank_swptr_read(self, i0):
        raw = await self.regs_bank_swptr_read_val(i0)
        return wb_dma_swptr_s.unpack(raw)
    async def regs_bank_swptr_write(self, i0, value):
        await self.regs_bank_swptr_write_val(i0, value.pack())
    async def regs_bank_swptr_write_val_masked(self, i0, mask, val):
        cur = await self.regs_bank_swptr_read_val(i0)
        await self.regs_bank_swptr_write_val(i0, (cur & ~mask) | (val & mask))

    # ----- Sub-component access. -----
    def ch_size(self):
        return 4
    def ch_at(self, i):
        return self.ch[i]

    async def configure_interrupt_routing(self, bank, channel_mask):
        """Route a set of channels to one of the two aggregate interrupt outputs.

        *§3.2 group 2, configuration.* Completes when INT_MSK_A/B has been
        updated; waits for nothing.

        The two banks are independent aggregate outputs, and a channel may be
        routed to both. ``channel_mask`` stays a bit vector rather than becoming
        a channel list because it genuinely is one: bit N routes channel N.

        **A hard prerequisite for every end-to-end operation, enforced by
        deadlock** on the event-wait profile. Completion IS the interrupt, so a
        test that routes nothing raises no interrupt, nothing calls
        ``notify_irq()``, and the first wait blocks forever. Routing at least one
        channel in a bank keeps the whole test alive, because ``notify_irq()``
        posts to every channel blind. That is intended: a hang is a more honest
        result than a green test whose completion path was never exercised.

        :param bank:         which aggregate output to program
        :param channel_mask: bit N routes channel N
        """
        vec = wb_dma_intmsk_s()
        vec.ch = channel_mask
        _subject = bank
        if _subject == wb_dma_int_bank_e.WB_DMA_INT_A:
            await self.regs.int_msk_a.write(vec)
        elif _subject == wb_dma_int_bank_e.WB_DMA_INT_B:
            await self.regs.int_msk_b.write(vec)
        else:
            _pss_error('configure_interrupt_routing: unmatched match subject' + " (%r)" % (_subject,))

    async def notify_irq(self):
        for i in range(4):
            self.ch[i].wake.try_put(1)

    async def pause_engine(self, pause):
        """Pause or un-pause the whole engine, and wait until it has taken effect.

        *§3.2 group 2, configuration.* Global, not per-channel.

        Completes when a readback of ``CSR.PAUSE`` matches the requested value.
        The engine only pauses after the CURRENT transfer completes, so the write
        and the state change are NOT simultaneous -- which is the entire reason
        this is an operation rather than a register write, and the clearest small
        illustration of the blocking rule: the operation is not done when the
        store retires.

        It waits for that readback, and is the one wait in this model with no
        interrupt behind it -- in a real driver, a retry or timer loop rather than
        an ISR wake. The global CSR is not read-to-clear, so unlike the channel
        CSR this poll is genuinely side-effect-free and may run any number of
        times.

        :param pause: 1 to pause, 0 to resume
        """
        gcsr = wb_dma_gcsr_s()
        gcsr.pause = pause
        await self.regs.csr.write(gcsr)
        while True:
            gcsr = await self.regs.csr.read()
            if gcsr.pause == pause:
                break
            await self._imports.yield_()

    async def read_descriptor_residual(self, desc_ptr):
        """Read back how much of a descriptor's transfer actually moved.

        *§3.2 group 3, configuration.* Completes when DESC_CSR has been loaded
        back from memory and decoded; waits for nothing.

        A device-specific decode, not a memory service -- the same rationale that
        keeps ``write_descriptor()`` in this model. Only meaningful when SZ_WB is
        set in the channel CSR and the descriptor was cut short by
        ``skip_to_next_descriptor()``. This is how software learns how much of a
        variable-length payload actually moved, which is the whole point of §3.9.

        .. note::
           Open question (§6.1): §3.9 says the remaining BYTES are written back,
           into a field Table 1 defines as a 12-bit WORD count. One of the two is
           wrong. This returns the raw field and lets the caller decide.

        :param desc_ptr: the descriptor whose control word is read back
        """
        desc_csr = 0
        desc_csr = await self._imports.read32(desc_ptr)
        return (desc_csr & 0xfff)

    async def write_descriptor(self, at, prev, desc):
        """Write one external descriptor into memory and link it to its predecessor.

        *§3.2 group 3, configuration.* Completes when the descriptor is in memory
        at ``at``, terminated (DESC_NEXT zero), and ``prev`` -- if there is one --
        points at it. Waits for nothing. Returns a handle to the slot immediately
        after ``at``, i.e. the natural place for the next descriptor, so a caller
        can build a list in place one link at a time.

        This is DEVICE KNOWLEDGE written through a memory path, not a path to
        memory: the next-pointer linkage and the EOL rule are the operation, the
        layout is declared by :pss:struct:`wb_dma_desc_s`, and ``write32`` is
        merely how it lands. That is what makes it an operation where a generic
        ``write_buffer()`` would not be.

        ``at`` must be reachable from interface 0: descriptors are fetched from
        IF0 regardless of which interface the DATA moves on (§3.3).

        :param at:   where this descriptor goes
        :param prev: the descriptor to link from; null/zero means "head of list"
        :param desc: the descriptor contents; the caller's copy is not modified
        """
        d = wb_dma_desc_s()
        csr_word = 0
        # Deep copy: `desc` is the caller's struct (aggregates pass by handle)
        # and we terminate this link ourselves.
        d._pss_assign(desc)
        d.next = 0
        # This block is one call -- write_struct(at, d) -- once read_struct /
        # write_struct land; they are commented out of the front end's
        # addr_reg_pkg ("TODO: generic type"). wb_dma_desc_s already declares
        # the packed layout, so nothing here adds information.
        csr_word = d.csr.tot_sz
        csr_word |= d.csr.dst_sel << 16
        csr_word |= d.csr.src_sel << 17
        csr_word |= d.csr.inc_dst << 18
        csr_word |= d.csr.inc_src << 19
        csr_word |= d.csr.eol << 20
        await self._imports.write32(at, csr_word)
        await self._imports.write32((at + 4), d.adr0)
        await self._imports.write32((at + 8), d.adr1)
        await self._imports.write32((at + 12), d.next)
        # Extend the list. The check is on the resolved address rather than a
        # handle comparison, because an address handle is opaque and not
        # usefully comparable.
        if prev != 0:
            await self._imports.write32((prev + 12), (at & 0xffffffff))
        return (at + 16)
