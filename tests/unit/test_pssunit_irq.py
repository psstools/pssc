"""P2.6a: interrupt delivery. ``ctx.raise_irq`` runs the root's interrupt
handler (``notify_irq`` unless the run names another), an exported function,
as a call of its own alongside the running one (be-bc host-abi.md
"Concurrent calls"), so a test blocked on what the handler posts wakes up;
the ``notify`` event says whether it was delivered.
"""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

import pssc.testing.vm as pv
from zuspec.be.bc.trace.events import EV_NOTIFY

IRQ = """\
import sync_pkg::*;
import pssunit_pkg::*;

import function void kick();

component i_f : fixture_c {
    rt_c rt;
    channel_c<bit, 1> wake;
    bit[32] seen;
    function void notify_irq() {
        seen = seen + 1;
        wake.try_put(1);
    }
    function void other_isr() {
        seen = seen + 10;
        wake.try_put(1);
    }
    @pssunit_pkg::test
    function void t_wait() {
        kick();
        wake.get();
        rt.check_eq_int(seen, 1, "handler ran once");
    }
    @pssunit_pkg::test
    function void t_no_wait() {
        kick();
    }
}
"""


def _kick(r: pv.Registry) -> pv.Registry:
    @r.implements("kick")
    def kick(ctx):
        ctx.raise_irq(2)
    return r


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    f = tmp_path_factory.mktemp("irq") / "irq.pss"
    f.write_text(IRQ)
    return f


def _notify(sink):
    return [e.detail for e in sink.events if e.kind == "notify"]


def test_the_handler_wakes_a_blocked_test(src):
    from zuspec.be.bc.trace import MemorySink

    sink = MemorySink()
    s = pv.load([src], root="i_f", use=[_kick(pv.Registry())], events=sink,
                watch=EV_NOTIFY)
    assert s.irq_entry is not None
    assert s.run_test("i_f::t_wait") == (1, 0, 0)
    assert s.irqs == [2]
    assert _notify(sink) == [{"irq": 2, "delivered": True}]


def test_the_handler_runs_before_the_run_ends(src):
    # nothing waits for it; it still runs (the drain runs every thread)
    s = pv.load([src], root="i_f", use=[_kick(pv.Registry())])
    assert s.run_test("i_f::t_no_wait") == (0, 0, 0)
    assert s.comp_obj.get_field_name("seen") == 1


def test_the_run_names_the_handler(src):
    s = pv.load([src], root="i_f", use=[_kick(pv.Registry())],
                irq_handler="i_f::other_isr")
    assert s.run_test("i_f::t_wait") == (0, 1, 0)      # seen == 10


def test_no_handler_is_not_delivered(src):
    from zuspec.be.bc.trace import MemorySink

    sink = MemorySink()
    s = pv.load([src], root="i_f", use=[_kick(pv.Registry())], events=sink,
                watch=EV_NOTIFY, irq_handler=None)
    assert s.irq_entry is None
    # undelivered: the unconsumed-irq sanitizer fails the test (P2.6b)
    assert s.run_test("i_f::t_no_wait") == (0, 1, 0)
    assert _notify(sink) == [{"irq": 2, "delivered": False}]
    # a name the image has no function entry for is no handler either
    s = pv.load([src], root="i_f", irq_handler="no_such_isr")
    assert s.irq_entry is None


class _Board(pv.Platform):
    """A plain platform double (no RegisterFake, no @pv.implements): the
    session hands it ``ctx`` before its ``attach`` hook (bug 4)."""

    def attach(self, model):
        self.attached_ctx = self.ctx

    def kick(self):
        self.ctx.raise_irq(2)


def test_a_plain_platform_raises_an_interrupt(src):
    board = _Board()
    s = pv.load([src], root="i_f", platform=board)
    assert board.ctx is s.ctx and board.attached_ctx is s.ctx
    assert s.run_test("i_f::t_wait") == (1, 0, 0)
    assert s.irqs == [2]


@pytest.mark.parametrize("engine", [None, "c"])
def test_raise_irq_returns_the_handler_call(src, engine):
    # bug 6: a level-triggered double hooks the call it started (G6: on C too)
    done = []

    class Level(_Board):
        def kick(self):
            call = self.ctx.raise_irq(2)
            assert call is not None
            call.on_done(lambda c, req: done.append(c))
            self.call = call

    board = Level()
    s = pv.load([src], root="i_f", platform=board, engine=engine)
    assert s.run_test("i_f::t_wait") == (1, 0, 0)
    assert done == [board.call]
    # not delivered: nothing to return
    s = pv.load([src], root="i_f", irq_handler=None)
    assert s.ctx.raise_irq(1) is None


# platform-doubles.rst's example, verbatim
class Dma(pv.Platform):
    def __init__(self):
        super().__init__()
        self.busy = False

    def kick(self):                     # a user import
        call = self.ctx.raise_irq(0)
        if call is not None:
            self.busy = True
            call.on_done(lambda call, req: setattr(self, "busy", False))


@pytest.mark.parametrize("engine", [None, "c"])
def test_the_documented_double_sees_its_handler_end(src, engine):
    dma = Dma()
    s = pv.load([src], root="i_f", platform=dma, engine=engine)
    assert s.run_test("i_f::t_wait") == (1, 0, 0)
    assert s.irqs == [0] and dma.busy is False


IRQ_N = """\
import sync_pkg::*;
import pssunit_pkg::*;

import function void kick();

component n_f : fixture_c {
    rt_c rt;
    channel_c<bit, 1> wake;
    bit[32] line;
    function void notify_irq(int irq) {
        line = irq;
        wake.try_put(1);
    }
    @pssunit_pkg::test
    function void t_line() {
        kick();
        wake.get();
        rt.check_eq_int(line, 2, "handler got line 2");
    }
}
"""


@pytest.mark.parametrize("engine", [None, "c"])
def test_the_handler_gets_the_line(tmp_path, engine):
    # bug 28: a handler with a parameter is told which line fired
    f = tmp_path / "irq_n.pss"
    f.write_text(IRQ_N)
    s = pv.load([f], root="n_f", use=[_kick(pv.Registry())], engine=engine)
    assert s.irq_entry is not None
    assert s.run_test("n_f::t_line") == (1, 0, 0)
    assert s.irqs == [2]
