"""Lower PSS coverage constructs to SV covergroup declarations.

The SV target reads the same IR model as bc (``zuspec.ir.core.coverage``):
each ``CovergroupDef`` of an action or struct becomes one embedded SV
``covergroup`` named after the PSS instance, with its coverpoints, ``iff``
guards, bins (arrays, ranges, ``default``, ``with`` filters, ignore and
illegal bins), crosses with their select bins, and ``option`` /
``type_option`` settings. An instance of a covergroup type is expanded per
instance by the front end, so it is emitted like an inline covergroup.

Sampling follows bc: an action's covergroups are sampled in
``post_solve()``; a struct's are sampled in its ``post_randomize()``, so
each randomization of a rand struct field samples them. Embedded
covergroups are constructed in the class constructor.
"""
from __future__ import annotations

import dataclasses
from typing import List, Optional, TYPE_CHECKING

import zuspec.ir.core as ir
from zuspec.ir.core.coverage import (
    BinKind, CovergroupDef, CovergroupOptions, TypeOptions,
)

from .lower_exprs import lower_expr, _BINOP_MAP, _UNARYOP_MAP, _CMPOP_MAP
from .string_literal import sv_string

if TYPE_CHECKING:
    from .context import LoweringContext


@dataclasses.dataclass
class CovergroupLowering:
    """What a class needs for its covergroups.

    ``decls``: one ``covergroup ... endgroup`` block per covergroup (class-body
    indentation, first line unindented); ``ctor_lines``: statements for
    ``new()``; ``sample_lines``: statements for the sample point.
    """
    decls: List[List[str]] = dataclasses.field(default_factory=list)
    ctor_lines: List[str] = dataclasses.field(default_factory=list)
    sample_lines: List[str] = dataclasses.field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.decls)


def lower_covergroups(ctx: 'LoweringContext', dtype) -> CovergroupLowering:
    """Lower the covergroups of an action or struct type."""
    out = CovergroupLowering()
    for cg in getattr(dtype, 'covergroups', None) or []:
        if not isinstance(cg, CovergroupDef):
            continue
        name = ctx.safe_field_name(cg.instance_name or cg.name)
        out.decls.append(_covergroup_lines(ctx, cg, name))
        out.ctor_lines.append(f"{name} = new();")
        out.sample_lines.append(f"{name}.sample();")
    return out


def add_covergroups(ctx: 'LoweringContext', cls, dtype, sample_fn: str) -> None:
    """Add *dtype*'s covergroups to the SV class *cls*: the declarations, their
    construction in ``new()`` and a sample in *sample_fn* (created if absent)."""
    from zuspec.be.sv.ir.sv import SVFunctionDecl, SVRawItem
    cov = lower_covergroups(ctx, dtype)
    if not cov:
        return
    cls.items.extend(SVRawItem(lines=d) for d in cov.decls)
    sup = ["super.new();"] if cls.extends_name else []
    cls.functions.insert(0, SVFunctionDecl(
        name="new", return_type="", body_lines=sup + cov.ctor_lines))
    fn = next((f for f in cls.functions if f.name == sample_fn), None)
    if fn is None:
        body = ([f"super.{sample_fn}();"]
                if cls.extends_name and sample_fn == "post_randomize" else [])
        fn = SVFunctionDecl(name=sample_fn, return_type="void",
                            is_virtual=sample_fn != "post_randomize",
                            body_lines=body)
        cls.functions.append(fn)
    fn.body_lines = [l for l in fn.body_lines if l not in ("// no-op",)]
    fn.body_lines.extend(cov.sample_lines)


def lower_action_covergroups(
    ctx: 'LoweringContext',
    action_qname: str,
    dtype: ir.DataTypeClass,
) -> List[str]:
    """SV covergroup declaration lines for a PSS action (empty if none)."""
    return [l for d in lower_covergroups(ctx, dtype).decls for l in d]


def _covergroup_lines(ctx, cg: CovergroupDef, name: str) -> List[str]:
    lines: List[str] = []
    if cg.type_name:
        lines.append(f"// instance of covergroup type {cg.type_name}")
    lines.append(f"covergroup {name};")
    lines.extend(f"  {s}" for s in _cg_option_lines(cg.options, cg.type_options))
    for cp in cg.coverpoints:
        lines.extend(f"  {s}" for s in _coverpoint_lines(ctx, cg, cp))
    for cx in cg.crosses:
        lines.extend(f"  {s}" for s in _cross_lines(ctx, cg, cx))
    lines.append("endgroup")
    return [lines[0]] + [f"  {s}" if s else s for s in lines[1:]]


def _cg_option_lines(o: CovergroupOptions, t: TypeOptions) -> List[str]:
    d, dt = CovergroupOptions(), TypeOptions()
    out = []
    for key in ("weight", "goal", "at_least", "auto_bin_max"):
        if getattr(o, key) != getattr(d, key):
            out.append(f"option.{key} = {getattr(o, key)};")
    for key in ("per_instance", "detect_overlap"):
        if getattr(o, key):
            out.append(f"option.{key} = 1;")
    if o.comment:
        out.append(f"option.comment = {_str(o.comment)};")
    if o.name:
        out.append(f"option.name = {_str(o.name)};")
    for key in ("weight", "goal"):
        if getattr(t, key) != getattr(dt, key):
            out.append(f"type_option.{key} = {getattr(t, key)};")
    if t.merge_instances:
        out.append("type_option.merge_instances = 1;")
    if t.comment:
        out.append(f"type_option.comment = {_str(t.comment)};")
    return out


# A coverpoint's or cross's weight and goal have their own defaults; its
# at_least and auto_bin_max default to the covergroup's (as in the IR).
_POINT_DEFAULTS = {"weight": 1, "goal": 100}


def _point_option_lines(cg: CovergroupDef, p, keys) -> List[str]:
    """Options a coverpoint or cross sets differently from its default."""
    out = []
    for key in keys:
        v = getattr(p, key)
        dflt = _POINT_DEFAULTS.get(key, getattr(cg.options, key, None))
        if v != dflt:
            out.append(f"option.{key} = {v};")
    if p.comment:
        out.append(f"option.comment = {_str(p.comment)};")
    return out


def _coverpoint_lines(ctx, cg: CovergroupDef, cp) -> List[str]:
    target = _cov_expr(ctx, cp.target, {}) if cp.target is not None else cp.name
    head = f"{cp.name}: coverpoint {target}"
    if cp.iff is not None:
        head += f" iff ({_cov_expr(ctx, cp.iff, {})})"
    body = _point_option_lines(cg, cp, ("weight", "goal", "at_least", "auto_bin_max"))
    for b in cp.bins:
        body.append(_bin_line(ctx, cp.name, b))
    if not body:
        return [head + ";"]
    return [head + " {"] + [f"  {s}" for s in body] + ["}"]


def _bin_line(ctx, cp_name: str, b) -> str:
    lhs = f"{b.kind.value} {b.name}"
    if b.array:
        lhs += f"[{_cov_expr(ctx, b.array_size, {})}]" if b.array_size is not None else "[]"
    if b.is_default:
        return f"{lhs} = default;"
    if b.values:
        rhs = "{" + ", ".join(_bin_value(ctx, v) for v in b.values) + "}"
    else:
        rhs = cp_name
    if b.with_expr is not None:
        # The coverpoint's name stands for the candidate value (SV ``item``).
        rhs += f" with ({_cov_expr(ctx, b.with_expr, {cp_name: 'item'})})"
    return f"{lhs} = {rhs};"


def _bin_value(ctx, v) -> str:
    if isinstance(v, ir.ExprRange):
        lo = lower_expr(ctx, v.lower) if v.lower is not None else "$"
        hi = lower_expr(ctx, v.upper) if v.upper is not None else "$"
        return f"[{lo}:{hi}]"
    return lower_expr(ctx, v)


def _cross_lines(ctx, cg: CovergroupDef, cx) -> List[str]:
    head = f"{cx.name}: cross {', '.join(cx.coverpoints)}"
    if cx.iff is not None:
        head += f" iff ({_cov_expr(ctx, cx.iff, {})})"
    body = _point_option_lines(cg, cx, ("weight", "goal", "at_least"))
    for b in cx.bins:
        rhs = cx.name
        if b.select is not None:
            rhs += f" with ({_cov_expr(ctx, b.select, {})})"
        body.append(f"{b.kind.value} {b.name} = {rhs};")
    if not body:
        return [head + ";"]
    return [head + " {"] + [f"  {s}" for s in body] + ["}"]


def _ref_name(e) -> Optional[str]:
    if isinstance(e, ir.ExprAttribute) and isinstance(e.value, ir.TypeExprRefSelf):
        return e.attr
    if isinstance(e, (ir.ExprRefLocal, ir.ExprRefUnresolved)):
        name = getattr(e, 'name', None)
        return name if isinstance(name, str) else None
    return None


def _cov_expr(ctx, e, rename: dict) -> str:
    """An ``iff``/``with``/select expression or coverpoint target; names in
    *rename* (a coverpoint standing for its value) are replaced."""
    name = _ref_name(e)
    if name is not None:
        return rename.get(name, ctx.safe_field_name(name))
    if isinstance(e, ir.ExprBin):
        op = _BINOP_MAP.get(e.op, "??")
        return f"({_cov_expr(ctx, e.lhs, rename)} {op} {_cov_expr(ctx, e.rhs, rename)})"
    if isinstance(e, ir.ExprUnary):
        return f"{_UNARYOP_MAP.get(e.op, '!')}({_cov_expr(ctx, e.operand, rename)})"
    if isinstance(e, ir.ExprCompare):
        parts = [_cov_expr(ctx, e.left, rename)]
        for op, c in zip(e.ops, e.comparators):
            parts += [_CMPOP_MAP.get(op, "=="), _cov_expr(ctx, c, rename)]
        return f"({' '.join(parts)})"
    if isinstance(e, ir.ExprBool):
        op = " && " if e.op == ir.BoolOp.And else " || "
        return "(" + op.join(_cov_expr(ctx, v, rename) for v in e.values) + ")"
    return lower_expr(ctx, e)


def _str(s: str) -> str:
    return sv_string(s)
