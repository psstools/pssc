"""The Tier 0 register fake (P1.10): moved to be-bc
(``zuspec.be.bc.platform.fake``, full-PSS plan F1.10); re-exported here so
``pv.RegisterFake`` and the hooks keep their names."""

from zuspec.be.bc.platform.fake import (  # noqa: F401
    Access, RegisterFake, on_read, on_write)
