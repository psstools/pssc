"""`--emit-manifest` pools, bindings and ICL (M8a3, design §4 item 2, §9.2).

The manifest's `pools`, `bindings` and `icl` sections are written from ir-core
`PoolTable` / `IclTable`, so they must say what the tables say: each reference
reaches the pool its binds give it, and candidates are explicit first.
"""
import json

import pytest

from pssc.targets import manifest as m
from pssc.testing import compile_op_model

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """
buffer d_b { rand bit[4] v; }
stream s_s { rand bit[4] v; }
resource r_r {}
component sub_c {
    action P { output d_b o; }
    action C { input d_b i; lock r_r r; }
    abstract action AB { output d_b o; }
}
component pss_top {
    sub_c s0, s1;
    sub_c arr[2];
    pool d_b p0;
    pool[2] r_r rp;
    pool s_s sp;
    bind p0 {s0.*};
    bind rp {*};
    function void nop() { }
    action T { activity { do sub_c::C; } }
}
"""


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    out = tmp_path_factory.mktemp("mp")
    src = out / "t.pss"
    src.write_text(_SRC)
    with compile_op_model("op-model-c", sources=[str(src)], root="pss_top",
                          output_dir=str(out / "o"),
                          progseq_manifest=str(out / "m.json")):
        return json.loads((out / "m.json").read_text())


def _bind(doc, inst, action, field):
    return next(b for b in doc["bindings"] if (b["instance"], b["action"],
                                               b["field"]) == (inst, action, field))


def test_no_version_bump(doc):
    """Adding sections is not a bump (manifest.py `VERSION` rule)."""
    assert doc["version"] == m.VERSION == 1


def test_pools_with_path_type_kind_and_size(doc):
    assert doc["pools"] == [
        {"path": "p0", "instance": "", "name": "p0", "type": "d_b",
         "kind": "buffer", "size": None},
        {"path": "rp", "instance": "", "name": "rp", "type": "r_r",
         "kind": "resource", "size": 2},
        {"path": "sp", "instance": "", "name": "sp", "type": "s_s",
         "kind": "stream", "size": None},
    ]


def test_bindings_follow_the_binds(doc):
    # explicit wildcard bind: s0 only
    assert _bind(doc, "s0", "sub_c::P", "o")["pool"] == "p0"
    assert _bind(doc, "s0", "sub_c::C", "i") == {
        "instance": "s0", "action": "sub_c::C", "field": "i",
        "kind": "input", "pool": "p0"}
    # no bind reaches s1's or an array element's buffer references
    assert _bind(doc, "s1", "sub_c::C", "i")["pool"] is None
    assert _bind(doc, "arr[1]", "sub_c::P", "o")["pool"] is None
    # `bind rp {*}` reaches every instance's lock claim
    for inst in ("s0", "s1", "arr[0]", "arr[1]"):
        b = _bind(doc, inst, "sub_c::C", "r")
        assert (b["kind"], b["pool"]) == ("lock", "rp")


def test_abstract_actions_have_no_bindings(doc):
    assert not [b for b in doc["bindings"] if b["action"] == "sub_c::AB"]


def test_icl_lists_candidates_explicit_first(doc):
    assert doc["icl"] == [{
        "pool": "p0",
        "producers": [{"instance": "s0", "action": "sub_c::P", "field": "o",
                       "explicit": False}],
        "consumers": [{"instance": "s0", "action": "sub_c::C", "field": "i",
                       "explicit": True}],
    }]


def test_sections_match_the_tables(doc):
    """Every binding is what `PoolTable.pool_of` says, every ICL row what
    `IclTable` says, for the same source."""
    from tests.unit.integration.test_pool_binding import _table
    from zuspec.ir.core.xf.pss_lower.icl import IclTable

    ctx, t = _table(_SRC)
    icl = IclTable(t)

    def pp(p):
        return ".".join(x for x in (t.insts[p.inst][1], p.name) if x)

    want = []
    for inst in sorted(t.insts):
        for a in icl.actions_of(inst):
            for f in icl.ref_fields(a):
                p = t.pool_of(inst, a, f)
                want.append((t.insts[inst][1], a, f.name,
                             pp(p) if p is not None else None))
    assert [(b["instance"], b["action"], b["field"], b["pool"])
            for b in doc["bindings"]] == want
    assert {r["pool"] for r in doc["icl"]} == {pp(p) for p in icl.pools()}


def test_a_model_without_pools_has_empty_sections(tmp_path):
    with compile_op_model("op-model-c", output_dir=str(tmp_path / "o"),
                          progseq_manifest=str(tmp_path / "m.json")):
        d = json.loads((tmp_path / "m.json").read_text())
    assert (d["pools"], d["icl"]) == ([], [])
