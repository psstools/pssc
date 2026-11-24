"""Integer ``**`` on bc (LRM 8.5.1, Table 12): the same results on the Python
VM and the C engine, including a negative exponent (1 for a base of 1, 1 or
-1 for -1 by parity, else 0) and a result truncated to the operand width."""
import pytest

from .test_bc_strings import _arity_calls

_POW = """\
import std_pkg::*;
component pss_top {
  action Top {
    exec body {
      int b = 3; int e = 4; int m = -2; int ng = -3; int one = 1; int mone = -1;
      bit[8] w = 2; bit[64] big = 3;
      message(NONE, "p=%d %d %d %d %d", b ** e, b ** 0, one ** e, 2 ** 10, m ** 3);
      message(NONE, "n=%d %d %d %d %d", one ** ng, mone ** ng, mone ** -4, b ** ng, m ** -1);
      bit[8] t = w ** 9;
      message(NONE, "w=%d %d", t, big ** 40 == 12157665459056928801);
    }
  }
}
"""


@pytest.mark.parametrize("engine", ["py", "c"])
def test_int_pow(engine):
    lines, _ = _arity_calls(engine, _POW, {})
    assert lines == ["p=81 1 1 1024 -8", "n=1 -1 1 0 0", "w=0 1"]
