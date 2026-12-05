"""PSS string formatting (LRM 21.1.1) for the generated Python module.

ONE source, used twice; the source is `pssc/share/py/_rt/fmt.py`, the runtime
package's formatter. The generators import `check_args` to check a
`message()` format when it is lowered -- a bad `%`, a count mismatch or a
specifier the argument's type cannot take is a build error, not a run-time one.
And the text between the two `# ---- inline` markers in `fmt.py` is copied into every
generated module that formats a message, because that module imports nothing
outside the standard library (see `backend.py`). Everything inside the markers
is therefore standard-library Python with no reference to pssc.

A value is rendered at its DECLARED type, carried beside it as a small tuple:

    ("i", width, signed)       an integer
    ("b",)                     a bool
    ("s",)                     a string
    ("e", ((name, value), ...)) an enum
    ("f",)                     a float32/float64

* `%d` prints a signed value as signed at its width. Rule c) says an unsigned
  value "is converted to signed type before being formatted" but gives no
  width; as SystemVerilog's `%d` does (and the bc backend), it converts to a
  signed type wide enough to keep the value, so it prints non-negative (a
  `bit[3]` holding 7 prints `7`).
* `%u %x %X %o %b %B` print it as unsigned at its width.
* `%n` prints a bool as `true`/`false` and an enum as its item name; an
  integer conversion prints a bool as 1 or 0 (7.12 b).
* `%s` prints a string.
* `%f %e %E %g %G` print a float as C's printf does.

`%p` is refused: the operation-model family has no chandle values to print.
"""

# Re-exported: tests and other generators call the formatter through here.
from pssc.share.py._rt.fmt import (  # noqa: F401
    _PSS_SPEC, _pss_fmt, _pss_float, _pss_int, _pss_pad, _pss_parse, _pss_text)


def parse_format(fmt: str):
    """The specifiers of ``fmt``; raises ValueError for LRM 21.1.1 rule a)."""
    return _pss_parse(fmt)


def check_args(name: str, fmt: str, vals, type_of):
    """``[(spec, PssType)]`` for ``name(fmt, *vals)``, LRM 21.1.1 a)-c)
    checked: the format parses, there is one argument per specifier, and each
    argument's type is one its conversion can print. ``type_of`` gives an
    argument's `PssType` (or None). Raises ValueError naming the call."""
    try:
        specs = _pss_parse(fmt)
    except ValueError as e:
        raise ValueError(f"{name}({fmt!r}): {e} (LRM 21.1.1 a)") from None
    if len(specs) != len(vals):
        raise ValueError(
            f"{name}({fmt!r}): {len(specs)} format specifier(s) for "
            f"{len(vals)} argument(s) (LRM 21.1.1 b)")
    out = []
    for k, (spec, v) in enumerate(zip(specs, vals), 1):
        conv, t = spec[5], type_of(v)
        where = f"{name}({fmt!r}), argument {k}"
        if t is None:
            raise ValueError(
                f"{where}: cannot determine its PSS type, which %{conv} needs "
                f"to print it")
        ok = {"n": ("bool", "enum"), "s": ("string",), "p": ("chandle",)}.get(
            conv, ("float",) if conv in "efgEG" else ("int", "bool", "enum"))
        if t.kind not in ok:
            raise ValueError(
                f"{where}: %{conv} cannot format a {t.kind} (LRM 21.1.1 c)")
        out.append((spec, t))
    return out


def inline_source() -> str:
    """The text copied into a generated module, markers excluded."""
    import inspect
    from pssc.share.py._rt import fmt
    src = inspect.getsource(fmt)
    begin = src.index("# ---- inline: begin\n") + len("# ---- inline: begin\n")
    end = src.index("# ---- inline: end")
    return src[begin:end].rstrip() + "\n"
