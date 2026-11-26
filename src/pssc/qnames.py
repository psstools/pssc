"""Qualified names of actions and components: export patterns and lookup.

One rule set for every place a user names an action or a root component
(``docs/design/pssvm-in-practice.md`` §3.0.7): the ``--export-action``
patterns given at build time, and the by-name lookup a host does at run time
(plusargs, ``pssvm_if``, the CLI). Names are the qualified names the linker
resolved (``dma_c::xfer_a``, ``dma_pkg::dma_c::xfer_a``). Pure Python, with
no dependency on the IR, so any layer may use it.

**Patterns (build time only).** ``*`` matches within one ``::`` segment and
``**`` across segments; no other character is special. A pattern is matched
against the whole name or a ``::``-aligned suffix of it, the same anchoring
as a run-time suffix lookup: ``*`` is every action, ``xfer_*`` every action
named ``xfer_...``, ``dma_c::*`` every action of ``dma_c`` (in any package),
``dma_pkg::**`` everything under ``dma_pkg``.

**Lookup (run time; no patterns).** The exact name, else the one name that
ends with ``::<given>``. More than one is an error that lists every
candidate; none is an error that lists the closest names. Case-sensitive,
because PSS is.
"""
from __future__ import annotations

import difflib
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

SEP = "::"


def is_pattern(text: str) -> bool:
    """Whether ``text`` is an export pattern rather than a name."""
    return "*" in text


def _segment_regex(seg: str) -> str:
    out = []
    i = 0
    while i < len(seg):
        if seg.startswith("**", i):
            out.append(".*")
            i += 2
        elif seg[i] == "*":
            out.append("[^:]*")
            i += 1
        else:
            out.append(re.escape(seg[i]))
            i += 1
    return "".join(out)


def pattern_regex(pattern: str) -> "re.Pattern[str]":
    """The compiled regex for ``pattern``: the whole name or any
    ``::``-aligned suffix of it matches. A segment that is exactly ``**``
    stands for zero or more whole segments."""
    parts: List[str] = []
    segs = pattern.split(SEP)
    for k, seg in enumerate(segs):
        last = k == len(segs) - 1
        if seg == "**":
            # zero or more segments, with their separators
            parts.append(".*" if last else r"(?:.*::)?")
        else:
            parts.append(_segment_regex(seg) + ("" if last else SEP))
    return re.compile(r"(?:^|.*::)" + "".join(parts) + r"\Z", re.DOTALL)


def glob(pattern: str, names: Iterable[str]) -> List[str]:
    """The names ``pattern`` matches, sorted. A plain name (no ``*``) is a
    pattern too: it matches itself and every name it is a suffix of."""
    rx = pattern_regex(pattern)
    return sorted({n for n in names if rx.match(n)})


class NameLookupError(LookupError):
    """A name that resolves to no name, or to several.

    ``kind`` is ``"not_found"`` or ``"ambiguous"``; ``candidates`` are the
    closest names (not found) or every match (ambiguous)."""

    def __init__(self, name: str, kind: str, candidates: Sequence[str],
                 what: str = "name", scope: Optional[str] = None):
        self.name = name
        self.kind = kind
        self.candidates = list(candidates)
        self.what = what
        self.scope = scope
        super().__init__(self._message())

    def _message(self) -> str:
        where = f" under {self.scope}" if self.scope else ""
        if self.kind == "ambiguous":
            return (f"{self.name} is ambiguous{where}: "
                    + ", ".join(self.candidates))
        msg = f"{self.what} {self.name} not found{where}"
        if self.candidates:
            msg += "; closest: " + ", ".join(self.candidates)
        return msg


def suffix_matches(name: str, names: Iterable[str]) -> List[str]:
    """Every name that is ``name`` or ends with ``::name``, sorted."""
    tail = SEP + name
    return sorted({n for n in names if n == name or n.endswith(tail)})


def closest(name: str, names: Iterable[str], n: int = 5) -> List[str]:
    """Up to ``n`` names close to ``name``, best first. A name is compared
    whole and by its last segment, so ``xfer_b`` finds ``dma_c::xfer_a``."""
    names = sorted(set(names))
    score: Dict[str, float] = {}
    for cand in names:
        r = max(difflib.SequenceMatcher(None, name, cand).ratio(),
                difflib.SequenceMatcher(
                    None, name.rsplit(SEP, 1)[-1],
                    cand.rsplit(SEP, 1)[-1]).ratio())
        if r >= 0.6:
            score[cand] = r
    return sorted(score, key=lambda c: (-score[c], c))[:n]


def lookup(name: str, names: Iterable[str], *, what: str = "name",
           scope: Optional[str] = None) -> str:
    """The one name of ``names`` that ``name`` denotes: an exact match, else
    the unique name ending with ``::name``. Raises :class:`NameLookupError`
    when there is none (with the closest names) or several (with all of
    them). Patterns are not allowed here; ``*`` is an ordinary character,
    so ``*xfer*`` is simply not found."""
    names = list(names)
    if name in names:
        return name
    hits = [n for n in suffix_matches(name, names) if n != name]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise NameLookupError(name, "ambiguous", hits, what, scope)
    raise NameLookupError(name, "not_found", closest(name, names), what,
                          scope)


class PatternError(ValueError):
    """An export pattern that matches no name."""


def expand(specs: Sequence[str], names: Iterable[str]
           ) -> List[Tuple[str, str]]:
    """``(name, spec)`` for every name each pattern of ``specs`` matches, in
    spec order then name order, each name once (its first spec). A spec that
    is not a pattern is passed through as ``(spec, spec)``, for the caller's
    own resolution. Raises :class:`PatternError` for a pattern that matches
    nothing."""
    names = list(names)
    out: List[Tuple[str, str]] = []
    seen = set()
    for spec in specs or ():
        if not is_pattern(spec):
            hits = [spec]
        else:
            hits = glob(spec, names)
            if not hits:
                raise PatternError(
                    f"--export-action '{spec}' matches no action"
                    + (f"; actions: {', '.join(sorted(names))}"
                       if names else ""))
        for h in hits:
            if h not in seen:
                seen.add(h)
                out.append((h, spec))
    return out
