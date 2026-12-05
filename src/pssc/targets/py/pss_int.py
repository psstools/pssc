"""PSS integer arithmetic (LRM 8.5.1, 8.7) for the generated Python module.

A Python `int` has no width and `//` rounds toward minus infinity. PSS integers
have a width and a signedness, and `/` truncates toward zero. The body emitter
(`lower_progseq.py`) works out the type each operation is carried out at and
spells most of the difference inline -- `& 0xff` for an unsigned wrap, plain
`//` where both operands are provably non-negative. What cannot be said in an
operator is here.

ONE source, used twice, like `pss_format.py`: the generator folds a constant
expression with these functions, and each function a generated body calls is
copied into that module, because the module imports nothing outside the
standard library. A function here therefore uses nothing but builtins.

Every value is carried at its type's INTERPRETATION: an unsigned `bit[N]` is in
``[0, 2**N)`` and a signed `int[N]` in ``[-2**(N-1), 2**(N-1))``, so a Python
comparison or print of it is already the PSS one.

The functions themselves live in `pssc/share/py/_rt/ints.py`, the runtime
package's copy, so there is one source; this module keeps the inline form.
"""
from __future__ import annotations

import inspect
from typing import Dict

from pssc.share.py._rt.ints import (  # noqa: F401
    _pss_sint, _pss_div, _pss_mod, _pss_pow, _pss_f32, _pss_fmath, _pss_fbits, _pss_tofloat)


#: The functions a generated module may call, by name.
HELPERS: Dict[str, object] = {
    f.__name__: f for f in (_pss_sint, _pss_div, _pss_mod, _pss_pow,
                            _pss_f32, _pss_fmath, _pss_fbits, _pss_tofloat)}


def inline_source(names) -> str:
    """The source of the helpers in *names*, in a fixed order, for a module."""
    names = set(names)
    if "_pss_mod" in names:
        names.add("_pss_div")
    return "\n\n".join(inspect.getsource(f) for n, f in HELPERS.items()
                       if n in names)
