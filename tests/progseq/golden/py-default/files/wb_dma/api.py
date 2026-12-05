"""The import API: what the platform supplies."""


from __future__ import annotations

from typing import Protocol, runtime_checkable


# ----- Supplied by the PLATFORM. -----
@runtime_checkable
class WbDmaImportApi(Protocol):
    """What `wb_dma_c` requires of the platform.

    STRUCTURAL. Nothing has to inherit this: pass any object with these
    methods and the generated model will drive it. It is generated from
    the model, so it lists exactly what these bodies call plus every
    import the model declares.

    `wb_dma._rt.MemoryBus` is one implementation, enough to bring the model
    up. `wb_dma._rt.check_import_api(obj, WbDmaImportApi)`
    reports what an object is missing, which `isinstance` cannot do.
    """

    def read32(self, addr: int) -> int: ...

    def write32(self, addr: int, data: int) -> None: ...

    def message(self, text: str) -> None: ...
