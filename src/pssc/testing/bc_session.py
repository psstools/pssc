"""Entering the ZBC (``zuspec-be-bc``) execution path: lower, run, read back.

The one place ``pssc test`` touches the bc backend, so that the runner speaks in
images, entries and ledgers rather than in the backend's API. Lowering goes the
way the compliance adapter (``tests/compliance/adapters/pssc_bc.py``) enters
bc: ``PSSToScenarioPass`` then ``lower_module(..., solve_unconstrained=True)``,
so an unconstrained rand field is drawn from its domain by dv-solve rather than
left at the run's default backend.

Every backend import is inside a function: the backend is a heavy import, and
the fast unit tier must be able to load the runner without it.
"""
from __future__ import annotations

import warnings
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from zuspec.be.bc import session as _session

from pssc.targets.ir_walk import NON_CHILD_FIELDS
from zuspec.be.bc.session import Session as _Session


def lower(ctx, comp: str, functions: Sequence[str] = (), debug: bool = False,
          generation: int = 0, reg_semantics: Optional[Dict] = None,
          every_tree: bool = False):
    """Lower root component ``comp`` of ``ctx`` to a ZBC model. Raises on a
    construct the backend cannot express (see :func:`lowering_failures`).
    ``functions`` (``<comp type>::<fn>``, or ``"*"`` for every function of
    every component type in the tree) also get entries (see :class:`Session`).
    ``debug`` marks where each PSS statement starts (the image's LINE table)
    and makes a debug-profile image, which carries the PSS sources and the
    image's identity: the API hash (every entry and import signature) and
    ``generation``, the caller's build number (0 = unset). ``pssunit_pkg``
    checks are first rewritten to capture their operands (``check_rewrite``);
    the model's ``checks`` is their table. ``reg_semantics``
    (``reg_semantics.load``, ``--reg-semantics``) gives register fields
    their kinds; a ``field_access`` annotation wins over it."""
    from zuspec.be.bc.lower import lower_module
    from zuspec.ir.core.xf.pss_lower import PSSToScenarioPass

    from . import check_rewrite
    from . import hooks as _hooks

    _refuse_field_writes(ctx, comp)
    checks = check_rewrite.rewrite(ctx)
    # every mock hook gets an entry, for the platform to run it
    functions = list(functions) + [h for h in _hooks.entry_symbols(ctx, comp)
                                   if h not in functions]
    # each claim's space first: a claim with no space is that error, not
    # the lowering's refusal of claims
    claims = _bind_claims(ctx, comp)
    _refuse_alloc_modes(ctx, claims)
    _place_claims(ctx, comp, claims)
    _mark_flow_carry(ctx)
    from ..targets.bit_select import lower as lower_selects
    lower_selects(ctx)
    module = PSSToScenarioPass(root=comp).lower(ctx)
    model = lower_module(module, solve_unconstrained=True,
                         entry_functions=list(functions), reg_offset=_reg_offset,
                         regions=_region_table(ctx, comp), debug=debug, profile="debug" if debug else "codegen",
                         every_tree=every_tree)
    model.generation = generation
    #: check id -> site (``check_rewrite.CheckSite``): the operand captures'
    #: source text, read by the runner's ``check_capture``
    model.checks = checks
    #: address spaces and their regions (F7.2), for claims and the bench
    model.memmap = _memmap(ctx, model)
    if claims:
        model.memmap["claims"] = claims
        # where the run places contiguous claims (F7.3e)
        for t in (getattr(model, "activations", None) or {}).values():
            t.set_regions(model.memmap)
    if debug:
        model.sources = _sources(model)
        model.registers = _registers(ctx, comp, model, reg_semantics)
        #: the ``mock_c`` reaction hooks, registers resolved (``hooks``)
        model.hooks = _hooks.declared(ctx, model)
    return model


def _refuse_field_writes(ctx, comp: str) -> None:
    """Refuse target code that writes a component field: each scenario has
    its own tree, so such a write is lost when the scenario ends."""
    from zuspec.be.bc.lower.errors import PssSemanticError

    from ..targets.image_field_writes import refusals
    writes = refusals(ctx, comp)
    if writes:
        raise PssSemanticError("%d write(s) of a component field from target "
                               "code\n%s" % (len(writes), "\n".join(writes)))


def _registers(ctx, comp: str, model,
               semantics: Optional[Dict] = None) -> Dict[int, Dict]:
    """reg-id -> register, for decoding ``access`` events (P1.7). A reg-id
    is the register's component instance (``model.components.paths``). Its
    offset, width and fields are its ``reg_layout.RegAccessor``'s in the
    nearest enclosing component that is not a register group (``comp``: its
    path; the offset is from that component's register base) -- the walk the
    manifest's ``registers`` come from."""
    import re
    from zuspec.ir.core.data_type import DataTypeRegister, DataTypeRegisterGroup
    from pssc.reg_field_resolve import struct_layout
    from pssc.targets.reg_layout import collect_accessors
    from .reg_semantics import kinds_for

    comps = getattr(model, "components", None)
    tm = getattr(ctx, "type_map", None) or {}
    if comps is None:
        return {}
    index = {p: i for i, p in enumerate(comps.paths)}
    memo: Dict[str, Dict] = {}

    def accessors(qname):
        if qname not in memo:
            dt = tm.get(qname)
            memo[qname] = ({} if dt is None or isinstance(
                dt, (DataTypeRegister, DataTypeRegisterGroup))
                else {a.path: a for a in collect_accessors(dt)})
        return memo[qname]

    out: Dict[int, Dict] = {}
    for i, path in enumerate(comps.paths):
        if not path or not isinstance(tm.get(comps.types[i]), DataTypeRegister):
            continue
        segs = path.split(".")
        for k in range(len(segs) - 1, -1, -1):
            owner = ".".join(segs[:k])
            rest = segs[k:]
            acc = accessors(comps.types[index[owner]]).get(
                tuple(re.sub(r"\[\d+\]$", "", s) for s in rest))
            if acc is None:
                continue
            idx = [int(x) for x in re.findall(r"\[(\d+)\]", ".".join(rest))]
            out[i] = {
                "path": path,
                "comp": owner,
                "reg": ".".join(rest),
                "type": comps.types[i],
                "comp_type": comps.types[index[owner]],
                "offset": acc.const_off + sum(x * st for x, st in zip(idx, acc.strides)),
                "width": acc.prim_bits,
                "access": acc.access,
                "fields": ([_field(ctx, f) for f in struct_layout(acc.value_struct)]
                           if acc.is_struct else []),
            }
            # the file's kinds are a base (a field it names that PSS does
            # not declare is dropped); annotations win
            names = {f["name"] for f in out[i]["fields"]}
            base = {k: v for k, v in kinds_for(semantics or {}, path).items()
                    if k in names}
            _field_kinds(out[i], acc,
                         {**base, **_field_access(ctx, comps, index, path, acc)})
            break
    return out


_SPACE_KINDS = (("addr_reg_pkg::transparent_addr_space_c", "transparent"),
                ("addr_reg_pkg::contiguous_addr_space_c", "contiguous"))
_ADD_REGION = {"add_region": True, "add_nonallocatable_region": False}
_INIT_EXECS = ("init_down", "init_up")


def _memmap(ctx, model) -> Dict[str, List[Dict]]:
    """The address spaces of the component tree and the regions their owners
    add in ``exec init_down``/``init_up`` (LRM 24.8; design
    address-space-bc-design.md §3). A space is a component instance whose
    type specializes ``contiguous_addr_space_c``/``transparent_addr_space_c``;
    its id is its index in ``spaces``. Component init is not random, so each
    region's ``size``, ``addr`` (transparent regions), ``tag`` and trait
    fields are folded from the constant assignments to a local region struct
    before the ``add_region`` call; a value that is not a constant there is
    refused, naming the call. ``addr`` is None for an opaque region (placed
    at run time); ``base`` is the opaque handle its ``add_region`` returns
    (None for a transparent region, or before lowering)."""
    comps = getattr(model, "components", None)
    tm = getattr(ctx, "type_map", None) or {}
    out: Dict[str, List[Dict]] = {"spaces": [], "regions": []}
    if comps is None:
        return out
    space_of: Dict[str, int] = {}
    for path, qname in zip(comps.paths, comps.types):
        kind = _space_kind(tm, tm.get(qname))
        if kind is not None:
            space_of[path] = len(out["spaces"])
            out["spaces"].append({"id": space_of[path], "path": path,
                                  "kind": kind, "type": qname})
    if not space_of:
        return out
    for path, qname in zip(comps.paths, comps.types):
        for fn in _init_execs(tm, tm.get(qname)):
            _fold_regions(fn, path, path or qname, space_of, out)
    # a contiguous region's ``base``: the opaque handle its add_region
    # returned in the lowered model (be-bc ``opaque_regions``), by space
    # and line (F7.3e)
    for rec in getattr(model, "opaque_regions", None) or []:
        path = comps.paths[rec["inst"]]
        for r in out["regions"]:
            if (r.get("base") is None and r["line"] == rec["line"]
                    and out["spaces"][r["space"]]["path"] == path):
                r["base"] = rec["base"]
                break
    return out


def _comp_instances(tm, root: str) -> List[Tuple[str, object]]:
    """``(path, component type)`` of every instance under root component
    type *root* ("" is the root), in the layout's path form
    (``subs[0].scratch``)."""
    from zuspec.ir.core.data_type import DataTypeArray, DataTypeComponent
    out: List[Tuple[str, object]] = []

    def walk(path, dt, depth=0):
        out.append((path, dt))
        if depth > 64:
            return
        for f in getattr(dt, "fields", None) or []:
            ft = f.datatype
            sub = path + "." + f.name if path else f.name
            if isinstance(ft, DataTypeComponent):
                walk(sub, tm.get(ft.name, ft), depth + 1)
            elif (isinstance(ft, DataTypeArray)
                  and isinstance(ft.element_type, DataTypeComponent)):
                et = tm.get(ft.element_type.name, ft.element_type)
                for i in range(int(ft.size or 0)):
                    walk("%s[%d]" % (sub, i), et, depth + 1)
    if tm.get(root) is not None:
        walk("", tm[root])
    return out


def _bind_claims(ctx, root: str) -> List[Dict]:
    """Bind every address claim of every action of the tree under *root* to
    its space (LRM 24.8.6; design address-space-bc-design.md §4): walking up
    from the action's component instance, the nearest instance with a space
    field whose trait type is the claim's. One ``{action, claim, comp,
    space}`` per action-instance and claim (``space`` the space's path, the
    key into ``memmap["spaces"]``). Refused, at the claim: no such space;
    two at one level; a transparent claim bound to a space that is not
    transparent. Claims of flow and resource objects are not bound yet."""
    from zuspec.be.bc.lower.errors import LoweringError
    from zuspec.ir.core.data_type import DataTypeComponent
    from zuspec.ir.core.xf.validate import _claim_fields
    tm = getattr(ctx, "type_map", None) or {}
    insts = _comp_instances(tm, root)
    spaces: Dict[str, List[Tuple[str, str, Optional[str]]]] = {}
    for path, dt in insts:
        kind = _space_kind(tm, dt)
        if kind is not None and path:
            parent = path.rsplit(".", 1)[0] if "." in path else ""
            targs = getattr(dt, "template_args", None) or [None]
            spaces.setdefault(parent, []).append((path, kind, targs[0]))
    out: List[Dict] = []
    seen = set()
    for qname, adt in tm.items():
        if (isinstance(adt, DataTypeComponent) or "::" not in qname
                or type(adt).__name__ != "DataTypeClass"
                or getattr(adt, "flow_kind", None) is not None):
            continue
        sites = list(_claim_fields(adt))
        if not sites:
            continue
        ctype = qname.rsplit("::", 1)[0]
        for path, cdt in insts:
            if (getattr(cdt, "name", None) != ctype
                    or (id(adt), path) in seen):
                continue
            seen.add((id(adt), path))
            for fpath, f in sites:
                out.append(_bind_one(tm, spaces, qname, path, fpath, f,
                                     root, LoweringError))
    return out


def _place_claims(ctx, root: str, claims: List[Dict]) -> None:
    """Constrain each transparent claim of *claims* (``_bind_claims``) where
    the solve can place it (design address-space-bc-design.md §5.2): inside
    one allocatable region of its space whose trait it matches, ``addr``
    aligned, ``size > 0``, and disjoint from the action's other claims in the
    same space. The constraints are added to the action type, one function
    per claim, marked ``_claim_alloc`` (the claim's field path) so the
    validator lets the claim through, and ``_claim_space`` (its space): the
    action tree keeps claims of actions that may run at the same time apart
    (ir-core action_tree.py ``_claim_disjoint``). Refused, at the claim:
    one action type whose instances bind a claim to different spaces."""
    from zuspec.be.bc.lower.errors import LoweringError
    from zuspec.ir.core import expr as ie
    from zuspec.ir.core.data_type import DataTypeInt, Function
    from zuspec.ir.core.fields import Field, FieldKind
    from zuspec.ir.core.stmt import StmtDefaultDisable, StmtExpr
    from zuspec.ir.core.xf.validate import _claim_fields
    tm = getattr(ctx, "type_map", None) or {}
    space_of: Dict[str, List[str]] = {}
    for b in claims:
        space_of.setdefault((b["action"], b["claim"]), [])
        if b["space"] not in space_of[(b["action"], b["claim"])]:
            space_of[(b["action"], b["claim"])].append(b["space"])
    if not space_of:
        return
    regions = _regions_by_space(tm, root)
    B = ie.BinOp

    def C(value):
        # unsigned 64-bit, as addr/size are (a bare literal reads as int)
        return ie.ExprConstant(value=value, width=64, signed=False)

    def bin_(lhs, op, rhs):
        return ie.ExprBin(lhs=lhs, op=op, rhs=rhs)

    def ref(fpath, *attrs):
        e = ie.TypeExprRefSelf()
        for a in tuple(fpath) + attrs:
            e = ie.ExprAttribute(value=e, attr=a)
        return e

    def all_(terms, op=B.And):
        out = terms[0]
        for t in terms[1:]:
            out = bin_(out, op, t)
        return out

    stores: Dict[str, Dict[tuple, Dict[str, object]]] = {}
    for (action, claim), spaces in space_of.items():
        adt = tm.get(action)
        if adt is None:
            continue
        sites = {".".join(p): (p, f) for p, f in _claim_fields(adt)}
        fpath, f = sites[claim]
        outs = _carrying_fields(adt, FieldKind.Output)
        if action not in stores:
            stores[action] = _flow_stores(adt, set(sites))
        if fpath[0] in _carrying_fields(adt, FieldKind.Input):
            # A claim in a buffer (or state) input is its producer's
            # allocation, which the object carries to this consumer (LRM
            # Table 29): it is not placed or claimed again here, only let
            # through the validator
            adt.functions.append(Function(
                name="_claim_in_%d" % len(adt.functions), body=[],
                metadata={"_is_constraint": True, "_claim_alloc": claim}))
            continue
        # A claim in a buffer output, or one whose handle is stored in a
        # buffer output, lives as long as that buffer object (LRM 24.8.5,
        # Table 29): the run's ledger keeps it until the object's last
        # consumer ends (``_claim_carry``). In a state output, while the
        # object is its pool's current state or `prev` of it (P1.6b)
        dests = stores[action].get(("claim", claim), {})
        carry = sorted({d for d in dests if d in outs}
                       | ({fpath[0]} if fpath[0] in outs else set()))
        other = {d: l for d, l in dests.items() if d not in outs}
        # a handle from the claim stored in any other flow or resource
        # object outlives the action too: the claim is kept to the end of
        # the test, as a permanent one (design §6.2)
        keep = []
        if other:
            carry = []
            loc = min(other.values(), key=lambda l: (
                getattr(l, "line", 0), getattr(l, "pos", 0)))
            # the library's `default permanent == false` is disabled, so a
            # contrary hard constraint is an unsat report naming both
            keep = [StmtDefaultDisable(target=ref(fpath, "permanent"), loc=loc),
                    StmtExpr(expr=bin_(ref(fpath, "permanent"), B.Eq, C(value=1)),
                             loc=loc)]
            warnings.warn(ClaimEscapeWarning(
                "%saddress claim %r in action %r: a handle made from it is "
                "stored in a flow or resource object, so the claim is kept "
                "to the end of the test (treated as permanent)"
                % ("%s:%s: " % (loc.file, loc.line) if loc is not None else "",
                   claim, action)), stacklevel=2)
        ct = tm.get(getattr(f.datatype, "ref_name", None)
                    or getattr(f.datatype, "name", None), f.datatype)
        transparent = (getattr(ct, "template", "") or "").endswith(
            "transparent_addr_claim_s")
        if len(spaces) > 1:
            raise LoweringError(
                "address claim %r in action %r: its instances bind it to "
                "different address spaces (%s); not supported yet"
                % (claim, action, ", ".join(map(repr, spaces))),
                loc=f.getLoc())
        size, addr = ref(fpath, "size"), ref(fpath, "addr")
        if not transparent:
            # contiguous: the solve picks size, alignment and trait to fit
            # some allocatable region; the run places it first-fit after
            # the solve (F7.3e, be-bc activation.py ``_addr_place``) and
            # writes where into the claim's hidden ``$addr``, which
            # make_handle_from_claim reads (F7.4b)
            if not any(x.name == "$addr" for x in getattr(ct, "fields", ())):
                ct.fields.append(Field(
                    name="$addr", datatype=DataTypeInt(bits=64, signed=False),
                    kind=FieldKind.Field))
            fits = [all_([bin_(ref(fpath, "trait", k), B.Eq, C(value=v))
                          for k, v in sorted(r["trait"].items())]
                         + [bin_(size, B.LtE, C(value=r["size"]))])
                    for r in regions.get(spaces[0], []) if r["allocatable"]]
            if not fits:
                raise LoweringError(
                    "address claim %r in action %r: address space %r has no "
                    "allocatable region" % (claim, action, spaces[0]),
                    loc=f.getLoc())
            body = [bin_(size, B.Gt, C(value=0)), all_(fits, B.Or)]
            n = sum(1 for g in adt.functions
                    if (g.metadata or {}).get("_is_constraint"))
            adt.functions.append(Function(
                name="_claim_%d" % n,
                body=[StmtExpr(expr=e, loc=f.getLoc()) for e in body] + keep,
                metadata={"_is_constraint": True, "_claim_alloc": claim,
                          "_claim_space": spaces[0], "_claim_carry": carry}))
            continue
        fixed = sorted((r for r in regions.get(spaces[0], [])
                        if r["allocatable"] and r["addr"] is not None),
                       key=lambda r: r["addr"])
        fits = []
        for r in fixed:
            fits.append(all_(
                [bin_(ref(fpath, "trait", k), B.Eq, C(value=v))
                 for k, v in sorted(r["trait"].items())]
                + [bin_(addr, B.GtE, C(value=r["addr"])),
                   bin_(size, B.LtE, C(value=r["size"])),
                   bin_(bin_(addr, B.Sub, C(value=r["addr"])), B.LtE,
                        bin_(C(value=r["size"]), B.Sub, size))]))
        if not fits:
            raise LoweringError(
                "address claim %r in action %r: address space %r has no "
                "allocatable region with a fixed address"
                % (claim, action, spaces[0]), loc=f.getLoc())
        body = [bin_(size, B.Gt, C(value=0))]
        if len(fixed) > 1 and fixed[-1]["addr"] + fixed[-1]["size"] < 1 << 64 and all(
                a["addr"] + a["size"] <= b["addr"] for a, b in zip(fixed, fixed[1:])):
            # Disjoint regions: "in one region" as ``||`` of plain
            # comparisons, with no ``&&`` inside (an ``&&`` over two variables
            # needs selector variables, which a cone's added constraint
            # cannot declare: dv-solve -4 once size or trait is solved with
            # another action's fields). Inside the span, out of every gap,
            # and a region whose trait differs is avoided.
            lo, hi = fixed[0]["addr"], fixed[-1]["addr"] + fixed[-1]["size"]
            end = bin_(addr, B.Add, size)
            body += [bin_(addr, B.GtE, C(value=lo)),
                     bin_(size, B.LtE, C(value=hi - lo)),
                     bin_(bin_(addr, B.Sub, C(value=lo)), B.LtE,
                          bin_(C(value=hi - lo), B.Sub, size))]
            for a, b in zip(fixed, fixed[1:]):
                body.append(bin_(bin_(end, B.LtE, C(value=a["addr"] + a["size"])),
                                 B.Or, bin_(addr, B.GtE, C(value=b["addr"]))))
            for r in fixed:
                for k, v in sorted(r["trait"].items()):
                    body.append(all_([
                        bin_(ref(fpath, "trait", k), B.Eq, C(value=v)),
                        bin_(addr, B.GtE, C(value=r["addr"] + r["size"])),
                        bin_(end, B.LtE, C(value=r["addr"]))], B.Or))
        else:
            body.append(all_(fits, B.Or))
        body += [bin_(bin_(addr, B.BitAnd,
                          bin_(ref(fpath, "alignment"), B.Sub, C(value=1))),
                     B.Eq, C(value=0))]
        # disjoint from the claims before it in this action and space; no
        # ``&&`` inside the ``||`` (a cone's added constraint cannot declare
        # the selector variables that needs; the region bounds the sums)
        for other, (opath, _of) in sites.items():
            if other == claim:
                break
            if space_of.get((action, other)) != spaces:
                continue
            ot = tm.get(getattr(_of.datatype, "ref_name", None)
                        or getattr(_of.datatype, "name", None), _of.datatype)
            if not (getattr(ot, "template", "") or "").endswith(
                    "transparent_addr_claim_s"):
                continue        # contiguous: the run's ledger avoids it
            oaddr, osize = ref(opath, "addr"), ref(opath, "size")
            body.append(bin_(
                bin_(addr, B.GtE, bin_(oaddr, B.Add, osize)), B.Or,
                bin_(oaddr, B.GtE, bin_(addr, B.Add, size))))
        n = sum(1 for g in adt.functions
                if (g.metadata or {}).get("_is_constraint"))
        adt.functions.append(Function(
            name="_claim_%d" % n,
            body=[StmtExpr(expr=e, loc=f.getLoc()) for e in body] + keep,
            metadata={"_is_constraint": True, "_claim_alloc": claim,
                      "_claim_space": spaces[0], "_claim_carry": carry}))


class ClaimEscapeWarning(UserWarning):
    """An address claim is kept to the end of the test because a handle made
    from it is stored in a flow or resource object (``_escaped_claims``)."""


def _mark_flow_carry(ctx) -> None:
    """Mark each action type that stores a handle from one of its buffer
    inputs (a handle leaf of it, or one made from a claim in it) into one of
    its buffer outputs: the output object carries the input's allocations on
    (LRM 24.8.5), so the run keeps them until the output's consumers end.
    The mark is a constraint function with no body, ``_flow_carry``:
    ``[(input, output), ...]`` (ir-core action_tree.py)."""
    from zuspec.ir.core.data_type import DataTypeComponent, Function
    from zuspec.ir.core.fields import FieldKind
    from zuspec.ir.core.xf.validate import _claim_fields
    for qname, adt in (getattr(ctx, "type_map", None) or {}).items():
        if (isinstance(adt, DataTypeComponent) or "::" not in qname
                or type(adt).__name__ != "DataTypeClass"
                or getattr(adt, "flow_kind", None) is not None):
            continue
        ins = _buffer_fields(adt, FieldKind.Input)
        outs = _buffer_fields(adt, FieldKind.Output)
        if not ins or not outs or any(
                (g.metadata or {}).get("_flow_carry") is not None
                for g in adt.functions or ()):
            continue
        claims = {".".join(p) for p, _ in _claim_fields(adt)}
        fwd = sorted({(src[1].split(".")[0], d)
                      for src, ds in _flow_stores(adt, claims).items()
                      for d in ds if d in outs and src[1].split(".")[0] in ins})
        if fwd:
            adt.functions.append(Function(
                name="_flow_carry", body=[],
                metadata={"_is_constraint": True, "_flow_carry": fwd}))


def _escaped_claims(adt, claims) -> Dict[str, object]:
    """The claims of *claims* (field paths) whose handle the execs of action
    type *adt* store into a field of a flow or resource object (input,
    output, lock or share), each with the location of the first such store:
    LRM 24.8.5, the claim then outlives the action. A handle is traced from
    ``make_handle_from_claim(c, ...)`` through locals (also through
    ``make_handle_from_handle``); any value computed from one counts, so
    this may keep a claim too long, never too short."""
    out: Dict[str, object] = {}
    for src, dests in _flow_stores(adt, claims).items():
        if src[0] == "claim":
            out[src[1]] = min(dests.values(), key=lambda l: (
                getattr(l, "line", 0), getattr(l, "pos", 0)))
    return out


def _flow_field_kinds(adt) -> Dict[str, Tuple[object, object]]:
    """*adt*'s flow and resource fields: name -> (FieldKind, flow kind)."""
    from zuspec.ir.core.fields import FieldKind
    return {f.name: (f.kind, getattr(f.datatype, "flow_kind", None))
            for f in getattr(adt, "fields", ()) or ()
            if f.kind in (FieldKind.Input, FieldKind.Output,
                          FieldKind.Lock, FieldKind.Share)}


def _buffer_fields(adt, kind) -> set:
    """The names of *adt*'s buffer fields of FieldKind *kind*."""
    from zuspec.ir.core.data_type import FlowKind
    return {n for n, (k, fk) in _flow_field_kinds(adt).items()
            if k == kind and fk == FlowKind.BUFFER}


def _carrying_fields(adt, kind) -> set:
    """The names of *adt*'s buffer and state fields of FieldKind *kind*:
    the flow objects that carry a claim in them (bug 29, P1.6b)."""
    from zuspec.ir.core.data_type import FlowKind
    return {n for n, (k, fk) in _flow_field_kinds(adt).items()
            if k == kind and fk in (FlowKind.BUFFER, FlowKind.STATE)}


def _flow_stores(adt, claims) -> Dict[tuple, Dict[str, object]]:
    """What the execs of action type *adt* store into its flow and resource
    fields (input, output, lock, share): ``source -> {field: location of the
    first store}``. A source is ``("claim", path)``, a handle made from claim
    *path* of *claims* (``make_handle_from_claim``), or ``("input", name)``,
    a handle read from buffer input *name* (a ``chandle`` leaf of it). Traced
    through locals (and ``make_handle_from_handle``); any value computed from
    a source counts, so this may keep an allocation too long, never too
    short (LRM 24.8.5)."""
    from zuspec.ir.core import expr as ie
    from zuspec.ir.core.data_type import DataTypeAddrHandle, DataTypeChandle
    from zuspec.ir.core.fields import FieldKind
    from zuspec.ir.core.stmt import StmtAnnAssign, StmtAssign
    flow = set(_flow_field_kinds(adt))
    if not flow:
        return {}
    inputs = _buffer_fields(adt, FieldKind.Input)
    ftype = {f.name: f.datatype for f in getattr(adt, "fields", ()) or ()}

    def is_handle(p):
        # does path p ("src.h") name a chandle leaf
        parts = p.split(".")
        dt = ftype.get(parts[0])
        for name in parts[1:]:
            dt = next((f.datatype for f in getattr(dt, "fields", ()) or ()
                       if f.name == name), None)
        return isinstance(dt, (DataTypeChandle, DataTypeAddrHandle))

    def nodes(x):
        # every IR node under x (statements and expressions alike)
        stack = [x]
        while stack:
            o = stack.pop()
            if isinstance(o, (list, tuple)):
                stack.extend(o)
            elif hasattr(o, "__dict__") and type(o).__module__.startswith(
                    "zuspec.ir"):
                yield o
                stack.extend(v for k, v in vars(o).items()
                             if k not in NON_CHILD_FIELDS and k != "ir_type")

    def path(e):
        # self.a.b -> "a.b"; None for anything else
        parts = []
        while isinstance(e, ie.ExprAttribute):
            parts.append(e.attr)
            e = e.value
        return ".".join(reversed(parts)) if isinstance(e, ie.TypeExprRefSelf) else None

    taint: Dict[str, set] = {}

    def carried(e):
        out = set()
        for o in nodes(e):
            if isinstance(o, ie.ExprCall) and isinstance(o.func, ie.ExprAttribute) \
                    and o.func.attr == "make_handle_from_claim" and o.args:
                c = path(o.args[0])
                if c in claims:
                    out.add(("claim", c))
            elif isinstance(o, ie.ExprRefLocal):
                out |= taint.get(o.name, set())
            elif isinstance(o, ie.ExprAttribute):
                p = path(o)
                if p and "." in p and p.split(".")[0] in inputs and is_handle(p):
                    out.add(("input", p.split(".")[0]))
        return out

    def root(e):
        # the action field a store target lies in, or the local it is
        while True:
            if isinstance(e, ie.ExprRefLocal):
                return None, e.name
            v = getattr(e, "value", None)
            if isinstance(e, ie.ExprAttribute) and isinstance(v, ie.TypeExprRefSelf):
                return e.attr, None
            if v is None:
                return None, None
            e = v

    execs = [fn for fn in getattr(adt, "functions", ()) or ()
             if (fn.metadata or {}).get("exec_kind")]
    stores = [s for fn in execs for s in nodes(fn.body)
              if isinstance(s, (StmtAssign, StmtAnnAssign))]
    out: Dict[tuple, Dict[str, object]] = {}
    changed = True
    while changed:                      # locals: to a fixed point
        changed = False
        for s in stores:
            if s.value is None:
                continue
            cs = carried(s.value)
            if not cs:
                continue
            targets = s.targets if isinstance(s, StmtAssign) else [s.target]
            for t in targets:
                field, local = root(t)
                if local is not None and not cs <= taint.get(local, set()):
                    taint.setdefault(local, set()).update(cs)
                    changed = True
                elif field in flow:
                    for c in cs:
                        if c == ("input", field):
                            continue    # a handle read back into its own input
                        out.setdefault(c, {}).setdefault(field, s.loc)
    return out


def _refuse_alloc_modes(ctx, claims: List[Dict]) -> None:
    """Refuse shared allocation (design address-space-bc-design.md §8): only
    the default ``alloc_mode`` (``EXCLUSIVE``, ``RANDOM``) is placed, so a
    constraint or inline ``with`` that names a claim's ``alloc_mode``, or a
    claim with its own ``ALLOC_MODE`` type, is an error at that site."""
    from zuspec.be.bc.lower.errors import LoweringError
    from zuspec.ir.core.data_type import DataType
    from zuspec.ir.core.xf.validate import _claim_fields
    if not claims:
        return
    tm = getattr(ctx, "type_map", None) or {}
    for b in claims:
        adt = tm.get(b["action"])
        sites = {".".join(p): f for p, f in _claim_fields(adt)} if adt else {}
        f = sites.get(b["claim"])
        if f is None:
            continue
        ct = tm.get(getattr(f.datatype, "ref_name", None)
                    or getattr(f.datatype, "name", None), f.datatype)
        targs = getattr(ct, "template_args", None) or []
        mode = targs[1] if len(targs) > 1 else None
        mname = getattr(mode, "name", None) or (
            mode if isinstance(mode, str) else None)
        if mname and not mname.endswith("alloc_base_mode_s"):
            raise LoweringError(
                "address claim %r in action %r: allocation mode type %r is "
                "not supported yet (claims are allocated EXCLUSIVE)"
                % (b["claim"], b["action"], mname), loc=f.getLoc())

    def walk(node, where, loc, seen):
        if node is None or isinstance(node, (str, int, float, bool, DataType)):
            return
        if id(node) in seen:
            return
        seen.add(id(node))
        if isinstance(node, (list, tuple)):
            for x in node:
                walk(x, where, loc, seen)
            return
        if isinstance(node, dict):
            for x in node.values():
                walk(x, where, loc, seen)
            return
        if not hasattr(node, "__dict__"):
            return
        loc = getattr(node, "loc", None) or loc
        if (type(node).__name__ == "ExprAttribute"
                and getattr(node, "attr", None) == "alloc_mode"):
            raise LoweringError(
                "%s: a constraint on an address claim's alloc_mode; shared "
                "allocation (SHARED, OVERLAP, SAME_ADDRESS) is not supported "
                "yet, claims are allocated EXCLUSIVE" % where, loc=loc)
        for k, v in vars(node).items():
            if k not in NON_CHILD_FIELDS:
                walk(v, where, loc, seen)

    for qname, t in tm.items():
        if ("::" not in qname or qname.startswith("addr_reg_pkg::")
                or type(t).__name__ != "DataTypeClass"):
            continue
        for g in getattr(t, "functions", None) or ():
            if (g.metadata or {}).get("_is_constraint"):
                walk(g.body, "in %r" % qname, getattr(t, "loc", None),
                     set())
        walk(getattr(t, "activity_ir", None), "in the activity of %r" % qname,
             getattr(t, "loc", None), set())


def _regions_by_space(tm, root: str) -> Dict[str, List[Dict]]:
    """Space path -> its regions (``_memmap``'s records), from the IR alone,
    before lowering."""
    from types import SimpleNamespace as NS
    insts = _comp_instances(tm, root)
    comps = NS(paths=[p for p, _ in insts],
               types=[getattr(dt, "name", None) for _, dt in insts])
    mm = _memmap(NS(type_map=tm), NS(components=comps))
    out: Dict[str, List[Dict]] = {}
    for r in mm["regions"]:
        out.setdefault(mm["spaces"][r["space"]]["path"], []).append(r)
    return out


def _region_table(ctx, root: str) -> List[Dict]:
    """The regions be-bc's ``get_tag()`` looks a handle up in (F7.4c):
    ``{path, k, addr, size, tag}``, ``k`` the region's index in its space
    (a contiguous region's opaque base, be-bc ``_opaque_region``)."""
    tm = getattr(ctx, "type_map", None) or {}
    return [{"path": path, "k": k, "addr": r["addr"], "size": r["size"],
             "tag": r["tag"]}
            for path, rs in _regions_by_space(tm, root).items()
            for k, r in enumerate(rs)]


def _bind_one(tm, spaces, action, path, fpath, f, root, err) -> Dict:
    """The binding of claim *f* (field path *fpath*) of *action* in the
    instance at *path* (see :func:`_bind_claims`)."""
    ct = tm.get(getattr(f.datatype, "ref_name", None)
                or getattr(f.datatype, "name", None), f.datatype)
    trait = (getattr(ct, "template_args", None) or [None])[0]
    transparent = (getattr(ct, "template", "") or "").endswith(
        "transparent_addr_claim_s")
    claim = ".".join(fpath)
    where = "address claim %r in action %r (in %s)" % (
        claim, action, path or root)
    level = path
    while True:
        cands = [s for s in spaces.get(level, []) if s[2] == trait]
        if len(cands) > 1:
            raise err("%s: two address spaces fit it, %s (one space per "
                      "trait type at each level)" % (
                          where, " and ".join(repr(c[0]) for c in cands)),
                      loc=f.getLoc())
        if cands:
            sp, kind, _ = cands[0]
            if transparent and kind != "transparent":
                raise err("%s: a transparent claim needs a transparent "
                          "address space, and %r is %s" % (where, sp, kind),
                          loc=f.getLoc())
            return {"action": action, "claim": claim, "comp": path,
                    "space": sp}
        if not level:
            raise err("%s: no address space with trait %r encloses it"
                      % (where, (trait or "?").rsplit("::", 1)[-1]),
                      loc=f.getLoc())
        level = level.rsplit(".", 1)[0] if "." in level else ""


def _space_kind(tm, dt) -> Optional[str]:
    """``transparent``/``contiguous`` when component type *dt* is an address
    space (its template or a base's), else None."""
    seen = set()
    while dt is not None and id(dt) not in seen:
        seen.add(id(dt))
        tmpl = getattr(dt, "template", None) or getattr(dt, "name", None)
        for name, kind in _SPACE_KINDS:
            if tmpl == name:
                return kind
        sup = getattr(dt, "super", None)
        dt = tm.get(getattr(sup, "ref_name", None)) if sup is not None else None
    return None


def _init_execs(tm, dt) -> List:
    """The ``init_down``/``init_up`` execs a component of type *dt* runs: its
    own, else its nearest base's (guess: a derived exec of a kind replaces
    the base's)."""
    out, kinds, seen = [], set(), set()
    while dt is not None and id(dt) not in seen:
        seen.add(id(dt))
        mine = [f for f in getattr(dt, "functions", None) or ()
                if (getattr(f, "metadata", None) or {}).get("exec_kind")
                in _INIT_EXECS]
        for f in mine:
            if f.metadata["exec_kind"] not in kinds:
                out.append(f)
        kinds |= {f.metadata["exec_kind"] for f in mine}
        sup = getattr(dt, "super", None)
        dt = tm.get(getattr(sup, "ref_name", None)) if sup is not None else None
    return out


_NONCONST = object()


def _fold_regions(fn, owner: str, label: str, space_of: Dict[str, int],
                  out) -> None:
    """Add the regions *fn* (an init exec of the component at *owner*,
    called *label* in messages) adds to ``out["regions"]``; see
    :func:`_memmap`."""
    from zuspec.be.bc.lower.errors import LoweringError
    from zuspec.ir.core.expr import ExprRefLocal
    from zuspec.ir.core.stmt import StmtAnnAssign, StmtAssign

    locals_: Dict[str, Dict[str, object]] = {}
    for st in fn.body or ():
        call = _region_call(st)
        if isinstance(st, StmtAnnAssign) and isinstance(st.target, ExprRefLocal):
            locals_[st.target.name] = {}
        elif (isinstance(st, StmtAssign) and call is None
              and len(st.targets) == 1):
            name, field = _local_field(st.targets[0])
            if name in locals_:
                locals_[name][field] = _const(st.value)
        if call is not None:
            _add_region(call, st, owner, label, space_of, locals_, out)
        elif _nested_region_call(st):
            raise LoweringError(
                "add_region inside a conditional or loop in exec %s of '%s': "
                "regions must be added unconditionally (address spaces are "
                "fixed at build time)" % (fn.name, label),
                loc=getattr(st, "loc", None))


def _region_call(st):
    """The ``<space>.add_region(...)``/``add_nonallocatable_region`` call
    statement *st* makes at its top (``(void)s.add_region(r);``,
    ``h = s.add_region(r);``), or None."""
    from zuspec.ir.core.expr import ExprAttribute, ExprCall
    e = getattr(st, "expr", None) or getattr(st, "value", None)
    # through a cast; a constant's ``value`` is a Python value, not an Expr
    while e is not None and not isinstance(e, ExprCall):
        e = getattr(e, "expr", None) or getattr(e, "value", None)
        e = e if hasattr(e, "loc") else None
    if (isinstance(e, ExprCall) and isinstance(e.func, ExprAttribute)
            and e.func.attr in _ADD_REGION):
        return e
    return None


def _nested_region_call(st) -> bool:
    """True when *st* holds an ``add_region`` call below its top."""
    import dataclasses as dc
    from zuspec.ir.core.expr import ExprAttribute

    def walk(x) -> bool:
        if isinstance(x, ExprAttribute) and x.attr in _ADD_REGION:
            return True
        if isinstance(x, (list, tuple)):
            return any(walk(y) for y in x)
        if dc.is_dataclass(x) and not isinstance(x, type):
            return any(walk(getattr(x, f.name)) for f in dc.fields(x)
                       if f.name not in ("loc", "annotation", "ir_type"))
        return False
    return walk(st)


def _local_field(target):
    """(local, dotted field) of an assignment target ``r.a.b``, or (None, None)."""
    from zuspec.ir.core.expr import ExprAttribute, ExprRefLocal
    parts = []
    while isinstance(target, ExprAttribute):
        parts.insert(0, target.attr)
        target = target.value
    if isinstance(target, ExprRefLocal) and parts:
        return target.name, ".".join(parts)
    return None, None


_FOLD = {"Add": lambda a, b: a + b, "Sub": lambda a, b: a - b,
         "Mult": lambda a, b: a * b, "LShift": lambda a, b: a << b,
         "RShift": lambda a, b: a >> b, "BitOr": lambda a, b: a | b,
         "BitAnd": lambda a, b: a & b, "BitXor": lambda a, b: a ^ b}


def _const(e):
    """*e*'s value when it is a constant (literals and integer ``+ - * << >>
    | & ^`` of them), else ``_NONCONST``."""
    from zuspec.ir.core.expr import ExprBin, ExprConstant
    if isinstance(e, ExprConstant):
        return e.value
    if isinstance(e, ExprBin) and e.op.name in _FOLD:
        a, b = _const(e.lhs), _const(e.rhs)
        if isinstance(a, int) and isinstance(b, int):
            return _FOLD[e.op.name](a, b)
    return _NONCONST


def _add_region(call, st, owner, label, space_of, locals_, out) -> None:
    from zuspec.be.bc.lower.errors import LoweringError
    from zuspec.ir.core.expr import ExprAttribute, ExprRefLocal, TypeExprRefSelf

    fn = call.func.attr
    where = getattr(st, "loc", None) or getattr(call, "loc", None)

    def refuse(why):
        raise LoweringError("%s() in '%s': %s" % (fn, label, why),
                            loc=where)

    sp, names = call.func.value, []
    while isinstance(sp, ExprAttribute):
        names.insert(0, sp.attr)
        sp = sp.value
    if not isinstance(sp, TypeExprRefSelf) or not names:
        refuse("the space must be a field of this component")
    space = ".".join(([owner] if owner else []) + names)
    if space not in space_of:
        refuse("'%s' is not an address space" % ".".join(names))
    arg = call.args[0] if len(call.args) == 1 else None
    if not isinstance(arg, ExprRefLocal) or arg.name not in locals_:
        refuse("the region must be a local struct variable of the exec "
               "(regions are fixed at build time)")
    vals = locals_[arg.name]
    for k, v in vals.items():
        if v is _NONCONST:
            refuse("region field '%s.%s' is not a constant (regions are "
                   "fixed at build time)" % (arg.name, k))
    sid = space_of[space]
    transparent = out["spaces"][sid]["kind"] == "transparent"
    out["regions"].append({
        "id": len(out["regions"]),
        "space": sid,
        "tag": vals.get("tag", ""),
        "addr": vals.get("addr", 0) if transparent else None,
        "base": None,
        "size": vals.get("size", 0),
        "allocatable": _ADD_REGION[fn],
        "trait": {k[len("trait."):]: v for k, v in sorted(vals.items())
                  if k.startswith("trait.")},
        "file": getattr(where, "file", None),
        "line": getattr(where, "line", 0),
    })


def _field(ctx, f) -> Dict:
    """A register field: name, lsb, width (+ ``enum``, item -> value, when
    its type is an enum: the register coverage's bins)."""
    from zuspec.ir.core.data_type import DataTypeEnum, DataTypeRef
    out = {"name": f.name, "lsb": f.lsb, "width": f.width}
    dt = getattr(f.decl, "datatype", None)
    get = getattr(ctx, "get_type", None)
    if isinstance(dt, DataTypeRef) and get is not None:
        dt = get(dt.ref_name)
    if isinstance(dt, DataTypeEnum) and dt.items:
        out["enum"] = {n: int(v) for n, v in dt.items.items()}
    return out


#: ``pssunit_pkg::access_kind_e``, and the kind a register's access gives
#: each of its fields.
FIELD_KINDS = ("RO", "WO", "RW", "RC", "W1C", "W1S", "VOLATILE")
_DEFAULT_KIND = {"READONLY": "RO", "WRITEONLY": "WO"}


def _field_access(ctx, comps, index, path: str, acc) -> Dict[str, str]:
    """field name -> kind, from the ``@pssunit_pkg::field_access``
    annotations that reach register instance ``path`` (P1.10b): on its
    register type, then on each enclosing register group -- its type and
    its instance -- outermost first with ``reg`` naming the register from
    there (``bank.adr0`` or ``bank[1].adr0``), then on the register
    instance. A later one wins."""
    import re
    from zuspec.ir.core.data_type import DataTypeRegisterGroup
    from pssc import annotations

    tm = ctx.type_map
    q = "pssunit_pkg::field_access"

    def decl(p):
        parent, _, name = p.rpartition(".")
        dt = tm.get(comps.types[index[parent]]) if parent in index else None
        name = re.sub(r"\[\d+\]$", "", name)
        return next((f for f in getattr(dt, "fields", None) or []
                     if f.name == name), None)

    def apply(node, rel):
        for a in annotations.all_of(node, q) if node is not None else ():
            if a.get("reg", "") in rel:
                kind = a["kind"]
                kinds[a["field"]] = str(getattr(kind, "item", kind)).upper()

    kinds: Dict[str, str] = {}
    apply(tm.get(comps.types[index[path]]), ("",))
    segs = path.split(".")
    for k in range(1, len(segs)):
        group = ".".join(segs[:k])
        if group not in index or not isinstance(
                tm.get(comps.types[index[group]]), DataTypeRegisterGroup):
            continue
        rest = ".".join(segs[k:])
        rel = (rest, re.sub(r"\[\d+\]", "", rest))
        apply(tm.get(comps.types[index[group]]), rel)
        apply(decl(group), rel)
    apply(decl(path) or acc.decl, ("",))
    return kinds


def _field_kinds(reg: Dict, acc, kinds: Dict[str, str]) -> None:
    """Give each field of ``reg`` its ``kind`` (`FIELD_KINDS`)."""
    names = {f["name"] for f in reg["fields"]}
    for name, kind in kinds.items():
        if name not in names:
            raise ValueError(f"field_access on register {reg['path']}: "
                             f"it has no field {name!r}")
        if kind not in FIELD_KINDS:
            raise ValueError(f"field_access on register {reg['path']}: "
                             f"unknown kind {kind!r}")
    for f in reg["fields"]:
        f["kind"] = kinds.get(f["name"], _DEFAULT_KIND.get(reg["access"], "RW"))


def decode_access(model, detail: Dict) -> Dict:
    """An ``access`` event's detail with its register named (be-bc
    ``trace.writer.decode_access``)."""
    from zuspec.be.bc.trace.writer import decode_access as _decode
    return _decode(model, detail)


def _sources(model) -> Dict[str, str]:
    """The text of each source file the model's provenance names, by path as
    provenance spells it; a file that cannot be read is left out."""
    sources: Dict[str, str] = {}
    for path in sorted({p.file for p in model.prov.entries if p.file}):
        try:
            with open(path, encoding="utf-8") as f:
                sources[path] = f.read()
        except (OSError, UnicodeDecodeError):
            continue
    return sources


def _reg_offset(group_dtype, name: str, index: Optional[int]) -> int:
    """Offset of ``name`` (``name[index]``) in a register group: the group's
    own ``get_offset_of_instance[_array]``, evaluated as progseq does."""
    from pssc.targets.progseq_model import array_base_stride, scalar_offset

    if index is None:
        return scalar_offset(group_dtype, name)
    base, stride = array_base_stride(group_dtype, name)
    return base + stride * index


def entries(model) -> Dict[str, int]:
    """Coroutine index of each entry of the model, by symbol: an action by
    its coroutine name, a function by ``<comp type>::<fn>``."""
    table = getattr(model, "entries", None)
    if table:
        return {sym: e.coro for sym, e in table.items()}
    return {c.name: i for i, c in enumerate(model.coros)}


def run(model, entry: int, seed: int, field_names: Sequence[str] = (),
        out: Optional[Callable[[str], None]] = None, args: Sequence[int] = (),
        events=None, watch: int = 0, name: str = "", bindings=None,
        setup: Sequence[int] = (), teardown: Sequence[int] = ()):
    """Run ``model`` from coroutine ``entry`` on a fresh action object.
    ``args`` are a function entry's arguments, in parameter order; its
    return value is the result's ``retval``.

    Returns ``(result, comp_obj)``: the backend's ``RunResult`` and the
    component object the run left behind, which is where a ledger's counts
    live. The run is be-bc's ``zuspec.be.bc.run.run_on`` over the host ABI,
    on a VM built here (PSS solves, the check watches); a run that fails
    raises its ``VMError``.

    ``events`` (a be-bc trace sink) gets the debug events in ``watch``
    (``zuspec.be.bc.trace.events.EV_*``); the run is a test named ``name``,
    between ``test.start`` and ``test.end``.

    ``bindings`` (``{"<comp type>::<fn>": callable}``) run host callables in
    place of those functions for this run only (``VM.bind``).

    ``setup`` and ``teardown`` are function entries (coroutine indices) of
    the root component, run in order on the same tree: setup after the tree
    is constructed, teardown after the entry whatever it did. A teardown that
    fails after the entry failed does not replace the entry's error.
    """
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.interp.solve_cache import SolveCache
    from zuspec.be.bc.interp.vm import VM
    from zuspec.be.bc.run import RunOpts, run_on
    from zuspec.be.bc.trace import MemorySink

    cache = SolveCache()
    vm = VM(model, solve_backend=NativeBlobBackend(), sink=MemorySink(),
            out=out, solve_cache=cache, events=events)
    if watch:
        vm.watch(watch)
        watch_checks(vm)
    done = False
    vm.host_event("test.start", {"name": name, "seed": seed})
    try:
        result = run_on(vm, entry, seed, RunOpts(
            args=args, setup=setup, teardown=teardown, bindings=bindings,
            field_names=field_names, host_abi=True))
        done = result.ok
    finally:
        cache.clear()
        vm.host_event("test.end", {"name": name, "done": done})
    return result.check(), result.cobj


_drain = _session.drain


def ledger(model, comp_obj, fields: Tuple[str, ...] = ("n_pass", "n_fail",
                                                        "n_skip")) -> Tuple[int, ...]:
    """``fields`` summed over every ledger instance in the component object.

    The component object is flat, each instance's fields named by its path
    (``rt.n_pass``). A ledger is an instance carrying all of ``fields``; all
    of them are summed rather than one required, since a fixture hierarchy
    may legitimately hold more than one.
    """
    comps = getattr(model, "components", None)
    if comp_obj is None or comps is None:
        return tuple(0 for _ in fields)
    names = set(comp_obj.field_names)
    totals: List[int] = [0] * len(fields)
    for path in comps.paths:
        pre = f"{path}." if path else ""
        if all(pre + f in names for f in fields):
            for k, f in enumerate(fields):
                totals[k] += comp_obj.get_field_name(pre + f)
    return tuple(totals)


Instance = _session.Instance


#: the native ledger's recording functions (pssunit_pkg ``rt_c``): every
#: ``check_*`` method ends in one of them
_LEDGER = "pssunit_pkg::rt_c::"
_RECORDS = {_LEDGER + "record": False, _LEDGER + "record_skip": True}


def watch_checks(vm) -> None:
    """Raise a ``check`` event (``EV_CHECK``) for each check the native
    ledger records: ``detail`` = ``{"verdict": "pass"|"fail"|"skip", "what",
    "check"}`` (``check``: the ``rt_c`` method the test called, such as
    ``check_eq_int``); the event's src_ref is that call's."""
    for i, c in enumerate(vm.model.coros):
        skip = _RECORDS.get(getattr(c, "fn_qname", ""))
        if skip is not None:
            vm.on_check(i, _ledger_check_skip if skip else _ledger_check)


def skip_dropped_checks(vm) -> None:
    """M8d5: a dropped action's checks (``RunOpts.drop``) are not recorded
    in the native ledger, so they neither pass nor fail."""
    for i, c in enumerate(vm.model.coros):
        if getattr(c, "fn_qname", "") in _RECORDS:
            vm.skip_when_dropped(i)


def _ledger_site(frame):
    """The outermost ledger frame above ``frame`` and its call's src_ref."""
    f = frame
    while f.parent is not None and f.parent.coro.fn_qname.startswith(_LEDGER):
        f = f.parent
    caller = f.parent
    if caller is None or caller.pc == 0:
        return f, f.coro.src_ref
    return f, caller.coro.code[caller.pc - 1].src_ref


def _string(vm, v):
    strings = vm.model.strings
    return strings[v] if isinstance(v, int) and 0 <= v < len(strings) else v


def _ledger_check(vm, frame):
    ok, what = (list(frame.args) + [0, 0])[:2]
    f, sr = _ledger_site(frame)
    return ({"verdict": "pass" if ok else "fail", "what": _string(vm, what),
             "check": f.coro.fn_qname[len(_LEDGER):]}, sr)


def _ledger_check_skip(vm, frame):
    what, reason = (list(frame.args) + [0, 0])[:2]
    f, sr = _ledger_site(frame)
    return ({"verdict": "skip", "what": _string(vm, what),
             "reason": _string(vm, reason),
             "check": f.coro.fn_qname[len(_LEDGER):]}, sr)


class Session(_Session):
    """One component tree, constructed once, whose functions a host calls
    one after another: state a call leaves in the tree is there for the
    next (``pssvm`` in the design)::

        s = Session.load(model)
        root = s.construct()
        s.call(root, "ch[0].transfer_single", 1, 2)
        counts = s.run_test("my_fixture::t_ok", seed=1)

    Construction runs the model's ``$comp_init`` coroutine, as a run does
    before its entry. A function is called through its entry
    (``lower(..., functions=[...])``; ``"*"`` gives every function one), in
    the instance it is called on.
    """

    def __init__(self, model, seed: int = 0,
                 out: Optional[Callable[[str], None]] = None,
                 events=None, watch: int = 0, memory=None, imports=None,
                 engine: Optional[str] = None):
        from .native import engine_name
        super().__init__(model, seed=seed, out=out, events=events,
                         watch=watch, memory=memory, imports=imports)
        #: ``py`` (be-bc's VM) or ``c`` (rt-eng, :meth:`run_test` only;
        #: ``testing/native.py``); default ``PSSC_ENGINE``, else ``py``
        self.engine = engine_name(engine)
        self._c_cobj = None       # the component object of the last C run
        #: rand variable name -> (lo, hi) the entry's solves keep to (a
        #: property test's shrink; Python engine only); ``solved``: what the
        #: last ``run_entry``'s solves chose, by the same names
        self.solve_bounds = None
        self.solved = {}
        #: a be-bc ``PlanLog`` the next ``run_entry`` records its realised
        #: plan into (``--plan-out``; Python engine only); None: none
        self.plan = None
        #: stim ids whose actions run with no effects (``--drop``,
        #: ``--reduce``; Python engine only)
        self.drop = frozenset()

    @classmethod
    def load(cls, model, seed: int = 0,
             out: Optional[Callable[[str], None]] = None) -> "Session":
        return cls(model, seed=seed, out=out)

    @property
    def comp_obj(self):
        """The component object (every instance's fields, by path); on the
        C engine, as the last run left it."""
        if self.vm is None:
            return self._c_cobj
        return getattr(self.vm, "cobj", None)

    def _setup_vm(self, vm) -> None:
        if self.watch:
            watch_checks(vm)
        vm.solve_bounds = self.solve_bounds

    def run_test(self, symbol: str, seed: Optional[int] = None,
                 bindings=None) -> Tuple[int, ...]:
        """Run test function ``symbol`` (``<comp type>::<fn>``) in the root of
        a freshly constructed tree; returns the ledger's
        ``(n_pass, n_fail, n_skip)``. ``bindings``
        (``{"<comp type>::<fn>": callable}``) last this test only: the next
        construction starts without them."""
        if seed is not None:
            self.seed = seed
        if self.engine == "c":
            return self._run_test_c(symbol, bindings)
        root = self.construct()
        for qname, fn in (bindings or {}).items():
            self.bind(qname, fn)
        fn = symbol.rpartition("::")[2]
        e = self.model.entries.get(symbol)
        if e is None:
            raise KeyError(f"{symbol} has no entry")
        if e.comp_type != root.type_qname:
            raise KeyError(f"{symbol} is not a function of the root "
                           f"{root.type_qname!r}")
        self.vm.host_event("test.start", {"name": symbol, "seed": self.seed})
        counts = None
        try:
            self.call(root, fn)
            counts = ledger(self.model, self.comp_obj)
        finally:
            end = {"name": symbol, "done": counts is not None}
            if counts is not None:
                end.update(zip(("n_pass", "n_fail", "n_skip"), counts))
            self.vm.host_event("test.end", end)
        return counts

    def _run_test_c(self, symbol: str, bindings, setup=(),
                    teardown=()) -> Tuple[int, ...]:
        """:meth:`run_test` on the C engine, with the session's mocks
        (``imports``) and ``bindings``: a root function, or an action on an
        object of its fields."""
        from . import native

        e = self.model.entries.get(symbol)
        if e is None:
            raise KeyError(f"{symbol} has no entry")
        self.close()
        return native.run_test(self.model, symbol, self.seed,
                               self.memory, self.imports,
                               self.events, self.watch,
                               keep=lambda o: setattr(self, "_c_cobj", o),
                               setup=setup, teardown=teardown,
                               bindings=bindings, **self._native_kw())

    def _native_kw(self) -> dict:
        """More keywords for ``native.run_test`` (a subclass's)."""
        return {}

    def _run_entry_c(self, coro: int, setup, teardown,
                     bindings) -> Tuple[int, ...]:
        """:meth:`run_entry` on the C engine: a root function or action
        entry (an action with an activity is refused by ``native.run_test``)."""
        sym = {e.coro: s for s, e in self.model.entries.items()}
        return self._run_test_c(sym[coro], bindings,
                                [sym[c] for c in setup],
                                [sym[c] for c in teardown])


    def run_entry(self, coro: int, name: str = "", seed: Optional[int] = None,
                  field_names: Sequence[str] = (), setup: Sequence[int] = (),
                  teardown: Sequence[int] = (), bindings=None,
                  new_vm: bool = True) -> Tuple[int, ...]:
        """``run`` on this session's platform: entry ``coro`` (an action or a
        root function) on a fresh tree, between ``setup`` and ``teardown``
        (root function entries); returns the ledger's
        ``(n_pass, n_fail, n_skip)``. ``name`` names the test in the
        ``test.start``/``test.end`` events. ``new_vm=False`` runs on the VM
        made beforehand (``_new_vm``), which a debug stub already holds. A
        :meth:`reload` during the run is staged until it ends."""
        from zuspec.be.bc.run import RunOpts, run_on

        if seed is not None:
            self.seed = seed
        if self.engine == "c":
            if self.plan is not None:
                raise ValueError("a run's plan is recorded on the Python "
                                 "engine only")
            if self.drop:
                raise ValueError("actions are dropped on the Python engine "
                                 "only")
            return self._run_entry_c(coro, setup, teardown, bindings)
        if new_vm or self.vm is None:
            self._new_vm()
        vm = self.vm
        vm.host_event("test.start", {"name": name, "seed": self.seed})
        counts = None
        self._depth += 1                   # a reload during the run is staged
        try:
            vm.solve_bounds = self.solve_bounds
            vm.plan = self.plan              # run_on keeps the VM's own
            vm.drop = frozenset(self.drop)   # (as it does its drop set)
            if self.drop:
                skip_dropped_checks(vm)
            # filled in as the run solves, so a failing run has it too
            def on_root(root):
                self.solved = vm.solved
            run_on(vm, coro, self.seed, RunOpts(
                setup=setup, teardown=teardown, bindings=bindings,
                field_names=field_names, host_abi=True,
                on_root=on_root)).check()
            counts = ledger(self.model, self.comp_obj)
        finally:
            end = {"name": name, "done": counts is not None}
            if counts is not None:
                end.update(zip(("n_pass", "n_fail", "n_skip"), counts))
            vm.host_event("test.end", end)
            self._depth -= 1
            if not self._depth and self._pending is not None:
                self._apply_reload()
        return counts


def solve_failures() -> tuple:
    """Exception types meaning "the model is unsatisfiable"."""
    try:
        from zuspec.be.bc.interp import SolveUnsatError
        return (SolveUnsatError,)
    except Exception:  # pragma: no cover - backend layout changed
        return ()


def lowering_failures() -> tuple:
    """Types meaning "the backend cannot express or decide this model": a
    construct it cannot lower, or a solve that ran out of budget (which may or
    may not have a solution -- a tool limit, not the model's verdict)."""
    types: List[type] = []
    for mod, name in (("zuspec.be.bc.lower.errors", "LoweringError"),
                      ("zuspec.ir.core.xf.validate", "UnsupportedConstructError"),
                      ("zuspec.be.bc.interp.solve_cache", "SolveBudgetError")):
        try:
            types.append(getattr(__import__(mod, fromlist=[name]), name))
        except Exception:  # pragma: no cover
            pass
    return tuple(types)
