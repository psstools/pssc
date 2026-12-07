"""pssvm -- a PSS image hosted in Python (pssvm-plan step 9; design
``docs/design/pssvm-in-practice.md`` §3.4).

The Python face of the VM, as ``pssvm_pkg`` is SystemVerilog's::

    from pssc import pssvm

    vm = pssvm.load("dma.zbc")              # engine "py" (pyvm)
    dma = vm.create(my_platform, 0x1000)    # the root; ctor args follow imp
    dma.irq(2)                              # an exported function
    dma.xfer_a(sz=64)                       # an exported action
    dma.traverse("xfer_a", sz=64, mode=1, comp="")  # with field overrides

Everything is found by NAME at run time, from the image: the root's
methods are its exports (``RootApi``), and an import is served by the
method of ``imp`` named as the import (``wait_done``), the memory seam by
``read8``..``read64``/``write8``..``write64`` -- the shape of op-model-py's
``<Root>ImportApi``, so one platform object serves every engine. A missing
import method is refused when the root is created, not at its first call.

Nothing here needs ``pssc py-api``'s facade: that module is for a type
checker only (a ``Protocol`` per root and a ``create`` that ``cast``s), and
code runs the same with or without it.

Engines, behind one ``Vm``/``Root`` (``load(engine=...)``):

* ``py`` -- be-bc's Python VM; the whole host ABI.
* ``gen-py`` -- an op-model-py module generated from the same model
  (``module=``): the differential check in pure Python. It has no solver:
  field overrides and ``comp=`` are refused.
* ``c`` -- rt-eng's C engine. It lags (owner direction 2026-11-25): one
  root, no constructor arguments, no overrides, ``comp=`` or async.

``await_style="async"`` makes every export a coroutine function and lets a
target import (and a memory access) of ``imp`` be ``async def``; solve
imports stay plain functions, as op-model-py's ``--py-await async``.
"""
from __future__ import annotations

import asyncio
import inspect
import os
from typing import Any, Callable, Dict, List, Optional, Sequence

from zuspec.be.bc.model import entry_hash_of, import_mismatch

from .image_api import API_MEM, Export, RootApi, root_rows, short

__all__ = ["load", "Vm", "Root", "PssvmError", "ENGINES"]

ENGINES = ("py", "gen-py", "c")


class PssvmError(RuntimeError):
    """A refusal of the host API: a name the image does not have, an import
    the platform does not implement, an engine that cannot do what was
    asked. An error of the model's run is raised as the engine raises it."""


def _mangle(name: str) -> str:
    from .targets.py.naming import mangle
    return mangle(name)


def load(image, *, engine: str = "py", seed: int = 0,
         traverse_seed: str = "index",
         await_style: str = "sync", module=None,
         out: Optional[Callable[[str], None]] = None) -> "Vm":
    """Load ``image`` (a path, or the bytes of a ``.zbc``) on ``engine``.

    ``seed`` seeds the tree and every call. ``traverse_seed``: "index"
    (default) gives the n-th action call after the first its own seed forked
    from ``seed``, so repeated calls differ yet repeat with ``seed``; "root"
    gives every action call ``seed``. ``module``: for ``gen-py``, the
    generated op-model-py module (or the path of its ``.py``, or of its
    package). ``out``
    takes each line the model prints (default: ``print``)."""
    if engine not in ENGINES:
        raise PssvmError(f"no engine '{engine}' (engines: {', '.join(ENGINES)})")
    if traverse_seed not in ("index", "root"):
        raise PssvmError(f"traverse_seed is 'index' or 'root', not "
                         f"'{traverse_seed}'")
    if await_style not in ("sync", "async"):
        raise PssvmError(f"await_style is 'sync' or 'async', not "
                         f"'{await_style}'")
    from zuspec.be.bc.model import ZbcModel
    if isinstance(image, (bytes, bytearray)):
        data, path = bytes(image), ""
    else:
        path = os.fspath(image)
        with open(path, "rb") as f:
            data = f.read()
    model = ZbcModel.from_bytes(data)
    return Vm(model, data, path=path, engine=engine, seed=seed,
              traverse_seed=traverse_seed, await_style=await_style, module=module, out=out)


class Vm:
    """A loaded image: its catalog, and the factory of its root."""

    def action_seed(self) -> int:
        """The seed of the next action call: the first takes ``seed``, the
        n-th after it ``fork_seed(seed, n)`` (``traverse_seed`` "root":
        ``seed`` for every one)."""
        n, self.traversals = self.traversals, self.traversals + 1
        if self.traverse_seed == "root" or n == 0:
            return self.seed
        from zuspec.be.bc.determinism import fork_seed
        return fork_seed(self.seed & ((1 << 64) - 1), n)

    def __init__(self, model, data: bytes, *, path: str, engine: str,
                 seed: int, await_style: str, module, out,
                 traverse_seed: str = "index"):
        self.model, self.data, self.path = model, data, path
        self.engine, self.seed, self.await_style = engine, seed, await_style
        self.traverse_seed = traverse_seed
        #: action calls made so far (``action_seed``)
        self.traversals = 0
        self.out = out
        self._apis: Dict[str, RootApi] = {}
        self._root: Optional[Root] = None
        self._module = module
        if engine == "gen-py" and module is None:
            raise PssvmError("engine 'gen-py' runs a generated op-model-py "
                             "module: pass module=")
        if engine == "c" and await_style == "async":
            raise PssvmError("engine 'c' has no async host yet")

    # -- the catalog ------------------------------------------------------ #

    @property
    def roots(self) -> List[str]:
        """The root candidates' types, the image's default first."""
        return [r["type"] for r in root_rows(self.model)]

    def api(self, root: Optional[str] = None) -> RootApi:
        """The host API of root candidate ``root`` (default: the image's)."""
        rows = root_rows(self.model)
        if not rows:
            raise PssvmError("the image has no root component")
        if root is None:
            row = rows[0]
        else:
            from .qnames import NameLookupError, lookup
            try:
                q = lookup(root, [r["type"] for r in rows])
            except NameLookupError as e:
                raise PssvmError(f"root candidate: {e}") from None
            row = next(r for r in rows if r["type"] == q)
        a = self._apis.get(row["type"])
        if a is None:
            a = self._apis[row["type"]] = RootApi(
                row, self.model.root_model(row["type"]), _mangle)
        return a

    def actions(self, root: Optional[str] = None) -> List[str]:
        """The exported actions under ``root``, by qualified name."""
        return [e.qname for e in self.api(root).actions]

    def functions(self, root: Optional[str] = None) -> List[str]:
        """The exported functions, by qualified name."""
        return [e.qname for e in self.api(root).functions]

    # -- the root --------------------------------------------------------- #

    def create(self, imp, *ctor_args, root: Optional[str] = None,
               api_hash: Optional[str] = None,
               import_hash: Optional[str] = None,
               imports: Optional[Dict[str, str]] = None,
               entries: Optional[Dict[str, str]] = None,
               wait_time: Optional[Callable[[int], Any]] = None) -> "Root":
        """Make root candidate ``root`` (default: the image's) the root of
        this VM, constructed with ``ctor_args``, its imports served by
        ``imp``. One root at a time: release the last first.
        ``import_hash`` (16 hex digits) and ``imports`` (qualified name ->
        signature hash) are the import API ``imp`` serves (a generated
        facade passes its own): when the image's differs, it is refused if
        it declares an import ``imp`` does not serve or serves with another
        signature, naming each (without ``imports``, any difference is
        refused). ``entries``
        (symbol -> signature hash, the entries a facade types) if one is
        missing or changed; other entries may come and go. ``api_hash``
        (the whole API: every entry and import) is refused if it differs.
        ``wait_time(ticks)`` is the host's clock for a PSS wait (none: it
        passes at once)."""
        if self._root is not None and not self._root.released:
            raise PssvmError(f"the VM's root is {self._root.api.qname}: "
                             f"release it first")
        api = self.api(root)
        if api_hash is not None and api.api_hash and api_hash != api.api_hash:
            raise PssvmError(f"{api.qname}: the image's API hash is "
                             f"{api.api_hash}, not {api_hash} (regenerate "
                             f"the facade from this image)")
        if (import_hash is not None and api.import_hash
                and import_hash != api.import_hash):
            if imports is None:
                raise PssvmError(f"{api.qname}: the image's import API hash "
                                 f"is {api.import_hash}, not {import_hash}, "
                                 f"and the facade does not list its imports "
                                 f"(regenerate it with this pssc)")
            bad = import_mismatch(api.import_sigs, imports)
            if bad:
                raise PssvmError(
                    f"{api.qname}: the image declares imports the platform "
                    f"does not serve: {', '.join(bad)}. The facade serves the "
                    f"imports of the PSS it was generated from; either the "
                    f"platform serves these too (declare them there and "
                    f"regenerate the facade with pssc py-api), or the image "
                    f"must not declare them")
        if entries:
            have = {e.symbol: e.hash for e in api.exports() + (
                [api.ctor_entry] if api.ctor_entry else [])}
            have.update({sym: f"{entry_hash_of(sym, e):016x}"
                         for sym, e in api.model.entries.items()
                         if sym not in have})
            bad = [f"{s} (not in the image)" if s not in have
                   else f"{s} (signature changed)"
                   for s, h in sorted(entries.items()) if have.get(s) != h]
            if bad:
                raise PssvmError(f"{api.qname}: the facade's typed entries do "
                                 f"not match the image: {', '.join(bad)} "
                                 f"(regenerate the facade from this image)")
        n = len(api.ctor_params)
        if len(ctor_args) != n:
            raise PssvmError(f"{api.qname} is constructed with {n} "
                             f"argument{'s' if n != 1 else ''}, not "
                             f"{len(ctor_args)}")
        _check_imports(api, imp, self.await_style)
        eng = {"py": _PyEngine, "gen-py": _GenPyEngine,
               "c": _CEngine}[self.engine](self, api, imp, wait_time)
        eng.construct([_word(v) for v in ctor_args])
        self._root = Root(self, api, eng)
        return self._root


def _check_imports(api: RootApi, imp, await_style: str) -> None:
    """Refuse a platform missing an import the root can reach (design §3.4:
    at load, not at the first call)."""
    missing = [n for n, _ in api.imports
               if not callable(getattr(imp, _mangle(short(n)), None))]
    if api.uses_mem:
        missing += _mem_missing(api, imp)
    if missing:
        raise PssvmError(f"{type(imp).__name__} does not implement "
                         f"{', '.join(sorted(set(missing)))}, which "
                         f"{api.qname} needs")
    if await_style == "sync":
        a = [n for n, _ in api.imports
             if inspect.iscoroutinefunction(getattr(imp, _mangle(short(n))))]
        if a:
            raise PssvmError(f"{', '.join(a)}: async methods need "
                             f"await_style='async'")
    else:
        a = [n for n, s in api.imports if not s.get("blocking", True)
             and inspect.iscoroutinefunction(getattr(imp, _mangle(short(n))))]
        if a:
            raise PssvmError(f"{', '.join(a)}: a solve import cannot be "
                             f"async (it runs inside a solve)")


def _mem_missing(api: RootApi, imp) -> List[str]:
    """The memory methods the root can reach (``read32``, ``write8``...)
    that ``imp`` does not have."""
    return [m for m in api.mem_methods if not callable(getattr(imp, m, None))]


def _word(v) -> int:
    """A host value as the engine's word: an int (an ``IntEnum`` is one), a
    bool, or a str (passed as is; the engine interns it)."""
    if isinstance(v, str):
        return v
    try:
        return int(v)
    except (TypeError, ValueError):
        raise PssvmError(f"{v!r} is not a PSS value (int, bool, enum or "
                         f"str)") from None


def _value(d: Optional[dict], v):
    """The engine's result ``v`` as the Python value of descriptor ``d``."""
    if d is None or v is None:
        return None
    k = d.get("kind")
    if isinstance(v, (str, bytes)) or k == "string":
        return v.decode() if isinstance(v, bytes) else v
    v = int(v)
    if k == "bool":
        return bool(v & 1)
    w = int(d.get("width") or 64)
    v &= (1 << w) - 1
    if d.get("signed") and v >> (w - 1):
        v -= 1 << w
    return v


class Root:
    """The root component of a VM, its exports as methods. ``root.f(...)``
    calls exported function or action ``f`` (its ``RootApi`` method name);
    ``call``/``traverse`` name one by its PSS name."""

    def __init__(self, vm: Vm, api: RootApi, engine):
        self.vm, self.api, self._eng = vm, api, engine
        self.released = False
        self._by_method = {api.method[e.qname]: e for e in api.exports()}

    def __repr__(self):
        return f"<pssvm root {self.api.qname} on {self.vm.engine}>"

    def __dir__(self):
        return sorted(set(super().__dir__()) | set(self._by_method))

    def __getattr__(self, name: str):
        if name.startswith("__") or "_by_method" not in self.__dict__:
            raise AttributeError(name)
        e = self._by_method.get(name)
        if e is None:
            raise AttributeError(
                f"{self.api.qname} exports no '{name}' (exports: "
                f"{', '.join(sorted(self._by_method)) or 'none'})")
        if e.kind == "function":
            return lambda *a, **kw: self._function(e, a, kw)
        return lambda *a, comp="", **kw: self._action(e, a, kw, comp)

    # -- by name ---------------------------------------------------------- #

    def _export(self, name: str, kind: str) -> Export:
        from .qnames import NameLookupError, lookup
        es = self.api.functions if kind == "function" else self.api.actions
        try:
            q = lookup(name, [e.qname for e in es])
        except NameLookupError as e:
            raise PssvmError(f"exported {kind}: {e}") from None
        return next(e for e in es if e.qname == q)

    def call(self, function: str, *args, **kwargs):
        """Call exported function ``function`` (its qualified name, or the
        unique one ending ``::function``)."""
        return self._function(self._export(function, "function"), args, kwargs)

    def traverse(self, action: str, *args, comp: str = "", **overrides):
        """Traverse exported action ``action``: its export's parameters by
        position or name, then field overrides (``mode=1``,
        ``**{"cfg.len": 4}``: a field fixed to that value; value text is
        parsed by the field's type), under the instance at ``comp``
        (default: the root)."""
        return self._action(self._export(action, "action"), args, overrides,
                            comp)

    # -- the calls --------------------------------------------------------- #

    def _live(self):
        if self.released:
            raise PssvmError(f"{self.api.qname}: the root is released")

    @staticmethod
    def _bind(e: Export, args, kwargs, rest: Optional[dict] = None) -> list:
        """``args``/``kwargs`` onto ``e``'s parameters, in order; keywords
        that are not parameters go to ``rest`` (overrides), or are refused."""
        names = [p for p, _ in e.params]
        if len(args) > len(names):
            raise PssvmError(f"{e.qname} takes {len(names)} arguments, not "
                             f"{len(args)}")
        vals = dict(zip(names, args))
        for k, v in kwargs.items():
            p = k if k in names else (k[:-1] if k.endswith("_")
                                      and k[:-1] in names else None)
            if p is None:
                if rest is None:
                    raise PssvmError(f"{e.qname} has no parameter '{k}'")
                rest[k] = v
            elif p in vals:
                raise PssvmError(f"{e.qname}: '{p}' is given twice")
            else:
                vals[p] = v
        lack = [p for p in names if p not in vals]
        if lack:
            raise PssvmError(f"{e.qname}: missing {', '.join(lack)}")
        return [_word(vals[p]) for p in names]

    def _function(self, e: Export, args, kwargs):
        self._live()
        words = self._bind(e, args, kwargs)
        return self._eng.function(e, words)

    def _action(self, e: Export, args, kwargs, comp: str):
        self._live()
        pins: Dict[str, Any] = {}
        words = self._bind(e, args, kwargs, pins)
        return self._eng.action(e, words, comp, pins)

    def run_end(self):
        """Run the tree's ``exec run_end`` blocks (once a run started)."""
        self._live()
        return self._eng.run_end()

    def release(self) -> None:
        """Free the tree; the VM may then create another root."""
        if not self.released:
            self._eng.release()
            self.released = True


# ---------------------------------------------------------------------------
# the platform seam: requests onto ``imp``'s methods


class _Seam:
    """be-bc's handler shapes (``call(fn_id, args)``; ``read``/``write``)
    onto the methods of ``imp`` named as each import, a string argument
    given as its text (host-abi.md "String arguments")."""

    def __init__(self, model, imp):
        self.imp = imp
        sigs = (getattr(model, "imports", None) or {}).items()
        self.names = {s.get("fn_id"): n for n, s in sigs}
        self.string_at = {s.get("fn_id"): {i for i in s.get("string_at") or ()
                                           if isinstance(i, int)}
                          for _, s in sigs}
        self.strings = list(getattr(model, "strings", None) or [])

    def method(self, fn_id: int):
        name = self.names.get(fn_id, f"import#{fn_id}")
        m = getattr(self.imp, _mangle(short(name)), None)
        if m is None:
            raise PssvmError(f"{type(self.imp).__name__} does not implement "
                             f"import {name}()")
        return m

    def args(self, fn_id: int, args: Sequence) -> list:
        at = self.string_at.get(fn_id)
        if not at:
            return list(args)
        return [self.strings[a] if i in at and isinstance(a, int)
                and 0 <= a < len(self.strings) else a
                for i, a in enumerate(args)]

    # be-bc's ImportProvider / Memory
    def call(self, fn_id: int, args: Sequence):
        return _answer(self.method(fn_id)(*self.args(fn_id, args)))

    def mem(self, kind: str, n: int):
        name = f"{'read' if kind == 'r' else 'write'}{8 * n}"
        m = getattr(self.imp, name, None)
        if m is None:
            raise PssvmError(f"{type(self.imp).__name__} does not implement "
                             f"{name}(), which the model calls")
        return m

    def read(self, addr: int, n: int) -> int:
        return _answer(self.mem("r", n)(addr))

    def write(self, addr: int, n: int, value: int) -> None:
        _answer(self.mem("w", n)(addr, value))

    # one request, sync or async (a coroutine to await)
    def serve(self, q):
        if q.api == API_MEM:
            if q.kind == "r":
                return self.mem("r", q.size)(q.addr)
            return self.mem("w", q.size)(q.addr, q.data)
        return self.method(q.fn)(*self.args(q.fn, q.args))


def _answer(v):
    if inspect.isawaitable(v):
        if hasattr(v, "close"):
            v.close()
        raise PssvmError("an import returned a coroutine: load with "
                         "await_style='async' to await it")
    return int(v) if isinstance(v, bool) else v


# ---------------------------------------------------------------------------
# engines


class _PyEngine:
    """be-bc's Python VM, through the host ABI's object calls
    (``CallTable``: ``new``/``sub``/``pin``/``call``/``release``)."""

    def __init__(self, vm: Vm, api: RootApi, imp, wait_time):
        from zuspec.be.bc.interp import VM
        from zuspec.be.bc.interp.host import calls_of
        self.api, self.seed, self.wait_time = api, vm.seed, wait_time
        self.top = vm
        self.async_ = vm.await_style == "async"
        self.seam = _Seam(api.model, imp)
        out = vm.out if vm.out is not None else (lambda l: print(l, flush=True))
        self.vm = VM(api.model, memory=self.seam, import_provider=self.seam,
                     out=out)
        self.t = calls_of(self.vm)
        self.t.link("*", self.seam)       # solve imports: called in the VM
        self.h = 0

    def construct(self, args) -> None:
        """``new`` of the root, then its constructor with ``args`` (as
        ``pssvm_if`` does): it must not wait."""
        from zuspec.be.bc.interp.host import DONE, ERROR
        self.h = self.t.new(self.api.qname, 0, seed=self.seed)
        ctor = self.api.ctor_entry
        if ctor is None:
            return
        c = self.t.call(self.h, ctor.symbol, args, seed=self.seed)
        try:
            while (r := c.run()).status not in (DONE, ERROR):
                if r.status != 1:       # REQS: a memory access or import
                    raise PssvmError(f"{ctor.qname} waits ({r.on}): a "
                                     f"constructor may not")
                while (q := c.take()) is not None:
                    try:
                        c.complete(q.req_id, _answer(self.seam.serve(q)))
                    except BaseException as e:
                        c.fail(q.req_id, e)
            if r.status == ERROR:
                raise r.exc
        finally:
            if not c.over:
                c.end()

    # a call, run sync or async
    def _run(self, c, done: Callable[[Any], Any]):
        if self.async_:
            return self._arun(c, done)
        from zuspec.be.bc.interp.host import run_sync
        try:
            v = run_sync(c, wait_time=self.wait_time)
        finally:
            if not c.over:
                c.end()
        return done(v)

    async def _arun(self, c, done):
        try:
            await _drive(c, self.seam, self.wait_time)
            return done(c.result)
        finally:
            if not c.over:
                c.end()

    def function(self, e: Export, args):
        c = self.t.call(self.h, e.symbol, args, seed=self.seed)
        return self._run(c, lambda v: _value(e.returns, v))

    def action(self, e: Export, args, comp: str, pins: dict):
        parent = self.t.sub(self.h, comp) if comp else self.h
        seed = self.top.action_seed()
        obj = self.t.new(e.qname, parent, seed=seed)
        try:
            for path, v in pins.items():
                self.t.pin(obj, path, _pin_text(v))
            c = self.t.call(obj, "", args, seed=seed)
        except BaseException:
            self.t.release(obj)
            raise

        def done(_v):
            self.t.release(obj)
        if self.async_:
            async def go():
                try:
                    return await self._run(c, lambda v: None)
                finally:
                    done(None)
            return go()
        try:
            return self._run(c, lambda v: None)
        finally:
            done(None)

    def run_end(self):
        comps = getattr(self.api.model, "components", None)
        if comps is None or comps.run_end_coro is None \
                or not self.t.handles.run_started:
            return _nothing(self.async_)
        return self._run(self.t.call(self.h, "$run_end", seed=self.seed),
                         lambda v: None)

    def release(self) -> None:
        if self.h:
            self.t.release(self.h)
            self.h = 0


async def _nothing_async():
    return None


def _nothing(async_: bool):
    return _nothing_async() if async_ else None


def _pin_text(v) -> str:
    """An override's value as the text ``pin`` parses by the field's type."""
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "true" if v else "false"
    try:
        return str(int(v))
    except (TypeError, ValueError):
        raise PssvmError(f"override value {v!r} is not a PSS value") from None


async def _drive(c, seam: _Seam, wait_time) -> None:
    """Run be-bc call ``c`` to DONE on the running event loop. Each request
    is a task: memory accesses of one executor reach ``imp`` in issue order
    (one after another), imports overlap -- the rule ``zsp_rt_bc_ctxt``
    keeps in simulation (owner ruling, 2026-11-26). A PSS wait awaits
    ``wait_time(ticks)``, else yields to the loop."""
    from zuspec.be.bc.interp.host import DONE, ERROR, REQS, WAIT
    pending: Dict[asyncio.Task, Any] = {}
    order: Dict[int, asyncio.Lock] = {}

    async def one(q):
        if q.api == API_MEM:
            lock = order.setdefault(q.executor, asyncio.Lock())
            async with lock:
                v = seam.serve(q)
                return (await v) if inspect.isawaitable(v) else v
        v = seam.serve(q)
        return (await v) if inspect.isawaitable(v) else v

    def finish(done):
        for t in done:
            q = pending.pop(t)
            exc = t.exception()
            if exc is not None:
                c.fail(q.req_id, exc)
            else:
                v = t.result()
                c.complete(q.req_id, int(v) if isinstance(v, bool) else v)

    try:
        while True:
            r = c.run()
            if r.status == DONE:
                return
            if r.status == ERROR:
                raise r.exc
            if r.status == REQS:
                while (q := c.take()) is not None:
                    pending[asyncio.ensure_future(one(q))] = q
            elif r.status == WAIT and r.on == "TIME" and not pending:
                if wait_time is not None:
                    v = wait_time(r.delay)
                    if inspect.isawaitable(v):
                        await v
                else:
                    await asyncio.sleep(0)
                continue
            elif r.status == WAIT and not pending:
                await asyncio.sleep(0)      # another task may notify or end
                continue
            if pending:
                done, _ = await asyncio.wait(
                    pending, return_when=asyncio.FIRST_COMPLETED)
                finish(done)
    finally:
        for t in pending:
            t.cancel()


class _GenPyEngine:
    """An op-model-py module of the same model: the root class built with
    ``imp`` and the constructor arguments, an export its method. It has no
    solver, so the refusals are those of a model with no randomization."""

    def __init__(self, vm: Vm, api: RootApi, imp, wait_time):
        self.api = api
        self.async_ = vm.await_style == "async"
        mod = vm._module
        if isinstance(mod, (str, os.PathLike)):
            mod = _import_path(os.fspath(mod))
        from .targets.py.naming import class_name
        cls = getattr(mod, class_name(short(api.qname)), None)
        if cls is None:
            raise PssvmError(f"{getattr(mod, '__file__', mod)} has no class "
                             f"for {api.qname}")
        self.cls, self.imp, self.dut = cls, imp, None

    def construct(self, args) -> None:
        self.dut = self.cls(self.imp, *args)

    def _method(self, e: Export):
        m = getattr(self.dut, _mangle(short(e.qname)), None)
        if m is None:
            raise PssvmError(f"the generated {self.cls.__name__} has no "
                             f"method for {e.qname} (was it exported when "
                             f"the module was generated?)")
        return m

    def function(self, e: Export, args):
        v = self._method(e)(*args)
        if self.async_:
            async def go():
                return _value(e.returns, await v)
            return go()
        return _value(e.returns, v)

    def action(self, e: Export, args, comp: str, pins: dict):
        if comp or pins:
            raise PssvmError(f"engine gen-py: {e.qname}: field overrides and "
                             f"comp= need a solver (engine 'py')")
        return self._method(e)(*args)

    def run_end(self):
        return _nothing(self.async_)

    def release(self) -> None:
        self.dut = None


def _import_path(path: str):
    import importlib.util
    import sys
    # Package layout: a file inside the package (or the package folder)
    # loads the package, whose `__init__` exports the component classes.
    pkg = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
    init = os.path.join(pkg, "__init__.py")
    if os.path.isfile(init):
        name = os.path.basename(os.path.abspath(pkg))
        spec = importlib.util.spec_from_file_location(
            name, init, submodule_search_locations=[pkg])
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    d = os.path.dirname(os.path.abspath(path))
    if d not in sys.path:
        sys.path.insert(0, d)     # the module imports pssc_rt beside it
    name = os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _CEngine:
    """rt-eng's C engine (ctypes). It lags pyvm by owner direction: the
    image's own root, built with no constructor arguments; functions and
    actions by entry, with no overrides or ``comp=``."""

    def __init__(self, vm: Vm, api: RootApi, imp, wait_time):
        from .testing import native
        if api.qname != vm.roots[0]:
            raise PssvmError(f"engine c runs the image's own root "
                             f"({vm.roots[0]}), not {api.qname}")
        if api.ctor_params:
            raise PssvmError(f"engine c: {api.qname}'s constructor takes "
                             f"arguments, which the C engine cannot pass yet "
                             f"(M14); use engine 'py'")
        try:
            native.check_model(api.model)
        except native.NativeUnsupported as e:
            raise PssvmError(f"engine c: {e}") from None
        from zuspec.rt.eng.host import Engine
        self.native, self.seed, self.top = native, vm.seed, vm
        self.api, self.seam = api, _Seam(api.model, imp)
        self.eng = Engine(native.engine_lib(native.needs_solver(api.model)),
                          vm.data, native.ENGINE_OPTS)
        self.eng.on_message(native.print_message)

    def construct(self, args) -> None:
        self.eng.construct()

    def _run(self, call):
        from zuspec.rt.eng.host import run_sync
        return run_sync(call, memory=self.seam, import_provider=self.seam)

    def function(self, e: Export, args):
        v = self._run(self.eng.call(e.symbol, args, seed=self.seed))
        return _value(e.returns, v)

    def action(self, e: Export, args, comp: str, pins: dict):
        if comp or pins:
            raise PssvmError(f"engine c: {e.qname}: field overrides and comp= "
                             f"are not in the C engine yet (M14)")
        n = self.native._action_obj(self.api.model, e.symbol)
        self._run(self.eng.call(e.symbol, args, seed=self.top.action_seed(),
                                obj_slots=n))

    def run_end(self):
        return None

    def release(self) -> None:
        self.eng.free()
