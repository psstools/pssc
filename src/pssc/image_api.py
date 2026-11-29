"""What an image offers a host, per root candidate: its exports, the imports
it needs and its constructor -- read from the image alone (ENTRY, IMPORT,
ROOT), never from the PSS sources.

One reading serves every host face: ``pssc sv-api`` (``sv_api``), the
Python host (``pssvm``) and its typing facade (``py_api``). Each face spells
names in its own language, so the method names are made with the face's
``mangle``.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

#: the API ids that are not the host's to implement as imports: ``mem`` is
#: the memory seam (``read32``/``write32``...); ``config``/``seq`` are the
#: runtime's
BUILTIN_APIS = (0, 1, 2)
API_MEM = 0
#: APIs whose imports pssc's engines serve themselves (pssunit's checks and
#: platform doubles): never part of the import API a host implements
HOST_APIS = ("pssunit_pkg",)


def short(qname: str) -> str:
    return qname.rsplit("::", 1)[-1]


class Export:
    """An entry of the image: an exported action or function, or a
    constructor. ``symbol`` is its ENTRY key (what a call names);
    ``qname`` its PSS name."""

    def __init__(self, symbol, qname, kind, params, returns, comp_type,
                 exported, hash=""):
        self.symbol, self.qname, self.kind = symbol, qname, kind
        self.params, self.returns = params, returns
        self.comp_type, self.exported = comp_type, exported
        #: the entry's signature hash (``entry_hash_of``), 16 hex digits:
        #: what a typed method for it checks the image against
        self.hash = hash


class RootApi:
    """The host API of root candidate ``row`` (an image ROOT row, or
    ``{"type": T, "ctor": None}``) of ``model`` (that candidate's model,
    ``root_model(T)``), its names made by ``mangle``."""

    def __init__(self, row: dict, model, mangle: Callable[[str], str]):
        from zuspec.be.bc.interp.handles import reachable_uses
        from zuspec.be.bc.model import (entry_hash_of, import_api_of,
                                        import_hash_of, import_sigs_of)
        self.qname = row["type"]
        self.model = model
        self.api_hash = f"{model.api_hash:016x}" if model.api_hash else ""
        imps = model.imports or {}
        #: the import-API hash (``import_hash_of``): what a generated
        #: package's imports are bound to; "" when the image carries no
        #: import signatures
        self.import_hash = ("" if getattr(model, "import_names", None) and not imps
                            else f"{import_hash_of(imps, model.apis, HOST_APIS):016x}")
        #: the import API one import at a time: qualified name ->
        #: signature hash (``import_sigs_of``), what a generated package
        #: lists so a refusal can name the imports that differ; {} when the
        #: image carries no import signatures
        self.import_sigs = ({} if not self.import_hash
                            else import_sigs_of(imps, model.apis, HOST_APIS))
        decl = import_api_of(imps, model.apis, HOST_APIS)
        #: ``(name, signature)`` of each import of the import API: every
        #: user import the image declares, reached or not, by qualified name.
        #: What a generated package declares, so one package serves every
        #: image with the same imports.
        self.import_api = sorted(
            ((n, sg) for n, sg in imps.items() if (sg.get("qname") or n) in decl),
            key=lambda x: x[1].get("qname") or x[0])
        self.ctor = row.get("ctor")
        uses = reachable_uses(model)
        #: the memory methods the root can reach (``read32``, ``write8``...)
        self.mem_methods: List[str] = sorted(
            uses.get(API_MEM) or (),
            key=lambda m: (not m.startswith("read"), int(m.lstrip("readwrit"))))
        self.uses_mem = bool(self.mem_methods)
        used = set()
        for api, names in uses.items():
            if api not in BUILTIN_APIS:
                used |= names
        #: ``(name, signature)`` of each import reachable under the root,
        #: in IMPORT order
        self.imports = sorted(
            ((n, s) for n, s in (model.imports or {}).items() if n in used),
            key=lambda x: x[1]["fn_id"])
        ents = [Export(sym, e.qname or sym, e.kind, list(e.params), e.returns,
                       e.comp_type, getattr(e, "exported", False),
                       f"{entry_hash_of(sym, e):016x}")
                for sym, e in model.entries.items()]
        ctor = (self.ctor or {}).get("name")
        # exported global functions only: a component function cannot be
        # exported yet (owner ruling, 2026-11-26)
        self.functions: List[Export] = sorted(
            (e for e in ents if e.kind == "function" and e.exported
             and e.comp_type is None),
            key=lambda e: e.qname)
        self.ctor_entry: Optional[Export] = next(
            (e for e in ents if e.kind == "function" and e.comp_type == self.qname
             and short(e.qname) == ctor), None) if ctor else None
        self.actions: List[Export] = sorted(
            (e for e in ents if e.kind == "action" and e.exported and e.qname),
            key=lambda e: e.qname)
        # one method name per export: the action's own name, qualified when
        # two exported actions (or a function) share it
        names = [short(e.qname) for e in self.functions]
        shorts = [short(e.qname) for e in self.actions]
        self.method: Dict[str, str] = {}
        for e in self.functions:
            self.method[e.qname] = mangle(short(e.qname))
        for e, s in zip(self.actions, shorts):
            clash = shorts.count(s) > 1 or s in names
            self.method[e.qname] = mangle(
                e.qname.replace("::", "__") if clash else s)

    @property
    def ctor_params(self) -> list:
        """The constructor's ``(name, descriptor)`` parameters."""
        return list(self.ctor_entry.params) if self.ctor_entry else []

    def exports(self) -> List[Export]:
        return list(self.functions) + list(self.actions)


def root_rows(model) -> List[dict]:
    """The image's root candidates as ROOT rows; an image without a ROOT
    section has its one root component. Empty: no root."""
    rows = list(getattr(model, "roots", None) or [])
    if not rows:
        comps = getattr(model, "components", None)
        if comps is not None and comps.types:
            rows = [{"type": comps.types[0], "ctor": None}]
    return rows
