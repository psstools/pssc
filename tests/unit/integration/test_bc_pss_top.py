"""A package function reaches the component tree (pssvm-plan step 8e).

Owner ruling, 2026-11-26 (pssvm-in-practice.md 3.0.2): an exported global
function, such as an interrupt handler the host calls, reaches the tree in
one of two ways:

* ``pss_top``, a meta-name for the root component instance, whatever type
  the root is: pssparser leaves a path rooted at an undeclared ``pss_top``
  unlinked, ast2ir writes ``ir.TypeExprRefRoot``, and bc resolves it against
  the root it lowers. Where the caller's instance is not known when
  lowering, the function is CALLed in the root (``INSTR_F_AT``).
* ``executor()`` into a variable of an executor's component type: a call
  through it is made in the executor instance the handle names, one CALL
  per instance of that type (``INSTR_F_AT``). A function the host calls
  on the root's context (``create()``'s handle) runs on the default
  executor, the one the root's ``set_executor`` puts in force.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pssc import cli
from zuspec.be.bc.model import INSTR_F_AT, Op
from zuspec.be.bc.lower.errors import LoweringError

from .test_activity_bc_runs import _lower, trace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]
                       / "src" / "pssc" / "share" / "py"))
import pssvm_dpi_shim as shim  # noqa: E402

ROOT_SRC = """\
import std_pkg::*;
import sync_pkg::*;
package p {
    function bit[8] peek() { return pss_top.cfg.v; }
    function void poke(bit[8] x) { (void)pss_top.cfg.last.try_put(x); }
    function bit[8] poked() {
        bit[8] x = 0;
        (void)pss_top.cfg.last.try_get(x);
        return x;
    }
    function bit[8] ask(bit[8] ch) { return pss_top.cfg.get(ch); }
    export target function ask;
    export target function poke;
    export target function poked;
    export target function peek;
}
component cfg_c {
    bit[8] v;
    channel_c<bit[8]> last;
    function bit[8] get(bit[8] ch) { return v + ch; }
}
component w_c {
    bit[8] tag;
    action A { exec body { message(NONE, "A %d %d", comp.tag, p::peek()); } }
}
component dma_c {
    cfg_c cfg;
    w_c w1, w2;
    exec init_down { cfg.v = 40; w1.tag = 1; w2.tag = 2; }
    action S { exec body { message(NONE, "S %d", p::ask(2)); } }
    action T { activity { do S; do w_c::A; do w_c::A; } }
}
"""


def _engine(tmp_path, src, root, *argv):
    (tmp_path / "m.pss").write_text(src)
    img = tmp_path / "m.zbc"
    assert cli.main(["build", "--api", "-o", str(img), "--root", root,
                     *argv, str(tmp_path / "m.pss")]) == 0
    e = shim.Engine()
    assert e.load(str(img)) == 0, e.error(0)
    e.share_tree(1)             # what one call writes, the next reads
    return e


def _call(e, fn, *args, path=""):
    for a in args:
        e.push_arg(a)
    h = e.call_start(fn, path)
    assert h > 0, e.error(0)
    st = e.run(h)
    err = e.error(h)
    return st, (e.result(h) if st == 0 else err)


def _calls_at(model):
    return [(ins.imm, model.coros[ins.args[0]].fn_qname)
            for c in model.coros for ins in c.code
            if ins.op == Op.CALL and ins.flags & INSTR_F_AT]


def test_pss_top_is_the_root_whatever_its_type(tmp_path):
    e = _engine(tmp_path, ROOT_SRC, "dma_c")
    assert _call(e, "p::ask", 2) == (0, 42)
    assert _call(e, "p::poke", 7) == (0, 0)
    assert _call(e, "p::poked") == (0, 7)
    assert _call(e, "p::peek") == (0, 40)
    # a package function runs in the root, whichever handle starts it
    assert _call(e, "p::ask", 1, path="w2") == (0, 41)


def test_in_an_action_of_one_instance_it_is_inlined_else_called_in_the_root():
    model = _lower(ROOT_SRC, "dma_c::T")
    # dma_c::S is the root's: `peek` inlines there. w_c has two instances,
    # so A's frame is not known when lowering: peek is CALLed in the root.
    assert _calls_at(model) == [(0, "peek")]
    lines = trace(ROOT_SRC, "dma_c::T")
    assert lines[0] == "S 42"
    assert sorted(lines[1:]) in (["A 1 40", "A 2 40"], ["A 1 40", "A 1 40"],
                                 ["A 2 40", "A 2 40"]), lines


def test_a_component_named_pss_top_is_the_root_too(tmp_path):
    src = ROOT_SRC.replace("component dma_c", "component pss_top")
    e = _engine(tmp_path, src, "pss_top")
    assert _call(e, "p::ask", 2) == (0, 42)


def test_a_declaration_named_pss_top_is_not_the_root(tmp_path):
    src = ROOT_SRC.replace(
        "function bit[8] peek() { return pss_top.cfg.v; }",
        "function bit[8] peek() { bit[8] pss_top = 3; return pss_top; }")
    e = _engine(tmp_path, src, "dma_c")
    assert _call(e, "p::peek") == (0, 3)


def test_pss_top_where_the_instance_is_not_known_is_refused():
    src = ROOT_SRC.replace('comp.tag, p::peek()', 'comp.tag, pss_top.cfg.v')
    with pytest.raises(LoweringError, match="pss_top in code whose component "
                       "instance bc does not know") as ex:
        _lower(src, "dma_c::T")
    assert ex.value.loc is not None


def test_a_name_the_root_lacks_is_refused_for_that_root(tmp_path):
    (tmp_path / "m.pss").write_text(ROOT_SRC.replace("pss_top.cfg.v;", "pss_top.nope.v;"))
    assert cli.main(["build", "--api", "-o", str(tmp_path / "m.zbc"),
                     "--root", "dma_c", str(tmp_path / "m.pss")]) != 0


EXEC_SRC = """\
import std_pkg::*;
import executor_pkg::*;
component core_c : executor_c<> {
    bit[8] id;
    function bit[8] who(bit[8] x) { return id * 10 + x; }
}
package p {
    function bit[8] who(bit[8] x) {
        core_c ex = executor();
        return ex.who(x);
    }
    export target function who;
}
component dev0_c {
    core_c core;
    exec init_down { set_executor(core); }
    action W { exec body { message(NONE, "W0 %d", p::who(1)); } }
}
component dev1_c {
    core_c core;
    exec init_down { set_executor(core); }
    action W { exec body { message(NONE, "W1 %d", p::who(2)); } }
}
component pss_top {
    dev0_c d0;
    dev1_c d1;
    exec init_down { d0.core.id = 3; d1.core.id = 4; }
    action T { activity { do dev0_c::W; do dev1_c::W; } }
}
"""


def test_a_call_through_an_executor_handle_runs_in_that_executor():
    model = _lower(EXEC_SRC)
    assert len({imm for imm, _ in _calls_at(model)}) == 2      # one per core
    assert trace(EXEC_SRC) == ["W0 31", "W1 42"]


def test_a_host_call_on_the_roots_context_runs_on_the_default_executor(tmp_path):
    """``create()``'s handle is the root's context: an export function called
    on it runs with the default executor -- the one the root's
    ``set_executor`` puts in force (21.7.2.6) -- as ``executor()``."""
    src = EXEC_SRC.replace("exec init_down { d0.core.id = 3; d1.core.id = 4; }",
                           "exec init_down { d0.core.id = 3; d1.core.id = 4; "
                           "set_executor(d1.core); }")
    e = _engine(tmp_path, src, "pss_top")
    assert e.exec_path(1) == "d1.core"
    assert _call(e, "p::who", 5) == (0, 45)
    # through an image: the default is in the EXEC section
    from zuspec.be.bc.model import ZbcModel
    m = ZbcModel.from_bytes((tmp_path / "m.zbc").read_bytes())
    assert m.default_executor == 1
    # the actions keep their own components' executors
    assert trace(src) == ["W0 31", "W1 42"]


def test_with_none_set_the_default_executor_is_inferred(tmp_path):
    """The root sets no executor: one is inferred (path "", owner ruling
    2026-11-26), and a host call runs on it. It is no ``core_c``, so a call
    through a ``core_c`` handle fails, located."""
    e = _engine(tmp_path, EXEC_SRC, "pss_top")
    assert [e.exec_path(i) for i in range(3)] == ["d0.core", "d1.core", ""]
    st, err = _call(e, "p::who", 5)
    assert st != 0 and "is null, or its executor is not a core_c" in err, err
    assert '"line": 10' in err, err


def test_an_executor_handle_of_a_type_with_no_instance_is_refused():
    src = EXEC_SRC.replace("component pss_top {",
                           "component other_c : executor_c<> {\n"
                           "    function bit[8] who(bit[8] x) { return x; }\n}\n"
                           "component pss_top {").replace(
        "core_c ex = executor();", "other_c ex = executor();")
    with pytest.raises(Exception, match="no executor of type"):
        _lower(src)


def test_the_c_engine_runs_a_call_in_another_instance():
    """A9a: the C engine runs a call through an executor handle (CALL with
    INSTR_F_AT); the sweep (act_sweep GUARD) checks its messages equal the
    Python VM's."""
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing import native
    from zuspec.rt.eng.host import Engine, run_sync

    model = _lower(EXEC_SRC)
    eng = Engine(native.engine_lib(True), model.to_bytes())
    entry = next(n for n, e in model.entries.items() if e.coro == model.entry_coro)
    run_sync(eng.call("", obj_slots=native._action_obj(model, entry)))
