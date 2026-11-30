"""Exec bodies as component functions, for the generated-C path (W4).

The c-host target inlines each traversed action into the root's coroutine.
Its exec body used to be inlined too, which left be-sw to render ``comp``,
component functions and registers -- none of which it knows. This pre-pass
moves each body to where op-model-c can render it: a function on the action's
context component.

For a traversed action ``A`` with an exec body, in context component ``C``:

  * ``struct A__f_s`` holds ``A``'s data fields;
  * ``function void A__body(A__f_s a)`` is added to ``C``. op-model-c passes a
    struct parameter by handle, so a field the body writes reaches the caller.
  * In the body, ``comp.X`` becomes ``X`` and ``self.f`` becomes ``a.f``.

``comp`` binds to the single instance of ``C``; a context type with more than
one instance is refused for now.
"""
from __future__ import annotations

import copy as _copy
import dataclasses as _dc
from typing import Dict, Optional

import zuspec.ir.core as ir

from ..diag import Refusal
from .sw_lower import (_is_action, _iter_traversals, _resolve_action_type,
                       _resolve_sub_action, _scope_of)

#: The name of the body function's struct parameter.
PARAM = "a"


def struct_name(action_name: str) -> str:
    return action_name.split("::")[-1] + "__f_s"


def body_name(action_name: str) -> str:
    return action_name.split("::")[-1] + "__body"


def _is_data(dt) -> bool:
    """A field the struct can hold: not a reference to an action, flow object
    or component."""
    if isinstance(dt, (ir.DataTypeRef, ir.DataTypeClass)):
        return False
    if isinstance(dt, ir.DataTypeArray):
        return _is_data(dt.element_type)
    return True


def _iter_anon(act_ir):
    """``ActivityAnonTraversal`` nodes (``do A;``), which `_iter_traversals`
    does not yield."""
    if isinstance(act_ir, ir.ActivityAnonTraversal):
        yield act_ir
        return
    for attr in ("stmts", "body"):
        for s in getattr(act_ir, attr, None) or []:
            yield from _iter_anon(s)
    for br in getattr(act_ir, "branches", None) or []:
        for s in br.body:
            yield from _iter_anon(s)


def traversed_actions(type_m) -> set:
    """Keys of the actions some activity traverses, by handle or by ``do``."""
    out = set()
    for name, dt in type_m.items():
        act_ir = getattr(dt, "activity_ir", None) if _is_action(dt) else None
        if act_ir is None:
            continue
        scope = _scope_of(name)
        for trav in _iter_traversals(act_ir):
            key, _ = _resolve_sub_action(dt, trav.handle, type_m, scope)
            if key:
                out.add(key)
        for trav in _iter_anon(act_ir):
            key = trav.type_qname if trav.type_qname in type_m else \
                _resolve_action_type(trav.action_type, type_m, scope)[0]
            if key:
                out.add(key)
    return out


def _rewrite(node, fields):
    """``self.comp`` -> ``self``; ``self.f`` (``f`` a field of the action) ->
    ``self.a.f`` (a parameter reads as ``self.<name>`` in a function body)."""
    if isinstance(node, ir.ExprAttribute) and isinstance(node.value, ir.TypeExprRefSelf):
        if node.attr == "comp":
            return node.value
        if node.attr in fields:
            return _dc.replace(node, value=ir.ExprAttribute(
                value=ir.TypeExprRefSelf(), attr=PARAM))
        return node
    if not _dc.is_dataclass(node):
        return node
    changes = {}
    for f in _dc.fields(node):
        v = getattr(node, f.name)
        if isinstance(v, ir.Base):
            nv = _rewrite(v, fields)
            if nv is not v:
                changes[f.name] = nv
        elif isinstance(v, list) and v:
            nl = [_rewrite(x, fields) if isinstance(x, ir.Base) else x for x in v]
            if any(a is not b for a, b in zip(nl, v)):
                changes[f.name] = nl
    return _dc.replace(node, **changes) if changes else node


def _comp_instances(type_m) -> Dict[str, int]:
    """Instances of each component type in the tree(s), by type_m key.

    A component no other component instantiates is a root (one instance); a
    field of component type adds its parent's count, times an array's size.
    """
    comps = {k: dt for k, dt in type_m.items()
             if isinstance(dt, ir.DataTypeComponent) and not _is_action(dt)}
    by_id = {}
    for k, dt in comps.items():
        by_id.setdefault(id(dt), k)

    def child_key(fdt, scope):
        n = 1
        while isinstance(fdt, ir.DataTypeArray):
            n *= fdt.size if isinstance(fdt.size, int) else 2
            fdt = fdt.element_type
        if isinstance(fdt, ir.DataTypeComponent):
            return by_id.get(id(fdt)), n
        ref = getattr(fdt, "ref_name", None)
        for cand in (f"{scope}::{ref}" if scope and ref else None, ref):
            if cand in comps:
                return by_id[id(comps[cand])], n
        return None, 0

    edges = {k: [] for k in set(by_id.values())}
    for k in edges:
        for fld in comps[k].fields:
            ck, n = child_key(fld.datatype, _scope_of(k))
            if ck is not None and ck != k:
                edges[k].append((ck, n))
    children = {ck for es in edges.values() for ck, _ in es}
    count: Dict[str, int] = {}

    def visit(k, n, depth=0):
        count[k] = count.get(k, 0) + n
        if depth < 64:
            for ck, m in edges[k]:
                visit(ck, n * m, depth + 1)

    for k in edges:
        if k not in children:
            visit(k, 1)
    return count


def lift_bodies(ctx, extra=()):
    """Return a shallow copy of ``ctx`` (an ``AstToIrContext``) whose context
    components carry ``<A>__body`` for every traversed action with an exec
    body, and whose ``type_map`` has the ``<A>__f_s`` structs. ``ctx`` itself
    is not changed. ``extra``: more action keys to lift (an atomic root)."""
    type_m = ctx.type_map
    traversed = traversed_actions(type_m) | set(extra)
    counts: Optional[Dict[str, int]] = None
    new_tm = dict(type_m)
    added: Dict[str, list] = {}

    for name in sorted(traversed):
        act = type_m.get(name)
        if act is None or not _is_action(act):
            continue
        body = next((fn for fn in act.functions or [] if fn.name == "body"), None)
        if body is None:
            continue
        scope = _scope_of(name)
        comp = type_m.get(scope)
        if not isinstance(comp, ir.DataTypeComponent):
            raise Refusal(f"action {name}: its context component {scope!r} "
                          f"is not found", body, act)
        if counts is None:
            counts = _comp_instances(type_m)
        if counts.get(scope, 1) > 1:
            raise Refusal(
                f"action {name} cannot be lowered to C: its exec body runs on "
                f"component {scope}, which has {counts[scope]} instances "
                f"(C supports one)", body, act)

        fields = [f for f in act.fields or [] if _is_data(f.datatype)]
        sname = struct_name(name)
        st = ir.DataTypeStruct(name=sname, py_type=None, super=None,
                               fields=[_copy.copy(f) for f in fields])
        new_tm[f"{scope}::{sname}" if scope else sname] = st
        fn = ir.Function(
            loc=body.loc, name=body_name(name),
            args=ir.Arguments(args=[ir.Arg(loc=body.loc, arg=PARAM, annotation=st)]),
            body=[_rewrite(s, {f.name for f in fields}) for s in body.body],
            returns=None, metadata={})
        added.setdefault(scope, []).append(fn)

    for scope, fns in added.items():
        old = type_m[scope]
        new = _dc.replace(old, functions=list(old.functions or []) + fns)
        for k, dt in type_m.items():
            if dt is old:
                new_tm[k] = new

    out = _copy.copy(ctx)
    out.type_map = new_tm
    return out
