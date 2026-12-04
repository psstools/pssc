"""An `instance ref` field as an action-traversal context (PSS 3.1 9.1.5.3).

The instance an `instance ref` is bound to in `exec init_down` is a context an
action of the holder's subtree may run in, as if it were a sub-instance; a
plain `ref` is not. The static pool binds of the holder do not reach through
the ref: the bound instance keeps its own (LRM 3.1 "Static bind and component
instance-ref" example). The target is read statically, from a top-level
assignment; any other, an assignment the traversal cannot follow, and a ref
leading back to its holder (9.1.5.3 b) are refused, located.
"""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from pssc import driver
from pssc.testing import bc_session, sources

from .test_activity_bc_runs import trace

# The LRM's "Use of instance-qualified component ref fields" example, cut
# down: mid_c's T runs sub_c::A, which mid_c has no instance of but reaches
# through r.
_MODEL = """\
import function void probe(int x);
component sub_c { int v; action A { exec body { probe(comp.v); } } }
component mid_c { %s action T { activity { do sub_c::A; } } }
component pss_top {
  sub_c s1, s2;
  mid_c m;
  exec init_down { s1.v = 1; s2.v = 2; %s }
  action T { activity { do mid_c::T; } }
}
"""


def _lower(tmp_path, src):
    p = tmp_path / "m.pss"
    p.write_text(src)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", functions=["*"])


def _calls(m, lane, seed):
    from zuspec.be.bc.interp.extern import ImportProvider, Memory
    from zuspec.be.bc.model import ZbcModel

    class Log(ImportProvider):
        def __init__(self):
            self.xs = []

        def call(self, fn_id, args):
            self.xs.append(args[0])
            return 0

    mm, engine = {"py": (m, "py"),
                  "image": (ZbcModel.from_bytes(m.to_bytes()), "py"),
                  "c": (m, "c")}[lane]
    log = Log()
    s = bc_session.Session(mm, seed=seed, memory=Memory(), imports=log, engine=engine)
    s.run_entry(next(i for i, co in enumerate(mm.coros) if co.name == "T"),
                "T")
    return log.xs


@pytest.mark.parametrize("lane", ["py", "image", "c"])
def test_an_action_runs_in_the_instance_a_ref_is_bound_to(tmp_path, lane):
    m = _lower(tmp_path, _MODEL % ("instance ref sub_c r;", "m.r = s2;"))
    assert [_calls(m, lane, seed) for seed in range(4)] == [[2]] * 4


def test_the_bound_instance_joins_the_holders_own_instances(tmp_path):
    m = _lower(tmp_path, _MODEL % (
        "instance ref sub_c r; sub_c own; exec init_down { own.v = 5; }",
        "m.r = s1;"))
    seen = {tuple(_calls(m, "py", seed)) for seed in range(12)}
    assert seen == {(1,), (5,)}


def test_a_ref_bound_to_another_ref_follows_it(tmp_path):
    m = _lower(tmp_path, _MODEL % ("instance ref sub_c r; instance ref sub_c r2;",
                                   "m.r2 = s1; m.r = m.r2;"))
    assert _calls(m, "py", 0) == [1]


def _refused(src):
    with pytest.raises(UnsupportedConstructError) as ei:
        trace(src.replace("import function void probe(int x);", "")
              .replace("probe(comp.v);", ""), root="pss_top::T")
    return str(ei.value)


def test_a_plain_ref_is_not_a_context():
    msg = _refused(_MODEL % ("ref sub_c r;", "m.r = s2;"))
    assert ":3:" in msg and "not instantiated in the subtree of 'mid_c'" in msg


def test_a_null_instance_ref_is_not_a_context():
    msg = _refused(_MODEL % ("instance ref sub_c r;", ""))
    assert "not instantiated in the subtree of 'mid_c'" in msg


def test_a_ref_bound_under_a_condition_is_refused_located():
    msg = _refused(_MODEL % ("instance ref sub_c r;", "if (s1.v == 1) { m.r = s2; }"))
    assert ":7:" in msg and "target is not static" in msg


def test_a_ref_cycle_in_a_traversal_context_is_refused_located():
    src = (_MODEL % ("instance ref sub_c r; instance ref pss_top up;",
                     "m.up = this; m.r = s2;"))
    msg = _refused(src)
    assert ":7:" in msg and "reference cycle" in msg and "9.1.5.3 b" in msg


def test_refs_that_differ_between_context_instances_are_refused_located():
    src = (_MODEL % ("instance ref sub_c r;", "m.r = s2; m2.r = s1;")
           ).replace("mid_c m;", "mid_c m, m2;")
    msg = _refused(src)
    assert "differ between the instances its context may be in" in msg


# LRM 3.1 "Static bind and component instance-ref": del's `bind my_buffer_p *`
# does not reach ab0 through ab0_r, so actA_a run there writes pss_top's pool,
# where Cn reads it.
_EX_STATIC_BIND = """\
import std_pkg::*;
buffer my_buffer { int x; }
component ab_c { int id; action actA_a { output my_buffer buf_out;
  exec post_solve { buf_out.x = comp.id; } } }
component delegator_c {
  pool my_buffer my_buffer_p; bind my_buffer_p *;
  instance ref ab_c ab0_r;
  action D { activity { do ab_c::actA_a; } }
}
component pss_top {
  pool my_buffer my_buffer_p; bind my_buffer_p ab0.*; bind my_buffer_p Cn.b;
  ab_c ab0; delegator_c del;
  exec init_down { del.ab0_r = ab0; ab0.id = 10; }
  action Cn { input my_buffer b; exec body { message(NONE, "Cn %d", b.x); } }
  action T { activity { do delegator_c::D; do Cn; } }
}
"""


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_static_binds_do_not_reach_through_an_instance_ref(seed):
    assert trace(_EX_STATIC_BIND, seed=seed) == ["Cn 10"]
