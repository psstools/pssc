"""`override` blocks in actions (LRM 20.5): specialize the types they reach.

`override { type A with B; }` in action T replaces the type of every action
field of type A in T -- and of every `do A`, an anonymous action field
(13.3.1.1) -- with B, a subtype of A, and so on down T's containment tree:
a field of T of type C runs a C whose own A fields are B's too.

Every consumer (ir-core's lowering, bc, the C engine, SV) lowers an action
TYPE once, not one per place it is used, so an override that depends on
where a type is used cannot be applied downstream. `apply(ctx)` applies it
here instead: an action whose fields or traversals an override changes gets
a copy of its type, `<name>__ovr<N>`, in the same component, and the field
or traversal names the copy. An action's own overrides (and its bases',
base first) are applied to the action itself, in place. Downstream sees
plain types.

A struct attribute field (`type S with S2;`, `instance a1.s with S2;`) is
retyped the same way in the action's field list. An override that reaches
a struct field inside another struct W gives W a copy, `<W>__ovr<N>`, with
the field retyped, as for actions.

`override { instance a1.x with B; }` in T replaces the type of the named
field `x` of T's field `a1` only (a `do` traversal has no instance path).

Precedence (20.5): walking up the containment tree, the outermost override
wins; in one container, an instance override beats a type override, and a
later override wins (a derived action's block comes after its base's).

An environment maps a type name, or "inst:<path>" with the path relative to
the action being built, to (with-type, rank): rank 0 is the action's own
block, a higher rank a container further out.

Types are copied, never edited: a field or activity node that changes is
copied with the new type name, so the declared types (and the other copies)
keep theirs.
"""
from __future__ import annotations

import copy
import dataclasses as dc
from typing import Dict, Optional, Tuple

Env = Dict[str, Tuple[str, int]]

from zuspec.ir import core as ir


def _is_action(dt) -> bool:
    return (isinstance(dt, ir.DataTypeClass)
            and not isinstance(dt, ir.DataTypeComponent)
            and getattr(dt, "flow_kind", None) is None)


def _super_qname(dt) -> Optional[str]:
    sup = getattr(dt, "super", None)
    return getattr(sup, "ref_name", None)


class _Specializer:
    def __init__(self, ctx):
        self.ctx = ctx
        tm = ctx.type_map
        # One qualified name per action object (a package action is in the
        # map under its simple name too).
        self.actions: Dict[str, object] = {}
        seen: Dict[int, str] = {}
        for q, dt in tm.items():
            if _is_action(dt) and len(q) > len(seen.get(id(dt), "")):
                seen[id(dt)] = q
        for i, q in seen.items():
            self.actions[q] = tm[q]
        # The types as declared: (super, fields, activity), read by every
        # specialization; the in-place results are written at the end.
        self.pristine = {q: (dt.super, list(dt.fields), dt.activity_ir)
                         for q, dt in self.actions.items()}
        self.memo: Dict[Tuple[str, frozenset], str] = {}
        self.in_place: Dict[str, object] = {}
        self.seq = 0

    # -- the override tables ------------------------------------------------

    def _chain(self, q):
        """*q* and its bases, base first."""
        out, seen = [], set()
        while q is not None and q in self.actions and q not in seen:
            seen.add(q)
            out.append(q)
            q = getattr(self.pristine[q][0], "ref_name", None)
        return out[::-1]

    def is_a(self, q, base) -> bool:
        return base in self._chain(q)

    def own_env(self, q) -> Env:
        env: Env = {}
        for c in self._chain(q):
            for kind, target, with_q, where in self.ctx.action_overrides.get(c, ()):
                env[target if kind == "type" else "inst:" + target] = (with_q, 0)
        return env

    def field_of(self, q, name):
        """The action field *name* declared in action *q* or a base."""
        for c in reversed(self._chain(q)):
            for f in self.pristine[c][1]:
                if getattr(f, "name", None) == name \
                        and getattr(f, "kind", None) == ir.FieldKind.Field \
                        and getattr(f, "type_qname", None) in self.actions:
                    return f
        return None

    # -- struct attribute fields (F8.8c2) -----------------------------------

    def struct(self, q):
        """The plain struct type named *q* (a field's type_qname, or an
        override's type), or None. A struct declared in a component is in
        the type map under its simple name."""
        if not q:
            return None
        tm = self.ctx.type_map
        dt = tm.get(q)
        if dt is None:
            dt = tm.get(q.rsplit("::", 1)[-1])
        if (isinstance(dt, ir.DataTypeStruct)
                and not isinstance(dt, ir.DataTypeClass)
                and getattr(dt, "flow_kind", None) is None):
            return dt
        return None

    def struct_is_a(self, q, base) -> bool:
        dt, want, seen = self.struct(q), self.struct(base), set()
        while dt is not None and id(dt) not in seen:
            if dt is want:
                return True
            seen.add(id(dt))
            dt = self.struct(_super_qname(dt))
        return False

    def struct_field_of(self, q, name):
        """The struct attribute field *name* of action *q* or a base."""
        for c in reversed(self._chain(q)):
            for f in self.pristine[c][1]:
                if getattr(f, "name", None) == name \
                        and getattr(f, "kind", None) == ir.FieldKind.Field \
                        and self.struct(getattr(f, "type_qname", None)) is not None:
                    return f
        return None

    def _check_struct(self, where, with_q, q, target):
        if self.struct(with_q) is None or not self.struct_is_a(with_q, q):
            self.ctx.add_error(
                f"{where}'{with_q}' does not inherit from '{q}', the type of "
                f"'{target}': an override's type must be a subtype of the type "
                f"it replaces (LRM 20.5)")

    def _struct_fields(self, dt):
        out, seen = [], set()
        while dt is not None and id(dt) not in seen:
            seen.add(id(dt))
            out += [f for f in getattr(dt, "fields", ()) or ()
                    if getattr(f, "kind", None) == ir.FieldKind.Field]
            dt = self.struct(_super_qname(dt))
        return out

    def build_struct(self, q: str, env: Env) -> str:
        """The name of struct *q* as used under *env*: *q* itself, or a copy
        `<q>__ovr<N>` whose struct attribute fields (its bases' too) are
        retyped (LRM 20.5: an override reaches down the containment tree)."""
        key = (q, frozenset(env.items()))
        done = self.memo.get(key)
        if done is not None:
            return done
        self.memo[key] = q
        dt = self.struct(q)
        sup = getattr(dt, "super", None)
        sq = getattr(sup, "ref_name", None)
        new_sup = sup
        if self.struct(sq) is not None:
            nq = self.build_struct(sq, env)
            if nq != sq:
                new_sup = ir.DataTypeRef(ref_name=nq)
        new_fields = [self._struct_field(f, env)
                      if getattr(f, "kind", None) == ir.FieldKind.Field
                      and self.struct(getattr(f, "type_qname", None)) is not None
                      else f for f in dt.fields]
        if new_sup is sup and all(a is b for a, b in zip(new_fields, dt.fields)):
            return q
        self.seq += 1
        nq = f"{q}__ovr{self.seq}"
        out = copy.copy(dt)
        out.super, out.fields = new_sup, new_fields
        out.name = f"{dt.name}__ovr{self.seq}"
        self.ctx.type_map[nq] = out
        if q in self.ctx.parent_comp_names:
            self.ctx.parent_comp_names[nq] = self.ctx.parent_comp_names[q]
        self.memo[key] = nq
        return nq

    def _struct_field(self, f, eff):
        """Struct attribute field *f* under *eff*: retyped in place of the
        field list, to the with-type, or to a copy of it whose own struct
        fields an override reaches (`build_struct`)."""
        tq, name = f.type_qname, getattr(f, "name", None)
        by_type = eff.get(tq)
        by_inst = eff.get(f"inst:{name}") if name is not None else None
        if by_inst is not None and (by_type is None or by_inst[1] >= by_type[1]):
            wq = by_inst[0]
        else:
            wq = by_type[0] if by_type is not None else tq
        wq = self.build_struct(wq, self.down(eff, name))
        if wq == tq:
            return f
        wdt = self.struct(wq)
        nf = copy.copy(f)
        nf.type_qname = wq
        dt = f.datatype
        if isinstance(dt, ir.DataTypeStruct):
            nf.datatype = wdt
        elif isinstance(getattr(dt, "element_type", None), ir.DataTypeStruct):
            nf.datatype = copy.copy(dt)
            nf.datatype.element_type = wdt
        else:
            nf.datatype = ir.DataTypeRef(ref_name=wq)
        return nf

    def _check_instance(self, owner, target, with_q, where):
        q, f = owner, None
        names = target.split(".")
        for i, name in enumerate(names):
            f = self.field_of(q, name) if q in self.actions else None
            if f is None:
                sf = (self.struct_field_of(q, name) if q in self.actions
                      else next((x for x in self._struct_fields(self.struct(q))
                                 if x.name == name and self.struct(
                                     getattr(x, "type_qname", None))), None))
                if sf is not None and i == len(names) - 1:
                    self._check_struct(where, with_q, sf.type_qname, target)
                    return
                if sf is not None:
                    q = sf.type_qname
                    continue
            if f is None:
                self.ctx.add_error(
                    f"{where}'{name}' in 'instance {target}' is not an action "
                    f"field of '{q}' (LRM 20.5)")
                return
            q = f.type_qname
        if with_q not in self.actions or not self.is_a(with_q, q):
            self.ctx.add_error(
                f"{where}'{with_q}' does not inherit from '{q}', the type of "
                f"'{target}': an override's type must be a subtype of the type "
                f"it replaces (LRM 20.5)")

    def check_tables(self):
        for owner, rows in self.ctx.action_overrides.items():
            for kind, target, with_q, where in rows:
                if kind == "instance":
                    self._check_instance(owner, target, with_q, where)
                    continue
                if self.struct(target) is not None:
                    self._check_struct(where, with_q, target, target)
                    continue
                if target not in self.actions:
                    what = ("a component type" if isinstance(
                        self.ctx.get_type(target), ir.DataTypeComponent)
                        else f"'{target}', which is not an action type")
                    self.ctx.add_error(
                        f"{where}an override of {what} in action '{owner}' "
                        + ("is an error (LRM 20.5)" if what == "a component type"
                           else "is not supported yet"))
                elif with_q not in self.actions or not self.is_a(with_q, target):
                    self.ctx.add_error(
                        f"{where}'{with_q}' does not inherit from '{target}': "
                        f"an override's type must be a subtype of the type it "
                        f"replaces (LRM 20.5)")

    # -- specialization -----------------------------------------------------

    def build(self, q: str, env: Env) -> str:
        """The name of action *q* as used under *env*: *q* itself, or a
        specialized copy."""
        if q not in self.actions:
            return q
        key = (q, frozenset(env.items()))
        done = self.memo.get(key)
        if done is not None:
            return done
        self.memo[key] = q          # a recursive use runs the declared type
        eff = {**self.own_env(q), **env}
        sup, fields, act = self.pristine[q]
        changed = False

        new_sup = sup
        sq = getattr(sup, "ref_name", None)
        if sq in self.actions:
            nq = self.build(sq, eff)
            if nq != sq:
                new_sup, changed = ir.DataTypeRef(ref_name=nq), True

        new_fields = []
        for f in fields:
            nf = self._field(f, eff)
            changed |= nf is not f
            new_fields.append(nf)
        new_act = self._walk(act, eff) if act is not None else None
        changed |= new_act is not act

        if not changed:
            return q
        orig = self.actions[q]
        out = copy.copy(orig)
        out.super, out.fields, out.activity_ir = new_sup, new_fields, new_act
        if not env:
            # The action's own overrides: applied to it, in place.
            self.in_place[q] = out
            return q
        self.seq += 1
        nq =f"{q}__ovr{self.seq}"
        out.name = f"{orig.name}__ovr{self.seq}"
        self.ctx.type_map[nq] = out
        if q in self.ctx.parent_comp_names:
            self.ctx.parent_comp_names[nq] = self.ctx.parent_comp_names[q]
        self.memo[key] = nq
        return nq

    @staticmethod
    def down(eff: Env, name: Optional[str]) -> Env:
        """The environment for the action in field *name* (None: a `do`):
        every type entry, and the instance entries under *name*, one rank
        further out. Ranks are renumbered 1.. so a recursive use meets the
        same environment again."""
        out: Env = {}
        pre = None if name is None else f"inst:{name}."
        for k, (w, r) in eff.items():
            if not k.startswith("inst:"):
                out[k] = (w, r)
            elif pre is not None and k.startswith(pre):
                out["inst:" + k[len(pre):]] = (w, r)
        dense = {r: i + 1 for i, r in enumerate(sorted({r for _, r in out.values()}))}
        return {k: (w, dense[r]) for k, (w, r) in out.items()}

    def _retype(self, tq, eff, name=None) -> Optional[str]:
        """The type *tq* of field *name* (None: a `do`) runs as under
        *eff*; None when unchanged."""
        if tq not in self.actions:
            return None
        by_type = eff.get(tq)
        by_inst = eff.get(f"inst:{name}") if name is not None else None
        if by_inst is not None and (by_type is None or by_inst[1] >= by_type[1]):
            wq = by_inst[0]
        else:
            wq = by_type[0] if by_type is not None else tq
        nq = self.build(wq, self.down(eff, name))
        return nq if nq != tq else None

    def _field(self, f, eff):
        if getattr(f, "kind", None) != ir.FieldKind.Field:
            return f                  # a reference field is not overridden
        if self.struct(getattr(f, "type_qname", None)) is not None:
            return self._struct_field(f, eff)
        nq = self._retype(getattr(f, "type_qname", None), eff,
                          getattr(f, "name", None))
        if nq is None:
            return f
        nf = copy.copy(f)
        nf.type_qname = nq
        dt = f.datatype
        if isinstance(dt, ir.DataTypeRef):
            nf.datatype = ir.DataTypeRef(ref_name=nq)
        elif isinstance(getattr(dt, "element_type", None), ir.DataTypeRef):
            nf.datatype = copy.copy(dt)
            nf.datatype.element_type = ir.DataTypeRef(ref_name=nq)
        return nf

    def _walk(self, node, eff):
        """*node* (an activity statement, or a list of them) with its
        traversals' and handles' types under *eff*: the same object when
        nothing changes, else a copy."""
        if isinstance(node, list):
            out = [self._walk(n, eff) for n in node]
            return out if any(a is not b for a, b in zip(out, node)) else node
        if isinstance(node, tuple):
            out = tuple(self._walk(n, eff) for n in node)
            return out if any(a is not b for a, b in zip(out, node)) else node
        if isinstance(node, ir.Field):
            return self._field(node, eff)
        if not isinstance(node, ir.ActivityStmt):
            return node
        repl = {}
        for fd in dc.fields(node):
            v = getattr(node, fd.name)
            if fd.name == "type_qname":
                # A handle traversal runs its field: the field's name picks
                # its instance override.
                nq = self._retype(v, eff, getattr(node, "handle", None))
                if nq is not None:
                    repl[fd.name] = nq
            elif isinstance(v, (list, tuple, ir.ActivityStmt, ir.Field)):
                nv = self._walk(v, eff)
                if nv is not v:
                    repl[fd.name] = nv
        if not repl:
            return node
        out = copy.copy(node)
        for k, v in repl.items():
            setattr(out, k, v)
        return out

    # -- abstract traversals ------------------------------------------------

    def check_abstract(self):
        """`do AB` of an abstract AB (LRM 10.2.3), after overrides: in the
        activity each concrete action runs."""
        tm, seen = self.ctx.type_map, set()
        for q, dt in list(tm.items()):
            if not _is_action(dt) or dt.is_abstract or id(dt) in seen:
                continue
            seen.add(id(dt))
            act, cur, hops = None, dt, 0
            while cur is not None and act is None and hops < 64:
                act, hops = cur.activity_ir, hops + 1
                cur = tm.get(_super_qname(cur))
            for t in _anon_traversals(act):
                target = tm.get(t.type_qname)
                where = getattr(t, "metadata_where", "")
                if getattr(target, "is_abstract", False) and where not in seen:
                    seen.add(where)
                    self.ctx.add_error(
                        f"{where}'{t.action_type}' is an abstract action, which "
                        f"may not be traversed directly (LRM 10.2.3); traverse "
                        f"an action that inherits from it")


def _anon_traversals(node):
    if isinstance(node, (list, tuple)):
        for n in node:
            yield from _anon_traversals(n)
    elif isinstance(node, ir.ActivityStmt):
        if isinstance(node, ir.ActivityAnonTraversal):
            yield node
        for fd in dc.fields(node):
            v = getattr(node, fd.name)
            if isinstance(v, (list, tuple, ir.ActivityStmt)):
                yield from _anon_traversals(v)


class _CompOverrides:
    """`override` blocks in components (LRM 20.5): `type C with C2;` and
    `instance a.b with C2;` retype component instance fields, down the
    component tree from each root (a component no other one instantiates),
    with the precedence of action overrides (`_Specializer.down`).

    A component is laid out by TYPE (ir-core comp_tree), and its actions run
    in every instance that is-a their component, so a copy of a component
    type would lose them: fields are retyped in place instead. A component
    type reached twice with different results (say, `sub_c` under two
    containers, only one of which overrides `leaf_c`) is refused."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.comps: Dict[str, object] = {}
        seen: Dict[int, str] = {}
        for q, dt in ctx.type_map.items():
            if isinstance(dt, ir.DataTypeComponent) \
                    and len(q) > len(seen.get(id(dt), "")):
                seen[id(dt)] = q
        for q in seen.values():
            self.comps[q] = ctx.type_map[q]
        # type -> (new fields, where it was first reached from)
        self.result: Dict[str, tuple] = {}
        self.memo: set = set()

    def _chain(self, q):
        out, seen = [], set()
        while q is not None and q in self.comps and q not in seen:
            seen.add(q)
            out.append(q)
            q = _super_qname(self.comps[q])
        return out[::-1]

    def is_a(self, q, base) -> bool:
        return base in self._chain(q)

    def field_type(self, f) -> Optional[str]:
        """The component type field *f* instantiates, or None."""
        if getattr(f, "kind", None) != ir.FieldKind.Field:
            return None
        tq = getattr(f, "type_qname", None)
        if tq in self.comps:
            return tq
        dt = getattr(f, "datatype", None)
        dt = getattr(dt, "element_type", dt)
        rq = getattr(dt, "ref_name", None)
        return rq if rq in self.comps else None

    def field_of(self, q, name):
        for c in reversed(self._chain(q)):
            for f in self.comps[c].fields:
                if getattr(f, "name", None) == name and self.field_type(f):
                    return f
        return None

    def own_env(self, q) -> Env:
        env: Env = {}
        for c in self._chain(q):
            for kind, target, with_q, _ in self.ctx.comp_overrides.get(c, ()):
                env[target if kind == "type" else "inst:" + target] = (with_q, 0)
        return env

    def check_tables(self):
        for owner, rows in self.ctx.comp_overrides.items():
            for kind, target, with_q, where in rows:
                if kind == "instance":
                    q = owner
                    for name in target.split("."):
                        f = self.field_of(q, name)
                        if f is None:
                            self.ctx.add_error(
                                f"{where}'{name}' in 'instance {target}' is "
                                f"not a component instance field of '{q}' "
                                f"(LRM 20.5)")
                            break
                        q = self.field_type(f)
                    else:
                        self._check_sub(where, with_q, q, target)
                    continue
                if target not in self.comps:
                    self.ctx.add_error(
                        f"{where}an override of '{target}', which is not a "
                        f"component type, in component '{owner}' is not "
                        f"supported yet")
                    continue
                self._check_sub(where, with_q, target, target)

    def _check_sub(self, where, with_q, q, what):
        if with_q not in self.comps or not self.is_a(with_q, q):
            self.ctx.add_error(
                f"{where}'{with_q}' does not inherit from '{q}', the type of "
                f"'{what}': an override's type must be a subtype of the type "
                f"it replaces (LRM 20.5)")

    def visit(self, q, env: Env, via: str):
        key = (q, frozenset(env.items()))
        if key in self.memo:
            return
        self.memo.add(key)
        eff = {**self.own_env(q), **env}
        for c in self._chain(q):
            fields, subs = [], []
            for f in self.comps[c].fields:
                tq = self.field_type(f)
                if tq is None:
                    fields.append(f)
                    continue
                name = f.name
                by_type = eff.get(tq)
                by_inst = eff.get(f"inst:{name}")
                if by_inst is not None and (by_type is None
                                            or by_inst[1] >= by_type[1]):
                    wq = by_inst[0]
                else:
                    wq = by_type[0] if by_type is not None else tq
                fields.append(f if wq == tq
                              else self._retyped(f, wq, self.ctx.type_map))
                subs.append((wq, _Specializer.down(eff, name),
                             f"{via}.{name}" if via else name))
            types = [getattr(f, "type_qname", None) for f in fields]
            prev = self.result.get(c)
            if prev is None:
                self.result[c] = (fields, types, via or q)
            elif prev[1] != types:
                self.ctx.add_error(
                    f"component '{c}' is reached at '{prev[2]}' and at "
                    f"'{via or q}' with different overrides of its component "
                    f"fields: not supported yet (LRM 20.5)")
                return
            for sq, senv, spath in subs:
                self.visit(sq, senv, spath)

    @staticmethod
    def _retyped(f, wq, types):
        # A component field's datatype is the component type itself, which
        # the op-model generators read: swap it too, or they build the base.
        nf = copy.copy(f)
        nf.type_qname = wq
        dt = f.datatype
        if isinstance(dt, ir.DataTypeRef):
            nf.datatype = ir.DataTypeRef(ref_name=wq)
        elif isinstance(dt, ir.DataTypeComponent) and wq in types:
            nf.datatype = types[wq]
        elif isinstance(getattr(dt, "element_type", None), ir.DataTypeRef):
            nf.datatype = copy.copy(dt)
            nf.datatype.element_type = ir.DataTypeRef(ref_name=wq)
        elif isinstance(getattr(dt, "element_type", None),
                        ir.DataTypeComponent) and wq in types:
            nf.datatype = copy.copy(dt)
            nf.datatype.element_type = types[wq]
        return nf

    def apply(self):
        self.check_tables()
        if self.ctx.errors:
            return
        inside = {self.field_type(f) for dt in self.comps.values()
                  for f in dt.fields} - {None}
        # A with-type is reached where it replaces a field, not as a root.
        inside |= {row[2] for rows in self.ctx.comp_overrides.values()
                   for row in rows}
        for q in self.comps:
            if q not in inside:
                self.visit(q, {}, "")
        if self.ctx.errors:
            return
        for c, (fields, _, _) in self.result.items():
            self.comps[c].fields = fields


class _VirtualDispatch:
    """`override action` (LRM 9.2.2, Ex 61): a traversal of action ``T::a``
    runs, in an instance of a component that overrides ``a``, that
    component's override action. Which one it is depends on the instance the
    traversal lands on, which every consumer lowers as ONE type per
    traversal; so it is resolved here, where the instances are known: the
    candidates of a traversal in action P are the instances of ``T`` in the
    subtree of P's component (9.1.5.1, ir-core ``CompLayouts.instances``),
    and each runs ``CompLayouts.dispatch(instance type, T::a)``.

    * all run ``T::a``: unchanged;
    * all run one override ``E``: the traversal (or handle field) names E;
    * several: an unlabeled ``do T::a`` becomes a ``select`` with a branch
      per action, weighted by its number of instances, so each instance is
      equally likely; the branch's traversal names its action, which runs
      only in the instances that do not override it again (ir-core
      ``CompLayouts.candidates(action=)``). A traversal of a handle ``h``
      with several becomes the same ``select``, each branch traversing a
      hidden handle ``h__<action>`` of that type (4m1), so each traversal
      lands anew. A reference to ``h`` outside its traversals (``h.n`` in a
      constraint), a handle array, a labeled ``do`` or a ``comp ==`` steer
      with several is refused ("not supported yet").

    A traversal is resolved by its context, the component of the action
    whose activity holds it (an inherited activity is resolved again in the
    derived action's). Each action's ``fields`` and ``activity_ir`` are
    replaced in place; the activity nodes that change are copies."""

    def __init__(self, ctx):
        from zuspec.ir.core.xf.pss_lower.comp_tree import CompLayouts
        self.ctx = ctx
        # A copy: CompLayouts adds keys for anonymous specializations.
        self.layouts = CompLayouts(dict(ctx.type_map))
        self.actions: Dict[str, object] = {}
        seen: Dict[int, str] = {}
        for q, dt in ctx.type_map.items():
            if _is_action(dt) and len(q) > len(seen.get(id(dt), "")):
                seen[id(dt)] = q
        for q in seen.values():
            self.actions[q] = ctx.type_map[q]
        self.reported: set = set()
        # Hidden per-candidate handles a walk asked for: {name: (handle, E)}.
        self.hidden: Dict[str, Tuple[str, str]] = {}
        # id(handle field) -> (declared type, candidates) of a handle whose
        # traversals dispatch.
        self.dispatching: Dict[int, Tuple[str, Dict[str, int]]] = {}

    def any_override(self) -> bool:
        return any(getattr(dt, "is_override", False) for dt in self.actions.values())

    def runs_as(self, comp: str, tq) -> Optional[Dict[str, int]]:
        """{action: number of instances} a traversal of *tq* from an action
        of component *comp* runs as; None when nothing changes."""
        if tq not in self.actions or "::" not in tq or comp is None:
            return None
        try:
            insts = self.layouts.instances(comp, tq.rsplit("::", 1)[0])
        except Exception:
            return None               # lowering reports it, located
        groups: Dict[str, int] = {}
        for _, t in insts:
            e = self.layouts.dispatch(t, tq)
            groups[e] = groups.get(e, 0) + 1
        if not groups or set(groups) == {tq}:
            return None
        return groups

    def _refuse(self, where, what, tq, groups):
        key = (where, tq)
        if key in self.reported:
            return
        self.reported.add(key)
        self.ctx.add_error(
            f"{where}{what} of '{tq}' runs as {', '.join(sorted(groups))} "
            f"by the component instance it lands on (override action, LRM "
            f"9.2.2): not supported yet; traverse it with an unlabeled `do`")

    def _retyped_field(self, f, comp, where):
        if getattr(f, "kind", None) != ir.FieldKind.Field:
            return f
        groups = self.runs_as(comp, getattr(f, "type_qname", None))
        if groups is None:
            return f
        if len(groups) > 1:
            if isinstance(f.datatype, (ir.DataTypeRef, ir.DataTypeClass)):
                # Its traversals dispatch to hidden handles (_walk); the
                # handle itself is never traversed, but must still name an
                # action that runs somewhere.
                nf = _CompOverrides._retyped(f, min(groups),
                                             self.ctx.type_map)
                self.dispatching[id(nf)] = (f.type_qname, groups)
                return nf
            self._refuse(where, f"handle '{f.name}'", f.type_qname, groups)
            return f
        return _CompOverrides._retyped(f, next(iter(groups)),
                                       self.ctx.type_map)

    def _walk(self, node, comp, where):
        """*node* with its traversals dispatched from *comp*: the same object
        when nothing changes, else a copy (activity nodes are shared: a
        derived action's inherited activity is its base's, LRM 17.1)."""
        if isinstance(node, list):
            out = [self._walk(n, comp, where) for n in node]
            return out if any(a is not b for a, b in zip(out, node)) else node
        if isinstance(node, tuple):
            out = tuple(self._walk(n, comp, where) for n in node)
            return out if any(a is not b for a, b in zip(out, node)) else node
        if isinstance(node, ir.Field):
            return self._retyped_field(node, comp, where)
        if not isinstance(node, (ir.ActivityStmt, ir.SelectBranch, ir.MatchCase)):
            return node
        repl = {}
        for fd in dc.fields(node):
            v = getattr(node, fd.name)
            if isinstance(v, (list, tuple, ir.ActivityStmt, ir.Field,
                              ir.SelectBranch, ir.MatchCase)):
                nv = self._walk(v, comp, where)
                if nv is not v:
                    repl[fd.name] = nv
        if repl:
            node = copy.copy(node)
            for k, v in repl.items():
                setattr(node, k, v)
        if not isinstance(node, (ir.ActivityAnonTraversal, ir.ActivityTraversal)):
            return node
        groups = self.runs_as(comp, node.type_qname)
        if groups is None:
            return node
        if len(groups) == 1:
            node = copy.copy(node)
            node.type_qname = next(iter(groups))
            return node
        at = getattr(node, "metadata_where", "") or where
        if isinstance(node, ir.ActivityTraversal) and (
                node.index is not None or node.comp_expr is not None):
            self._refuse(at, f"a traversal of handle '{node.handle}'",
                         node.type_qname, groups)
            return node
        if node.label is not None:
            self._refuse(at, f"labeled traversal '{node.label}'",
                         node.type_qname, groups)
            return node
        branches = []
        for e, n in sorted(groups.items()):
            t = copy.copy(node)
            t.type_qname = e
            if isinstance(node, ir.ActivityTraversal):
                t.handle = f"{node.handle}__{e.replace('::', '__')}"
                self.hidden[t.handle] = (node.handle, e)
            branches.append(ir.SelectBranch(
                weight=ir.ExprConstant(value=n), body=[t]))
        sel = ir.ActivitySelect(branches=branches)
        sel.loc = getattr(node, "loc", None)
        sel.metadata_where = getattr(node, "metadata_where", "")
        return sel

    def apply(self):
        if not self.any_override():
            return
        for q, dt in self.actions.items():
            comp = self.ctx.parent_comp_names.get(q)
            dt.fields = [self._retyped_field(f, comp, "") for f in dt.fields]
        # Then the activities: a derived action's walk needs its bases'
        # handles retyped.
        for q, dt in self.actions.items():
            comp = self.ctx.parent_comp_names.get(q)
            where = ""
            if dt.activity_ir is not None:
                self.hidden = {}
                dt.activity_ir = self._walk(dt.activity_ir, comp, where)
                self._add_hidden(dt)
            self._check_refs(dt)

    def _chain_fields(self, dt):
        """*dt*'s fields and its bases' (a derived action inherits them)."""
        out, seen = [], set()
        while dt is not None and id(dt) not in seen:
            seen.add(id(dt))
            out.extend(dt.fields)
            sup = getattr(dt, "super", None)
            if isinstance(sup, ir.DataTypeRef):
                sup = self.ctx.type_map.get(sup.ref_name)
            dt = sup
        return out

    def _add_hidden(self, dt):
        have = {f.name: f for f in self._chain_fields(dt)}
        for name, (h, e) in sorted(self.hidden.items()):
            if name in have or h not in have:
                continue
            nf = _CompOverrides._retyped(have[h], e, self.ctx.type_map)
            nf.name = name
            dt.fields.append(nf)

    def _check_refs(self, dt):
        """Refuse a reference to a dispatching handle outside its traversals:
        its fields would need a type chosen at run time."""
        multi = {f.name: self.dispatching[id(f)]
                 for f in self._chain_fields(dt) if id(f) in self.dispatching}
        if not multi:
            return
        seen, stack = set(), [getattr(dt, n.name) for n in dc.fields(dt)
                                if n.name not in ("fields", "super")]
        while stack:
            v = stack.pop()
            if id(v) in seen or v is None or isinstance(v, (str, int, float, bool)):
                continue
            seen.add(id(v))
            if (isinstance(v, ir.ExprAttribute) and v.attr in multi
                    and isinstance(v.value, ir.TypeExprRefSelf)):
                self._refuse("", f"handle '{v.attr}', referenced outside its "
                             f"traversals,", *multi[v.attr])
                continue
            if isinstance(v, (list, tuple)):
                stack.extend(v)
            elif isinstance(v, dict):
                stack.extend(v.values())
            elif dc.is_dataclass(v) and not isinstance(v, ir.DataType):
                stack.extend(getattr(v, n.name) for n in dc.fields(v))


def apply(ctx) -> None:
    """Apply every action's `override` block (see the module doc)."""
    if getattr(ctx, "comp_overrides", None):
        _CompOverrides(ctx).apply()
    sp = _Specializer(ctx)
    if ctx.action_overrides:
        sp.check_tables()
        if not ctx.errors:
            for q in list(sp.actions):
                sp.build(q, {})
            for q, out in sp.in_place.items():
                dt = sp.actions[q]
                dt.super, dt.fields, dt.activity_ir = (
                    out.super, out.fields, out.activity_ir)
    sp.check_abstract()
    if not ctx.errors:
        _VirtualDispatch(ctx).apply()
