"""Depth-1 channels for the synchronous model (from `pssc_rt.py`)."""
from __future__ import annotations

__all__ = ["Chan1", "ChannelEmpty", "ChannelFull"]


class ChannelEmpty(Exception):
    """A blocking `get()` on an empty channel, with no scheduler to wait in."""


class ChannelFull(Exception):
    """A blocking `put()` on a full channel, with no scheduler to wait in."""


class Chan1(object):
    """A depth-1 `sync_pkg::channel_c`.

    Depth 1 only, matching `share/c/pssc_chan.h` and `share/cpp/pssc_chan.hpp`:
    a deeper channel is a ring buffer, which is a different type per capacity,
    and the generator refuses one rather than quietly widening it.

    `get`/`put` SUSPEND in PSS, and a model generated with `--py-await sync` has
    no scheduler to suspend to, so they raise instead of blocking -- the same
    position the C and C++ targets take, and for the same reason: a `get()` that
    returned whatever was in the slot would report a completion nobody
    signalled. Use `try_get`/`try_put`, which the generator does lower. The
    async form gets `pssc_rt_async.Chan1`, where blocking has an answer.
    """

    __slots__ = ("value", "full")

    def __init__(self):
        self.value = 0
        self.full = False

    def try_put(self, value) -> bool:
        if self.full:
            return False
        self.value = value
        self.full = True
        return True

    def try_get(self, out):
        """Receive into *out*, a ONE-ELEMENT LIST; return whether anything came.

        The list is how a PSS output argument reaches Python. `try_get(tok)`
        writes through a pointer in C and cannot in Python, where an int is
        immutable and a name rebound inside a call is not rebound outside it --
        so the generator declares exactly those locals as cells (it knows which
        ones; the same analysis widens them to 64 bits in the C backend) and
        this writes into the cell.

        A tuple return would read better and would not work: the call appears
        in `if (!inflight.try_get(tok))`, where its value is a condition and
        there is nowhere to unpack a second result to.
        """
        if not self.full:
            return False
        self.full = False
        out[0] = self.value
        return True

    def put(self, value):
        raise ChannelFull(
            "put() blocks, and a model generated with --py-await sync has no "
            "scheduler to block in. Use try_put(), or generate with "
            "--py-await async.")

    def get(self):
        raise ChannelEmpty(
            "get() blocks, and a model generated with --py-await sync has no "
            "scheduler to block in. Use try_get(), or generate with "
            "--py-await async.")
