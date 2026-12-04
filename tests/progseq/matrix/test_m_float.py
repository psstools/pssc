"""float32/float64 values, literals, casts and mixed arithmetic (LRM 7.3,
4.6.2, 8.7). The source-language targets render them (F6.6b) and pyvm runs
them (F6.6c), as does the C engine (F6.6d).
Every target, pyvm and the C engine also run the float library (F6.6e).

See `_matrix` for what a case is and how it is run.
"""
from __future__ import annotations

from ._matrix import ALL, Case, define_tests, ONE, Refused

FLOAT_EXPR = (r"(?:line \d+|:\d+:\d+): this expression is floating point \(float32/float64\), "
              r"which is not supported")
#: Targets that do not render floats yet, and how each case is refused there.
NOT_YET = ()
#: Targets that render floats.
RENDERED = ("c", "cpp", "py", "sv", "pyvm")
POW = r"`\*\*` of a float is not lowered by this target yet"
#: Targets that do not lower the float library yet (none since F6.6e4).
LIB_NOT_YET = ()
FLOAT_LIB = (r"\d+:\d+: pss_top::run: cannot lower call: '\w+' is a PSS "
             r"core-library function \(PSS 21\.5\.\d\)")


def refused_on(*patterns):
    return {t: Refused(list(patterns)) for t in NOT_YET}


def each(pattern, n):
    """``n`` separate occurrences of ``pattern`` (test_m_refusals.py)."""
    return rf"(?s)(?:{pattern}.*?){{{n}}}"


CASES = {

    "floating point": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    float64 f = 1.5;
    a.STS.write_val((bit[32])f);
  }
}""", ["write 32 0x1004 0x1"],
        refused=refused_on(r"(?:line \d+|:\d+:\d+): local 'f' is floating point",
                           r"not supported"),
        covers=("DT-FP", "DT-FP.1", "EX-LIT.8", "ST-VAR.5")),

    "a floating-point parameter": Case("""
component pss_top {""" + ONE + """
  function int g(int x, float32 y) { return x + (int)y; }
  target function void run() { a.STS.write_val(g(1, 2.0)); }
}""", ["write 32 0x1004 0x3"],
        refused=refused_on(r"(?:line \d+|:\d+:\d+): parameter 'y' of 'g' is floating point"),
        covers=("DT-FP", "FN-PARAM", "DT-FP.1")),

    # Float literals converted to integers (8.7.1, 8.7.2): -2.7 truncates to
    # -2, 300.9 to 300 and then 44 at bit[8], and (bit[8])-1.5 to -1, 0xFF.
    "float literals converted to integers": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    int i = -2.7;
    bit[8] b = 300.9;
    bit[8] c = (bit[8])-1.5;
    a.STS.write_val(i + b + c);
  }
}""", ["write 32 0x1004 0x129"],
        refused=refused_on(each(FLOAT_EXPR, 3)),
        covers=("DT-FP.3", "DT-FP.5", "DT-CAST.4")),

    # 0.1 rounded to binary32 is not 0.1 as a float64 (7.3, 8.7.2): false.
    "a float32 compared with a float64": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    float32 f = 0.1;
    if (f == 0.1) { a.STS.write_val(1); } else { a.STS.write_val(2); }
  }
}""", ["write 32 0x1004 0x2"],
        refused=refused_on(r"(?:line \d+|:\d+:\d+): local 'f' is floating point",
                           each(FLOAT_EXPR, 2)),
        covers=("DT-FP.4",)),

    # An integer operand is self-determined, then converted just before the
    # float operator (8.7.1 Table 22, Ex 44): `x + y` wraps at 2 bits to 1,
    # so `x + y + 10.0` is 11.0; `2 < 2.5` and `1.5 in [1..2]` are true.
    "integer operands mixed with floating point": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    int i = 2;
    bit[2] x = 3;
    bit[2] y = 2;
    if (i < 2.5) { a.STS.write_val(1); }
    if (1.5 in [1..2]) { a.STS.write_val(2); }
    a.STS.write_val((int)(x + y + 10.0));
  }
}""", ["write 32 0x1004 0x1", "write 32 0x1004 0x2", "write 32 0x1004 0xb"],
        refused=refused_on(each(FLOAT_EXPR, 3)),
        covers=("DT-FP.6", "DT-FP.7", "EX-REL.4", "EX-IN.9", "EX-WIDTH.7")),

    # `x ** 2.0` is a float64 9.0 (8.5.1): pow(), the float library's. The
    # C target and pyvm run it; the others refuse it, located, for now.
    "a float power": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    bit[2] x = 3;
    a.STS.write_val((int)(x ** 2.0));
  }
}""", ["write 32 0x1004 0x9"],
        refused={**{t: Refused([POW]) for t in LIB_NOT_YET}},
        covers=("EX-WIDTH.7",)),

    # The float library (21.5.2) and the bit functions (21.5.1). 20.25 is
    # 1.265625 * 2^4: exponent 1023 + 4, mantissa 17 * 2^46; atan2(1, 1) is
    # pi/4; round halves away from zero; to_float(0, 1024, 0) is 2.0.
    "floating-point library functions": Case("""
import std_pkg::*;
component pss_top {""" + ONE + """
  target function void run() {
    a.STS.write_val((bit[32])sqrt(4.0));
    a.STS.write_val((bit[32])pow(2.0, 10.0));
    a.STS.write_val((bit[32])round(2.5));
    a.STS.write_val((bit[32])(atan2(1.0, 1.0) * 4000.0));
    bit[32] e = float_exponent(20.25);
    a.STS.write_val(e);
    a.STS.write_val(float_sign(-1.0));
    a.STS.write_val((bit[32])(float_mantissa(20.25) >> 32));
    a.STS.write_val((bit[32])to_float(0, 1024, 0));
  }
}""", ["write 32 0x1004 0x2", "write 32 0x1004 0x400", "write 32 0x1004 0x3",
       "write 32 0x1004 0xc45", "write 32 0x1004 0x403",
       "write 32 0x1004 0x1", "write 32 0x1004 0x44000",
       "write 32 0x1004 0x2"],
        refused={**{t: Refused([each(FLOAT_LIB, 8)]) for t in LIB_NOT_YET}},
        covers=("LIB-FP.1", "LIB-FP.3")),

    # A struct with a non-rand float field is still a randomizable type (7.1).
    "a struct with a floating-point field": Case("""
struct s_s { float64 f; rand int a; }
component pss_top {""" + ONE + """
  target function void run() {
    s_s s; s.a = 2; s.f = 0.5;
    a.STS.write_val(s.a + (int)(s.f * 4.0));
  }
}""", ["write 32 0x1004 0x4"],
        refused=refused_on(r"(?:line \d+|:\d+:\d+): field 'f' is floating point"),
        covers=("DT-FP.2",)),

    # %f %e %g print a float as C's printf does (21.1.1); a float32 prints
    # its binary32 value widened, so 0.1 shows its rounding at %.10f.
    "floats in a message": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    float64 d = 2.5;
    float32 f = 0.1;
    message(LOW, "%f %e %g %E %G", d, d, d, d * 1e10, d / 1e10);
    message(LOW, "[%8.3f] [%-8.1f] [%07.2f] [%.10f]", d, -d, d, f);
  }
}""", ["2.500000 2.500000e+00 2.5 2.500000E+10 2.5E-10",
       "[   2.500] [-2.5    ] [0002.50] [0.1000000015]"],
        covers=("DT-FP", "DT-FP.1")),

    # IEEE edge values (be-bc value-abi.md 1.1): x/0 is an infinity, 0/0 a
    # NaN that prints as `nan` whatever its sign; a NaN compares unequal to
    # itself; a float out of int64 range converts to 0x8000000000000000.
    "float infinities and NaN": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    float64 z = 0.0;
    float64 big = 1e30;
    float64 n = z / z;
    bit[64] b = (bit[64])big;
    message(LOW, "%f %f %f %f %e", 1.0 / z, -1.0 / z, n, -n, -0.0 / -1.0);
    if (n != n && !(n == n) && !(n < 1.0)) { a.STS.write_val(1); }
    a.STS.write_val(b >> 32);
  }
}""", ["inf -inf nan nan 0.000000e+00", "write 32 0x1004 0x1", "write 32 0x1004 0x80000000"],
        xfail={"c": "C target: 0/0 prints `-nan` (x86 default NaN), not `nan`",
               "cpp": "C++ target: 0/0 prints `-nan` (x86 default NaN), not `nan`",
               "py": "Python target: a float divided by 0.0 raises ZeroDivisionError",
               "sv": "SV target: 0/0 prints `-nan`; an out-of-range real-to-int "
                     "conversion is not 0x8000000000000000"},
        covers=("DT-FP",)),

    # `+`, ` ` and `#` on a float (21.1.1) have no SV rendering: refused there.
    "a float message with the + flag": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    float64 d = 2.5;
    message(LOW, "[%+.2e] [% .1f]", d, -d);
  }
}""", ["[+2.50e+00] [-2.5]"],
        refused={"sv": Refused([r"flags '\+' on %e have no SystemVerilog rendering"])},
        covers=("DT-FP",)),

    # `sum()` of a float array is a float64 (7.9.2.2 Table 8).
    "sum of a float array": Case("""
component pss_top {""" + ONE + """
  target function void run() {
    array<float64, 3> f = {1.5, 2.25, -0.5};
    array<float32, 2> g = {0.5, 0.25};
    message(LOW, "%.3f %.3f", f.sum(), g.sum());
  }
}""", ["3.250 0.750"], covers=("DT-ARR.10",)),
}

test_construct = define_tests(CASES)
