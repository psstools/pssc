"""`message(verbosity, fmt, args...)` for C and C++ (LRM 21.1.1).

A PSS format is not a printf format. `%d` prints a value at its PSS width
(an unsigned one converted to a signed type wide enough to keep it, rule c,
so it prints non-negative), `%b` exists, and `%n` prints a
bool as `true`/`false` and an enum as its item name -- where printf's `%n`
STORES the character count through a pointer argument, so passing the format
through wrote to the address an enum's value happened to be.

So every integer, bool and enum field is formatted by the generated code
itself, with the seam's `pssc_fmt_int`/`pssc_enum_name` (C, `pssc_env.h`) or
`pssc::fmt_int`/`pssc::enum_name` (C++, `pssc_env.hpp`), and the platform's
printf-style function receives a format holding only `%s` and `%%`. A string
argument's `%s` keeps its field width, precision and `-`, which printf reads
as PSS does. The output is held to op-model-py's `_pss_fmt`, which is held to
bc's formatter.
"""
from __future__ import annotations

from typing import List

from ...diag import Refusal
from ..py.pss_format import check_args

__all__ = ["CFormat", "CppFormat", "lower_format"]

_FLAG_BITS = {"-": 1, "+": 2, " ": 4, "#": 8, "0": 16}
#: not a printf flag: the seam's PSSC_FMT_UNSIGNED / pssc::FMT_UNSIGNED, set
#: for `%d` of an unsigned value so that it prints non-negative (21.1.1 c)
FMT_UNSIGNED = 32


def _flag_bits(flags: str) -> int:
    bits = 0
    for f in flags:
        bits |= _FLAG_BITS[f]
    return bits


def _int_buf(fwidth, prec) -> int:
    """Bytes a formatted integer field needs: a sign, a prefix, 64 digits,
    the field width and the precision, and the NUL."""
    return max(fwidth or 0, (prec if prec is not None else 0) + 3, 67) + 1


def _str_spec(flags: str, fwidth, prec) -> str:
    """`%s` with what printf and PSS both read of a text field."""
    return ("%" + ("-" if "-" in flags else "")
            + (str(fwidth) if fwidth is not None else "")
            + (f".{prec}" if prec is not None else "") + "s")


class CFormat:
    """C's spelling of a formatted field."""

    def int_field(self, x: str, width: int, conv: str, flags: int,
                  fwidth, prec) -> str:
        return (f"pssc_fmt_int((char[{_int_buf(fwidth, prec)}]){{0}}, "
                f"(unsigned long long)({x}), {width}, '{conv}', {flags}, "
                f"{fwidth or 0}, {prec if prec is not None else -1})")

    def enum_field(self, x: str, items) -> str:
        values = ", ".join(f"{v}" for _, v in items)
        names = ", ".join(f'"{n}"' for n, _ in items)
        return (f"pssc_enum_name((char[21]){{0}}, (long long)({x}), "
                f"{len(items)}, (const long long[]){{{values}}}, "
                f"(const char *const[]){{{names}}})")


class CppFormat:
    """C++'s spelling of a formatted field."""

    def int_field(self, x: str, width: int, conv: str, flags: int,
                  fwidth, prec) -> str:
        return (f"pssc::fmt_int<{_int_buf(fwidth, prec)}>("
                f"static_cast<unsigned long long>({x}), {width}, '{conv}', "
                f"{flags}, {fwidth or 0}, "
                f"{prec if prec is not None else -1}).s")

    def enum_field(self, x: str, items) -> str:
        n = max([21] + [len(k) + 1 for k, _ in items])
        pairs = ", ".join(f'{{{v}, "{k}"}}' for k, v in items)
        return (f"pssc::enum_name<{n}>(static_cast<long long>({x}), "
                f"{{{pairs}}}).s")


def lower_format(name: str, fmt: str, vals, types, render, spell,
                 literal) -> List[str]:
    """The arguments of the platform call for ``name(fmt, *vals)``: the
    rewritten format as a literal, then one argument per field. ``render``
    spells an expression, ``spell`` is a `CFormat`/`CppFormat` and
    ``literal`` makes a string literal. Raises ValueError on a format LRM
    21.1.1 refuses (`check_args`)."""
    try:
        checked = check_args(name, fmt, vals, types.type_of)
    except ValueError as e:
        # The format is the model's (21.1.1); the emitter locates it at the
        # statement it is rendering.
        raise Refusal(str(e), *vals) from None
    out, args, pos = [], [], 0
    for ((start, end, flags, fwidth, prec, conv), t), v in zip(checked, vals):
        out.append(fmt[pos:start])
        pos = end
        x = render(v)
        if conv == "s":
            out.append(_str_spec(flags, fwidth, prec))
            args.append(x)
        elif conv == "n":
            out.append(_str_spec(flags, fwidth, prec))
            args.append(f'(({x}) ? "true" : "false")' if t.kind == "bool"
                        else spell.enum_field(x, t.items))
        elif conv == "p":
            # a chandle in hexadecimal with a leading 0x (21.1.1); the
            # seam's integer formatter pads, so a padded `%p` is refused
            if flags or fwidth is not None or prec is not None:
                raise Refusal(f"{name}({fmt!r}): '{fmt[start:end]}' has no "
                              f"C rendering yet (only an unpadded %p)", *vals)
            out.append("0x%s")
            args.append(spell.int_field(x, 64, "x", 0, None, None))
        elif conv in "efgEG":
            # printf reads a float field as PSS does; a float32 is promoted.
            out.append("%" + flags + (str(fwidth) if fwidth is not None else "")
                       + (f".{prec}" if prec is not None else "") + conv)
            args.append(f"(double)({x})")
        else:
            # A bool converts to 1 or 0 (7.12 b) and an enum is a 32-bit
            # value, as `_pss_fmt` reads them.
            width = 32 if t.kind in ("bool", "enum") else t.width
            bits = _flag_bits(flags)
            if conv == "d" and t.kind == "int" and not t.signed:
                bits |= FMT_UNSIGNED
            out.append("%s")
            args.append(spell.int_field(x, width, conv, bits, fwidth, prec))
    out.append(fmt[pos:])
    return [literal("".join(out))] + args
