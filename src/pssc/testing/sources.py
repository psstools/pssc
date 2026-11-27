"""Turning what the user typed into an ordered list of PSS files.

``pssc test examples/wb_dma`` has to mean something, and ``pssc compile``'s
answer -- an explicit list of file paths -- is the wrong one for a test runner:
a suite is a directory that grows files, not a list someone maintains by hand.

A spec is a file, a directory (recursively, ``*.pss``), a glob, or ``@filelist``.
Deliberately NOT here: ivpm/dv-flow integration, incremental caching, per-file
include paths. A directory walk covers every early user, and the smaller this
contract is the longer it stays changeable.

ORDER IS PART OF THE CONTRACT. The resulting list feeds ``driver.translate``,
and pssc has been bitten by file order before (see
``tests/unit/test_file_order_independence.py``). Every expansion here sorts
explicitly rather than inheriting whatever order the filesystem hands back, so
two runs on the same tree translate the same way.
"""
from __future__ import annotations

import glob as _glob
import os
import re
from pathlib import Path
from typing import List, Optional, Sequence

#: Directory of ``pssc``'s built-in PSS packages, relative to the package root.
STD_LIBS = "std_libs"

#: The built-in framework package, injected ahead of the user's sources.
#: One flat file, like the rest of ``std_libs/`` -- which is also what the
#: ``std_libs/*.pss`` package-data glob matches. A ``pssunit_pkg/`` directory
#: would need a second pattern, and would otherwise ship as nothing at all in a
#: wheel while working perfectly in a development checkout.
PSSUNIT_PKG = "pssunit_pkg.pss"

#: pssc's own capture plumbing (``check_rewrite``), added after a library the
#: user chose: a tool-neutral library does not declare ``check_capture``.
CAPTURE_PKG = "pssc_capture_pkg.pss"

#: The packages of the pssunit library: what the check rewrite captures and
#: what the runner must implement (``imports``).
LIBRARY_PACKAGES = ("pssunit_pkg", "pssunit_mock_pkg")

#: The library chosen for this process (``set_library``); None: the bundled one.
_library: Optional[List[Path]] = None


class SourceSpecError(Exception):
    """A source spec named nothing, or named something unreadable.

    A user error, not a test failure: it exits 2 and produces no report.
    """


def _rebase(path: Path, base: Optional[Path]) -> Path:
    if base is None or path.is_absolute():
        return path
    return base / path


def _expand_filelist(path: Path, seen: set) -> List[Path]:
    """One path per line, ``#`` comments stripped, relative to the filelist.

    Relative to the filelist's own directory rather than the cwd, so a filelist
    can be checked in and used from anywhere. Lines are themselves specs, so a
    filelist may name directories and globs.
    """
    real = path.resolve()
    if real in seen:
        raise SourceSpecError(
            f"filelist '{path}' includes itself (directly or through another "
            f"filelist)")
    seen.add(real)

    try:
        text = path.read_text()
    except OSError as e:
        raise SourceSpecError(f"cannot read filelist '{path}': {e}") from None

    out: List[Path] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        entry = line.split("#", 1)[0].strip()
        if not entry:
            continue
        try:
            out.extend(_expand_one(entry, base=path.parent, seen=seen))
        except SourceSpecError as e:
            raise SourceSpecError(f"{path}:{lineno}: {e}") from None
    return out


def _expand_one(spec: str, base: Optional[Path], seen: set) -> List[Path]:
    if spec.startswith("@"):
        return _expand_filelist(_rebase(Path(spec[1:]), base), seen)

    path = _rebase(Path(spec), base)

    if path.is_dir():
        found = sorted(path.rglob("*.pss"))
        if not found:
            raise SourceSpecError(f"no .pss files under directory '{spec}'")
        return found

    if path.is_file():
        return [path]

    # Not an existing path -- the only remaining reading is a glob. A pattern
    # that matches nothing is an error rather than an empty contribution: a
    # mistyped spec that quietly contributes no files ends as a green run over
    # a suite that was never loaded.
    matched = sorted(Path(p) for p in _glob.glob(str(path), recursive=True))
    if matched:
        return matched

    raise SourceSpecError(f"source spec matches nothing: '{spec}'")


def resolve_sources(specs: Sequence[str]) -> List[Path]:
    """Expand ``specs`` to an ordered, de-duplicated list of ``.pss`` files.

    With no specs, the current directory -- ``pssc test`` inside a suite should
    run the suite.

    Duplicates are dropped rather than rejected: overlapping specs
    (``tests/ tests/smoke_a.pss``) are a reasonable thing to type, and handing
    the same file to the parser twice is not.
    """
    if not specs:
        specs = ["."]

    out: List[Path] = []
    seen_files: set = set()
    seen_lists: set = set()
    for spec in specs:
        for path in _expand_one(spec, base=None, seen=seen_lists):
            key = path.resolve()
            if key not in seen_files:
                seen_files.add(key)
                out.append(path)
    return out


def set_library(paths: Optional[Sequence]) -> None:
    """Use ``paths``, in order, as the pssunit library in place of the bundled
    ``pssunit_pkg.pss`` (``--pssunit-lib``, ``[tool.pssunit] library``);
    None goes back to the bundled one. The order is the user's: a cfg file,
    ``pssunit_pkg.pss``, then ``pssunit_mock_pkg.pss``."""
    global _library
    if paths is None:
        _library = None
        return
    out = []
    for p in paths:
        path = Path(p)
        if not path.is_file():
            raise SourceSpecError(f"pssunit library file not found: '{p}'")
        out.append(path)
    if not out:
        raise SourceSpecError("the pssunit library is an empty list")
    _library = out


def library() -> Optional[List[Path]]:
    """The library ``set_library`` chose, or None (the bundled one)."""
    return None if _library is None else list(_library)


def declared_library(cli: Optional[Sequence[str]] = None,
                     pyproject: str = "pyproject.toml") -> Optional[List[Path]]:
    """``--pssunit-lib`` if given, else ``[tool.pssunit] library`` (paths
    relative to the ``pyproject.toml``), else None: the bundled library."""
    if cli:
        return [Path(p) for p in cli]
    if os.path.isfile(pyproject):
        import tomllib
        with open(pyproject, "rb") as f:
            cfg = tomllib.load(f).get("tool", {}).get("pssunit", {})
        lib = cfg.get("library")
        if lib:
            base = Path(pyproject).parent
            return [base / p for p in ([lib] if isinstance(lib, str) else lib)]
    return None


def pssunit_sources(package: str = "pssc") -> List[Path]:
    """The pssunit library's sources: the files ``set_library`` chose, then
    pssc's capture package; else the built-in ``pssunit_pkg`` source shipped
    inside ``package``.

    Through ``importlib.resources`` rather than ``__file__`` arithmetic: the
    latter works right up until someone builds a zipped or relocated
    distribution, and then fails as a missing file with no mention of the
    package that was supposed to provide it.

    A list, though it holds one path today: the framework package growing a
    second file should not change this function's contract.
    """
    try:
        from importlib.resources import files
        root = files(package)
    except ModuleNotFoundError as e:
        raise SourceSpecError(
            f"cannot locate {PSSUNIT_PKG}: package '{package}' is not "
            f"importable ({e})") from None

    name = PSSUNIT_PKG if _library is None else CAPTURE_PKG
    path = Path(str(root / STD_LIBS / name))
    if not path.is_file():
        raise SourceSpecError(
            f"package '{package}' ships no {name}: expected {path}. "
            f"It must be listed in {package}'s package-data as "
            f"'{STD_LIBS}/*.pss'")
    return [path] if _library is None else list(_library) + [path]


def all_sources(specs: Sequence[str], package: str = "pssc") -> List[Path]:
    """The pssunit library, then :func:`resolve_sources`.

    The library goes first so that a user source referring to
    ``pssunit_pkg::test_a`` sees it declared. It is, in order:

    * the files ``set_library`` chose (``--pssunit-lib``), else
    * the sources that declare the library's packages, when one of them
      declares ``pssunit_pkg`` -- the library given as source, recognized
      and moved ahead in the order cfg, ``pssunit_pkg``, ``pssunit_mock_pkg``
      -- else
    * the bundled ``pssunit_pkg.pss``, which the user never names.

    pssc's capture package follows a library that is not the bundled one.
    Exactly one ``pssunit_pkg`` loads: one in the sources that the chosen
    library does not include is an error naming both.
    """
    user = resolve_sources(specs)
    if _library is not None:
        lib = pssunit_sources(package)
        seen = {p.resolve() for p in lib}
        user = [p for p in user if p.resolve() not in seen]
        mine = next((p for p in user if "pssunit_pkg" in declared_packages(p)), None)
        if mine is not None:
            theirs = next((p for p in lib if "pssunit_pkg" in declared_packages(p)),
                          lib[0])
            raise SourceSpecError(
                f"{mine} declares package pssunit_pkg, and so does the pssunit "
                f"library in use ({theirs}): only one may load")
        return lib + user
    found = [p for p in user if declared_packages(p) & _LIBRARY_DECLS]
    if any("pssunit_pkg" in declared_packages(p) for p in found):
        rank = {n: i for i, n in enumerate(_LIBRARY_ORDER)}
        found.sort(key=lambda p: min(rank[n] for n in declared_packages(p)
                                     if n in rank))
        rest = [p for p in user if p not in found]
        return found + [_bundled(package, CAPTURE_PKG)] + rest
    return pssunit_sources(package) + user


#: The library's packages, in the order they load; the cfg package
#: (``pssunit_cfg_pkg::MOCK``) is the user's choice and comes first.
_LIBRARY_ORDER = ("pssunit_cfg_pkg",) + LIBRARY_PACKAGES
_LIBRARY_DECLS = frozenset(_LIBRARY_ORDER)

_PKG_DECL = re.compile(r"\bpackage\s+([A-Za-z_]\w*)")
_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_DECLS: dict = {}


def declared_packages(path) -> frozenset:
    """The names of the packages ``path`` declares at its top level or
    nested (comments ignored); cached by path and modification time."""
    path = Path(path)
    try:
        key = (str(path.resolve()), path.stat().st_mtime_ns)
    except OSError:
        return frozenset()
    if key not in _DECLS:
        try:
            text = _COMMENT.sub("", path.read_text())
        except (OSError, UnicodeDecodeError):
            text = ""
        _DECLS[key] = frozenset(_PKG_DECL.findall(text))
    return _DECLS[key]


def is_library_file(path) -> bool:
    """Whether ``path`` is part of the pssunit library, whichever one is in
    use: a file pssc ships in ``std_libs/``, or one that declares a library
    package. The gate and coverage exempt these."""
    p = os.path.realpath(str(path))
    if os.sep + STD_LIBS + os.sep in p:
        return True
    return bool(declared_packages(p) & _LIBRARY_DECLS)


def _bundled(package: str, name: str) -> Path:
    from importlib.resources import files
    path = Path(str(files(package) / STD_LIBS / name))
    if not path.is_file():
        raise SourceSpecError(f"package '{package}' ships no {name}: expected {path}")
    return path
