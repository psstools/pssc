"""The code a pssc flow task's output depends on, as one fingerprint, and
the up-to-date hook that checks it.

dv-flow decides whether to call a task before the task runs: it compares
the task's params, the contents of its declared inputs and the *name* of
its implementation. A task's own memento is only consulted if dv-flow calls
the task, which it does only when one of those changed. So a change to the
code doing the generating -- a pssc generator, a runtime file in a
``share/`` directory that a task copies out, the parser, the engine --
was invisible: the old output was restored from ``exec.json`` and compiled
into the next simulation.

The fix has two halves. A task records :func:`code_fingerprint` in its
memento (``memento["code"]``), and names :func:`UpToDate` as its
``uptodate:`` hook, which dv-flow calls after its own check passes. The
hook answers "up to date" only while the fingerprint still matches; a
memento without one re-runs once. Sources and params need no second check:
dv-flow's own covers them.

The fingerprint covers every package whose code shapes a task's output
(:data:`CODE_PACKAGES`), found with ``importlib.util.find_spec`` -- no
package body is imported. Text files are hashed by content, so a checkout
that only changes timestamps rebuilds nothing; a compiled extension (the
parser's ``.so``, 47 MB) by size and mtime, which a rebuild always
changes. About 10 ms, once per dv-flow process.
"""
from __future__ import annotations

import functools
import hashlib
import importlib.util
import os
from typing import Iterable, Optional, Sequence

__all__ = ["CODE_PACKAGES", "code_fingerprint", "files_fingerprint",
           "UpToDate"]

#: The packages whose code shapes what a pssc task writes: the compiler,
#: its parser, the IR and lowering, the bytecode back end, solver and the
#: runtimes whose ``share/`` files tasks copy out.
CODE_PACKAGES: Sequence[str] = (
    "pssc", "pssparser", "zuspec.ir.core", "zuspec.be.bc", "zuspec.solver",
    "zuspec.rt.core", "zuspec.rt.eng", "dv_solve")

#: Build products: hashed by size and mtime, not content (see the module
#: docstring).
_BINARY = (".so", ".dylib", ".dll", ".pyd", ".a")

_SKIP_DIRS = {"__pycache__", ".git", "build"}


def _package_dirs(name: str) -> list:
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return []
    if spec is None:
        return []
    if spec.submodule_search_locations:
        return sorted(spec.submodule_search_locations)
    return [spec.origin] if spec.origin else []


def _walk(path: str) -> Iterable[str]:
    if os.path.isfile(path):
        yield path
        return
    for d, dn, fn in os.walk(path):
        dn[:] = sorted(x for x in dn if x not in _SKIP_DIRS)
        for f in sorted(fn):
            if not f.endswith((".pyc", ".pyo")):
                yield os.path.join(d, f)


def files_fingerprint(paths: Iterable[str], h=None) -> str:
    """The fingerprint of ``paths`` (files, or directories walked), into
    hash ``h`` if given."""
    h = h if h is not None else hashlib.blake2b(digest_size=16)
    for root in paths:
        for f in _walk(root):
            rel = os.path.relpath(f, root) if os.path.isdir(root) else f
            h.update(b"\0" + rel.encode() + b"\0")
            try:
                if f.endswith(_BINARY):
                    st = os.stat(f)
                    h.update(f"{st.st_size}:{st.st_mtime_ns}".encode())
                else:
                    with open(f, "rb") as fp:
                        h.update(fp.read())
            except OSError:
                h.update(b"?")
    return h.hexdigest()


@functools.lru_cache(maxsize=None)
def code_fingerprint(packages: Sequence[str] = CODE_PACKAGES) -> str:
    """One fingerprint over ``packages``' files (each found where Python
    would import it from). A package that is not installed contributes its
    absence. Computed once per process."""
    h = hashlib.blake2b(digest_size=16)
    for name in packages:
        dirs = _package_dirs(name)
        h.update(f"|{name}:{len(dirs)}".encode())
        files_fingerprint(dirs, h)
    return h.hexdigest()


def memento_code(memento) -> Optional[str]:
    return memento.get("code") if isinstance(memento, dict) else None


async def UpToDate(ctxt) -> bool:
    """dv-flow ``uptodate:`` hook for a task that records
    :func:`code_fingerprint` in its memento: up to date only while the
    code that produced the output is unchanged."""
    return memento_code(ctxt.memento) == code_fingerprint()
