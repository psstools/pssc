"""The runtime package `pssc/share/py/_rt`, vendored into each generated
Python package: standard library only, importable without pssc, and kept
behaviourally equal to the legacy `pssc_rt.py` / `pssc_rt_async.py` copies
until the legacy single-module form goes."""
import asyncio
import importlib.util
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import pssc
from pssc.share.py import _rt
from pssc.share.py._rt import aio

SHARE = Path(pssc.__file__).parent / "share" / "py"
RT = SHARE / "_rt"


@pytest.fixture
def legacy():
    """`share/py/pssc_rt{,_async}.py` as modules, the way a legacy model
    imports them; `sys.modules` is restored afterwards so no other test sees
    them."""
    names = ("pssc_rt", "pssc_rt_async")
    saved = {n: sys.modules.get(n) for n in names}
    mods = {}
    try:
        for name in names:
            spec = importlib.util.spec_from_file_location(
                name, SHARE / f"{name}.py")
            mods[name] = importlib.util.module_from_spec(spec)
            sys.modules[name] = mods[name]
            spec.loader.exec_module(mods[name])
        yield mods
    finally:
        for n, m in saved.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m


def test_imports_with_only_its_own_directory_and_no_pssc():
    script = textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {str(RT.parent)!r})
        before = set(sys.modules)
        import _rt
        assert "pssc" not in sys.modules
        bad = sorted(m for m in set(sys.modules) - before
                     if m.split(".")[0] not in sys.stdlib_module_names
                     and m.split(".")[0] != "_rt")
        assert not bad, bad
        print(len(_rt.__all__))
    """)
    r = subprocess.run([sys.executable, "-I", "-S", "-c", script],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert int(r.stdout) == len(_rt.__all__)


def test_every_public_name_is_exported_and_unprefixed():
    for name in _rt.__all__:
        assert not name.startswith("_"), name
        assert getattr(_rt, name) is not None


def test_no_import_of_the_legacy_module_names():
    for f in RT.glob("*.py"):
        text = f.read_text()
        assert "from pssc_rt" not in text and "import pssc_rt" not in text, f


def _drive(bus):
    bus.write32(0x10, 0x1234_5678)
    bus.write8(0x20, 0x1ff)
    bus.message("hi")
    return [bus.read32(0x10), bus.read16(0x10), bus.read8(0x20),
            bus.read64(0x40)]


def test_memory_bus_matches_the_legacy_copy(legacy):
    legacy = legacy["pssc_rt"]
    assert sorted(legacy.__all__) == sorted(
        n for n in _rt.__all__ if n in legacy.__all__)
    old, new = legacy.MemoryBus(), _rt.MemoryBus()
    assert _drive(old) == _drive(new)
    assert old.log == new.log and old.mem == new.mem


def test_channel_matches_the_legacy_copy(legacy):
    legacy = legacy["pssc_rt"]
    for mod in (legacy, _rt):
        c = mod.Chan1()
        assert c.try_put(3) and not c.try_put(4)
        out = [None]
        assert c.try_get(out) and out[0] == 3
        try:
            c.get()
        except mod.ChannelEmpty:
            pass
        else:
            raise AssertionError("get() on an empty channel did not raise")


def test_async_runtime_matches_the_legacy_copy(legacy):
    legacy = legacy["pssc_rt_async"]

    async def run(bus_cls, chan_cls):
        bus = bus_cls()
        await bus.write32(0x8, 7)
        got = await bus.read32(0x8)
        ch = chan_cls()
        await ch.put(5)
        return got, await ch.get(), bus.log

    old = asyncio.run(run(legacy.AsyncMemoryBus, legacy.Chan1))
    new = asyncio.run(run(aio.AsyncMemoryBus, aio.AsyncChan1))
    assert old == new


def test_errors_and_values():
    from pssc.share.py._rt import errors, values
    try:
        errors.pss_fatal(3, "boom")
    except _rt.PssFatal as e:
        assert e.status == 3 and str(e) == "boom"

    class R(values.RegValue):
        __slots__ = ("A", "B")
        LAYOUT = (("A", 0, 4), ("B", 4, 4))
        BITS = 8
    assert R.unpack(0x5a).pack() == 0x5a and R(A=1).B == 0

    class S(values.Struct):
        __slots__ = ("x", "l")
        FIELDS = ("x", "l")
    s = S(1, [R(A=2)])
    t = S._pss_copy(s)
    assert t == s and t.l[0] is not s.l[0]


def test_format_and_int_helpers_are_the_generators_own():
    from pssc.targets.py import pss_format, pss_int, pss_str
    assert pss_format._pss_parse is _rt.fmt._pss_parse
    assert pss_int.HELPERS["_pss_sint"] is _rt.ints._pss_sint
    assert pss_str.HELPERS["_pss_find"] is _rt.strs._pss_find
    assert _rt.pss_fmt("%d %x%%", (5, ("i", 8, False)),
                       (255, ("i", 8, False))) == "5 ff%"
