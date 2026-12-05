"""Enums and structs of `wb_dma`."""


from __future__ import annotations

from ._rt import Struct as _Struct


# ----- Data types used by the export API. -----
class wb_dma_int_bank_e(object):
    WB_DMA_INT_A = 0
    WB_DMA_INT_B = 1

class wb_dma_status_e(object):
    WB_DMA_DONE = 0
    WB_DMA_ERROR = 1
    WB_DMA_PENDING = 2

class wb_dma_if_e(object):
    WB_DMA_IF0 = 0
    WB_DMA_IF1 = 1

class wb_dma_mode_e(object):
    WB_DMA_SOFTWARE = 0
    WB_DMA_HW_HANDSHAKE = 1

class packed_s(_Struct):
    """Base type for structs with bit-packed fields"""

    __slots__ = ()
    FIELDS = ()

class wb_dma_desc_csr_s(packed_s):
    """The control word of one external (linked-list) descriptor
    (§3.3 Figure 6 / Table 1).

    A packed struct whose declaration order IS the bit numbering,
    LITTLE_ENDIAN -- this is the MEMORY LAYOUT, not a decoded view, so
    ``write_descriptor()`` places fields rather than composing them.

    The interface selects are plain bits rather than
    :pss:enum:`wb_dma_if_e` because a packed struct may only hold an enum
    that has a base type, and the front end does not parse enum base types.
    0 = IF0, 1 = IF1.

    :group: Structures
    """

    __slots__ = (
        "tot_sz", "reserved0", "dst_sel", "src_sel", "inc_dst", "inc_src",
        "eol", "reserved1",
    )
    FIELDS = (
        "tot_sz", "reserved0", "dst_sel", "src_sel", "inc_dst", "inc_src",
        "eol", "reserved1",
    )

class wb_dma_desc_s(packed_s):
    """One external (linked-list) descriptor, as it sits in memory.

    A descriptor carries a strict SUBSET of the channel CSR: mode, priority,
    ARS, the address masks and CHK_SZ are not in it and stay whatever the
    channel registers hold. That is why ``transfer_list()`` depends on a
    prior ``configure_channel()``.

    :group: Structures
    """

    __slots__ = ("csr", "adr0", "adr1", "next")
    FIELDS = ("csr", "adr0", "adr1", "next")

    def _pss_defaults(self):
        super()._pss_defaults()
        self.csr = wb_dma_desc_csr_s()

class wb_dma_ch_caps_s(_Struct):
    """Build-time per-channel capabilities (RTL ``chN_conf``).

    Modelled because they change WHICH OPERATIONS ARE LEGAL on a channel: an
    absent capability makes the corresponding control bit SILENTLY IGNORED by
    hardware rather than raising an error (App. A), so a test that programs
    ARS on a channel built without it gets no error and no auto-restart.

    Set on ``wb_dma_ch_c.caps`` from an init exec, and read by the operations
    to decide what they will attempt.

    :group: Structures
    """

    __slots__ = ("present", "ars", "ed", "cbuf")
    FIELDS = ("present", "ars", "ed", "cbuf")

    def _pss_defaults(self):
        super()._pss_defaults()
        self.present = True
        self.ars = True
        self.ed = True
        self.cbuf = True

class wb_dma_ch_cfg_s(_Struct):
    """Everything ``configure_channel()`` programs into a channel's register
    bank (§3.2, ``chan_cfg_s``).

    Fields that land directly on a CSR bit are declared ``bit`` rather than
    ``bool`` so the operation code can assign them into the register-value
    struct without a conversion; the trailing comment names the bit.

    Deliberately NOT in here: anything the DMA drives itself, and anything
    belonging to the test writer's own memory path. Filling the source region
    and checking the destination region are plain memory accesses, not part
    of the transfer's configuration.

    :group: Structures
    """

    __slots__ = (
        "src", "dst", "src_mask", "dst_mask", "tot_sz", "chk_sz", "src_if",
        "dst_if", "inc_src", "inc_dst", "mode", "prio", "auto_restart",
        "hw_restart_en", "sz_wb", "int_on_done", "int_on_err", "int_on_chunk",
    )
    FIELDS = (
        "src", "dst", "src_mask", "dst_mask", "tot_sz", "chk_sz", "src_if",
        "dst_if", "inc_src", "inc_dst", "mode", "prio", "auto_restart",
        "hw_restart_en", "sz_wb", "int_on_done", "int_on_err", "int_on_chunk",
    )

    def _pss_defaults(self):
        super()._pss_defaults()
        self.src_if = wb_dma_if_e.WB_DMA_IF0
        self.dst_if = wb_dma_if_e.WB_DMA_IF0
        self.mode = wb_dma_mode_e.WB_DMA_SOFTWARE
