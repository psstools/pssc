"""pssvm-plan step 9: an image hosted from Python (``pssc.pssvm``), by name
and duck typing, on each engine; and ``pssc py-api``'s facade, which is for
a type checker only."""
import asyncio
import os
import sys

import pytest

from pssc import cli, pssvm

sys.path.insert(0, os.path.dirname(__file__))
from test_sv_api import DMA_B  # noqa: E402

# A model every engine runs: no randomization, no constructor arguments.
TMR = """\
import addr_reg_pkg::*;

package tmr_pkg {
    function void tick(bit[8] n);
    import target function tick;
    function bit[32] arm(bit[8] n) {
        pss_top.kick(n);
        return n * 2;
    }
    export target function arm;
}

component tmr_c {
    import tmr_pkg::*;
    addr_handle_t base;
    exec init_down { base = make_handle_from_handle(base, 0x1000); }
    target function void kick(bit[8] n) {
        write32(make_handle_from_handle(base, 0x10), n);
    }
    action blink_a {
        exec body {
            bit[32] v = read32(make_handle_from_handle(comp.base, 0));
            write32(make_handle_from_handle(comp.base, 4), v + 1);
            tick(3);
        }
    }
}
export target tmr_c::blink_a();
"""


def _build(tmp, name, src, root):
    (tmp / f"{name}.pss").write_text(src)
    out = tmp / f"{name}.zbc"
    assert cli.main(["build", "--api", "--image", str(out), "--root", root,
                     str(tmp / f"{name}.pss")]) == 0
    return out


@pytest.fixture(scope="module")
def dma(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("dma"), "dma", DMA_B, "dma_c")


@pytest.fixture(scope="module")
def tmr(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("tmr"), "tmr", TMR, "tmr_c")


class Plat:
    """A platform by duck typing: a method per import, the memory seam."""

    def __init__(self, mem=None):
        self.log, self.mem = [], dict(mem or {})

    def wait_done(self, ch):
        self.log.append(("wait_done", ch))

    def tick(self, n):
        self.log.append(("tick", n))

    def read32(self, addr):
        self.log.append(("r", addr))
        return self.mem.get(addr, 0)

    def write32(self, addr, data):
        self.log.append(("w", addr, data))
        self.mem[addr] = data


# -- engine py, sync ---------------------------------------------------------

def test_the_catalog(dma):
    vm = pssvm.load(dma)
    assert vm.roots == ["dma_c"]
    assert vm.actions() == ["dma_c::par_xfer_a", "dma_c::xfer_a"]
    assert vm.functions() == ["dma_pkg::chan_mask", "dma_pkg::irq"]
    api = vm.api()
    assert [n for n, _ in api.imports] == ["wait_done"]
    assert [p for p, _ in api.ctor_params] == ["b"]


def test_exports_are_methods_by_name(dma):
    p = Plat()
    root = pssvm.load(dma, seed=1).create(p, 0x1000)
    assert {"chan_mask", "irq", "xfer_a", "par_xfer_a"} <= set(dir(root))
    assert root.chan_mask(3) == 8 and root.call("chan_mask", ch=5) == 32
    root.irq(2)                       # reaches the tree through pss_top
    assert p.log == [("w", 0x1010, 4)]
    p.log.clear()
    root.xfer_a(sz=64)
    assert [e[0] for e in p.log] == ["w", "wait_done"]
    assert p.log[0][1] in range(0x1100, 0x1180, 0x20)


def test_overrides_and_comp(dma):
    p = Plat()
    root = pssvm.load(dma, seed=1).create(p, 0x1000)
    root.traverse("xfer_a", sz=8, src="0x40", comp="")
    root.xfer_a(sz=8, src=0x80)
    assert [e[2] for e in p.log if e[0] == "w"] == [0x40, 0x80]


def test_refusals(dma):
    vm = pssvm.load(dma)
    with pytest.raises(pssvm.PssvmError, match="does not implement wait_done, "
                       "write32, which dma_c needs"):
        vm.create(object(), 0x1000)          # at create, not the first call
    with pytest.raises(pssvm.PssvmError, match="constructed with 1 argument, "
                       "not 0"):
        vm.create(Plat())
    with pytest.raises(pssvm.PssvmError, match="API hash"):
        vm.create(Plat(), 0x1000, api_hash="0" * 16)

    class Async(Plat):
        async def wait_done(self, ch):
            pass
    with pytest.raises(pssvm.PssvmError, match="await_style='async'"):
        vm.create(Async(), 0x1000)
    root = vm.create(Plat(), 0x1000)
    with pytest.raises(pssvm.PssvmError, match="release it first"):
        vm.create(Plat(), 0x1000)
    with pytest.raises(AttributeError, match="exports no 'nope'"):
        root.nope()
    with pytest.raises(pssvm.PssvmError, match="no parameter 'x'"):
        root.chan_mask(1, x=2)
    with pytest.raises(pssvm.PssvmError, match="missing ch"):
        root.chan_mask()
    root.release()
    with pytest.raises(pssvm.PssvmError, match="released"):
        root.irq(1)
    vm.create(Plat(), 0x1000).irq(1)         # a new root once released
    with pytest.raises(pssvm.PssvmError, match="no engine"):
        pssvm.load(dma, engine="xls")


# -- engine py, async ---------------------------------------------------------

def test_async_overlaps_imports(dma):
    class APlat(Plat):
        async def wait_done(self, ch):
            await asyncio.sleep(0.002 * (3 - ch))
            self.log.append(("wait_done", ch))

        async def write32(self, addr, data):
            self.log.append(("w", addr, data))

    async def main():
        p = APlat()
        root = pssvm.load(dma, seed=1, await_style="async").create(p, 0x1000)
        assert await root.chan_mask(3) == 8
        await root.par_xfer_a(total=100)
        done = [e[1] for e in p.log if e[0] == "wait_done"]
        # both transfers' waits were outstanding at once: the later
        # channel's shorter wait ended first
        assert len(set(done)) == 2 and done == sorted(done, reverse=True)
        p.log.clear()
        await asyncio.gather(root.irq(1), root.irq(0))
        assert sorted(p.log) == [("w", 0x1010, 1), ("w", 0x1010, 2)]
    asyncio.run(main())


# -- one platform, three engines ---------------------------------------------

def _gen_module(tmp, src):
    from pssc.testing import gen_py
    (tmp / "tmr.pss").write_text(src)
    g = gen_py.generate([str(tmp / "tmr.pss")], "tmr_c", ["tmr_c::blink_a"],
                        str(tmp / "gen"))
    return next(p for p in g.outputs if p.endswith("tmr.py"))


@pytest.fixture(scope="module")
def tmr_gen(tmp_path_factory):
    return _gen_module(tmp_path_factory.mktemp("tmr_gen"), TMR)


def _need_c():
    import shutil
    if shutil.which(os.environ.get("CC", "cc")) is None:   # pragma: no cover
        pytest.skip("no C compiler for the C engine")


def _blink(vm):
    p = Plat({0x1000: 41})
    vm.create(p).blink_a()
    return p.log


def test_engines_agree(tmr, tmr_gen):
    want = [("r", 0x1000), ("w", 0x1004, 42), ("tick", 3)]
    assert _blink(pssvm.load(tmr)) == want
    assert _blink(pssvm.load(tmr, engine="gen-py", module=tmr_gen)) == want
    _need_c()
    assert _blink(pssvm.load(tmr, engine="c")) == want


@pytest.mark.parametrize("engine", ["py", "c"])
def test_function_through_pss_top(tmr, engine):
    if engine == "c":
        _need_c()
    p = Plat()
    root = pssvm.load(tmr, engine=engine).create(p)
    assert root.arm(5) == 10
    assert p.log == [("w", 0x1010, 5)]


def test_engine_refusals(dma, tmr, tmr_gen):
    with pytest.raises(pssvm.PssvmError, match="pass module="):
        pssvm.load(tmr, engine="gen-py")
    gen = pssvm.load(tmr, engine="gen-py", module=tmr_gen).create(Plat())
    with pytest.raises(pssvm.PssvmError, match="no method for tmr_pkg::arm"):
        gen.arm(1)
    with pytest.raises(pssvm.PssvmError, match="need a solver"):
        gen.traverse("blink_a", comp="x")
    with pytest.raises(pssvm.PssvmError, match="constructor takes arguments"):
        pssvm.load(dma, engine="c").create(Plat(), 0x1000)


# -- pssc py-api: types only ---------------------------------------------------

def _facade(tmp, image, *argv):
    import importlib.util
    out = tmp / f"{image.stem}_api{len(argv)}.py"
    assert cli.main(["py-api", str(image), "-o", str(out), *argv]) == 0
    spec = importlib.util.spec_from_file_location(out.stem, out)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return out, mod


def _members(proto):
    return {n for n in vars(proto) if not n.startswith("_")}


def test_facade_types_what_pssvm_finds(dma, tmp_path):
    out, api = _facade(tmp_path, dma)
    text = out.read_text()
    assert "class DmaImportApi(Protocol):" in text
    assert "    def wait_done(self, ch: int) -> None: ..." in text
    assert "    def write32(self, addr: int, data: int) -> None: ..." in text
    assert "    def chan_mask(self, ch: int) -> int: ..." in text
    assert ("    def xfer_a(self, sz: int, *, comp: str = \"\", "
            "**overrides: object) -> None: ...") in text
    vm = pssvm.load(dma, seed=1)
    root = api.create_dma_c(vm, Plat(), 0x1000)
    # the facade is a cast: the object is pssvm's, and every member the
    # Protocol declares is one pssvm serves by name
    assert type(root) is pssvm.Root
    assert all(hasattr(root, m) for m in _members(api.Dma))
    # the import API: every user import the image declares
    assert _members(api.DmaImportApi) == {"wait_done", "write32", "num_channels"}
    assert root.chan_mask(4) == 16
    # another import API hash: the imports are compared one at a time, and
    # an image is refused only for one the platform does not serve (or
    # serves with another signature)
    api.IMPORT_HASH_DMA = "1" * 16
    served = dict(api.IMPORTS_DMA)
    api.IMPORTS_DMA = dict(served, **{"dma_pkg::spare": "3" * 16})
    root.release()
    api.create_dma_c(pssvm.load(dma), Plat(), 0x1000)     # serves more: fine
    api.IMPORTS_DMA = {q: h for q, h in served.items() if q != "dma_pkg::wait_done"}
    with pytest.raises(pssvm.PssvmError,
                       match=r"does not serve: dma_pkg::wait_done \(not served\)"):
        api.create_dma_c(pssvm.load(dma), Plat(), 0x1000)
    api.IMPORTS_DMA = dict(served, **{"dma_pkg::wait_done": "4" * 16})
    with pytest.raises(pssvm.PssvmError,
                       match=r"dma_pkg::wait_done \(signature differs\)"):
        api.create_dma_c(pssvm.load(dma), Plat(), 0x1000)
    with pytest.raises(pssvm.PssvmError, match="does not list its imports"):
        pssvm.load(dma).create(Plat(), 0x1000, import_hash="1" * 16)
    # a typed entry the image lacks (or has with another signature)
    with pytest.raises(pssvm.PssvmError, match="gone_a .not in the image."):
        pssvm.load(dma).create(Plat(), 0x1000, entries={"gone_a": "2" * 16})


def test_facade_async(dma, tmp_path):
    out, _ = _facade(tmp_path, dma, "--py-await", "async")
    text = out.read_text()
    assert "    async def wait_done(self, ch: int) -> None: ..." in text
    assert "    async def chan_mask(self, ch: int) -> int: ..." in text
    assert "    def release(self) -> None: ..." in text


def test_pssvm_never_needs_the_facade():
    import pssc.pssvm as m
    src = open(m.__file__).read()
    assert "py_api" not in src.replace("pssc py-api", "")


def test_facade_type_checks(dma, tmp_path):
    mypy = pytest.importorskip("mypy.api")
    out, _ = _facade(tmp_path, dma)
    user = tmp_path / "user.py"
    user.write_text(
        "from pssc import pssvm\n"
        f"from {out.stem} import create_dma_c\n"
        "class P:\n"
        "    def wait_done(self, ch: int) -> None: ...\n"
        "    def write32(self, addr: int, data: int) -> None: ...\n"
        "    def num_channels(self) -> int: return 4\n"
        "r = create_dma_c(pssvm.load('x.zbc'), P(), 0x1000)\n"
        "n: int = r.chan_mask(3)\n")
    stdout, _, rc = mypy.run([str(user), "--ignore-missing-imports"])
    assert rc == 0, stdout
