"""The SV target picks a resource claim's pool from the shared pool-binding
table (ir-core ``PoolTable``), so an explicit bind wins over the first pool of
the claimed type."""
import warnings

from zuspec.be.sv.ir.sv_emit import SVEmitter

from pssc.targets.sv.pss_to_sv import pss_to_sv
from tests.unit.integration.test_pool_binding import _ctx

SRC = """
resource R {}
component pss_top {
    pool [2] R a;
    pool [5] R b;
    bind b {A.r};
    action A { lock R r; }
    action T { activity { do A; } }
}
"""


def _sv(src):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return SVEmitter().emit_all(pss_to_sv(_ctx(src)))


def test_explicit_bind_picks_pool_and_capacity():
    sv = _sv(SRC)
    # A.r is bound to b (capacity 5), not a (the first R pool).
    assert "[0:4]" in sv and "[0:1]" not in sv
    assert "comp.b" in sv and "comp.a." not in sv


def test_wildcard_bind_keeps_type_match():
    sv = _sv(SRC.replace("bind b {A.r};", "bind a *;").replace("pool [5] R b;", ""))
    assert "[0:1]" in sv
