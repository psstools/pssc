"""Imports between the files of a generated package (`--py-layout package`).

Decided from each file's own TEXT, as the single module decides which helpers
to inline: a file imports a name exactly when one of its tokens is that name
and another file of the package (or `_rt`) defines it. Strings and comments
are not tokens of interest, so a name mentioned in a docstring imports
nothing.
"""

from __future__ import annotations

import ast
import io
import keyword
import tokenize
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Sequence, Set, Tuple

#: The runtime package `generate` copies into the output (`share/py/_rt`).
RT_DIR = Path(__file__).resolve().parents[2] / "share" / "py" / "_rt"


def rt_public_names() -> List[str]:
    """`_rt`'s `__all__`, read from its source rather than imported."""
    tree = ast.parse((RT_DIR / "__init__.py").read_text())
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], "id", None) == "__all__"):
            return [ast.literal_eval(e) for e in node.value.elts]
    raise AssertionError("share/py/_rt/__init__.py has no __all__")


def rt_aliases(await_style: str) -> Dict[str, str]:
    """`{name the generated text uses: _rt public name}`.

    The bodies still spell the helpers as the single module defines them
    (`_pss_div`, `_RegValue`); a package imports the public name under that
    spelling, so one body emitter serves both layouts.
    """
    out: Dict[str, str] = {}
    for pub in rt_public_names():
        if pub.startswith("pss_"):
            out["_" + pub] = pub
        elif pub in ("RegValue", "Struct"):
            out["_" + pub] = pub
        elif pub == "copy_list":
            out["_pss_copy_list"] = pub
        elif pub.startswith("Async"):
            continue
        else:
            out[pub] = pub
    if await_style == "async":
        out["Chan1"] = "AsyncChan1"
        out["RegGroup"] = "AsyncRegGroup"
    return out


def names_used(text: str) -> Set[str]:
    """Every identifier token of *text* not written after a `.`."""
    out: Set[str] = set()
    prev = None
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if (tok.type == tokenize.NAME and not keyword.iskeyword(tok.string)
                and prev != "."):
            out.add(tok.string)
        if tok.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT):
            prev = tok.string
    return out


def names_defined(text: str) -> List[str]:
    """The top-level classes, functions and assigned names of *text*."""
    out: List[str] = []
    for node in ast.parse(text).body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            out.append(node.name)
        elif isinstance(node, ast.Assign):
            out += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return out


def module_ref(frm: str, to: str) -> str:
    """The relative module name of file *to* as written in file *frm*
    (both `/`-separated relpaths inside the package)."""
    depth = len(PurePosixPath(frm).parts) - 1
    p = PurePosixPath(to)
    parts = list(p.parts[:-1])
    if p.name != "__init__.py":
        parts.append(p.stem)
    return "." * (depth + 1) + ".".join(parts)


def from_import(module: str, names: Sequence[str], pad: str = "",
                width: int = 79) -> List[str]:
    """`from <module> import a, b`, wrapped one name per line if long."""
    one = f"{pad}from {module} import {', '.join(names)}"
    if len(one) <= width:
        return [one]
    return ([f"{pad}from {module} import ("]
            + [f"{pad}    {n}," for n in names] + [f"{pad})"])


def rt_import(frm: str, used: Iterable[str], aliases: Dict[str, str]
              ) -> List[str]:
    """The `_rt` import of file *frm* for the names in *used*."""
    items = [n if aliases[n] == n else f"{aliases[n]} as {n}"
             for n in sorted(set(used) & set(aliases))]
    if not items:
        return []
    return from_import(module_ref(frm, "_rt/__init__.py"), items)


def sibling_imports(frm: str, used: Set[str], own: Set[str],
                    producers: Sequence[Tuple[str, List[str]]]
                    ) -> Tuple[List[str], List[str]]:
    """`(run-time, type-checking-only)` imports of *frm* from *producers*.

    *producers* is `[(relpath, names defined)]` in package order. A name from
    a file listed BEFORE *frm* is imported at run time; from one after it,
    under `TYPE_CHECKING` only, which is what keeps the package free of
    import cycles (the Protocol names component classes only there).
    """
    now: List[str] = []
    later: List[str] = []
    before = True
    taken = set(own)
    for rel, defs in producers:
        if rel == frm:
            before = False
            continue
        hit = [n for n in defs if n in used and n not in taken]
        taken.update(hit)
        if hit:
            (now if before else later).extend(
                from_import(module_ref(frm, rel), hit,
                            pad="" if before else "    "))
    return now, later
