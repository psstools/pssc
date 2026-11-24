"""Component data qualifiers on bc (PSS 3.1 9.1.6, 9.1.5.3; plan F8.8d).

A `mutable` component field may change after the component tree is built:
an action's `post_solve` updates it and later actions read the new value.
An `instance ref` field refers to another component instance, bound in
`init_down`; actions reach that instance's fields through it. Both run the
same on the Python engine, from an image and on the C engine.
"""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """\
import function void probe(int x);
component sub_c { int v; }
component mid_c {
  instance ref sub_c peer;
  action M { exec body { probe(comp.peer.v); } }
}
component pss_top {
  mutable int total;
  sub_c s1, s2;
  mid_c m;
  exec init_down { total = 5; s1.v = 7; s2.v = 9; m.peer = s2; }
  action T { exec post_solve { comp.total = comp.total + 1; } exec body { probe(comp.total); } }
  action R { activity { do T; do T; } }
  action P { activity { do mid_c::M; } }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    p = tmp_path_factory.mktemp("compq") / "m.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", functions=["*"])


def _calls(m, action, lane):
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
    s = bc_session.Session(mm, seed=1, memory=Memory(), imports=log, engine=engine)
    s.run_entry(next(i for i, co in enumerate(mm.coros) if co.name == action), action)
    return log.xs


@pytest.mark.parametrize("lane", ["py", "image", "c"])
def test_post_solve_updates_a_mutable_field(model, lane):
    # init_down sets 5; each T's post_solve adds one before its body reads it.
    assert _calls(model, "R", lane) == [6, 7]


@pytest.mark.parametrize("lane", ["py", "image", "c"])
def test_an_instance_ref_reaches_the_bound_instance(model, lane):
    # m.peer is bound to s2, not s1.
    assert _calls(model, "P", lane) == [9]
