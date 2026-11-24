"""``--platform replay:<trace>``: run a test against a recorded run.

The trace is what ``pssc test --trace`` wrote (NDJSON, one file per test),
or the same records in the binary form (``.pstrace``: what the C engine and
a simulation write; its events have no source line):
each bus access (``access``: rw, width, addr, data) and each user import
call (``import``: name, ret) in the order the run made them. Replay answers
the run's reads and imports from it, in order, and checks that each access
and import is the one recorded. The first that is not stops the test
(``ReplayDivergence``): the model, the test or the seed no longer does what
the recorded run did. A run that ends before the recording does diverges
too (``ReplayPlatform.left``).

Interrupts the recorded run raised (``notify`` events) are raised again
(``Ctx.raise_irq``) while the replay serves the access or import recorded
after them -- the one whose double raised them -- so the handler runs at
the same point. One recorded after the last access or import is not.

The replay itself lives in be-bc (``zuspec.be.bc.trace.replay`` and
``.steps``, F1.12); pssc says which imports are the test's own (not
``pssunit_pkg``'s): ``_user_import``.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from zuspec.be.bc.trace import replay as _replay
from zuspec.be.bc.trace import steps as _steps
from zuspec.be.bc.trace.replay import ReplayDivergence  # noqa: F401
from zuspec.be.bc.trace.steps import (  # noqa: F401 -- re-exported
    _records, _show, recorded_seed, same_step, trace_for)

from . import imports as _imports


def _user_import(name: str) -> bool:
    base = name.rpartition("::")[2]
    return "%s::%s" % (_imports.PACKAGE, base) not in _imports.IMPORTS


def load_trace(path: str) -> tuple:
    """``(header, steps)`` of the trace at ``path``, pssunit_pkg's own
    imports left out (be-bc ``steps.load_trace``)."""
    return _steps.load_trace(path, _user_import)


def steps(events) -> List[Dict[str, Any]]:
    """The replay steps of trace *events*, pssunit_pkg's own imports left
    out (be-bc ``steps.steps``)."""
    return _steps.steps(events, _user_import)


class ReplayPlatform(_replay.ReplayPlatform):
    """be-bc's ``ReplayPlatform``, pssunit_pkg's own imports not replayed."""

    def __init__(self, path: str, test: Optional[str] = None,
                 user_imports=()):
        super().__init__(path, test, user_imports, user_import=_user_import)
