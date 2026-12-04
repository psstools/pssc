"""Buffer inference knows what its producers can reach (dv-solve
``arrange`` "Reach": an interval hull per output leaf per chain depth).

Two things it buys, both shown by ``examples/inference``: a demand no
chain of producers can satisfy is refused at once, saying what the leaf
reaches, where growth used to run to the engine's capacity and die with an
internal error; and a long chain (50 transforms) is found by propagation
down the hulls, where growth by path used to wander past a thousand
instances and give up."""
from __future__ import annotations

import time

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from zuspec.be.bc.interp.activation import ScopeUnsatError

from pssc import driver
from pssc.testing import bc_session, sources

ROUTING = """\
component pss_top {
  function void probe(bit[16] x) { }
  buffer data_b { rand bit[3] region; rand bit[16] size; constraint region <= 5; }
  pool data_b dp;
  bind dp *;
  action cpu_write {
    output data_b o;
    constraint o.region == 0 && o.size > 0;
    exec body { comp.probe(o.size); }
  }
  action dma_move {
    input  data_b i;
    output data_b o;
    constraint o.region == i.region + 1 && o.size == i.size;
    exec body { comp.probe(o.size); }
  }
  action checksum {
    input data_b i;
    exec body { comp.probe(i.size); }
  }
  action ok   { activity { do checksum with { i.region == 3; i.size == 64; }; } }
  action none { activity { do checksum with { i.region == 3; i.size == 0; }; } }
}
"""

PIPELINE = """\
component pss_top {
  function void probe(bit[16] x) { }
  buffer val_b { rand bit[16] v; }
  pool val_b vp;
  bind vp *;
  action S { output val_b o; constraint o.v == 0; exec body { comp.probe(0); } }
  %s
  action R { input val_b i; constraint i.v == TARGET; exec body { comp.probe(i.v); } }
  action main { activity { do R; } }
}
""" % "\n  ".join(
    "action T%d { input val_b i; output val_b o; constraint o.v == i.v + %d; "
    "exec body { comp.probe(o.v); } }" % (k, k) for k in range(1, 9))


def _lower(tmp_path_factory, text, name):
    p = tmp_path_factory.mktemp(name) / "m.pss"
    p.write_text(text)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", debug=True)


def _run(model, action, seed=1):
    calls = []
    entry = next(i for i, c in enumerate(model.coros) if c.name == action)
    result, _ = bc_session.run(model, entry, seed, out=lambda line: None,
                               bindings={"pss_top::probe": calls.append})
    return result, calls


@pytest.fixture(scope="module")
def routing(tmp_path_factory):
    return _lower(tmp_path_factory, ROUTING, "routing")


def test_a_reachable_demand_is_routed(routing):
    result, sizes = _run(routing, "ok")
    assert result.verdict == "ok", result.error
    # cpu_write, three moves (region 0 -> 3), the checksum: one size throughout
    assert sizes == [64] * 5


def test_a_demand_out_of_every_producers_reach_is_refused_at_once(routing):
    """No producer makes a size of 0: cpu_write writes more and dma_move
    keeps what it is given. The hulls say so at their fixpoint, before any
    solve, and the message names the leaf, the producers and the demand."""
    t0 = time.time()
    with pytest.raises(ScopeUnsatError) as e:
        _run(routing, "none")
    msg = str(e.value)
    assert "none can, at any depth: the inferred producers reach size 1..65535" in msg
    assert "pss_top::cpu_write 1..65535" in msg and "pss_top::dma_move 1..65535" in msg
    assert msg.endswith("and the input needs 0")
    assert time.time() - t0 < 5, "a refusal from the hulls takes no growth"


@pytest.mark.parametrize("target,steps", [(152, 19), (400, 50), (800, 100)])
def test_a_long_chain_is_the_shortest(tmp_path_factory, target, steps):
    """The shortest chain to *target* is ``steps`` transforms (of 1..8) and
    the source: every seed finds exactly that, 400 included, where growth
    by path gave up on some seeds."""
    m = _lower(tmp_path_factory, PIPELINE.replace("TARGET", str(target)), "pipe%d" % target)
    for seed in (1, 2, 3):
        result, calls = _run(m, "main", seed)
        assert result.verdict == "ok", result.error
        assert len(calls) == steps + 2 and calls[0] == 0 and calls[-1] == target
