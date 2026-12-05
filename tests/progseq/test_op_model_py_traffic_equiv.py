"""The package form drives the bus exactly as the legacy module form does
(plan 7.1, the traffic differential).

Each model is compiled twice: `package` layout (register objects) and
`module` layout (per-register methods, byte-identical to 0.4.1). Both are
constructed on a `MemoryBus` with the same handles, every public function of
the root class is called with the same fixed arguments, and the two logs --
reads, writes and messages, in order -- must be equal, as must each call's
result or the type of exception it raised.
"""
from __future__ import annotations

import argparse
import asyncio
import inspect
import re
import sys
from pathlib import Path

import pytest

from pssc import driver
from pssc.targets.py.naming import class_name
from pssc.testing import load_py_model, load_py_runtime

_ROOT = Path(__file__).resolve().parents[2]
_DATA = Path(__file__).resolve().parent / "data"
_UNIT = _ROOT / "tests" / "unit"
_OP_MODEL = _ROOT / "examples" / "op_model" / "pss"

sys.path.insert(0, str(_UNIT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_py_reg_objects import IMPLICIT, NESTED, READ_ONLY_16  # noqa: E402
from test_op_model_py_executors import _TAP  # noqa: E402

_HEAD = ("import std_pkg::*;\nimport addr_reg_pkg::*;\n"
         "import executor_pkg::*;\n")

#: The register access the executor test delegates, plus an array and a
#: function the executor does not override.
_TAPPED = _TAP + """
pure component regs_c : reg_group_c {
  reg_c<bit[32], READWRITE, 32> CTRL;
  reg_c<bit[32], READWRITE, 32> STAT;
  reg_c<bit[8], READWRITE, 8> B[4];
  function bit[64] get_offset_of_instance(string name) {
    match (name) { ["CTRL"]: return 0x0; ["STAT"]: return 0x8; }
    return 0;
  }
  function bit[64] get_offset_of_instance_array(string name, int index) {
    match (name) { ["B"]: return 0x10 + index; default: return -1; }
  }
}
component pss_top {
  tap_c tap;
  regs_c regs;
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    set_executor(tap);
    transparent_addr_region_s<> mmio;
    mmio.size = 0x1000;
    mmio.addr = 0x40000000;
    regs.set_handle(sys_mem.add_nonallocatable_region(mmio));
  }
  target function void g() {
    regs.CTRL.write_val(regs.STAT.read_val() | 1);
  }
  target function void b(int i, bit[8] v) {
    regs.B[i].write_val(regs.B[i].read_val() ^ v);
  }
}
"""


def _wb_dma():
    return [str(_OP_MODEL / re.sub(r"^src/pss/", "", ln.strip()))
            for ln in (_OP_MODEL / "files.f").read_text().splitlines()
            if ln.strip() and not ln.startswith("#")]


#: name -> (sources or inline text, root component)
_MODELS = {
    "py_two_groups": ([_DATA / "py_two_groups.pss"], "pss_top"),
    "offset_fold": ([_DATA / "offset_fold.pss"], "fold_top_c"),
    "wb_dma": (None, "wb_dma_c"),
    "wb_dma_exports": (None, "wb_dma_c"),
    "nested": (NESTED, "pss_top"),
    "implicit": (IMPLICIT, "pss_top"),
    "read_only_16": (READ_ONLY_16, "pss_top"),
    "executor": (_HEAD + _TAPPED, "pss_top"),
}


#: (model, await style) pairs that do not compile, and why.
_SKIP = {
    ("wb_dma_exports", "sync"):
        "exports `notify_irq`, which the sync form of wb_dma does not declare",
}


def _sources(tmp_path, name):
    src, _root = _MODELS[name]
    if name == "wb_dma":
        return _wb_dma()
    if name == "wb_dma_exports":
        return _wb_dma() + [str(_DATA / "wb_dma_exports.pss")]
    if isinstance(src, str):
        path = tmp_path / "m.pss"
        path.write_text(src)
        return [str(path)]
    return [str(p) for p in src]


def _compile(srcs, root, out, layout, await_style):
    driver.compile(srcs, target="op-model-py", opts=argparse.Namespace(
        output_dir=str(out), progseq_root=root, py_layout=layout,
        py_await=await_style))


def _load(out, which):
    mod = load_py_model(out)
    rt = load_py_runtime(model=mod, which=which)
    if which == "async":
        # AsyncMemoryBus imports `pssc_rt` by its absolute name, lazily.
        sys.modules["pssc_rt"] = load_py_runtime(model=mod, which="sync")
    return mod, rt


#: Fixed argument vectors: every function is called once with each. Values
#: stay below 3 so that an argument used as an array index is in range (the
#: package form refuses an index out of range; the module form does not).
_ARGS = [lambda k: 0, lambda k: 1, lambda k: (k + 2) % 3,
         lambda k: (k + 1) % 3]


#: Accesses allowed per call. A function that polls a status register until
#: the device answers would otherwise spin forever on a memory that never
#: changes; cut off, it stops at the same access in both forms.
_BUDGET = 256


#: Seconds an async call may wait for an event before it is cut off.
_WAIT = 0.05


class AccessBudgetSpent(Exception):
    pass


def _limit(bus):
    """Make `bus` (a `MemoryBus`) raise after `bus.budget` accesses."""
    read, write = bus._read, bus._write

    def spend():
        bus.budget -= 1
        if bus.budget < 0:
            raise AccessBudgetSpent()

    def _read(width, addr):
        spend()
        return read(width, addr)

    def _write(width, addr, data):
        spend()
        write(width, addr, data)
    bus._read, bus._write = _read, _write


def _is_component(obj):
    init = getattr(type(obj), "__init__", None)
    return (inspect.isfunction(init)
            and "imports" in inspect.signature(init).parameters)


def _components(obj, path=""):
    """`(path, component)` for `obj` and every component below it."""
    yield path, obj
    for attr, v in sorted(vars(obj).items()):
        if attr.startswith("_"):
            continue
        items = (list(enumerate(v)) if isinstance(v, (list, tuple))
                 else [(None, v)])
        for i, sub in items:
            if _is_component(sub):
                sub_path = f"{path}.{attr}" + ("" if i is None else f"[{i}]")
                yield from _components(sub, sub_path)


def _outcome(r):
    """A call's result, with a component reduced to its class name (the two
    forms' classes live in different modules)."""
    return type(r).__name__ if _is_component(r) else r


def _functions(cls):
    return sorted(n for n, f in vars(cls).items()
                  if not n.startswith("_") and inspect.isfunction(f)
                  and n != "set_handle")


def _arity(fn):
    params = list(inspect.signature(fn).parameters.values())[1:]
    return [p for p in params if p.default is inspect.Parameter.empty
            and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]


def _drive(out, root, which, calls=None):
    """Construct the root on a fresh bus, call each component's functions
    with each argument vector, and return (bus log, [(call, outcome)], calls
    made). `calls` defaults to every public function of every component; the
    module form also has per-register accessor methods, so it is given the
    package's list."""
    mod, rt = _load(out, which)
    cls = getattr(mod, class_name(root))
    bus = rt.AsyncMemoryBus() if which == "async" else rt.MemoryBus()
    handles = [0x10000 * (k + 1) for k in range(len(_arity(cls.__init__)) - 1)]
    sync_bus = bus._sync if which == "async" else bus
    _limit(sync_bus)
    sync_bus.budget = _BUDGET
    top = cls(bus, *handles)
    results = []

    comps = dict(_components(top))
    if calls is None:
        calls = [(p, n) for p, c in comps.items() for n in _functions(type(c))]

    async def call(fn, args):
        r = fn(*args)
        # A call that waits for an event no one sets (a DMA completion, an
        # interrupt) is cut off: nothing touches the bus while it waits.
        return await asyncio.wait_for(r, _WAIT) if inspect.isawaitable(r) else r

    async def run_all():
        for path, name in calls:
            fn = getattr(comps[path], name)
            n = len(_arity(getattr(type(comps[path]), name)))
            for gen in _ARGS:
                args = [gen(k) for k in range(n)]
                sync_bus.budget = _BUDGET
                try:
                    out_ = _outcome(await call(fn, args))
                except Exception as e:  # compared, not judged
                    out_ = ("raised", type(e).__name__)
                results.append(((path, name, tuple(args)), out_))

    # One event loop for the whole run: a generated channel's events belong
    # to the loop that made them.
    asyncio.run(run_all())
    return list(bus.log), results, calls


@pytest.mark.parametrize("await_style", ["sync", "async"])
@pytest.mark.parametrize("model", sorted(_MODELS))
def test_both_layouts_drive_the_same_traffic(tmp_path, model, await_style):
    if (model, await_style) in _SKIP:
        pytest.skip(_SKIP[model, await_style])
    srcs = _sources(tmp_path, model)
    root = _MODELS[model][1]
    runs = []
    calls = None
    for layout in ("package", "module"):
        out = tmp_path / layout
        _compile(srcs, root, out, layout, await_style)
        runs.append(_drive(out, root, await_style, calls))
        calls = runs[-1][2]
    (pkg_log, pkg_res, _), (mod_log, mod_res, _) = runs
    # The differential means something only if calls get through.
    assert any(not (isinstance(r, tuple) and r[:1] == ("raised",))
               for _, r in pkg_res), pkg_res
    assert pkg_log, "no bus traffic"
    assert pkg_res == mod_res
    assert pkg_log == mod_log
