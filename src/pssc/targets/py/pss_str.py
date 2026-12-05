"""PSS string methods (LRM 7.6.3) for the generated Python module.

`str.find` and `str.rfind` are nearly PSS's `find` and `find_last`; the
difference is the empty sub-string, which PSS finds at 0 and at the string's
size respectively, whatever the start. As with `pss_int.py`, each helper a
generated body calls is copied into that module, so a helper uses nothing but
builtins.

The functions themselves live in `pssc/share/py/_rt/strs.py`, the runtime
package's copy, so there is one source; this module keeps the inline form.
"""
from __future__ import annotations

import inspect
from typing import Dict

from pssc.share.py._rt.strs import (  # noqa: F401
    _pss_find, _pss_find_last)


#: The functions a generated module may call, by name.
HELPERS: Dict[str, object] = {
    f.__name__: f for f in (_pss_find, _pss_find_last)}


def inline_source(names) -> str:
    """The source of the helpers in *names*, in a fixed order, for a module."""
    names = set(names)
    return "\n\n".join(inspect.getsource(f) for n, f in HELPERS.items()
                       if n in names)
