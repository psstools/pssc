"""The link check on the C engine names what the Python engine's does
(c-engine-catchup-plan A6a, be-bc host-abi.md "Linking"): given the
host's links, each API a coroutine reachable from an entry or construction
calls with no handler for every executor, with its imports; an import no
entry reaches is not named."""
import json
from types import SimpleNamespace

import pytest

from .test_c_engine_catalog import _build, _engines, wb  # noqa: F401

pytest.importorskip("zuspec.rt.eng.host")

MODEL = """\
package p_pkg {
    import function bit[32] rd(bit[32] a);
    import function void note(bit[32] a);
    import function void unused(bit[32] a);
}
package q_pkg {
    import function bit[32] cfg(bit[32] a);
}
component pss_top {
    action xfer {
        rand bit[8] v;
        exec body { v = p_pkg::rd(1); p_pkg::note(v); }
    }
    action other {
        exec body { q_pkg::cfg(2); }
    }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    d = tmp_path_factory.mktemp("links")
    (d / "m.pss").write_text(MODEL)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer",
                      "--export-action", "pss_top::other"], d / "m.zbc")


def _py(py, linked):
    n = py.missing_links(linked)
    if n <= 0:
        return n
    return json.loads(py.error(0))["message"]


def _c(c, linked):
    m = c.missing_links(linked)
    return "no handler linked for " + "; ".join(m) if m else 0


def _lists(py):
    p, q = py.api_id("p_pkg"), py.api_id("q_pkg")
    assert p >= 16 and q >= 16
    return ["", "-1:-1", f"{p}:-1", f"{p}:-1;{q}:-2", f"{p}:-2;{q}:-1",
            f"{q}:-1;0:-1", "-1:-2", f"{p}:-2;{p}:0;{q}:-1",
            f"{p}:-1;{q}:-1"]


def test_missing_links_match_pyvm(model):
    py, c = _engines(model)
    got = [(_py(py, s), _c(c, s)) for s in _lists(py)]
    for want, have in got:
        assert have == want
    msgs = [w for w, _ in got]
    assert msgs[0] == "no handler linked for p_pkg: note, rd; q_pkg: cfg"
    assert msgs[1] == 0 and msgs[-1] == 0
    assert "unused" not in msgs[0]
    # the default executor: no-executor alone does not cover an API; it
    # and each executor do
    assert msgs[3] == "no handler linked for q_pkg: cfg" and msgs[-2] == 0


def test_missing_links_mem_matches_pyvm(request):
    """The WB DMA image's accesses name ``mem`` and its widths."""
    py, c = _engines(request.getfixturevalue("wb"))
    for s in ("", "-1:-1", "0:-1", "0:-2"):
        assert _c(c, s) == _py(py, s)
    assert "mem: " in _py(py, "")


def test_bad_link_list_is_refused(model):
    from zuspec.rt.eng.host import NativeError
    _, c = _engines(model)
    with pytest.raises(NativeError):
        c.missing_links("x:1")


# -- linked handlers (A6a2) ------------------------------------------------ #

SYNC = """\
package p_pkg {
    import function bit[32] cfg(bit[32] a);
    import target function bit[32] rd(bit[32] a);
    import target function void wr(bit[32] a);
}
component pss_top {
    bit[32] x;
    exec init_down { x = p_pkg::cfg(3); }
    action xfer {
        rand bit[8] v;
        bit[32] a;
        bit[32] b;
        exec body { a = p_pkg::cfg(v); b = p_pkg::rd(comp.x); p_pkg::wr(b); }
    }
}
"""


@pytest.fixture(scope="module")
def sync(tmp_path_factory):
    d = tmp_path_factory.mktemp("sync")
    (d / "m.pss").write_text(SYNC)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer"], d / "m.zbc")


def _handler(seen, defer=None):
    """Answers arg * 10; ``defer`` (the engine's DEFER) for cfg(7), at the
    exec, not at construction (cfg(3))."""
    def h(q):
        seen.append((q.name, list(q.args)))
        return defer if defer is not None and q.args[0] == 7 else q.args[0] * 10
    return h


def _py_xfer(py, h):
    py._table().link("p_pkg", h)
    a = py.new_obj("pss_top::xfer", py.new_obj("pss_top", 0))
    assert py.pin(a, "v", "7") == 0
    k = py.call_obj(a, "")
    while (st := py.run(k)) == 1:
        while (rid := py.take(k)) >= 0:
            q = SimpleNamespace(name=py.req_str(k, rid, "name"), args=[
                py.req_arg(k, rid, i) for i in range(py.req_nargs(k, rid))])
            py.complete(k, rid, h(q))
    if st != 0:
        return json.loads(py.error(k))["message"]
    return py.field(a, "a"), py.field(a, "b")


def _c_xfer(c, h):
    from zuspec.rt.eng.host import DONE, REQS, NativeError
    c.link("p_pkg", h)
    try:
        a = c.new_obj("pss_top::xfer", c.new_obj("pss_top"))
    except NativeError as e:
        return str(e)
    c.pin(a, "v", "7")
    k = c.call_obj(a, "")
    reqs = []
    while (r := k.run()).status == REQS:
        while (q := k.take()) is not None:
            reqs.append(q.name)
            k.complete(q.req_id, h(q))
    if r.status != DONE:
        return (r.error or {}).get("message", "?"), reqs
    return (c.obj_field(a, "a"), c.obj_field(a, "b")), reqs


def test_linked_non_blocking_import_is_called_at_once_as_pyvm(sync):
    """Non-blocking imports (``cfg``, also at construction; ``rd``, a target
    function with a result) are answered by the handler with no request; a
    blocking one (``wr``) is still one."""
    py, c = _engines(sync)
    ps, cs = [], []
    want = _py_xfer(py, _handler(ps))
    have, reqs = _c_xfer(c, _handler(cs))
    assert want == (70, 300)                   # x = cfg(3) = 30 at construction
    assert have == want and cs == ps
    assert reqs == ["wr"]                      # cfg, rd never posted
    assert ps == [("cfg", [3]), ("cfg", [7]), ("rd", [30]), ("wr", [300])]


def test_a_deferred_non_blocking_import_fails_as_pyvm(sync):
    from zuspec.be.bc.interp.host import DEFER as PY_DEFER
    from zuspec.rt.eng.host import DEFER as C_DEFER
    py, c = _engines(sync)
    want = _py_xfer(py, _handler([], PY_DEFER))
    have = _c_xfer(c, _handler([], C_DEFER))
    assert "deferred a non-blocking call" in want
    assert want in have
