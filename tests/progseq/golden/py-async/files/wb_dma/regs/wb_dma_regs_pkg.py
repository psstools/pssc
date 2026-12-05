"""Register value and group classes."""


from __future__ import annotations

from .._rt import (
    GroupArray,
    Reg,
    AsyncRegGroup as RegGroup,
    RegValue as _RegValue,
)


class wb_dma_csr_s(_RegValue):
    """wb_dma_regs.bank[].csr"""

    __slots__ = (
        "ch_en", "dst_sel", "src_sel", "inc_dst", "inc_src", "mode", "ars",
        "use_ed", "sz_wb", "stop", "busy", "done", "err", "prio", "rest_en",
        "ine_err", "ine_done", "ine_chk_done", "int_err", "int_done",
        "int_chk_done", "rsvd_23",
    )
    BITS = 32
    LAYOUT = (
        ("ch_en", 0, 1),   # [0] sw=rw hw=r reset=0x0
        ("dst_sel", 1, 1),   # [1] sw=rw hw=r reset=0x0
        ("src_sel", 2, 1),   # [2] sw=rw hw=r reset=0x0
        ("inc_dst", 3, 1),   # [3] sw=rw hw=r reset=0x0
        ("inc_src", 4, 1),   # [4] sw=rw hw=r reset=0x0
        ("mode", 5, 1),   # [5] sw=rw hw=r reset=0x0
        ("ars", 6, 1),   # [6] sw=rw hw=r reset=0x0
        ("use_ed", 7, 1),   # [7] sw=rw hw=r reset=0x0
        ("sz_wb", 8, 1),   # [8] sw=rw hw=r reset=0x0
        ("stop", 9, 1),   # [9] sw=w hw=r reset=0x0
        ("busy", 10, 1),   # [10] sw=r hw=w
        ("done", 11, 1),   # [11] sw=r hw=w
        ("err", 12, 1),   # [12] sw=r hw=w
        ("prio", 13, 3),   # [15:13] sw=rw hw=r reset=0x0
        ("rest_en", 16, 1),   # [16] sw=rw hw=r reset=0x0
        ("ine_err", 17, 1),   # [17] sw=rw hw=r reset=0x0
        ("ine_done", 18, 1),   # [18] sw=rw hw=r reset=0x0
        ("ine_chk_done", 19, 1),   # [19] sw=rw hw=r reset=0x0
        ("int_err", 20, 1),   # [20] sw=r hw=w reset=0x0 dropped: onread=rclr, intr, enable
        ("int_done", 21, 1),   # [21] sw=r hw=w reset=0x0 dropped: onread=rclr, intr, enable
        ("int_chk_done", 22, 1),   # [22] sw=r hw=w reset=0x0 dropped: onread=rclr, intr, enable
        ("rsvd_23", 23, 9),   # [31:23] reserved
    )


class wb_dma_sz_s(_RegValue):
    """wb_dma_regs.bank[].sz"""

    __slots__ = ("tot_sz", "rsvd_12", "chk_sz", "rsvd_25")
    BITS = 32
    LAYOUT = (
        ("tot_sz", 0, 12),   # [11:0] sw=rw hw=r
        ("rsvd_12", 12, 4),   # [15:12] reserved
        ("chk_sz", 16, 9),   # [24:16] sw=rw hw=r
        ("rsvd_25", 25, 7),   # [31:25] reserved
    )


class wb_dma_addr_s(_RegValue):
    """wb_dma_regs.bank[].adr0 (+1 more)"""

    __slots__ = ("addr",)
    BITS = 32
    LAYOUT = (
        ("addr", 0, 32),   # [31:0] sw=rw hw=r
    )


class wb_dma_amask_s(_RegValue):
    """wb_dma_regs.bank[].am0 (+1 more)"""

    __slots__ = ("mask",)
    BITS = 32
    LAYOUT = (
        ("mask", 0, 32),   # [31:0] sw=rw hw=r reset=0xfffffffc
    )


class wb_dma_descptr_s(_RegValue):
    """wb_dma_regs.bank[].desc"""

    __slots__ = ("ptr",)
    BITS = 32
    LAYOUT = (
        ("ptr", 0, 32),   # [31:0] sw=rw hw=rw
    )


class wb_dma_swptr_s(_RegValue):
    """wb_dma_regs.bank[].swptr"""

    __slots__ = ("ptr", "en")
    BITS = 32
    LAYOUT = (
        ("ptr", 0, 31),   # [30:0] sw=rw hw=r reset=0x0
        ("en", 31, 1),   # [31] sw=rw hw=r reset=0x0
    )


class wb_dma_gcsr_s(_RegValue):
    """wb_dma_regs.csr"""

    __slots__ = ("pause", "rsvd_1")
    BITS = 32
    LAYOUT = (
        ("pause", 0, 1),   # [0] sw=rw hw=r reset=0x0
        ("rsvd_1", 1, 31),   # [31:1] reserved
    )


class wb_dma_intmsk_s(_RegValue):
    """wb_dma_regs.int_msk_a (+1 more)"""

    __slots__ = ("ch", "rsvd_31")
    BITS = 32
    LAYOUT = (
        ("ch", 0, 31),   # [30:0] sw=rw hw=r reset=0x0
        ("rsvd_31", 31, 1),   # [31] reserved
    )


class wb_dma_intsrc_s(_RegValue):
    """wb_dma_regs.int_src_a (+1 more)"""

    __slots__ = ("ch", "rsvd_31")
    BITS = 32
    LAYOUT = (
        ("ch", 0, 31),   # [30:0] sw=r hw=w reset=0x0
        ("rsvd_31", 31, 1),   # [31] reserved
    )


class wb_dma_ch_regs_c(RegGroup):
    """wb_dma_regs.bank[]"""

    csr = Reg("csr", 0x0, 32, wb_dma_csr_s, "READWRITE")   # wb_dma_ch_regs_c.csr @ 0x0
    sz = Reg("sz", 0x4, 32, wb_dma_sz_s, "READWRITE")   # wb_dma_ch_regs_c.sz @ 0x4
    adr0 = Reg("adr0", 0x8, 32, wb_dma_addr_s, "READWRITE")   # wb_dma_ch_regs_c.adr0 @ 0x8
    am0 = Reg("am0", 0xc, 32, wb_dma_amask_s, "READWRITE")   # wb_dma_ch_regs_c.am0 @ 0xc
    adr1 = Reg("adr1", 0x10, 32, wb_dma_addr_s, "READWRITE")   # wb_dma_ch_regs_c.adr1 @ 0x10
    am1 = Reg("am1", 0x14, 32, wb_dma_amask_s, "READWRITE")   # wb_dma_ch_regs_c.am1 @ 0x14
    desc = Reg("desc", 0x18, 32, wb_dma_descptr_s, "READWRITE")   # wb_dma_ch_regs_c.desc @ 0x18
    swptr = Reg("swptr", 0x1c, 32, wb_dma_swptr_s, "READWRITE")   # wb_dma_ch_regs_c.swptr @ 0x1c


class wb_dma_regs_c(RegGroup):
    """wb_dma_regs"""

    csr = Reg("csr", 0x0, 32, wb_dma_gcsr_s, "READWRITE")   # wb_dma_regs_c.csr @ 0x0
    int_msk_a = Reg("int_msk_a", 0x4, 32, wb_dma_intmsk_s, "READWRITE")   # wb_dma_regs_c.int_msk_a @ 0x4
    int_msk_b = Reg("int_msk_b", 0x8, 32, wb_dma_intmsk_s, "READWRITE")   # wb_dma_regs_c.int_msk_b @ 0x8
    int_src_a = Reg("int_src_a", 0xc, 32, wb_dma_intsrc_s, "READONLY")   # wb_dma_regs_c.int_src_a @ 0xc
    int_src_b = Reg("int_src_b", 0x10, 32, wb_dma_intsrc_s, "READONLY")   # wb_dma_regs_c.int_src_b @ 0x10
    bank = GroupArray(wb_dma_ch_regs_c, 0x20, 4, 0x20)   # wb_dma_regs_c.bank @ 0x20 + i*0x20, [4]
