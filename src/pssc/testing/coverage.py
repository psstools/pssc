"""Code coverage of a debug-lowered model (P2.7b): the collector moved to
be-bc (``zuspec.be.bc.cov.coverage``, full-PSS plan F1.10/F1.11) and is
re-exported here. What stays is what needs the pssc front end:
:func:`boundary` (which scopes count: the code under test, not the tests,
fixtures, mocks, ``pssunit_pkg`` or the standard libraries) and
:func:`envelope_ops` (the operations of the envelope, P5.7, with
:func:`_point_spec`)."""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, Iterable, Optional, Set

from . import sources as _sources
from zuspec.be.bc.cov.coverage import (  # noqa: F401
    VERSION, Coverage, point_id, _bins, _count, _cross, _envelope_point,
    _point_bin, _point_bins, _where)

# -- the boundary (P2.7c2) ------------------------------------------------------

STD_PKGS = ("pssunit_pkg", "std_pkg", "addr_reg_pkg", "executor_pkg",
            "sync_pkg", "sml_pkg")
UNDER_TEST = "pssunit_pkg::under_test"
NOCOVER = "pssunit_pkg::nocover"
COVER_CROSS = "pssunit_pkg::cover_cross"


def boundary(ctx, items: Iterable = (), scopes: Iterable[str] = ()
             ) -> Callable[[str], bool]:
    """Which coverage scopes count, as a predicate on a point's scope.

    The component types under test are ``scopes`` (``--cov-scope``) and the
    ``@pssunit_pkg::under_test {.comp=...}`` of the tests' root components
    and their bases. With any, a scope counts only if its type is one of
    them, a type derived from one, a base of one, or (recursively) the type
    of a sub-component of one -- or an action of such a component. With
    none, every scope counts but the excluded ones, which never do: the
    standard libraries and ``pssunit_pkg``, the tests' root components and
    their bases, ``mock_c`` components, test actions, and anything marked
    ``@pssunit_pkg::nocover`` (a component, an action, or a function).

    A scope that is no type's (a package-level function) counts only when
    no component is named under test.
    """
    from pssc import annotations
    from .catalog import FIXTURE_BASE, base_chain, function_of
    from .discover import resolve_type_name
    from .hooks import MOCK

    tm: Dict[str, Any] = ctx.type_map
    parents: Dict[str, str] = getattr(ctx, "parent_comp_names", None) or {}
    chains: Dict[str, list] = {}

    def chain(name):
        if name not in chains:
            dt = tm.get(name)
            try:
                chains[name] = base_chain(ctx, dt) if dt is not None else []
            except Exception:
                chains[name] = []
        return chains[name]

    def resolve(name):
        if name in tm:
            return name
        try:
            return resolve_type_name(ctx, name)
        except Exception:
            return None

    def anns(node, qname):
        return [a for a in getattr(node, "annotations", None) or []
                if getattr(a, "type_qname", None) == qname]

    std = {id(dt) for k, dt in tm.items() if k.split("::")[0] in STD_PKGS}

    def is_std(name):
        dt = tm[name]
        if id(dt) in std or name.split("::")[0] in STD_PKGS:
            return True
        f = getattr(getattr(dt, "loc", None), "file", None) or ""
        return (os.sep + "std_libs" + os.sep in f or os.sep + "stdlib" + os.sep in f
                or bool(f) and _sources.is_library_file(f))

    # -- what never counts
    items = list(items)
    dropped: Set[str] = set()
    for it in items:
        dropped.add(it.comp)
        dropped.update(c for c in chain(it.comp) if c in tm)
        if it.kind == "action":
            dropped.add(it.decl)
    for name, dt in tm.items():
        if anns(dt, NOCOVER) or MOCK in chain(name) or FIXTURE_BASE in chain(name):
            dropped.add(name)
    nocover_fns = {(name, fn.name) for name, dt in tm.items()
                   for fn in getattr(dt, "functions", None) or []
                   if anns(fn, NOCOVER)}

    # -- what is under test
    named: Set[str] = set()
    for s in scopes:
        r = resolve(s)
        if r is None:
            raise ValueError(f"--cov-scope: no component type '{s}'")
        named.add(r)
    for root in {it.comp for it in items}:
        for c in [root] + chain(root):
            for a in anns(tm.get(c), UNDER_TEST):
                r = resolve(a.values.get("comp") or "")
                if r is not None:
                    named.add(r)
    under: Optional[Set[str]] = None
    if named:
        under = set()
        todo = list(named)
        while todo:
            c = todo.pop()
            if c in under:
                continue
            under.add(c)
            todo.extend(n for n in tm if c in chain(n))       # derived
            for f in getattr(tm.get(c), "fields", None) or []:
                dt = getattr(f, "datatype", None)
                dt = getattr(dt, "element_type", None) or dt
                n = getattr(dt, "name", None)
                if n and type(dt).__name__ == "DataTypeComponent":
                    r = resolve(n)
                    if r is not None:
                        todo.append(r)
        under.update(b for c in list(under) for b in chain(c) if b in tm)

    short: Dict[str, list] = {}
    for n in tm:
        short.setdefault(n.rpartition("::")[2], []).append(n)

    def keep(scope: str) -> bool:
        name, fn = scope, None
        if "::" not in name and name not in tm and len(short.get(name, ())) == 1:
            # an action's exec coroutine is named by the action alone
            # (``abort_a/body/0``): its type is the one of that name
            name = short[name][0]
        if name not in tm:
            name, _, fn = scope.rpartition("::")
            if name not in tm:
                return under is None and name.split("::")[0] not in STD_PKGS
        if name in dropped or is_std(name):
            return False
        comp = parents.get(name)
        if comp is not None and (comp in dropped or is_std(comp)):
            return False
        if fn is not None:
            decl = function_of(ctx, name, fn)
            if decl is not None and tuple(decl.rsplit("::", 1)) in nocover_fns:
                return False
        if under is None:
            return True
        return name in under or comp in under

    return keep


# -- the operation envelope (P5.7) -----------------------------------------------

def envelope_ops(ctx, keep: Optional[Callable[[str], bool]] = None
                 ) -> Dict[str, Dict]:
    """The operations of the envelope: each public function (an exported
    operation, ``op_api.public_functions``) of each component type, named
    ``<comp type>::<fn>``, that ``keep`` (:func:`boundary`) keeps. Per
    operation, its parameters' and result's point specs
    (:func:`_point_spec`); plain data, so it goes to ``-j`` workers."""
    from pssc.targets.op_api import public_functions
    out: Dict[str, Dict] = {}
    for name, dt in sorted((getattr(ctx, "type_map", None) or {}).items()):
        if type(dt).__name__ != "DataTypeComponent":
            continue
        try:
            fns = public_functions(dt, None)
        except Exception:
            continue
        for fn in fns:
            op = f"{name}::{fn.name}"
            if keep is not None and not keep(op):
                continue
            params = []
            for a in getattr(getattr(fn, "args", None), "args", None) or ():
                p = _point_spec(getattr(a, "annotation", None))
                params.append(dict(p or {}, name=a.arg, bins=bool(p)))
            res = _point_spec(getattr(fn, "returns", None))
            points = {p["name"] for p in params if p["bins"]}
            if res is not None:
                points.add("result")
            crosses = []
            for a in getattr(fn, "annotations", None) or ():
                if getattr(a, "type_qname", None) != COVER_CROSS:
                    continue
                names = [n.strip() for n in
                         str((a.values or {}).get("params") or "").split(",")
                         if n.strip()]
                if len(names) >= 2 and set(names) <= points \
                        and names not in crosses:
                    crosses.append(names)
            out[op] = {"params": params, "result": res, "crosses": crosses}
    return out


def _point_spec(dt) -> Optional[Dict[str, Any]]:
    """A parameter's or result's type, as what its bins need: ``enum``
    (items), ``bool`` or ``int`` (width, signed); None: no coverpoint (a
    string, struct, chandle, or void)."""
    if dt is None:
        return None
    cn = type(dt).__name__
    if cn == "DataTypeEnum":
        return {"type": dt.name or "enum", "kind": "enum",
                "items": dict(getattr(dt, "items", None) or {})}
    if cn == "DataTypeBool" or (cn == "DataTypeInt" and dt.name == "bool"):
        return {"type": "bool", "kind": "bool"}
    if cn == "DataTypeInt":
        w = int(getattr(dt, "bits", 32) or 32)
        sg = bool(getattr(dt, "signed", False))
        return {"type": (f"int[{w}]" if w != 32 else "int") if sg else f"bit[{w}]",
                "kind": "int", "width": w, "signed": sg}
    return None
