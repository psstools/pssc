"""The pool-binding table (B5a, LRM 12.3): which pool an action's reference
uses, in each component instance it may run in.

ir-core ``xf/pss_lower/pools.py`` is the one walk that answers it: explicit
bindings over default ones (c), the top-most instance's over a lower one's
(e), ``{sub.*}`` reaching only ``sub``'s subtree, and the errors 12.3 names.
"""
import os
import tempfile

import pytest

import pssc
from pssc.ast2ir import AstToIrTranslator
from zuspec.ir.core.xf.pss_lower.comp_tree import CompLayouts
from zuspec.ir.core.xf.pss_lower.pools import PoolTable
from zuspec.ir.core.xf.validate import UnsupportedConstructError

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _ctx(src):
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator().translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    assert not ctx.errors, ctx.errors
    return ctx


def _table(src, root="pss_top"):
    ctx = _ctx(src)
    return ctx, PoolTable(CompLayouts(ctx.type_map), root)


def _pool(ctx, table, inst_path, action, field):
    """``pool@instance path`` reference *field* of *action* uses in the
    instance at *inst_path*, or None."""
    inst = next(i for i, (_, p, _) in table.insts.items() if p == inst_path)
    f = next(f for f in ctx.type_map[action].fields if f.name == field)
    p = table.pool_of(inst, action, f)
    return None if p is None else "%s@%s" % (p.name, table.insts[p.inst][1])


_EX134 = """
resource cpu_core_s {}
component dma_c {
    resource channel_s {}
    pool[2] channel_s channels;
    bind channels {*};
    action transfer { lock channel_s chan; lock cpu_core_s core; }
}
component pss_top {
    dma_c dma0, dma1;
    pool[4] cpu_core_s cpu;
    bind cpu {dma0.*, dma1.*};
    action T { activity { do dma_c::transfer; } }
}
"""


def test_ex134_each_instance_its_own_channels_one_cpu_pool():
    ctx, t = _table(_EX134)
    assert _pool(ctx, t, "dma0", "dma_c::transfer", "chan") == "channels@dma0"
    assert _pool(ctx, t, "dma1", "dma_c::transfer", "chan") == "channels@dma1"
    assert _pool(ctx, t, "dma0", "dma_c::transfer", "core") == "cpu@"
    assert _pool(ctx, t, "dma1", "dma_c::transfer", "core") == "cpu@"


def test_a_wildcard_under_an_instance_reaches_only_its_subtree():
    """`bind p {a.*}` was recorded as a bare `*` once: it bound b too."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { action A { output d_b o; } }
component pss_top {
    sub_c a, b;
    pool d_b p;
    bind p {a.*};
    action T { activity { do sub_c::A; } }
}""")
    assert _pool(ctx, t, "a", "sub_c::A", "o") == "p@"
    assert _pool(ctx, t, "b", "sub_c::A", "o") is None


def test_explicit_over_default_and_top_down():
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c {
    pool d_b own;
    bind own *;
    action A { output d_b o; input d_b i; }
}
component pss_top {
    sub_c a, b;
    pool d_b top;
    pool d_b special;
    bind top *;
    bind special {a.A.i};
    action T { activity { do sub_c::A; } }
}""")
    # The top's default binding wins over sub_c's own (12.3 e) ...
    assert _pool(ctx, t, "a", "sub_c::A", "o") == "top@"
    assert _pool(ctx, t, "b", "sub_c::A", "i") == "top@"
    # ... and an explicit one over both (12.3 c).
    assert _pool(ctx, t, "a", "sub_c::A", "i") == "special@"


def test_a_pool_of_another_type_is_not_a_default():
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
buffer e_b { rand bit[4] v; }
component pss_top {
    pool e_b ep;
    bind ep *;
    pool d_b dp;
    bind dp *;
    action A { output d_b o; }
    action T { activity { do A; } }
}""")
    assert _pool(ctx, t, "", "pss_top::A", "o") == "dp@"


def test_an_explicit_bind_to_a_pool_of_another_type_is_an_error():
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
buffer e_b { rand bit[4] v; }
component pss_top {
    pool e_b ep;
    bind ep {A.o};
    action A { output d_b o; }
    action T { activity { do A; } }
}""")
    with pytest.raises(UnsupportedConstructError, match="12.3 g"):
        _pool(ctx, t, "", "pss_top::A", "o")


def test_two_defaults_from_one_component_are_an_error():
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component pss_top {
    pool d_b p1;
    pool d_b p2;
    bind p1 *;
    bind p2 *;
    action A { output d_b o; }
    action T { activity { do A; } }
}""")
    with pytest.raises(UnsupportedConstructError, match="12.3 f"):
        _pool(ctx, t, "", "pss_top::A", "o")


def test_a_pool_named_by_a_path_into_a_sub_instance():
    """12.3 a: the pool is a relative instance path (`bind a.own ...`)."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { pool d_b own; action A { output d_b o; } }
component pss_top {
    sub_c a, b;
    bind a.own {a.*, b.*};
    action T { activity { do sub_c::A; } }
}""")
    assert _pool(ctx, t, "a", "sub_c::A", "o") == "own@a"
    assert _pool(ctx, t, "b", "sub_c::A", "o") == "own@a"


def test_a_component_array_is_bound_by_name():
    """12.3 b: `bind p {arr.*}` reaches every element of the array."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { action A { output d_b o; } }
component pss_top {
    sub_c arr[3];
    sub_c other;
    pool d_b p;
    bind p {arr.*};
    action T { activity { do sub_c::A; } }
}""")
    for i in range(3):
        assert _pool(ctx, t, "arr[%d]" % i, "sub_c::A", "o") == "p@"
    assert _pool(ctx, t, "other", "sub_c::A", "o") is None


def test_an_explicit_bind_through_a_component_array():
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { action A { output d_b o; input d_b i; } }
component pss_top {
    sub_c arr[2];
    pool d_b p;
    bind p {arr.A.i};
    action T { activity { do sub_c::A; } }
}""")
    assert _pool(ctx, t, "arr[1]", "sub_c::A", "i") == "p@"
    assert _pool(ctx, t, "arr[1]", "sub_c::A", "o") is None


def test_a_default_bind_in_an_array_element_type():
    """Ex 134 over an array: each element binds its own pool."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { pool d_b own; bind own *; action A { output d_b o; } }
component pss_top {
    sub_c arr[2];
    action T { activity { do sub_c::A; } }
}""")
    assert _pool(ctx, t, "arr[0]", "sub_c::A", "o") == "own@arr[0]"
    assert _pool(ctx, t, "arr[1]", "sub_c::A", "o") == "own@arr[1]"


def test_two_explicit_binds_from_one_component_are_an_error():
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component pss_top {
    pool d_b p1;
    pool d_b p2;
    bind p1 {A.o};
    bind p2 {A.o};
    action A { output d_b o; }
    action T { activity { do A; } }
}""")
    with pytest.raises(UnsupportedConstructError, match="12.3 d"):
        _pool(ctx, t, "", "pss_top::A", "o")


def test_explicit_binds_resolve_top_down():
    """12.3 e for explicit bindings: the top-most instance's wins."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c {
    pool d_b own;
    bind own {A.o};
    action A { output d_b o; }
}
component pss_top {
    sub_c a;
    pool d_b top;
    bind top {a.A.o};
    action T { activity { do sub_c::A; } }
}""")
    assert _pool(ctx, t, "a", "sub_c::A", "o") == "top@"


def test_a_derived_type_does_not_bind_to_its_base_pool():
    """12.3 g: exact type; a derived buffer is not a default of a base pool,
    and an explicit bind to it is an error."""
    src = """
buffer base_b { rand bit[4] v; }
buffer der_b : base_b { rand bit[4] w; }
component pss_top {
    pool base_b bp;
    bind bp %s;
    action A { output der_b o; }
    action T { activity { do A; } }
}"""
    ctx, t = _table(src % "*")
    assert _pool(ctx, t, "", "pss_top::A", "o") is None
    ctx, t = _table(src % "{A.o}")
    with pytest.raises(UnsupportedConstructError, match="12.3 g"):
        _pool(ctx, t, "", "pss_top::A", "o")


def test_binds_and_pools_from_an_extend_component():
    """`extend component` contributes pools and binds like the body does."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { action A { output d_b o; } }
component pss_top {
    sub_c a;
    action T { activity { do sub_c::A; } }
}
extend component pss_top {
    pool d_b p;
    bind p {a.*};
}""")
    assert _pool(ctx, t, "a", "sub_c::A", "o") == "p@"


def test_elements_of_a_component_array_by_index_and_range():
    """12.3 a: `arr[1..2].*` and `arr[3].A.o` select array elements."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { action A { output d_b o; input d_b i; } }
component pss_top {
    sub_c arr[4];
    pool d_b p;
    pool d_b q;
    bind p {arr[1..2].*};
    bind q {arr[0].A.i, arr[3].A.i};
    action T { activity { do sub_c::A; } }
}""")
    got = [_pool(ctx, t, "arr[%d]" % k, "sub_c::A", "o") for k in range(4)]
    assert got == [None, "p@", "p@", None]
    got = [_pool(ctx, t, "arr[%d]" % k, "sub_c::A", "i") for k in range(4)]
    assert got == ["q@", "p@", "p@", "q@"]


def test_an_open_range_runs_to_the_top_element():
    """LRM Ex 114 (3.0; Ex 131 in 3.1): `mem.*` all elements, `mem[0..2].*`
    a closed range, `mem[1..].*` up to the top element, `mem[2,3].*` a list."""
    ctx, t = _table("""
buffer b1 { rand bit[4] v; }
buffer b2 { rand bit[4] v; }
buffer b3 { rand bit[4] v; }
buffer b4 { rand bit[4] v; }
component mem_c {
    action A { output b1 o1; output b2 o2; output b3 o3; output b4 o4; }
}
component pss_top {
    mem_c mem[4];
    pool b1 mbuf_p;
    pool b2 mbufA_p;
    pool b3 mbufB_p;
    pool b4 mbufC_p;
    bind mbuf_p  mem.*;
    bind mbufA_p mem[0..2].*;
    bind mbufB_p mem[1..].*;
    bind mbufC_p mem[2,3].*;
    action T { activity { do mem_c::A; } }
}""")
    got = {f: [_pool(ctx, t, "mem[%d]" % k, "mem_c::A", f) for k in range(4)]
           for f in ("o1", "o2", "o3", "o4")}
    assert got == {
        "o1": ["mbuf_p@"] * 4,
        "o2": ["mbufA_p@"] * 3 + [None],
        "o3": [None, "mbufB_p@", "mbufB_p@", "mbufB_p@"],
        "o4": [None, None, "mbufC_p@", "mbufC_p@"],
    }


def test_an_open_range_of_explicit_binds():
    """`bind p {arr[2..].A.i}` binds A.i in arr[2] and arr[3] only."""
    ctx, t = _table("""
buffer d_b { rand bit[4] v; }
component sub_c { action A { input d_b i; } }
component pss_top {
    sub_c arr[4];
    pool d_b p;
    bind p {arr[2..].A.i};
    action T { activity { do sub_c::A; } }
}""")
    got = [_pool(ctx, t, "arr[%d]" % k, "sub_c::A", "i") for k in range(4)]
    assert got == [None, None, "p@", "p@"]


_EX116 = """
state power_state_s { rand bit[4] v; }
component graphics_c {
    pool power_state_s power_state_var;
    bind power_state_var *;
}
component pss_top {
    graphics_c gfx[2];
    action observe_same_power_state_a { input power_state_s gfx_state[2]; }
    bind gfx[0].power_state_var observe_same_power_state_a.gfx_state[0];
    bind gfx[1].power_state_var observe_same_power_state_a.gfx_state[1];
}
"""


def test_each_element_of_a_reference_array_binds_its_own_pool():
    """LRM Ex 116 (POOL.9): ``bind gfx[k].power_state_var a.gfx_state[k]``
    gives element k the pool of ``gfx[k]``; the whole array has none."""
    ctx, table = _table(_EX116)
    a = "pss_top::observe_same_power_state_a"
    f = next(f for f in ctx.type_map[a].fields if f.name == "gfx_state")
    root = next(i for i, (_, p, _) in table.insts.items() if p == "")
    names = ["%s@%s" % (p.name, table.insts[p.inst][1])
             for p in (table.pool_of(root, a, f, elem=k) for k in (0, 1))]
    assert names == ["power_state_var@gfx[0]", "power_state_var@gfx[1]"]
    assert table.pool_of(root, a, f) is None
    assert table.elem_bound(root, a, f)


def test_an_open_range_over_a_reference_array_is_refused():
    src = _EX116.replace("gfx_state[1];", "gfx_state[1..];")
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator().translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    assert any("bind of a range of reference fields" in e and ":11:" in e
               for e in ctx.errors), ctx.errors
