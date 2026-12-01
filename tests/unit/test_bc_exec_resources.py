"""F8.6c: a resource derived from ``executor_claim_s`` picks the executor its
claimer runs on (LRM 24.6.2.4, Example 294): the claim's trait matches the
trait of one executor of the group."""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """\
import executor_pkg::*;
struct my_core_trait_s : executor_trait_s {
  rand int in [0..7] core_id;
}
resource my_core_r : executor_claim_s<my_core_trait_s> {
  constraint trait.core_id == instance_id;
}
component my_cores_group_c : executor_group_c<my_core_trait_s> {
  executor_c<my_core_trait_s> cores[8];
  exec init_down {
    foreach (c: cores[i]) {
      c.trait.core_id = i;
      add_executor(c);
    }
  }
}
component pss_top {
  function void probe(int x) { }
  my_cores_group_c core_group;
  pool [8] my_core_r core_pool;
  bind core_pool *;
  action op1 {
    lock my_core_r core;
    exec body { comp.probe(core.instance_id); comp.probe(core.trait.core_id); }
  }
  action op2 {
    share my_core_r core;
    exec body { comp.probe(core.instance_id); comp.probe(core.trait.core_id); }
  }
  action T_one { activity { do op1; } }
  action T_seq { activity { do op1; do op2; } }
  action T_ex294 { activity { repeat (4) { select { do op1; do op2; } } } }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    p = tmp_path_factory.mktemp("exres") / "m.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", debug=True)


def _run(model, action, seed=1):
    calls = []
    entry = next(i for i, c in enumerate(model.coros) if c.name == action)
    result, _ = bc_session.run(model, entry, seed, out=lambda line: None,
                               bindings={"pss_top::probe": calls.append})
    return result, calls


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("action,n", [("T_one", 1), ("T_seq", 2)])
def test_the_claimed_trait_matches_the_instance(model, action, n, seed):
    # The resource's own constraint and the executor match are both in force
    # (two constraints of one claim, one of them with selector variables).
    result, calls = _run(model, action, seed)
    assert result.verdict == "ok", result.error
    assert len(calls) == 2 * n
    for iid, core in zip(calls[0::2], calls[1::2]):
        assert 0 <= iid < 8 and core == iid


def test_ex294_select_over_lock_and_share(model):
    result, calls = _run(model, "T_ex294")
    assert result.verdict == "ok", result.error
    assert len(calls) == 8
    for iid, core in zip(calls[0::2], calls[1::2]):
        assert core == iid


@pytest.fixture(scope="module")
def imodel(tmp_path_factory):
    # probe as an import, which the C engine can call
    p = tmp_path_factory.mktemp("exres_c") / "m.pss"
    p.write_text(MODEL.replace("  function void probe(int x) { }\n", "")
                 .replace("comp.probe", "probe")
                 .replace("import executor_pkg::*;",
                          "import executor_pkg::*;\nimport function void probe(int x);"))
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", functions=["*"])


def _lanes(m, action, seed, lanes):
    from zuspec.be.bc.interp.extern import ImportProvider, Memory
    from zuspec.be.bc.model import ZbcModel

    class Log(ImportProvider):
        def __init__(self):
            self.xs = []

        def call(self, fn_id, args):
            self.xs.append(args[0])
            return 0

    from .integration.act_sweep import whole_cones
    # an image and the C engine solve whole cones: so does the in-memory run
    # compared with them (cut-points §8 step 6b)
    whole_cones(m)
    img = ZbcModel.from_bytes(m.to_bytes())
    out = []
    for lane in lanes:
        mm, engine = {"py": (m, "py"), "image": (img, "py"), "c": (m, "c")}[lane]
        log = Log()
        s = bc_session.Session(mm, seed=seed, memory=Memory(), imports=log, engine=engine)
        s.run_entry(next(i for i, co in enumerate(mm.coros) if co.name == action), action)
        out.append(log.xs)
    return out


@pytest.mark.parametrize("seed", [1, 2])
@pytest.mark.parametrize("action", ["T_one", "T_seq", "T_ex294"])
def test_an_image_runs_executor_claims_as_lowered(imodel, action, seed):
    # Two claims' executor matches each declare selector variables; the
    # cone's base reserves them, so the image's blobs add in any order.
    py, image = _lanes(imodel, action, seed, ("py", "image"))
    assert py == image and py
    assert all(a == b for a, b in zip(py[0::2], py[1::2]))


@pytest.mark.parametrize("action", ["T_one", "T_seq"])
def test_the_c_engine_runs_executor_claims_the_same(imodel, action):
    pytest.importorskip("zuspec.rt.eng.host")
    py, c = _lanes(imodel, action, 1, ("py", "c"))
    assert py == c and py


def test_the_c_engine_runs_ex294(imodel):
    # Resource attributes claimed inside a select: the C engine keeps the
    # F8.6e rule (actvar flag 16) as pyvm does
    pytest.importorskip("zuspec.rt.eng.host")
    for seed in (1, 2, 3, 7):
        py, c = _lanes(imodel, "T_ex294", seed, ("py", "c"))
        assert py == c and py, seed
