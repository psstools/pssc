"""Source contributions: a plug-in reads a source file that is not PSS.

A compile's sources are PSS files, and the parser reads each one as PSS. A
tool that derives PSS from something else -- a UVM bench's SystemVerilog, a
register description -- would otherwise have to write the PSS to disk first,
and every flow would then name the generated file instead of the one the user
wrote. A source contributor lets the user name the original.

An entry point in the ``pssc.sources`` group names a callable::

    claim(path, opts) -> Optional[list[(name, text)]]

``path`` is one source as given to the compile (never resolved), and ``opts``
is the compile's option namespace, ``opts.sources`` included. ``None`` means
"not mine": the next contributor is asked, and a path nobody claims is read as
PSS, as before. A list claims the path: its ``(name, text)`` units are parsed
IN PLACE of the file, at its position among the sources, and ``name`` is what
a diagnostic pointing into a unit reports. An empty list claims the path and
contributes nothing.

Discovery follows `pssc.preludes`: idempotent, never raises, all or nothing
per entry point, and ``PSSC_NO_PLUGINS=1`` skips it. A contributor that fails
to load, or raises or returns something malformed when called, is recorded
(:func:`source_errors`) and skipped for that path; the others are still asked.
Contributors are asked in entry-point NAME order, so which one claims a path
does not depend on how the environment happened to list them.

:func:`pssc.driver.translate` asks, so every caller of it -- ``compile``,
``pssc.Check``, ``pssc.testing`` -- sees the same sources.
"""
from __future__ import annotations

import dataclasses as dc
import os
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .preludes import _checked

__all__ = ["SOURCE_GROUP", "Contributor", "discover", "register",
           "contributors", "expand_sources", "source_errors",
           "source_error_report"]

#: The entry-point group source contributors advertise themselves in.
SOURCE_GROUP = "pssc.sources"

Unit = Tuple[str, str]


@dc.dataclass(frozen=True)
class Contributor:
    """One loaded entry point: its name, its distribution, its callable."""
    name: str
    dist: str
    fn: Callable[[str, Any], Optional[Sequence[Unit]]]


_CONTRIBUTORS: List[Contributor] = []
_LOAD_ERRORS: List[object] = []
_CALL_ERRORS: List[object] = []
_discovered = False


def _entry_points():
    from importlib.metadata import entry_points
    try:                                    # 3.10+
        return list(entry_points(group=SOURCE_GROUP))
    except TypeError:                       # pragma: no cover - 3.9 and older
        return list(entry_points().get(SOURCE_GROUP, []))


def register(name: str, fn: Callable, dist: str = "") -> None:
    """Add a contributor by hand (an embedding tool, or a test).

    Replaces a contributor already registered under ``name``, as
    `pssc.preludes.register` does.
    """
    if not callable(fn):
        raise TypeError(
            f"a source contributor must be callable as "
            f"(path, opts) -> None or list[(name, text)]; got "
            f"{type(fn).__name__}")
    _CONTRIBUTORS[:] = [c for c in _CONTRIBUTORS if c.name != name]
    _CONTRIBUTORS.append(Contributor(name, dist, fn))
    _CONTRIBUTORS.sort(key=lambda c: (c.name, c.dist))


def contributors() -> Tuple[Contributor, ...]:
    """The contributors loaded, in the order they are asked."""
    return tuple(_CONTRIBUTORS)


def discover(force: bool = False) -> None:
    """Load contributors from the ``pssc.sources`` group.

    Idempotent, and never raises. ``force=True`` re-runs it from scratch,
    which is for tests.
    """
    global _discovered
    if _discovered and not force:
        return
    _discovered = True
    _CONTRIBUTORS.clear()
    _LOAD_ERRORS.clear()
    _CALL_ERRORS.clear()

    from .targets import NO_PLUGINS_ENV, PluginError, _dist_of
    if os.environ.get(NO_PLUGINS_ENV):
        return

    try:
        eps = _entry_points()
    except Exception as e:      # pragma: no cover - broken metadata on the path
        _LOAD_ERRORS.append(PluginError("(entry-point scan)", "", e))
        return

    for ep in sorted(eps, key=lambda ep: (ep.name, _dist_of(ep))):
        try:
            register(ep.name, ep.load(), dist=_dist_of(ep))
        except BaseException as e:
            # Broad on purpose, as in target discovery.
            _LOAD_ERRORS.append(PluginError(ep.name, _dist_of(ep), e))


def expand_sources(paths: Sequence[str], opts: Any
                   ) -> Tuple[List[str], Dict[str, List[Unit]]]:
    """``paths`` unchanged, and the units each claimed path is parsed as.

    The second item maps a claimed path to its units; a path not in it is read
    as PSS. A contributor that raises or returns anything but ``None`` or a
    list of ``(name, text)`` pairs is reported by :func:`source_errors` until
    the next call, and the next contributor is asked in its place.
    """
    from .targets import PluginError
    _CALL_ERRORS.clear()
    claimed: Dict[str, List[Unit]] = {}
    for path in paths:
        for c in _CONTRIBUTORS:
            try:
                units = c.fn(path, opts)
                if units is None:
                    continue
                claimed[path] = _checked(c, units)
                break
            except BaseException as e:
                if isinstance(e, (KeyboardInterrupt, SystemExit)):
                    raise
                _CALL_ERRORS.append(PluginError(c.name, c.dist, e))
    return list(paths), claimed


def source_errors() -> Tuple[object, ...]:
    """Contributors that failed to load in the last :func:`discover`, then
    those that failed in the last :func:`expand_sources` call."""
    return tuple(_LOAD_ERRORS) + tuple(_CALL_ERRORS)


def source_error_report() -> List[str]:
    """The failed-contributor block, as lines, or ``[]``.

    The usual symptom of a missing contributor is a parse error in a file that
    is not PSS; the cause should be on screen beside it.
    """
    errs = source_errors()
    if not errs:
        return []
    from .targets import NO_PLUGINS_ENV
    n = len(errs)
    lines = [f"{n} source contributor{'' if n == 1 else 's'} failed "
             f"(a file only they would claim is parsed as PSS):"]
    lines += [f"  {e}" for e in errs]
    lines.append(f"  set {NO_PLUGINS_ENV}=1 to skip plugin discovery entirely")
    return lines
