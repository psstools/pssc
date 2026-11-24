"""Field kinds from a register description (``--reg-semantics FILE``, P5.6):
moved to be-bc (``zuspec.be.bc.platform.reg_semantics``, full-PSS plan F1.10);
re-exported here."""

from zuspec.be.bc.platform.reg_semantics import (  # noqa: F401
    Table, ipxact, kind, kinds_for, load, rdl)
