"""Register value and group classes."""


from .wb_dma_regs_pkg import (
    wb_dma_csr_s,
    wb_dma_sz_s,
    wb_dma_addr_s,
    wb_dma_amask_s,
    wb_dma_descptr_s,
    wb_dma_swptr_s,
    wb_dma_gcsr_s,
    wb_dma_intmsk_s,
    wb_dma_intsrc_s,
    wb_dma_ch_regs_c,
    wb_dma_regs_c,
)


__all__ = (
    "wb_dma_csr_s", "wb_dma_sz_s", "wb_dma_addr_s", "wb_dma_amask_s",
    "wb_dma_descptr_s", "wb_dma_swptr_s", "wb_dma_gcsr_s", "wb_dma_intmsk_s",
    "wb_dma_intsrc_s", "wb_dma_ch_regs_c", "wb_dma_regs_c",
)
