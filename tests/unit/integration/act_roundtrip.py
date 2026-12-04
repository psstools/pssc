"""The ACT image section (P4.10a): an activation table written to an image
and read back has the same tree, slot names and initial values. Each
constraint's expression is not in the section (its cone's blobs and text
hold it, P4.10b2), so it is left out of the tree comparison, as are source
locations and docs; the blobs and text are compared instead. A
constraint's ``cause`` is for the cut report only and is not in images
either. The shapes (scenario-shapes G7) are compared as a run reads them:
each shape's ports, each shape node's template and its consumers' cones'
read sets."""

import dataclasses as dc
import enum

from zuspec.be.bc.format.writer import Section
from zuspec.be.bc.model import ZbcModel

_SKIP = {"loc", "doc", "doc_trailing", "constraint", "infer", "cause",
         "cov_pools"}  # 5b3: lowering only


def plain(x):
    """*x* as dicts, lists and scalars, without the fields ACT leaves out."""
    if dc.is_dataclass(x):
        return {f.name: plain(getattr(x, f.name)) for f in dc.fields(x) if f.name not in _SKIP}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, enum.Enum):
        return x.value
    return x


def roundtrip(tables):
    """``{coro: ActivationTable}`` through an ACT payload and back."""
    holder = ZbcModel.__new__(ZbcModel)
    holder.activations = tables
    payload = holder._serialize_activations()
    return ZbcModel._parse_activations(Section(0, payload, count=1, elem_size=0))


def check(tables, back):
    assert sorted(back) == sorted(tables)
    for coro, t in tables.items():
        b = back[coro]
        assert plain(b.tree) == plain(t.tree), coro
        assert b.names == t.names, coro
        assert b.init_values == t.init_values, coro
        for c in t.tree.cones:
            assert b.cone_image(c.id) == t.cone_image(c.id), (coro, c.id)
        check_shapes(t, b, coro)


_SHAPE_SKIP = {"constraints", "residual", "inputs", "comp_reads", "compound", "viable", "pool"}


def _shape(sh):
    return {f.name: plain(getattr(sh, f.name)) if f.name != "ports" else [
        {g.name: plain(getattr(pt, g.name)) for g in dc.fields(pt) if g.name not in _SHAPE_SKIP}
        for pt in sh.ports] for f in dc.fields(sh) if f.name not in _SHAPE_SKIP}


def check_shapes(t, b, coro):
    from zuspec.be.bc.interp.shape_infer import shape_template
    sn = getattr(t.tree, "shape_nodes", None) or {}
    assert b.tree.shape_nodes == sn, coro
    ss = getattr(t.tree, "stream_shapes", None) or {}
    assert {k: [(i, list(ns)) for i, ns in v] for k, v in b.tree.stream_shapes.items()} == {
        k: [(i, list(ns)) for i, ns in v] for k, v in ss.items()}, coro
    for key, sh in b.tree.shapes.table.items():
        assert _shape(sh) == _shape(t.tree.shapes.of(*key)), (coro, key)
    assert set(sh.key for sh in b.tree.shapes.table.values()) >= set(sn.values()), coro
    for p, (k, an) in sn.items():
        buf, nv, reads, comp = shape_template(t, p, t.tree.shapes.of(k, an))
        assert b.tree.shape_templates[p] == (None if buf is None else bytes(buf), nv, reads,
                                             comp), (coro, p)
    for cid, cv in b._con_vars.items():
        assert cv == t.con_vars(t.cones[cid]), (coro, cid)
