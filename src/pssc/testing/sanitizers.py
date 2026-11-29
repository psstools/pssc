"""Sanitizers, first set (design §6.8; plan P1.12).

Each is a consumer of the VM's ``access`` events (``detail`` = ``{"rw",
"width", "addr", "data"}`` + ``reg_id`` for a register's access), so it runs
on whatever produced the stream: a register fake or, later, RTL.

* ``poll-budget`` -- a read of one address returned the same value more than
  ``poll_budget`` times with no progress between (no write, no read of that
  address returning something else). A spin on a fake that never completes
  stops the test, located at the polling read, instead of hanging.
* ``unmapped`` -- an access no register and no declared region covers.
  Registers are placed from the register accesses seen (a component's base is
  learned the first time one of its registers is accessed). With ``regions``
  (``[(base, size)]``) declared, any other address is unmapped; without, only
  an address inside a placed register block that no register covers is (the
  rest is taken to be plain memory).
* ``access-rule`` -- a write to a READONLY register, or a read of a WRITEONLY
  one. A register with fields is read-only when all its fields are RO
  (write-only: all WO), whatever its access says.
* ``inflight`` (P2.5a) -- a consumer of ``chan`` events, checked at the end of
  a test (``end``): a latch still holds a token, i.e. an operation started
  and never completed. A latch is a channel the model only ever uses with
  ``try_put``/``try_get`` (``latches``; a wake channel, which someone
  ``get``s, is not one). Channels are told apart by name, as the code wrote
  it, so the ``inflight`` of every instance is one count; the finding is
  located at the ``try_put`` whose token was never taken. A test that stopped
  early (a failed require, a sanitizer that stops) is not checked.
* ``rc-read`` (P2.5b) -- a read of a register with a read-to-clear (``RC``)
  field whose value the code drops: ``regs.st.read_val();`` as a statement
  clears the field and loses what it held. Debug lowering marks such reads
  (the ``access`` event says ``discarded``). A test that means the clear
  says so with ``@pssunit_pkg::allow {.what = "rc-read"}``.
* ``unbound`` (P2.5c) -- an access to a register of a group no ``set_handle``
  has placed. The engine says whether the group's handle has been written
  (the ``access`` event's ``placed``), so a group placed at address 0 is
  placed. An engine that does not say (the C engine) is judged by the
  address, the register's bare offset, and a group really placed at 0 looks
  unplaced; its tests say ``@pssunit_pkg::allow {.what = "unbound"}``.
* ``unconsumed-irq`` (P2.6b) -- an interrupt raised (``ctx.raise_irq``) that
  nothing delivers: the run has no interrupt handler (``irq_handler``) and
  the platform no ``raise_irq`` of its own, so nothing ever sees it. Located at the access or import whose double
  raised it (the next ``access``/``import`` event: the one in progress);
  one finding per interrupt number per test.

``@pssunit_pkg::allow {.what = "<name>"}`` on a test function switches one off
for that test (``allows``). A finding is a FAIL located at the access.

The sanitizers live in be-bc (``zuspec.be.bc.trace.sanitizers``, F1.12);
pssc keeps ``allows`` (it reads the model's annotations).
"""

from __future__ import annotations

from typing import Dict, Set

from zuspec.be.bc.trace.sanitizers import (  # noqa: F401 -- re-exported
    DEFAULT_POLL_BUDGET, NAMES, Finding, SanitizerFailed, Sanitizers, _size,
    latches)


def allows(ctx) -> Dict[str, Set[str]]:
    """``<comp type>::<function>`` -> the sanitizers its
    ``@pssunit_pkg::allow`` annotations switch off, for each component type
    of ``ctx`` and each function it declares or inherits."""
    from pssc import annotations
    from .catalog import base_chain

    out: Dict[str, Set[str]] = {}
    tm = ctx.type_map
    for cname, dt in tm.items():
        if type(dt).__name__ != "DataTypeComponent":
            continue
        for decl in [cname] + list(base_chain(ctx, dt)):
            for fn in getattr(tm.get(decl), "functions", None) or []:
                what = {str(a.get("what", "")) for a in
                        annotations.all_of(fn, "pssunit_pkg::allow")}
                if what:
                    out.setdefault(f"{cname}::{fn.name}", set()).update(what)
    unknown = sorted({w for ws in out.values() for w in ws} - set(NAMES))
    if unknown:
        raise ValueError("@pssunit_pkg::allow names no sanitizer: "
                         + ", ".join(unknown))
    return out
