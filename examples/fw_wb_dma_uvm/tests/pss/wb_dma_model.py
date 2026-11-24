"""Lane S3, Python-model column: a register-level model of the WB DMA core.

    pssc test @model.f . --platform py:wb_dma_model:WbDmaModel -k par_xfer_model

Each channel's registers sit at core offset 0x20*(ch+1) (csr, sz, adr0, am0,
adr1, am1); the core's int_msk_a/int_msk_b at 0x4/0x8. Writing a csr with
CH_EN set runs the transfer at once: tot_sz words from adr0 on the source
interface (csr SRC_SEL) to adr1 on the destination one (csr DST_SEL), the
address stepping by 4 when INC_SRC/INC_DST is set; then DONE is set and
CH_EN cleared, as the RTL does at the end of a single transfer. The two
interfaces are word memories (``ifmem[0]``, ``ifmem[1]``) preloaded with a
pattern; each transfer is kept in ``copies`` and reported by ``message``.
"""
from typing import Dict, List, Tuple

import pssc.testing.vm as pv

CH_EN, DST_SEL, SRC_SEL, INC_DST, INC_SRC = 1 << 0, 1 << 1, 1 << 2, 1 << 3, 1 << 4
BUSY, DONE, ERR = 1 << 10, 1 << 11, 1 << 12
#: csr bits software cannot write (busy, done, err, int_done, int_chk_done,
#: int_err) and STOP (write-only, reads 0)
HW_BITS = BUSY | DONE | ERR | (0x7 << 20)
STOP = 1 << 9
N_CH = 4


class WbDmaModel(pv.Platform):
    """The DMA core at ``BASE``; any other address is plain memory."""

    BASE = 0x1000_0000
    SPAN = 0x20 * (N_CH + 1)

    def __init__(self):
        super().__init__()
        self.regs: Dict[int, int] = {}          # core offset -> value
        self.ifmem: List[Dict[int, int]] = [{}, {}]
        self.copies: List[Tuple[int, int, int, int, int, int]] = []

    # ---- the pssunit platform double: where the device is ----
    def base(self, name: str) -> int:
        return self.BASE

    # ---- the interfaces' memories ----
    @staticmethod
    def pattern(sel: int, addr: int) -> int:
        """What word ``addr`` of interface ``sel`` holds before any copy."""
        return ((sel + 1) << 28 | addr * 0x9E37) & 0xFFFF_FFFF

    def word(self, sel: int, addr: int) -> int:
        return self.ifmem[sel].get(addr, self.pattern(sel, addr))

    # ---- the back door to the bench's RAMs (pssunit mem_poke/mem_peek) ----
    #: interface -> (base, size), as the bench maps them (src/pss-env/wb_dma_mem_map.pss)
    RAMS = ((0x10000, 0x8000), (0x18000, 0x8000))

    def ram(self, addr: int) -> int:
        """The interface whose RAM holds ``addr``."""
        for sel, (lo, size) in enumerate(self.RAMS):
            if lo <= addr < lo + size:
                return sel
        raise ValueError("wb_dma_model: 0x%x is in neither RAM" % addr)

    def mem_poke(self, addr: int, value: int, width: int = 32) -> None:
        sel = self.ram(addr)
        self._check_free(sel, addr, addr + width // 8, "mem_poke")
        self.ifmem[sel][addr] = value & 0xFFFF_FFFF

    def mem_peek(self, addr: int, width: int = 32) -> int:
        return self.word(self.ram(addr), addr)

    def _check_free(self, sel: int, lo: int, hi: int, what: str) -> None:
        """The sanitizer: nothing may touch a buffer an earlier copy of this
        run read or wrote (the copies a test makes run at once)."""
        for ch, n, ssel, src, dsel, dst in self.copies:
            for side, bsel, b in (("source", ssel, src), ("destination", dsel, dst)):
                if bsel == sel and lo < b + 4 * n and b < hi:
                    raise AssertionError(
                        "wb_dma_model: %s if%d:[0x%x, 0x%x) overlaps ch%d's "
                        "%s [0x%x, 0x%x)" % (what, sel, lo, hi, ch, side, b,
                                             b + 4 * n))

    # ---- bus ----
    def _offset(self, addr: int):
        off = addr - self.BASE
        return off if 0 <= off < self.SPAN else None

    def _read(self, width: int, addr: int) -> int:
        off = self._offset(addr)
        if off is None:
            return super()._read(width, addr)
        v = self.regs.get(off & ~3, 0)
        self.log.append(("read", width, addr, v))
        return v

    def _write(self, width: int, addr: int, data: int) -> None:
        off = self._offset(addr)
        if off is None:
            return super()._write(width, addr, data)
        data &= (1 << width) - 1
        off &= ~3
        self.log.append(("write", width, addr, data))
        ch, reg = off // 0x20 - 1, off % 0x20
        if ch < 0 or reg != 0:
            self.regs[off] = data
            return
        old = self.regs.get(off, 0)
        csr = (data & ~(HW_BITS | STOP)) | (old & HW_BITS)
        if data & CH_EN:
            csr = self._transfer(ch, csr)
        self.regs[off] = csr

    def _transfer(self, ch: int, csr: int) -> int:
        """Run channel ``ch``'s single transfer; the csr it leaves."""
        bank = 0x20 * (ch + 1)
        n = self.regs.get(bank + 0x4, 0) & 0xFFF
        src, dst = self.regs.get(bank + 0x8, 0), self.regs.get(bank + 0x10, 0)
        ssel, dsel = int(bool(csr & SRC_SEL)), int(bool(csr & DST_SEL))
        sstep = 4 if csr & INC_SRC else 0
        dstep = 4 if csr & INC_DST else 0
        if dstep and sstep:
            self._check_free(ssel, src, src + 4 * n, "ch%d source" % ch)
            self._check_free(dsel, dst, dst + 4 * n, "ch%d destination" % ch)
        words = [self.word(ssel, src + i * sstep) for i in range(n)]
        for i, w in enumerate(words):
            self.ifmem[dsel][dst + i * dstep] = w
        self.copies.append((ch, n, ssel, src, dsel, dst))
        self.message("wb_dma_model: ch%d %d words if%d:0x%x -> if%d:0x%x"
                     % (ch, n, ssel, src, dsel, dst))
        return (csr & ~(CH_EN | BUSY)) | DONE
