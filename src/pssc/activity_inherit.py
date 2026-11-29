"""Activities and inheritance (LRM 17.1, Table 27).

A derived action's (or monitor's) activity *shadows* its base's, and may
run the base's with `super;`. With no activity of its own there is nothing
to shadow: it runs the base's. `complete(ctx)` writes both into the IR, so
every consumer walks one type's ``activity_ir`` and finds the activity it
runs, the way `action_override` hands consumers plain types:

* a derived type with no activity gets its base's (after the base's own is
  completed), as a new top-level block over the same statements;
* each `super;` (``ActivitySuper``) is replaced, in its statement list, by
  the statements of the base's (completed) activity -- none when the base
  has no activity. `super;` in a type with no base is an error.

The base's statements are shared, not copied: an IR activity node is never
edited in place once built (`action_override` and the dispatch copy what
they change). It runs before `action_override.apply`, so a derived action's
`override` block reaches the activity it inherits (LRM Ex 226).
"""
from __future__ import annotations

import copy
import dataclasses as dc
from typing import Any, Dict, Optional, Set

from zuspec.ir import core as ir


def _is_activity_owner(dt) -> bool:
    return (isinstance(dt, ir.DataTypeClass)
            and not isinstance(dt, ir.DataTypeComponent)
            and getattr(dt, "flow_kind", None) is None)


def _base(tm: Dict[str, Any], dt) -> Optional[Any]:
    name = getattr(getattr(dt, "super", None), "ref_name", None)
    base = tm.get(name) if name else None
    return base if _is_activity_owner(base) else None


def _where(dt) -> str:
    line = getattr(getattr(dt, "loc", None), "line", None)
    return f"line {line}: " if line and line > 0 else ""


def _expand(node, base_stmts, state):
    """*node* with each `super;` in a statement list replaced by
    *base_stmts*: the same object when nothing changes, else a copy."""
    if isinstance(node, list):
        out, changed = [], False
        for n in node:
            if isinstance(n, ir.ActivitySuper):
                state["seen"] = True
                out.extend(base_stmts or ())
                changed = True
                continue
            nn = _expand(n, base_stmts, state)
            changed |= nn is not n
            out.append(nn)
        return out if changed else node
    if isinstance(node, tuple):
        out = tuple(_expand(n, base_stmts, state) for n in node)
        return out if any(a is not b for a, b in zip(out, node)) else node
    if not isinstance(node, (ir.ActivityStmt, ir.SelectBranch, ir.MatchCase)):
        return node
    if isinstance(node, ir.ActivitySuper):
        # Alone where a statement list was expected (a branch body that is
        # one statement): a sequence of the base's statements.
        state["seen"] = True
        return ir.ActivitySequenceBlock(stmts=list(base_stmts or ()))
    repl = {}
    for fd in dc.fields(node):
        v = getattr(node, fd.name)
        if isinstance(v, (list, tuple, ir.ActivityStmt, ir.SelectBranch, ir.MatchCase)):
            nv = _expand(v, base_stmts, state)
            if nv is not v:
                repl[fd.name] = nv
    if not repl:
        return node
    out = copy.copy(node)
    for k, v in repl.items():
        setattr(out, k, v)
    return out


def _complete(ctx, tm, dt, done: Set[int], stack: Set[int]) -> None:
    if id(dt) in done:
        return
    if id(dt) in stack:
        return                  # an inheritance cycle: reported elsewhere
    stack.add(id(dt))
    base = _base(tm, dt)
    if base is not None:
        _complete(ctx, tm, base, done, stack)
    stack.discard(id(dt))
    done.add(id(dt))
    act = dt.activity_ir
    base_act = base.activity_ir if base is not None else None
    base_stmts = (list(base_act.stmts) if isinstance(base_act, ir.ActivitySequenceBlock)
                  else [base_act] if base_act is not None else [])
    if act is None:
        if base_act is not None:
            inh = ir.ActivitySequenceBlock(stmts=base_stmts)
            inh.loc = getattr(base_act, "loc", None)
            dt.activity_ir = inh
        return
    state = {"seen": False}
    new = _expand(act, base_stmts, state)
    if state["seen"] and base is None:
        ctx.add_error(f"{_where(dt)}`super;` in the activity of "
                      f"'{getattr(dt, 'name', '?')}', which has no base type "
                      f"(LRM 17.1)")
        return
    if new is not act:
        dt.activity_ir = new


def _body_of(tm, dt):
    """The `exec body` *dt* runs: its own, else the nearest base's, as
    (block, declaring type); (None, None) when there is none."""
    seen: Set[int] = set()
    while dt is not None and id(dt) not in seen:
        seen.add(id(dt))
        for fn in getattr(dt, "functions", None) or ():
            if (getattr(fn, "metadata", None) or {}).get("exec_kind") == "body":
                return fn, dt
        dt = _base(tm, dt)
    return None, None


def _check_compound_body(ctx, tm, dt) -> None:
    """LRM 9.2.1 a: an action with an activity is compound, and a compound
    action shall not specify an `exec body` -- the two are mutually
    exclusive. Its body would never run (the activity is what a traversal
    runs), so it is refused, at the body, rather than dropped. Either may be
    inherited: an activity is (17.1), and so is an exec block."""
    if dt.activity_ir is None or getattr(dt, "is_abstract", False):
        return
    fn, owner = _body_of(tm, dt)
    if fn is None:
        return
    name = getattr(dt, "name", "?")
    line = getattr(getattr(fn, "loc", None), "line", None)
    where = f"line {line}: " if line and line > 0 else _where(dt)
    whose = "" if owner is dt else f" (inherited from '{getattr(owner, 'name', '?')}')"
    ctx.add_error(
        f"{where}action '{name}' has an activity, so it is a compound action, "
        f"and a compound action shall not have an `exec body`{whose} (LRM "
        f"9.2.1 a: activity and body are mutually exclusive); move the "
        f"body's work into an atomic action the activity traverses")


def complete(ctx) -> None:
    """Give every derived action and monitor the activity it runs (see the
    module doc), in place; refuse a compound action with an `exec body`."""
    tm = getattr(ctx, "type_map", None) or {}
    done: Set[int] = set()
    owners = []
    for dt in list(tm.values()):
        if _is_activity_owner(dt) and id(dt) not in done:
            owners.append(dt)
            _complete(ctx, tm, dt, done, set())
    for dt in owners:
        _check_compound_body(ctx, tm, dt)
