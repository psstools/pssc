"""An image whose target code writes a component field is refused, with the
place of each write (LRM 9.1.4.1, 9.1.6, 20.7.3 b)."""
import pytest

from pssc import driver
from pssc.targets.image_field_writes import refusals
from pssc.testing import bc_session, sources

pytest.importorskip("zuspec.be.bc")

MODEL = """\
import sync_pkg::*;
struct s_s { int a; }
component sub_c {
    int m;
    function void bump() { m += 1; }
}
component base_c {
    int inh;
    function void hook() { }
    action via_base { exec body { comp.hook(); } }
}
component pss_top : base_c {
    int n; s_s st; int arr[4]; sub_c sub[2]; mutable int mu;
    channel_c<int> ch;
    exec init_down { n = 1; init_only(); }
    exec init_up { sub[1].m = 3; sub[0].bump(); seti(); }
    function void init_only() { n = 2; }
    solve function int slv() { mu = 4; return mu; }
@MEMBERS@
    action A {
        rand int x;
        int f;
        exec pre_solve { comp.mu = 3; }
        exec post_solve { f = comp.slv(); }
        exec body {
            int n;
            n = 4; f = 2;
            (void)comp.ch.try_put(n); (void)comp.ch.try_get(n);
@BODY@
        }
    }
}
function void seti() { pss_top.n = 1; }
@PKG@
"""


def _ctx(tmp_path, body="", members="", pkg=""):
    p = tmp_path / "m.pss"
    p.write_text(MODEL.replace("@BODY@", body).replace("@MEMBERS@", members)
                 .replace("@PKG@", pkg))
    ctx = driver.translate([str(s) for s in sources.all_sources([str(p)])])
    assert not ctx.errors
    return ctx


def _line(text, tmp_path):
    lines = (tmp_path / "m.pss").read_text().splitlines()
    return next(i for i, s in enumerate(lines, 1) if text in s)


def test_initialization_and_solve_code_may_write(tmp_path):
    ctx = _ctx(tmp_path)
    assert refusals(ctx, "pss_top") == []
    assert bc_session.lower(ctx, "pss_top", functions=["*"]).entries


@pytest.mark.parametrize("kw, at, says", [
    ({"body": "comp.n = 5;"}, "comp.n = 5", "field 'n'"),
    ({"body": "comp.inh = 5;"}, "comp.inh = 5", "field 'inh'"),
    ({"body": "comp.mu = 5;"}, "comp.mu = 5", "field 'mu'"),
    ({"body": "comp.st.a = 5;"}, "comp.st.a = 5", "field 'st.a'"),
    ({"body": "comp.arr[2] = 5;"}, "comp.arr[2]", "field 'arr'"),
    ({"body": "comp.sub[1].m += 5;"}, "comp.sub[1].m +=", "field 'm'"),
    ({"body": "(void)comp.ch.try_get(comp.n);"}, "try_get(comp.n)", "field 'n'"),
    ({"body": "comp.sub[1].bump();"}, "function void bump",
     "field 'm', in 'bump'"),
    ({"body": "seti();"}, "function void seti", "field 'n', in 'seti'"),
    ({"members": "exec run_start { n = 9; }"}, "exec run_start",
     "'exec run_start' of 'pss_top' writes component field 'n'"),
    ({"members": "exec run_end { n = 9; }"}, "exec run_end",
     "'exec run_end' of 'pss_top' writes component field 'n'"),
    ({"members": "target function void t() { n = 9; }"}, "target function",
     "target function 'pss_top::t' writes component field 'n'"),
    ({"members": "function void hook() { n = 9; }"}, "{ n = 9",
     "'exec body' of 'base_c::via_base' writes component field 'n', in 'hook'"),
    ({"pkg": "function void isr() { pss_top.sub[0].m = 1; }\n"
             "export target function isr;"}, "function void isr",
     "exported function 'isr' writes component field 'm'"),
])
def test_target_code_may_not(tmp_path, kw, at, says):
    ctx = _ctx(tmp_path, **kw)
    msgs = refusals(ctx, "pss_top")
    assert len(msgs) == 1, msgs
    assert "m.pss:%d:" % _line(at, tmp_path) in msgs[0] and says in msgs[0]
    from zuspec.be.bc.lower.errors import PssSemanticError
    with pytest.raises(PssSemanticError, match="set only while it is init"):
        bc_session.lower(ctx, "pss_top")


def test_a_fixtures_own_state_is_test_code(tmp_path):
    """The ledger and the doubles count in fields; the model may not."""
    p = tmp_path / "m.pss"
    p.write_text("""\
import pssunit_pkg::*;
component dut_c { int n; }
component dbl_c : mock_c { int hits; function void hit() { hits += 1; } }
component t_f : fixture_c {
    rt_c rt; dbl_c dbl; dut_c dut; int seen;
    action t : test_a { exec body {
        comp.seen = 1; comp.dbl.hit(); comp.dbl.hits = 0;
        comp.rt.check_true(true, "ok");
        comp.dut.n = 1;
    } }
}
""")
    ctx = driver.translate([str(s) for s in sources.all_sources([str(p)])])
    msgs = refusals(ctx, "t_f")
    assert len(msgs) == 1 and "m.pss:9:" in msgs[0]
