"""An image's target code does not write component fields (LRM 9.1.4.1,
9.1.6, 20.7.3 b).

The rule is `field_writes`'s, for the actions and functions of a ZBC image
instead of an operation model: every action may run, so every action's
``body`` counts, and so do the ``run_start``/``run_end`` execs, every
`target` function and every exported package function. A write is found through the component's
bases and sub-components, and through the functions the code calls; a call
through a base component is followed into each override the image has.

Test code is not the model: a component derived from one of ``pssunit_pkg``
(a ``fixture_c``, the ``rt_c`` ledger, a ``mock_c`` double) may keep its state
in fields, which the test runner reads (``share_tree``). The model's
components in a fixture may not.

Not followed: a component field changed through a struct parameter, and a
function without `target` that only a test function or a host calls.
"""
from __future__ import annotations

import os
from typing import Dict, Iterator, List, Optional, Tuple

from ..diag import at
from .field_writes import _params, _walk
from . import pkg_functions as pf
from .progseq_model import _dt_name

__all__ = ["refusals"]

#: exec kinds that run on the target
TARGET_EXECS = ("body", "run_start", "run_end")
#: ones that run while the scenario is solved, or the tree is built
SOLVE_EXECS = ("init", "init_down", "init_up", "pre_solve", "post_solve",
               "pre_body")


class _Types:
    def __init__(self, ctx, root: str):
        self.tm = ctx.type_map
        self.root = self.tm.get(root)
        self.pkg = pf.declared(ctx)
        self.tree = self._tree(root)

    def resolve(self, dt):
        return self.tm.get(getattr(dt, "ref_name", None)
                           or getattr(dt, "name", None), dt)

    def bases(self, dt) -> Iterator[object]:
        """``dt``, then its base, and so on up."""
        seen = set()
        while dt is not None and id(dt) not in seen:
            seen.add(id(dt))
            yield dt
            sup = getattr(dt, "super", None)
            dt = self.resolve(sup) if sup is not None else None

    def field(self, dt, name):
        """The type of field ``name`` of ``dt`` or a base; None if none."""
        for t in self.bases(dt):
            for f in getattr(t, "fields", None) or []:
                if f.name == name:
                    return self.resolve(f.datatype)
        return None

    def function(self, dt, name):
        """The function that a call on an instance of ``dt`` runs."""
        for t in self.bases(dt):
            for f in getattr(t, "functions", None) or []:
                if f.name == name:
                    return f
        return None

    def is_comp(self, dt) -> bool:
        return _dt_name(dt) == "DataTypeComponent"

    def is_test(self, dt) -> bool:
        return any(os.path.basename(getattr(getattr(t, "loc", None), "file",
                                            None) or "") == "pssunit_pkg.pss"
                   for t in self.bases(dt))

    def _tree(self, root: str) -> List[object]:
        """The component types instantiated under ``root``, root first."""
        out, stack = [], [self.tm.get(root)]
        while stack:
            dt = stack.pop()
            while dt is not None and getattr(dt, "element_type", None) is not None:
                dt = self.resolve(dt.element_type)
            if dt is None or not self.is_comp(dt) or any(dt is o for o in out):
                continue
            out.append(dt)
            for t in self.bases(dt):
                stack.extend(self.resolve(f.datatype)
                             for f in getattr(t, "fields", None) or [])
        return out

    def overriders(self, dt) -> List[object]:
        """The tree's component types a reference to ``dt`` can hold."""
        return [c for c in self.tree
                if any(b is dt for b in self.bases(c))] or [dt]


class _Scope:
    """Where a body runs: ``this`` is `self`'s type (None in a package
    function); ``comp`` an action's component, else None."""
    def __init__(self, types, fn, this, comp):
        self.types, self.fn, self.this, self.comp = types, fn, this, comp
        self.params = _params(fn)

    def type_of(self, e):
        cn = _dt_name(e)
        if cn == "TypeExprRefSelf":
            return self.this
        if cn == "TypeExprRefRoot":     # `pss_top.sub.x`
            return self.types.root
        if cn == "ExprSubscript":
            t = self.type_of(e.value)
            et = getattr(t, "element_type", None)
            return self.types.resolve(et) if et is not None else None
        if cn == "ExprAttribute":
            if _dt_name(e.value) == "TypeExprRefSelf":
                if e.attr in self.params:
                    return None         # a parameter is spelled `self.p` too
                if e.attr == "comp" and self.comp is not None:
                    return self.comp
            t = self.type_of(e.value)
            return self.types.field(t, e.attr) if t is not None else None
        return None

    def written(self, e) -> Optional[Tuple[object, str]]:
        """``(component type, path)`` if ``e`` is in a component's field."""
        path: List[str] = []
        while _dt_name(e) in ("ExprSubscript", "ExprAttribute"):
            if _dt_name(e) == "ExprAttribute":
                path.append(e.attr)
                own = _dt_name(e.value) == "TypeExprRefSelf"
                t = None if own and e.attr in self.params \
                    else self.type_of(e.value)
                if t is not None and self.types.is_comp(t) \
                        and self.types.field(t, e.attr) is not None:
                    return t, ".".join(path[::-1])
            e = e.value
        return None


def _writes(scope) -> Iterator[Tuple[object, str, object]]:
    for n in _walk(getattr(scope.fn, "body", None)):
        cn = _dt_name(n)
        tgts = (n.targets if cn == "StmtAssign" else
                [n.target] if cn in ("StmtAugAssign", "StmtAnnAssign") else [])
        if cn == "ExprCall" and getattr(n.func, "attr", None) == "try_get" \
                and n.args:
            tgts = [n.args[0]]
        for t in tgts:
            w = scope.written(t)
            if w is not None:
                yield w[0], w[1], n


def _calls(scope) -> Iterator[Tuple[object, object]]:
    """``(instance type, function)`` for each call; the type is None for a
    package function."""
    types = scope.types
    for n in _walk(getattr(scope.fn, "body", None)):
        if _dt_name(n) != "ExprCall":
            continue
        f = pf.callee(n, types.pkg)
        if f is not None:
            yield None, f
            continue
        f = n.func
        if _dt_name(f) == "ExprAttribute":
            t, name = scope.type_of(f.value), f.attr
        elif _dt_name(f) == "ExprRefLocal":
            t, name = scope.this, f.name
        else:
            continue
        if t is None or not types.is_comp(t):
            continue
        # `self` is the instance the walk came with; a field's type is exact
        for c in [t] if t is scope.this else types.overriders(t):
            hit = types.function(c, name)
            if hit is not None:
                yield c, hit


def _kind(fn) -> Optional[str]:
    return (getattr(fn, "metadata", None) or {}).get("exec_kind")


def _roots(types, exported) -> Iterator[Tuple[_Scope, str]]:
    owners: Dict[str, object] = {}
    for c in types.tree:
        for t in types.bases(c):
            owners.setdefault(t.name, t)
            for f in getattr(t, "functions", None) or []:
                sym = f"{t.name}::{f.name}"
                if _kind(f) in TARGET_EXECS:
                    yield _Scope(types, f, c, None), f"'exec {_kind(f)}' of '{t.name}'"
                elif getattr(f, "is_target", False):
                    yield _Scope(types, f, c, None), f"target function '{sym}'"
    for name in exported:
        if name in types.pkg:
            yield (_Scope(types, types.pkg[name], None, None),
                   f"exported function '{name}'")
    for name, dt in types.tm.items():
        owner = owners.get(str(name).rpartition("::")[0])
        if owner is None or _dt_name(dt) != "DataTypeClass":
            continue
        for f in getattr(dt, "functions", None) or []:
            if _kind(f) in TARGET_EXECS:
                for c in types.overriders(owner):
                    yield _Scope(types, f, dt, c), f"'exec {_kind(f)}' of '{name}'"


def refusals(ctx, root: str) -> List[str]:
    """One message per component field that a function or exec writes, and
    target code of the image of ``root`` reaches."""
    types = _Types(ctx, root)
    exported = [x.function for x in getattr(ctx, "exports", None) or ()
                if x.scope is None]
    msgs: List[str] = []
    seen, said = set(), set()
    for top, what in _roots(types, exported):
        stack = [top]
        while stack:
            sc = stack.pop()
            key = (id(sc.fn), id(sc.this), id(sc.comp))
            if key in seen:
                continue
            seen.add(key)
            if types.is_comp(sc.this) and types.is_test(sc.this):
                continue
            for comp, path, node in _writes(sc):
                if types.is_test(comp) or (id(sc.fn), path) in said:
                    continue
                said.add((id(sc.fn), path))
                via = "" if sc is top else f", in '{sc.fn.name}'"
                msgs.append(at((node, sc.fn),
                    f"{what} writes component field '{path}'{via}; a "
                    f"component's fields are set only while it is initialized "
                    f"(LRM 9.1.4.1, 9.1.6, 20.7.3 b). Keep run-time state in "
                    f"a local, a parameter or a channel"))
            for inst, f in _calls(sc):
                if getattr(f, "is_solve", False) or _kind(f) in SOLVE_EXECS:
                    continue        # not callable here; not this check's error
                stack.append(_Scope(types, f, inst, None))
    return msgs
