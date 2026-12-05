"""A tier-B extension of `op-model-py`: one file added to the generated
package, and one name from it re-exported by the package's `__init__.py`.

The Python counterpart of `backend.py`, and the source the custom-generator
guide quotes for "Adding a module to the generated package". As there, its
length is the claim: adding a file is two short overrides of published
methods, and nothing here reaches past them.
"""
from __future__ import annotations

from pssc.targets.py.backend import PyOpModelBackend
from pssc.targets.py_progseq_tgt import PyProgSeqTarget

#: The added module. A file added through `insert_module` gets no header or
#: imports of its own, so its one section writes both.
_TRACE = '''"""ACME bus trace: wraps an import API and logs every call."""


class AcmeTrace:
    """Pass every call through to *api*, appending `(name, args)` to `log`."""

    def __init__(self, api):
        self._api = api
        self.log = []

    def __getattr__(self, name):
        target = getattr(self._api, name)

        def call(*args):
            self.log.append((name, args))
            return target(*args)
        return call
'''


class AcmePyBackend(PyOpModelBackend):
    """The two overrides: a file in the package, and an export from it."""

    def package_modules(self, model):
        return self.insert_module(
            super().package_modules(model), "api.py", "acme_trace.py",
            [("acme_trace", lambda m: _TRACE)])

    def init_exports(self, model):
        return super().init_exports(model) + [("acme_trace.py", "AcmeTrace")]


class AcmePyTarget(PyProgSeqTarget):
    """Everything not stated here comes from `op-model-py`."""

    name = "op-model-acme-py"
    description = "ACME house Python package (tier-B extension of op-model-py)"
    derives_from = "op-model-py"
    backend_cls = AcmePyBackend
