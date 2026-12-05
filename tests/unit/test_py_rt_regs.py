"""Register objects in the runtime package (`_rt/regs.py`, `_rt/aio.py`),
alone: hand-written group classes on a `MemoryBus`, checked by the traffic
they make, not by their spelling."""
import asyncio

import pytest

from pssc.share.py._rt import (AsyncMemoryBus, AsyncRegGroup, ExecutorPort,
                               Group, GroupArray, MemoryBus, Reg, RegArray,
                               RegGroup, RegValue)


class ctl_s(RegValue):
    __slots__ = ("en", "mode")
    LAYOUT = (("en", 0, 1), ("mode", 1, 3))


class ch_c(RegGroup):
    ctl = Reg("ctl", 0x0, 32, ctl_s, "READWRITE")
    sts = Reg("sts", 0x4, 32, None, "READONLY")
    go = Reg("go", 0x8, 32, None, "WRITEONLY")
    narrow = Reg("narrow", 0xc, 16, None, "READWRITE", value_bits=12)


class blk_c(RegGroup):
    ch = GroupArray(ch_c, 0x100, 4, 0x20)
    buf = RegArray("buf", 0x0, 32, None, "READWRITE", count=3, stride=8)


class top_c(RegGroup):
    blk = Group(blk_c, 0x1000)
    id = Reg("id", 0x0, 32, None, "READONLY")


def ops(bus):
    return [e for e in bus.log if e[0] != "message"]


def test_each_method_makes_one_access_at_the_folded_address():
    bus = MemoryBus()
    regs = ch_c(bus, base=0x40)
    regs.ctl.write_val(5)
    assert regs.ctl.read_val() == 5
    regs.ctl.write(ctl_s(en=1, mode=2))
    v = regs.ctl.read()
    assert isinstance(v, ctl_s) and (v.en, v.mode) == (1, 2)
    regs.go.write(3)
    assert regs.sts.read() == 0
    assert ops(bus) == [("write", 32, 0x40, 5), ("read", 32, 0x40, 5),
                        ("write", 32, 0x40, 5), ("read", 32, 0x40, 5),
                        ("write", 32, 0x48, 3), ("read", 32, 0x44, 0)]
    assert regs.ctl.addr == 0x40 and regs.go.addr == 0x48


def test_bus_width_is_prim_bits_and_value_bits_is_only_carried():
    bus = MemoryBus()
    regs = ch_c(bus)
    regs.narrow.write_val(0xfff)
    assert ops(bus) == [("write", 16, 0xc, 0xfff)]
    assert ch_c.narrow.bits == 16 and ch_c.narrow.value_bits == 12
    # The runtime masks nothing: the call site converts (phase 6).
    regs.narrow.write_val(0x1fff)
    assert bus.log[-1] == ("write", 16, 0xc, 0x1fff)


def test_write_val_masked_is_one_read_and_one_write():
    bus = MemoryBus()
    bus.mem[0x0] = 0xf0
    regs = ch_c(bus)
    regs.ctl.write_val_masked(0x0f, 0x05)
    assert ops(bus) == [("read", 32, 0x0, 0xf0), ("write", 32, 0x0, 0xf5)]


def test_a_forbidden_direction_is_absent_and_named():
    regs = top_c(MemoryBus(), path="top")
    sts = regs.blk.ch[1].sts
    assert hasattr(sts, "read_val") and not hasattr(sts, "write_val")
    assert not hasattr(sts, "write_val_masked")
    with pytest.raises(AttributeError,
                       match=r"^top\.blk\.ch\[1\]\.sts is READONLY: no write_val$"):
        sts.write_val(1)
    go = regs.blk.ch[0].go
    assert not hasattr(go, "read") and not hasattr(go, "write_val_masked")
    with pytest.raises(AttributeError, match="is WRITEONLY: no read"):
        go.read()
    with pytest.raises(AttributeError, match="no attribute 'nope'"):
        go.nope


def test_array_indices_outside_the_range_are_refused():
    regs = blk_c(MemoryBus())
    with pytest.raises(IndexError):
        regs.buf[3]
    with pytest.raises(IndexError):
        regs.buf[-1]
    with pytest.raises(IndexError):
        regs.ch[4]
    with pytest.raises(IndexError):
        regs.ch[-1]


def test_len_and_iteration_over_register_and_group_arrays():
    regs = blk_c(MemoryBus(), base=0x2000)
    assert len(regs.buf) == 3 and len(regs.ch) == 4
    assert [r.addr for r in regs.buf] == [0x2000, 0x2008, 0x2010]
    assert [c.ctl.addr for c in regs.ch] == [0x2100, 0x2120, 0x2140, 0x2160]


def test_a_parent_set_handle_is_seen_through_a_cached_child():
    bus = MemoryBus()
    regs = top_c(bus)
    ch = regs.blk.ch[2]
    assert regs.blk is regs.blk and regs.blk.ch[2] is ch
    assert ch.sts.addr == 0x1000 + 0x100 + 2 * 0x20 + 4
    regs.set_handle(0x8000_0000)
    assert ch.sts.addr == 0x8000_0000 + 0x1144
    ch.ctl.write_val(1)
    assert bus.log[-1] == ("write", 32, 0x8000_1140, 1)


def test_a_bound_register_is_kept_and_follows_set_handle():
    # Plan 7.4: a bound register is made once per group instance, so its
    # address must be read from the group on each access, not stored.
    bus = MemoryBus()
    regs = top_c(bus)
    sts, buf = regs.blk.ch[2].sts, regs.blk.buf[1]
    assert regs.blk.ch[2].sts is sts and regs.blk.buf[1] is buf
    assert buf.addr == 0x1008
    regs.set_handle(0x8000_0000)
    buf.write_val(3)
    assert bus.log[-1] == ("write", 32, buf.addr, 3)
    assert buf.addr == 0x8000_1008
    assert sts.addr == 0x8000_0000 + 0x1144
    # A cached item is not reached by an index that only hashes like one.
    with pytest.raises(TypeError):
        regs.blk.buf[True]
    with pytest.raises(TypeError):
        regs.blk.ch[True]


def test_a_child_set_handle_is_refused():
    regs = top_c(MemoryBus())
    with pytest.raises(AttributeError, match="follows its parent"):
        regs.blk.set_handle(0)
    with pytest.raises(AttributeError, match="follows its parent"):
        regs.blk.ch[0].set_handle(0)


def test_registers_and_groups_are_not_assignable():
    regs = top_c(MemoryBus())
    with pytest.raises(AttributeError):
        regs.id = 3
    with pytest.raises(AttributeError):
        regs.blk = None


def test_repr_does_no_bus_access():
    bus = MemoryBus()
    regs = top_c(bus, base=0x10, path="top")
    texts = [repr(regs), repr(regs.blk), repr(regs.blk.ch),
             repr(regs.blk.ch[1].ctl), repr(regs.blk.buf), repr(top_c.id)]
    assert bus.log == []
    assert repr(regs.blk.ch[1].ctl) == "<top.blk.ch[1].ctl @ 0x1130>"
    assert repr(regs.blk.buf[2]) == "<top.blk.buf[2] @ 0x1020>"
    assert all(texts)


def test_walk_yields_every_register_with_its_path_and_group():
    regs = top_c(MemoryBus(), path="top")
    seen = [(p, spec.name) for p, spec, _ in regs._pss_walk()]
    assert ("top.id", "id") in seen and ("top.blk.buf", "buf") in seen
    assert ("top.blk.ch[3].narrow", "narrow") in seen
    assert len(seen) == 2 + 4 * 4
    assert list(regs.__iter_regs__()) == list(regs._pss_walk())


class Xtr:
    def __init__(self):
        self.log = []

    def read32(self, addr, desc):
        self.log.append(("read", addr, desc))
        return 7

    def write32(self, addr, data, desc):
        self.log.append(("write", addr, data, desc))


class Comp:
    pass


def test_executor_port_binds_late_and_builds_a_descriptor_per_access():
    comp, made = Comp(), []

    def make_desc():
        made.append(object())
        return made[-1]

    regs = ch_c(ExecutorPort(comp, make_desc))
    comp._pss_xtr = first = Xtr()
    assert regs.sts.read_val() == 7
    comp._pss_xtr = second = Xtr()
    regs.go.write_val(1)
    assert first.log == [("read", 0x4, made[0])]
    assert second.log == [("write", 0x8, 1, made[1])]
    assert made[0] is not made[1]


class ach_c(AsyncRegGroup):
    ctl = Reg("ctl", 0x0, 32, ctl_s, "READWRITE")
    sts = Reg("sts", 0x4, 32, None, "READONLY")
    narrow = Reg("narrow", 0xc, 16, None, "READWRITE", value_bits=12)


class atop_c(AsyncRegGroup):
    ch = GroupArray(ach_c, 0x100, 2, 0x20)


def test_async_registers_make_the_same_traffic():
    def sync_run():
        bus = MemoryBus()
        r = top_c(bus).blk.ch[1]
        r.ctl.write(ctl_s(en=1, mode=3))
        got = (r.ctl.read(), r.sts.read_val())
        r.ctl.write_val_masked(0x1, 0x0)
        r.narrow.write_val(0x1ff)
        return got, ops(bus)

    async def async_run():
        bus = AsyncMemoryBus()
        r = atop_c(bus, base=0x1000).ch[1]
        await r.ctl.write(ctl_s(en=1, mode=3))
        got = (await r.ctl.read(), await r.sts.read_val())
        await r.ctl.write_val_masked(0x1, 0x0)
        await r.narrow.write_val(0x1ff)
        assert r.ctl.addr == 0x1120 and not hasattr(r.sts, "write")
        return got, ops(bus)

    assert asyncio.run(async_run()) == sync_run()
