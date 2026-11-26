"""`pssc image ls IMAGE [--json]`: an image's catalog, from the image alone.

The catalog is what a host can name in the image
(docs/design/pssvm-in-practice.md §3.0.7): its root candidates (the ROOT
rows), each with its API hash and constructor, and its exported actions
(ENTRY rows flagged ``ZBC_ENTRY_F_EXPORTED``), each with the root candidates
it runs under and the fields it fixes. An image without ROOT rows lists the
root its ``pssc.image`` document names.

``--json`` prints one ``pssc.image-catalog/1`` document
(docs/schemas/pssc.image-catalog-1.json).
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, List

#: the ``pssc image ls --json`` schema
SCHEMA = "pssc.image-catalog/1"


def catalog(path: str) -> Dict[str, Any]:
    """The ``pssc.image-catalog/1`` document of image file ``path``. Reads
    the image's sections (and, for a nested root candidate, its image's)
    only; nothing is restored or run."""
    from zuspec.be.bc.model import ZbcModel
    from .build_cmd import IMAGE

    with open(path, "rb") as f:
        model = ZbcModel.from_bytes(f.read())
    rows = list(model.roots)
    if not rows:
        info = json.loads(model.meta[IMAGE]) if IMAGE in (model.meta or {}) else {}
        rows = ([{"type": info["root"], "ctor": None,
                  "api_hash": model.api_hash}] if info.get("root") else [])
    roots: List[Dict[str, Any]] = []
    actions: Dict[str, Dict[str, Any]] = {}
    for i, r in enumerate(rows):
        roots.append({"name": r["type"], "api_hash": f"{r['api_hash']:016x}",
                      "ctor": r.get("ctor")})
        m = model if i == 0 else model.root_model(r["type"])
        for e in m.entries.values():
            if e.kind != "action" or not e.exported or not e.qname:
                continue
            a = actions.setdefault(e.qname, {"name": e.qname, "roots": [],
                                             "fixed": list(e.fixed)})
            a["roots"].append(r["type"])
    return {"schema": SCHEMA, "image": path, "roots": roots,
            "actions": list(actions.values())}


def _ctor_text(ctor) -> str:
    if not ctor:
        return ""
    params = ", ".join(f"{p['type']} {p['name']}"
                       for p in ctor.get("params") or [])
    return f"{ctor['name']}({params})"


def render(doc: Dict[str, Any]) -> str:
    """The catalog as text (§3.0.7's layout)."""
    names = ([r["name"] for r in doc["roots"]]
             + [a["name"] for a in doc["actions"]])
    w = max([24] + [len(n) for n in names]) + 2
    rw = max([len(", ".join(a["roots"])) for a in doc["actions"]] + [0])
    lines: List[str] = ["roots:"]
    for r in doc["roots"]:
        line = f"  {r['name']:<{w}} (api {r['api_hash'][:8]})"
        ctor = _ctor_text(r.get("ctor"))
        if ctor:
            line += f"   {ctor}"
        lines.append(line)
    if not doc["roots"]:
        lines.append("  (none)")
    lines.append("exported actions:")
    for a in doc["actions"]:
        line = f"  {a['name']:<{w}} roots: {', '.join(a['roots']):<{rw}}"
        if a["fixed"]:
            line += f"     fixed: {', '.join(a['fixed'])}"
        lines.append(line.rstrip())
    if not doc["actions"]:
        lines.append("  (none)")
    return "\n".join(lines) + "\n"


def cmd_ls(args: argparse.Namespace) -> int:
    try:
        doc = catalog(args.image)
    except OSError as e:
        print(f"pssc: error: {args.image}: {e.strerror or e}",
              file=sys.stderr)
        return 2
    except Exception as e:      # not a zbc image
        print(f"pssc: error: {args.image}: not a readable image: "
              f"{type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(doc, indent=2))
    else:
        print(render(doc), end="")
    return 0


def add_parser(sub) -> None:
    """Register `pssc image` on the top-level subparsers *sub*."""
    im = sub.add_parser("image", help="inspect a model image (.zbc) "
                        "written by pssc build --image")
    isub = im.add_subparsers(dest="image_cmd", metavar="QUERY")
    isub.required = True
    ls = isub.add_parser("ls", help="the image's catalog: its roots (API "
                         "hash, constructor) and exported actions (roots, "
                         "fixed parameters), from the image alone")
    ls.add_argument("image", metavar="IMAGE", help="the .zbc image")
    ls.add_argument("--json", action="store_true",
                    help=f"print one JSON document (schema {SCHEMA})")
    ls.set_defaults(func=cmd_ls)
