"""PSS string methods (LRM 7.6.3) for the generated Python module.

`str.find` and `str.rfind` are nearly PSS's `find` and `find_last`; the
difference is the empty sub-string, which PSS finds at 0 and at the string's
size respectively, whatever the start. As with `ints.py`, each helper a
legacy single-module body calls is copied into that module, so a helper uses nothing but
builtins.
"""


def _pss_find(s, sub, first=0):
    """`s.find(sub, first)`: where `sub` first starts at or after `first`,
    or -1; an empty `sub` is at 0."""
    if sub == "":
        return 0
    return s.find(sub, first)


def _pss_find_last(s, sub, first=-1):
    """`s.find_last(sub, first)`: where `sub` last starts at or before
    `first` (the end of `s` if -1), or -1; an empty `sub` is at the size."""
    if sub == "":
        return len(s)
    if first < 0:
        return s.rfind(sub)
    return s.rfind(sub, 0, first + len(sub))


#: Public spellings.
pss_find = _pss_find
pss_find_last = _pss_find_last

__all__ = ["pss_find", "pss_find_last"]
