"""`pssc.qnames`: export patterns (build time) and name lookup (run time),
docs/design/pssvm-in-practice.md §3.0.7."""

from __future__ import annotations

import pytest

from pssc import qnames

NAMES = [
    "dma_c::xfer_a", "dma_c::par_xfer_a", "dma_c::xfer_b",
    "uart_c::xfer_a", "uart_c::rx_a",
    "dma_pkg::dma2_c::xfer_a", "dma_pkg::sub_pkg::s_c::poke_a",
]


@pytest.mark.parametrize("pattern, want", [
    ("dma_c::*", ["dma_c::par_xfer_a", "dma_c::xfer_a", "dma_c::xfer_b"]),
    ("*::xfer_*", ["dma_c::xfer_a", "dma_c::xfer_b",
                   "dma_pkg::dma2_c::xfer_a", "uart_c::xfer_a"]),
    ("*", sorted(NAMES)),
    ("**", sorted(NAMES)),
    ("dma_pkg::**", ["dma_pkg::dma2_c::xfer_a",
                     "dma_pkg::sub_pkg::s_c::poke_a"]),
    # * stays within one segment; ** crosses them
    ("dma_pkg::*::poke_a", []),
    ("dma_pkg::**::poke_a", ["dma_pkg::sub_pkg::s_c::poke_a"]),
    ("**::poke_a", ["dma_pkg::sub_pkg::s_c::poke_a"]),
    ("xfer_*", ["dma_c::xfer_a", "dma_c::xfer_b",
                "dma_pkg::dma2_c::xfer_a", "uart_c::xfer_a"]),
    ("*xfer*", ["dma_c::par_xfer_a", "dma_c::xfer_a", "dma_c::xfer_b",
                "dma_pkg::dma2_c::xfer_a", "uart_c::xfer_a"]),
    # anchored at a :: boundary: `ma_c::*` is not a suffix of `dma_c::...`
    ("ma_c::*", []),
    # case-sensitive; no other character is special
    ("DMA_C::*", []),
    ("dma_c::xfer_?", []),
    ("dma_c::xfer_[ab]", []),
])
def test_glob(pattern, want):
    assert qnames.glob(pattern, NAMES) == want


def test_is_pattern():
    assert qnames.is_pattern("dma_c::*") and qnames.is_pattern("**")
    assert not qnames.is_pattern("dma_c::xfer_a")


def test_expand_keeps_order_and_names_once():
    got = qnames.expand(["uart_c::*", "dma_c::xfer_a", "*::xfer_a"], NAMES)
    assert got == [("uart_c::rx_a", "uart_c::*"),
                   ("uart_c::xfer_a", "uart_c::*"),
                   ("dma_c::xfer_a", "dma_c::xfer_a"),
                   ("dma_pkg::dma2_c::xfer_a", "*::xfer_a")]


def test_expand_refuses_a_pattern_that_matches_nothing():
    with pytest.raises(qnames.PatternError, match="'nope_c::\\*' matches no"):
        qnames.expand(["dma_c::*", "nope_c::*"], NAMES)


def test_lookup_exact_and_unique_suffix():
    assert qnames.lookup("dma_c::xfer_a", NAMES) == "dma_c::xfer_a"
    assert qnames.lookup("par_xfer_a", NAMES) == "dma_c::par_xfer_a"
    assert qnames.lookup("dma2_c::xfer_a", NAMES) == "dma_pkg::dma2_c::xfer_a"
    assert qnames.lookup("s_c::poke_a", NAMES) == \
        "dma_pkg::sub_pkg::s_c::poke_a"
    # an exact name wins over the names it is a suffix of
    assert qnames.lookup("a", ["a", "b::a"]) == "a"


def test_lookup_ambiguity_lists_every_candidate():
    with pytest.raises(qnames.NameLookupError) as ei:
        qnames.lookup("xfer_a", NAMES)
    e = ei.value
    assert e.kind == "ambiguous"
    assert e.candidates == ["dma_c::xfer_a", "dma_pkg::dma2_c::xfer_a",
                            "uart_c::xfer_a"]
    assert str(e) == ("xfer_a is ambiguous: dma_c::xfer_a, "
                      "dma_pkg::dma2_c::xfer_a, uart_c::xfer_a")


@pytest.mark.parametrize("name", ["xfer", "XFER_A", "*xfer*", "c::xfer_a",
                                  "ma_c::xfer_a", "Dma_c::xfer_a"])
def test_lookup_refuses_anything_else(name):
    with pytest.raises(qnames.NameLookupError) as ei:
        qnames.lookup(name, NAMES)
    assert ei.value.kind == "not_found"


def test_not_found_lists_the_closest_names():
    with pytest.raises(qnames.NameLookupError) as ei:
        qnames.lookup("dma_c::xfer_c", NAMES, what="action",
                      scope="root dma_c")
    e = ei.value
    assert e.candidates[:2] == ["dma_c::xfer_a", "dma_c::xfer_b"]
    assert str(e).startswith("action dma_c::xfer_c not found under root "
                             "dma_c; closest: dma_c::xfer_a, dma_c::xfer_b")
    with pytest.raises(qnames.NameLookupError) as ei:
        qnames.lookup("zzz", NAMES)
    assert ei.value.candidates == [] and str(ei.value) == "name zzz not found"


def test_lookup_does_not_depend_on_order():
    for names in (NAMES, list(reversed(NAMES))):
        with pytest.raises(qnames.NameLookupError) as ei:
            qnames.lookup("xfer_a", names)
        assert ei.value.candidates == sorted(ei.value.candidates)
