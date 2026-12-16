"""Assemble a PSS operation model into a Python package (or, in the legacy
`module` layout, one Python module).

Built as a class, and for the same two reasons `c/backend.py` is:

* **Every `emit_*` returns text; only `generate`/`write_files` touch disk.** A
  method that writes cannot be wrapped by a subclass calling `super()`, which is
  the whole point of the class.
* **The module is exactly its `sections()`**, in order, each section carrying
  its own trailing blank -- so a subclass changes one by name
  (`targets/sections.py`) rather than by re-deriving the whole file.

TWO LAYOUTS (`layout`). The default `package` writes a folder: `__init__.py`
re-exporting the root, one module per component, the shared parts (value
types, register group classes, the import `Protocol`) in their own files, and
the runtime vendored as `_rt/`. `package_modules` lists every file in one
place; a derived target adds one with `insert_module` and re-exports names
with `init_exports`. Each component module imports only what it uses
(`emit_file_imports`), which is how a component and its parent avoid an
import cycle. The legacy `module` layout is ONE FILE, byte-identical to 0.4.1,
kept for one release behind `--py-layout module --py-reg-api methods`.

WHAT THE GENERATED CODE IMPORTS: nothing outside the STANDARD LIBRARY and
its own package. That is a property worth keeping rather than an accident --
a generated driver gets copied onto a lab machine, and a folder needing no
install is one that still runs there. The platform seam is structural: the
package generates its own `Protocol` for it and requires nothing to inherit
that. In the module layout the base classes are emitted into the module
itself, and a model with channels imports the runtime's `Chan1` from
`pssc_rt` -- the one exception, and it is visible.
"""
from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Sequence, Tuple

from ...diag import Refusal
from ..overridable import overridable
from ..progseq_model import (INIT_EXEC_KINDS, FuncKind, _dt_name,
                             channel_fields, exec_kind, field_is_reg_group,
                             sub_components)
from .. import comp_inherit as ci
from ..reg_layout import group_layout, reachable_group_types
from .. import executors as xtr
from .. import pkg_functions as pf
from . import lower_api_types as api
from . import lower_import_api as impapi
from . import lower_progseq as lp
from . import lower_reg_model as reg
from . import pkg_imports as pki
from .naming import (BIND_METHOD, CONSTRUCT_METHOD, CTOR_METHOD,
                     DEFAULT_EXECUTOR, EXECUTOR_ATTR, IMPORTS_ATTR,
                     IMPORTS_PARAM, INIT_METHOD, class_name,
                     component_modules, def_kw,
                     field_storage, group_base, init_kind_method, is_async,
                     mangle, module_name, package_name, regs_module)

_DT_STRUCT = "DataTypeStruct"
_DT_ARRAY = "DataTypeArray"


def _pss_package(dtype) -> str:
    """The PSS package of *dtype*'s qualified name (`a::b` of `a::b::t`)."""
    return "::".join((getattr(dtype, "name", "") or "").split("::")[:-1])


def _no_component():
    """The scope a package function's body is rendered in: a component with
    nothing in it, so `self.x` can only be a parameter or a package constant
    and a call can only be a package function, an import or a built-in."""
    import zuspec.ir.core as ir
    return ir.DataTypeComponent(name="", super=None, fields=[], functions=[])


_NO_COMPONENT = _no_component()


def _initializers():
    """The function a component's field initializers are rendered in: none.
    They are constant expressions, so there is no scope to carry."""
    import zuspec.ir.core as ir
    return ir.Function(name="<initializers>")


_INITIALIZERS = _initializers()



def _suite(body: List[str]) -> List[str]:
    """*body*, a method's lines, with `pass` added when it holds nothing but
    comments: a suite of only comments is a syntax error. The rule of
    `lower_progseq` `block()`; an init block always renders its `# exec`
    line, and a body may be a detached comment alone."""
    if not any(ln.strip() and not ln.strip().startswith("#") for ln in body):
        return body + ["        pass"]
    return body


def _chan_value(f, arg: str) -> str:
    """A channel field's value: a `Chan1`, or a list of them for an array of
    channels (E10)."""
    from ..progseq_model import channel_count
    n = channel_count(f)
    return (f"Chan1({arg})" if n is None
            else f"[Chan1({arg}) for _ in range({n})]")


#: What `emit_errors` puts in a module that reports a run-time error.
_ERRORS_SOURCE = '''# ----- PSS run-time errors (LRM 21.3). -----


class PssError(Exception):
    """The model reported an error: `error()`, or a `match` nothing
    matched."""


class PssFatal(PssError):
    """`fatal()`: the run stops, with the model's `status`."""

    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


def _pss_error(text):
    raise PssError(text)


def _pss_fatal(status, text):
    raise PssFatal(status, text)
'''

class PyOpModelBackend(object):
    """Turns an `OpModel` into the text of one Python module."""

    def __init__(self, module: str = "", await_style: str = "sync",
                 layout: str = "module", reg_api: str = "methods"):
        #: The generated module's name, without `.py`. Empty means "derive it
        #: from the root component", which is what every command line that does
        #: not pass `--py-module` gets.
        self.module = module
        #: `"sync"` or `"async"` -- `--py-await`. Held here rather than read
        #: from options at each site so that a subclass driving the backend
        #: directly picks a form the same way the command line does.
        self.await_style = await_style
        #: `"package"` or `"module"` -- `--py-layout`. The constructor default
        #: is the legacy pair, so a subclass written against the single-module
        #: backend keeps its output.
        self.layout = layout
        #: `"objects"` or `"methods"` -- `--py-reg-api`.
        self.reg_api = reg_api
        #: `--line-directives`: precede each statement with a `# file:line`
        #: comment naming its PSS source line.
        self.line_directives = False
        #: `id(model)` -> each component's class text. The import-API Protocol is
        #: derived from the text the bodies emit (`lower_import_api`), and the
        #: same text is then emitted; rendering it twice would be correct and
        #: wasteful, and would run every body's diagnostics twice.
        self._components_memo: Dict[int, List[str]] = {}
        #: `id(model)` -> `(async ids, functions section)`; see `_pkg_async`.
        self._functions_memo: Dict[int, Tuple[frozenset, str]] = {}

    #: The body emitter in force. Marked `provisional` for the same reason the C
    #: backend's is: `BodyWalker` is not a published override surface, and a
    #: change to how bodies are walked moves what a subclass here sees.
    body_emitter_cls = lp._BodyEmitter
    ctor_emitter_cls = lp._CtorEmitter

    # -- assembly ------------------------------------------------------------

    def module_sections(self, model) -> Sequence[Tuple[str, Any]]:
        """`[(name, emit)]` -- the module, in order.

        THE list. `emit_module` joins exactly these and nothing else, so a
        subclass inserting a section (`sections.insert_after`) gets it into the
        output without re-deriving the file, and a section it renames raises
        here rather than silently vanishing.
        """
        return [
            ("banner", self.emit_banner),
            ("runtime_imports", self.emit_runtime_imports),
            ("import_api", self.emit_import_api),
            ("api_types", self.emit_api_types),
            ("value_types", self.emit_value_types),
            ("formatting", self.emit_formatting),
            ("integers", self.emit_integers),
            ("strings", self.emit_strings),
            ("errors", self.emit_errors),
            ("functions", self.emit_functions),
            ("executors", self.emit_executors),
            ("components", self.emit_components),
        ]

    @overridable(since="0.6.0", stability="provisional")
    def package_modules(self, model) -> List[Tuple[str, Sequence[Tuple[str, Any]]]]:
        """`[(relpath, [(section, emit)])]` -- every file written, in order.

        THE hook for adding a file: a derived target overrides this, calls
        `super()` and adds its entry with `insert_module`. Each `emit` is
        called with the model and returns the section's text; an added file
        gets no header or imports of its own, so its sections write them.
        `generate` refuses a *relpath* that is absolute or contains `..`.

        THE list of files, as `module_sections` is the list of one file's
        sections: `generate` writes exactly these and `sections` reports
        exactly these. *relpath* is relative to `output_dir(model)` and uses
        `/`. The `module` layout is one entry, today's module, so the legacy
        output is literally `module_sections`.

        Entries are in file order, but an `emit` may be called in any order:
        the components section is rendered first (memoised) whichever file
        asks for it, because the Protocol and the helper demand are read off
        its text.
        """
        if self.layout == "module":
            return [(self.file_name(model), list(self.module_sections(model)))]
        files = [("__init__.py", [("banner", self.emit_banner),
                                  ("exports", self.emit_init_exports)]),
                 ("py.typed", [("marker", lambda m: "")])]
        for rel, what, body in self._code_files(model):
            secs: List[Tuple[str, Any]] = []
            secs.append(("header", lambda m, what=what, secs=secs:
                         f'"""{what}"""' if self._code_text(secs, m).strip()
                         else ""))
            if not rel.endswith("__init__.py"):     # a re-export imports itself
                secs.append(("imports", lambda m, rel=rel, secs=secs:
                             self.emit_file_imports(rel, secs, m)))
            secs += body
            files.append((rel, secs))
        return files

    @overridable(since="0.6.0", stability="provisional")
    def insert_module(self, modules, after: str, relpath: str,
                      sections) -> List[Tuple[str, Sequence[Tuple[str, Any]]]]:
        """A copy of *modules* (a `package_modules` list) with the file
        `(relpath, sections)` placed right after the entry *after*.

        Raises `KeyError`, naming the files there are, when *after* is not
        in the list, and `ValueError` when *relpath* already is: a second
        entry for one path would silently overwrite the first.
        """
        rels = [rel for rel, _ in modules]
        if after not in rels:
            raise KeyError(f"no file {after!r} in the package; it has: "
                           + ", ".join(repr(r) for r in rels))
        if relpath in rels:
            raise ValueError(f"the package already has a file {relpath!r}")
        out = list(modules)
        out.insert(rels.index(after) + 1, (relpath, list(sections)))
        return out

    #: Sections of a package file that are not its code: what the imports
    #: are decided from is everything else.
    _PLUMBING = ("header", "imports")

    def _code_files(self, model) -> List[Tuple[str, str, List[Tuple[str, Any]]]]:
        """`[(relpath, docstring, [(section, emit)])]` -- the package's code
        files, IN IMPORT ORDER: a file imports at run time only from files
        before it (`pkg_imports.sibling_imports`)."""
        pkg = self.module_name(model)
        out = [("types.py", f"Enums and structs of `{pkg}`.",
                [("api_types", self.emit_package_types)])]
        mods = self._regs_modules(model)
        for mod, (_vs, gts) in mods.items():
            out.append((f"regs/{mod}.py",
                        "Register value and group classes." if gts
                        else "Register value classes.",
                        [("value_types", lambda m, mod=mod:
                          self.emit_regs_module(mod, m)),
                         ("group_classes", lambda m, mod=mod:
                          self.emit_regs_groups(mod, m))]))
        if mods:
            out.append(("regs/__init__.py",
                        "Register value and group classes."
                        if any(g for _v, g in mods.values())
                        else "Register value classes.",
                        [("exports", self.emit_regs_init)]))
        out += [
            ("api.py", "The import API: what the platform supplies.",
             [("import_api", self.emit_import_api)]),
            ("functions.py", "Package functions the model calls.",
             [("functions", self.emit_functions)]),
            ("executors.py", "The default executor: the platform.",
             [("executors", self.emit_executors)]),
        ]
        # One module per class, base before derived and children before
        # parents (`_class_nodes`), so every class a module needs at load
        # time comes from a file before it.
        nodes = self._class_nodes(model)
        names = [getattr(n.dtype, "name", "") for n in nodes]
        mods = component_modules(names)
        for i, name in enumerate(names):
            out.append((f"{mods[name]}.py",
                        f"Component `{name}`.",
                        [("component", lambda m, i=i:
                          self._component_texts(m)[i])]))
        return out

    def output_dir(self, model) -> Path:
        """Where `package_modules`' relpaths are rooted: `out_dir` for the
        module layout, the package folder `out_dir/<pkg>` for the package
        layout."""
        if self.layout == "module":
            return model.out_dir
        return Path(model.out_dir) / self.module_name(model)

    def emit_file(self, sections, model) -> str:
        """One file: its sections, in order, each with its own blank. A file
        whose sections are all empty is empty."""
        out: List[str] = []
        for _, emit in sections:
            text = emit(model)
            if text:
                out.append(text.rstrip("\n"))
        return "\n\n\n".join(out) + "\n" if out else ""

    # -- package layout --------------------------------------------------------

    def _code_text(self, sections, model) -> str:
        """A package file's code: its sections other than `_PLUMBING`."""
        return "\n\n\n".join(emit(model) for name, emit in sections
                              if name not in self._PLUMBING)

    def _producers(self, model) -> List[Tuple[str, List[str]]]:
        """`[(relpath, names defined)]` of the package's code files, in
        package order. A re-exporting `__init__.py` defines nothing."""
        return [(rel, pki.names_defined(self._code_text(secs, model)))
                for rel, secs in self.package_modules(model)
                if rel.endswith(".py") and not rel.endswith("__init__.py")]

    def emit_file_imports(self, rel, sections, model) -> str:
        """What file *rel* imports: from `_rt` and from the package's other
        files, exactly the names its code uses (`pkg_imports`). Empty for a
        file with no code, so that file is not written."""
        text = self._code_text(sections, model)
        if not text.strip():
            return ""
        used = pki.names_used(text)
        own = set(pki.names_defined(text))
        lines = ["from __future__ import annotations"]
        now, later = pki.sibling_imports(rel, used, own,
                                         self._producers(model))
        for alias, arel, name in self._import_aliases(rel, model):
            if alias in used:
                now += pki.from_import(pki.module_ref(rel, arel),
                                       [f"{name} as {alias}"])
        typing = [n for n in ("Protocol", "runtime_checkable")
                  if n in used and n not in own]
        if later:
            typing.insert(0, "TYPE_CHECKING")
        if typing:
            lines += ["", f"from typing import {', '.join(typing)}"]
        rt = pki.rt_import(rel, used - own, pki.rt_aliases(self.await_style))
        if rt or now:
            lines.append("")
        lines += rt + now
        if later:
            lines += ["", "if TYPE_CHECKING:"] + later
        return "\n".join(lines)

    def emit_package_types(self, model) -> str:
        """`types.py`: `emit_api_types` without the struct base, which the
        package imports from `_rt`."""
        return "\n".join(api.lower_api_types(
            model, self._default_of(model), with_base=False)).rstrip()

    def _regs_groups(self, model) -> Dict[str, List[Any]]:
        """`{regs module: [value struct]}`, keyed by the PSS package of the
        struct's qualified name (`naming.regs_module`), first-use order."""
        out: Dict[str, List[Any]] = {}
        seen = set()
        for s in model.value_structs:
            if id(s) in seen:
                continue
            seen.add(id(s))
            out.setdefault(regs_module(_pss_package(s)), []).append(s)
        return out

    def _regs_modules(self, model) -> Dict[str, Tuple[List[Any], List[Any]]]:
        """`{regs module: ([value struct], [group type])}`. Group types are
        every component's `reg_layout.reachable_group_types`, children first,
        each in the module of its PSS package (`naming.regs_module`).

        Modules are in first-use order, except that one whose group classes
        use another's classes comes after it: a `regs/` module imports at run
        time only from modules before it. A cycle between PSS packages is
        refused."""
        hit = getattr(self, "_regs_memo", None)
        if hit is not None and hit[0] is model:
            return hit[1]
        table: Dict[str, Tuple[List[Any], List[Any]]] = {
            mod: (vs, []) for mod, vs in self._regs_groups(model).items()}
        home: Dict[int, str] = {}
        seen = set()
        for comp in model.comp_dtypes:
            for g in reachable_group_types(comp):
                if id(g) in seen:
                    continue
                seen.add(id(g))
                mod = regs_module(_pss_package(g))
                home[id(g)] = mod
                table.setdefault(mod, ([], []))[1].append(g)
        for mod, (vs, _g) in table.items():
            for s in vs:
                home[id(s)] = mod
        deps: Dict[str, List[str]] = {mod: [] for mod in table}
        for mod, (_vs, gts) in table.items():
            for g in gts:
                for c in group_layout(g):
                    used = c.dtype if c.kind == "group" else c.value_struct
                    other = home.get(id(used)) if used is not None else None
                    if other and other != mod and other not in deps[mod]:
                        deps[mod].append(other)
        order: List[str] = []
        state: Dict[str, int] = {}

        def visit(mod, chain):
            if state.get(mod) == 2:
                return
            if state.get(mod) == 1:
                cyc = chain[chain.index(mod):] + [mod]
                raise Refusal(
                    "register groups of PSS packages "
                    + " -> ".join(cyc) + " contain each other in a cycle; "
                    "the Python package needs the groups of one PSS package "
                    "not to depend, through others, on that package",
                    *table[mod][1][:1])
            state[mod] = 1
            for d in deps[mod]:
                visit(d, chain + [mod])
            state[mod] = 2
            order.append(mod)

        for mod in table:
            visit(mod, [])
        out = {mod: table[mod] for mod in order}
        self._regs_memo = (model, out)
        return out

    def _regs_aliases(self, model) -> Dict[str, Dict[int, Tuple[str, str, str]]]:
        """`{regs module: {id(dtype): (alias, home module, class name)}}`:
        the classes of another PSS package's module that a module's group
        classes use under a name it defines too, or that two other modules
        define (two PSS packages each with a `cfg_c`). Those are imported as
        `from .<home> import <name> as _<home>_<name>`; every other class
        by its plain name."""
        hit = getattr(self, "_aliases_memo", None)
        if hit is not None and hit[0] is model:
            return hit[1]
        mods = self._regs_modules(model)
        home: Dict[int, str] = {}
        for mod, (vs, gts) in mods.items():
            for d in list(vs) + list(gts):
                home[id(d)] = mod

        def name_of(d):
            return (reg.group_class_name(d) if d in mods[home[id(d)]][1]
                    else reg.value_class_name(d))
        out: Dict[str, Dict[int, Tuple[str, str, str]]] = {}
        for mod, (vs, gts) in mods.items():
            own = {name_of(d) for d in list(vs) + list(gts)}
            used: Dict[int, Any] = {}
            for g in gts:
                for c in group_layout(g):
                    d = c.dtype if c.kind == "group" else c.value_struct
                    if d is not None and home.get(id(d), mod) != mod:
                        used[id(d)] = d
            homes: Dict[str, set] = {}
            for d in used.values():
                homes.setdefault(name_of(d), set()).add(home[id(d)])
            for i, d in used.items():
                n = name_of(d)
                if n in own or len(homes[n]) > 1:
                    out.setdefault(mod, {})[i] = (
                        f"_{home[i]}_{n}", home[i], n)
        self._aliases_memo = (model, out)
        return out

    def _import_aliases(self, rel, model) -> List[Tuple[str, str, str]]:
        """`[(alias, relpath, name)]` file *rel* imports under an alias
        (`_regs_aliases`); empty for every file but a `regs/` module."""
        if not rel.startswith("regs/"):
            return []
        got = self._regs_aliases(model).get(PurePosixPath(rel).stem, {})
        return [(a, f"regs/{h}.py", n) for a, h, n in got.values()]

    def emit_regs_groups(self, mod, model) -> str:
        """`regs/<mod>.py`: the register-group classes of one PSS package,
        children first (`lower_reg_model.emit_group_class`)."""
        gts = self._regs_modules(model).get(mod, ([], []))[1]
        al = self._regs_aliases(model).get(mod, {})

        def ref(d):
            return al[id(d)][0] if id(d) in al else None
        return "\n\n\n".join(reg.emit_group_class(g, ref=ref) for g in gts)

    def emit_regs_module(self, mod, model) -> str:
        """`regs/<mod>.py`: the value classes of one PSS package."""
        return "\n\n\n".join(
            reg.emit_value_class(s, self._default_of(model))
            for s in self._regs_groups(model).get(mod, []))

    def _regs_shared_names(self, model) -> set:
        """Class names more than one `regs/` module defines (two PSS packages
        each with a `cfg_c`): re-exported by neither, so `regs.cfg_c` is not
        one of them at random; each is `regs.<pkg>.cfg_c`."""
        seen: Dict[str, int] = {}
        for structs, gts in self._regs_modules(model).values():
            for n in set([reg.value_class_name(s) for s in structs]
                         + [reg.group_class_name(g) for g in gts]):
                seen[n] = seen.get(n, 0) + 1
        return {n for n, k in seen.items() if k > 1}

    def emit_regs_init(self, model) -> str:
        """`regs/__init__.py`: re-exports every value and group class whose
        name one module alone defines (`_regs_shared_names`)."""
        names: List[str] = []
        lines: List[str] = []
        shared = self._regs_shared_names(model)
        for mod, (structs, gts) in self._regs_modules(model).items():
            got = [n for n in ([reg.value_class_name(s) for s in structs]
                               + [reg.group_class_name(g) for g in gts])
                   if n not in shared]
            if not got:
                continue
            lines += pki.from_import(f".{mod}", got)
            names += got
        return "\n".join(lines + ["", ""] + reg.tuple_lines(
            "__all__", names, ""))

    @overridable(since="0.6.0", stability="provisional")
    def init_exports(self, model) -> List[Tuple[str, str]]:
        """`[(module relpath, name)]` the package's `__init__.py` imports
        and lists in `__all__`: the root class, the import-API Protocol and
        every enum, struct and register value class. A derived target
        extends this list (`super()` plus its own pairs); each pair becomes
        `from .<module> import <name>`, in list order."""
        files = dict(self._producers(model))
        root = class_name((getattr(model.root, "name", "") or "")
                          .split("::")[-1])
        out = [(rel, root) for rel, defs in files.items() if root in defs]
        out.append(("api.py", impapi.import_api_name(model)))
        out += [("types.py", n) for n in files.get("types.py", [])]
        shared = self._regs_shared_names(model)
        out += [("regs/__init__.py", reg.value_class_name(s))
                for g in self._regs_groups(model).values() for s in g
                if reg.value_class_name(s) not in shared]
        return out

    def emit_init_exports(self, model) -> str:
        """The `__init__.py` imports of `init_exports`, and `__all__`."""
        by_mod: Dict[str, List[str]] = {}
        for rel, name in self.init_exports(model):
            by_mod.setdefault(rel, []).append(name)
        lines: List[str] = []
        for rel, names in by_mod.items():
            lines += pki.from_import(pki.module_ref("__init__.py", rel), names)
        names = [n for _, n in self.init_exports(model)]
        return "\n".join(lines + ["", ""] + reg.tuple_lines(
            "__all__", names, ""))

    def emit_module(self, model) -> str:
        """The whole module (`module` layout): `module_sections`, joined."""
        return self.emit_file(self.module_sections(model), model)

    def sections(self, model) -> Dict[str, str]:
        """`{"<file>:<section>": text}`. Nothing is written.

        What the differential test helper compares. Attributing a change to the
        section that produced it turns "the module changed" into "the
        `components` section changed", which is a claim an extension author can
        declare in advance. *file* is the path relative to `out_dir`.
        """
        base = self._out_prefix(model)
        return {f"{base}{rel}:{sec}": emit(model)
                for rel, secs in self.package_modules(model)
                for sec, emit in secs}

    def _out_prefix(self, model) -> str:
        """`output_dir` relative to `out_dir`, as a `/`-ended prefix."""
        rel = Path(self.output_dir(model)).relative_to(model.out_dir)
        return "" if str(rel) == "." else rel.as_posix() + "/"

    def module_name(self, model) -> str:
        """The generated module's (or package's) importable name.
        `--py-module` wins; a package name also avoids the standard library's
        (`naming.package_name`)."""
        root = getattr(model.root, "name", "op_model")
        if self.layout != "module":
            return package_name(root, self.module)
        return self.module or module_name(root)

    def file_name(self, model) -> str:
        return self.module_name(model) + ".py"

    # -- sections ------------------------------------------------------------

    def emit_banner(self, model) -> str:
        """The module docstring: what this is, what it needs, how to drive it.

        A docstring rather than a comment block, because Python has one and a
        generated module people `help()` should answer.
        """
        from ... import __version__

        root = (getattr(model.root, "name", "") or "").split("::")[-1]
        cls = class_name(root)
        ctor = model.ctor(model.root)
        op = self._first_operation(model)
        args = self._example_ctor_args(ctor)
        return "\n".join([
            f'"""Programming API for `{root}`, generated by pssc '
            f'{__version__} (op-model-py).',
            "",
            "DO NOT EDIT. Regenerate from the PSS model instead.",
            "",
            f"The platform seam is `{impapi.import_api_name(model)}` below: a "
            "PROTOCOL, not a",
            "base class. Pass any object with those methods -- nothing has to",
        ] + ([
            "inherit anything. `pssc_rt.py`, copied beside this file, ships a",
            "stub to bring the model up on and a `check_import_api()` that",
            "reports what an object is missing.",
        ] if self.layout == "module" else [
            "inherit anything. `_rt`, inside this package, ships a stub to",
            "bring the model up on and a `check_import_api()` that reports",
            "what an object is missing.",
        ]) + [
            "",
        ] + self._usage(model, cls, args, op) + ['"""'])

    def _example_ctor_args(self, ctor) -> List[str]:
        """VALUES for the banner's snippet, not the parameter names.

        The snippet has to run, and a line reading `WbDma(MemoryBus(), base)`
        does not: `base` is a name nothing in the snippet defines. The address
        handle gets a plausible one and everything else gets zero -- neither is
        a claim about the device, which is why the snippet stops at construction
        unless there is a no-argument operation to call.
        """
        if ctor is None:
            return []
        addr = self._addr_arg(ctor)
        return ["0x1000" if mangle(a.arg) == addr else "0"
                for a in ctor.args.args]

    def _usage(self, model, cls, args, op) -> List[str]:
        """The runnable snippet in the banner.

        RUNNABLE AS WRITTEN, against the runtime this generation copies beside
        the module -- there is a test that executes it. A usage example that
        was true when it was written and is not now is worse than none, and the
        async form is exactly where that would happen: it needs a different
        import, a different stub and an event loop to be in.
        """
        mod = self.module_name(model)
        rt, rt_async = (("pssc_rt", "pssc_rt_async") if self.layout == "module"
                        else (f"{mod}._rt", f"{mod}._rt"))
        if self.await_style != "async":
            return [
                f"    from {mod} import {cls}",
                f"    from {rt} import MemoryBus",
                "",
                f"    dut = {cls}(MemoryBus(), {', '.join(args)})",
            ] + ([f"    dut.{op}()"] if op else [])
        return [
            "    import asyncio",
            f"    from {mod} import {cls}",
            f"    from {rt_async} import AsyncMemoryBus",
            "",
            "    async def main():",
            f"        dut = {cls}(AsyncMemoryBus(), {', '.join(args)})",
        ] + ([f"        await dut.{op}()"] if op else ["        pass"]) + [
            "",
            "    asyncio.run(main())",
        ]

    def _first_operation(self, model):
        """A no-argument operation of the root, for the banner. Or ``None``.

        No-argument, because the snippet has to RUN and this file cannot invent
        a plausible value for `cfg`. A model whose root operations all take
        arguments gets a snippet that constructs and stops there, which is
        still true.
        """
        for fn in model.operations(model.root):
            if not fn.args.args:
                return mangle(fn.name)
        return None

    def emit_runtime_imports(self, model) -> str:
        """The module's imports: the standard library, then `pssc_rt` if needed.

        The invariant this section exists to keep is NOTHING FROM OUTSIDE THE
        STANDARD LIBRARY unless the model declares channels. A generated driver
        gets copied onto a lab machine, and a single file that runs there with
        no install step is worth more than any convenience an import would buy.

        `typing` and `__future__` are not an exception to that -- they ship with
        the interpreter. What is excluded is `pssc_rt`, and a model with
        channels needs its `Chan1` and says so.
        """
        lines = [
            "# Annotations are strings (PEP 563): the import API below names",
            "# classes this module defines further down, and a forward",
            "# reference costs nothing at run time.",
            "from __future__ import annotations",
            "",
            "from typing import Protocol, runtime_checkable",
        ]
        if any(model.channels(n.dtype) for n in model.components):
            # WHICH runtime depends on the form, and the difference is the one
            # thing the two forms genuinely disagree about: `get()`/`put()`
            # suspend, so the sync channel raises on them and the async one
            # waits.
            mod = ("pssc_rt_async" if self.await_style == "async"
                   else "pssc_rt")
            lines += [
                "",
                "# This model declares channels, so it needs the shipped",
                "# depth-1 channel. Everything else in this module stands"
                " alone.",
                f"from {mod} import Chan1",
            ]
        return "\n".join(lines)

    def emit_import_api(self, model) -> str:
        """The `<Root>ImportApi` Protocol -- what the platform must supply.

        Under `reg_api == "objects"` the members are what rendering recorded
        (`import_demand`). The legacy `methods` output keeps reading them off
        the components section's own text (`lower_import_api.imports_used`);
        `tests/unit/test_py_import_demand.py` holds the two in step.
        """
        if self.reg_api == "objects":
            used = self.import_demand(model)
        else:
            used = impapi.imports_used(self._bodies_text(model))
        rt = ("pssc_rt" if self.layout == "module"
              else f"{self.module_name(model)}._rt")
        return "\n".join(impapi.lower_import_api(
            model, await_style=self.await_style, used=used, rt=rt))

    def emit_api_types(self, model) -> str:
        return "\n".join(api.lower_api_types(
            model, self._default_of(model))).rstrip()

    def emit_value_types(self, model) -> str:
        return "\n\n\n".join(reg.lower_value_classes(
            model, self._default_of(model))).rstrip()

    def _default_of(self, model):
        """`field -> text`: a struct field's default, rendered the way a
        component field's is (`_initial_value`)."""
        be = self._initializer_emitter(_NO_COMPONENT, model)
        return lambda f: self._initial_value(f, be)

    def _initializer_emitter(self, comp, model):
        """An emitter for constant initializers in the scope of *comp*."""
        be = self.ctor_emitter_cls(_INITIALIZERS, comp, model,
                                   imports=model.imports,
                                   ctor_names=model.ctor_names,
                                   await_style=self.await_style,
                                   pkg_async=self._pkg_async(model))
        be.demand = self._demand(model)
        return be

    def emit_formatting(self, model) -> str:
        """`_pss_fmt`, the PSS string formatter -- only if a message uses it.

        Carried by the module rather than imported, for the same reason as the
        value base classes: the module runs where it is copied. Its source is
        `pss_format.py`, which the generator also uses to check each format, so
        what is checked and what runs are one piece of code. Decided from the
        generated bodies' own text, as the import API's demand is.
        """
        if "_pss_fmt(" not in self._bodies_text(model):
            return ""
        from .pss_format import inline_source
        return ("# ----- PSS string formatting (LRM 21.1.1) for message(). "
                "-----\n\n" + inline_source())

    def emit_integers(self, model) -> str:
        """The PSS integer helpers the bodies call (`pss_int.py`) -- only
        those, so a model whose arithmetic Python's operators already spell
        carries none. Decided from the generated text, as `_pss_fmt` is."""
        from .pss_int import HELPERS, inline_source
        text = self._bodies_text(model)
        used = [n for n in HELPERS if f"{n}(" in text]
        if not used:
            return ""
        return ("# ----- PSS integer arithmetic (LRM 8.5.1, 8.7). -----\n\n"
                + inline_source(used))

    def emit_strings(self, model) -> str:
        """The PSS string-method helpers the bodies call (`pss_str.py`) --
        only those, decided from the generated text as `_pss_fmt` is."""
        from .pss_str import HELPERS, inline_source
        text = self._bodies_text(model)
        used = [n for n in HELPERS if f"{n}(" in text]
        if not used:
            return ""
        return ("# ----- PSS string methods (LRM 7.6.3). -----\n\n"
                + inline_source(used))

    def emit_errors(self, model) -> str:
        """`PssError`/`PssFatal` and the two calls that raise them -- only if
        a body reports an error: `error()`, `fatal()` (LRM 21.3) or a
        `match` nothing matched (20.7.10 g). Carried by the module, as the
        formatter is; the platform catches `PssError` (and so `PssFatal`)."""
        text = self._bodies_text(model)
        if "_pss_error(" not in text and "_pss_fatal(" not in text:
            return ""
        return _ERRORS_SOURCE

    def emit_components(self, model) -> str:
        """One class per component, CHILDREN FIRST.

        Python resolves a name at call time, so the order is not a requirement
        the way C's is. It is `model.components` anyway, because that is the
        order every other backend emits in and a reader comparing two generated
        languages should not have to account for a difference that means
        nothing.
        """
        return self._components_text(model)

    def _demand(self, model) -> "impapi.ImportDemand":
        """The `ImportDemand` the emitters of *model* record into. Kept per
        model for as long as its rendered text is (`_components_memo`): the
        text is rendered once, so the demand is recorded once."""
        memo = self.__dict__.setdefault("_demand_memo", {})
        if id(model) not in memo:
            memo[id(model)] = impapi.ImportDemand()
        return memo[id(model)]

    def import_demand(self, model) -> "impapi.ImportDemand":
        """Every member the generated code calls on the import API, decided
        from what was rendered rather than from its text (plan 6.4).

        The bodies are rendered first (memoised), which records their seam
        calls; then each register of every group type a component reaches
        adds its primitive -- on the seam, or on the executor in a model with
        executors -- and the primitives `_PssDefaultExecutor` defines are
        added, since it calls the seam for them."""
        d = self._demand(model)
        self.emit_functions(model)
        self._components_text(model)
        via = xtr.has_executors(model)
        seen = set()
        for comp in model.comp_dtypes:
            for g in reachable_group_types(comp):
                if id(g) not in seen:
                    seen.add(id(g))
                    d.add_registers(group_layout(g), via_executor=via)
        if via:
            d.update(self._default_primitives(model))
        return d

    def _default_primitives(self, model) -> List[str]:
        """The primitives `_PssDefaultExecutor` defines, from the demand: one
        called through an executor that can reach the default
        (`executors.default_reachable`), or called as `super().<p>(`."""
        d = self._demand(model)
        return [p for p in xtr.PRIMITIVES
                if (p in d.executor and xtr.default_reachable(model, p))
                or p in d.super_]

    def _bodies_text(self, model) -> str:
        """Everything that renders a PSS body: package functions, the default
        executor and components. What the import API and the formatter are
        derived from."""
        return (self.emit_functions(model) + "\n" + self.emit_executors(model)
                + "\n" + self._components_text(model))

    # -- executors -----------------------------------------------------------

    def emit_executors(self, model) -> str:
        """`_PssDefaultExecutor`: the memory primitives' default
        implementation, which is the platform (LRM 21.13.9.5).

        Only for a model with an executor (`executors.has_executors`); every
        other model calls the seam directly, as it always has. A component
        with no executor is bound to an instance of this class, and every
        executor class DERIVES from it, so a primitive an executor does not
        override reaches the platform by ordinary method lookup.

        It defines the primitives a delegated call can actually reach it with
        and no others -- decided from the bodies' text, as the import API's
        demand is, and narrowed by `executors.default_reachable` -- so the
        platform is asked for nothing the model does not do. A root that
        assigns an executor overriding every primitive it uses needs none.
        """
        if not xtr.has_executors(model):
            return ""
        if self.reg_api == "objects":
            self.import_demand(model)
            used = self._default_primitives(model)
        else:
            used = self._default_primitives_text(model)
        return self._default_executor(model, used)

    def _default_primitives_text(self, model) -> List[str]:
        """`_default_primitives`, read off the generated text: the legacy
        (`reg_api == "methods"`) rule."""
        text = self.emit_functions(model) + "\n" + self._components_text(model)
        # Called through an executor and able to reach the default
        # (`executors.default_reachable`), or called as the default outright.
        used = [p for p in xtr.PRIMITIVES
                if (f".{EXECUTOR_ATTR}.{p}(" in text
                    and xtr.default_reachable(model, p))
                or f"{DEFAULT_EXECUTOR}.{p}(" in text
                # `super().read32(...)` in an executor: its base's, which may
                # be this class (a user executor's base may be too, and then
                # the method is simply not reached).
                or f"super().{p}(" in text]
        return used

    def _default_executor(self, model, used) -> str:
        """`_PssDefaultExecutor`, defining the primitives *used*."""
        d = def_kw(self.await_style)
        aw = "await " if is_async(self.await_style) else ""
        lines = [
            f"class {DEFAULT_EXECUTOR}(object):",
            '    """The memory primitives with no override: the platform.',
            "",
            "    A component with no executor is bound to one of these, and "
            "every",
            "    executor class derives from it (LRM 21.7.2.6, 21.13.9.5). The",
            "    descriptor is not passed on: 21.13.9 lets a tool ignore it "
            "when it",
            '    maps a primitive directly.',
            '    """',
            "",
            f"    def __init__(self, {IMPORTS_PARAM}: "
            f"{impapi.import_api_name(model)}):",
            f"        self.{IMPORTS_ATTR} = {IMPORTS_PARAM}",
        ]
        for p in used:
            direction, _ = xtr.PRIMITIVES[p]
            if direction == "read":
                lines += ["", f"    {d} {p}(self, hndl, desc):",
                          f"        return {aw}self.{IMPORTS_ATTR}.{p}(hndl)"]
            else:
                lines += ["", f"    {d} {p}(self, hndl, data, desc):",
                          f"        {aw}self.{IMPORTS_ATTR}.{p}(hndl, data)"]
        return "\n".join(lines)

    # -- package-scope functions ---------------------------------------------

    def emit_functions(self, model) -> str:
        """The package-scope functions the model calls (`pkg_functions.py`),
        as module-level functions, in first-reached order."""
        return self._functions(model)[1]

    def emit_function(self, fn, model, pkg_async) -> Tuple[List[str], bool]:
        """One package function, and whether its body awaits anything.

        Its first parameter is the CALLING component, named `self` because
        the body is rendered by the same emitter as an operation's and reaches
        the platform the same way, through `self._imports`. It reads nothing
        else from it: a package function has no component (LRM 22.2).
        """
        params = ["self"]
        args = list(fn.args.args) if fn.args else []
        defaults = list(getattr(fn.args, "defaults", None) or [])
        first_dflt = len(args) - len(defaults)
        be = self.body_emitter_cls(fn, _NO_COMPONENT, model,
                                   imports=model.imports,
                                   ctor_names=model.ctor_names,
                                   await_style=self.await_style,
                                   pkg_async=pkg_async)
        be.line_directives = self.line_directives
        be.demand = self._demand(model)
        for i, a in enumerate(args):
            p = mangle(a.arg)
            if i >= first_dflt:
                p += f"={be.expr(defaults[i - first_dflt])}"
            params.append(p)
        body = be.emit(fn.body, 1)
        kw = "async def" if id(fn) in pkg_async else "def"
        lines = [f"{kw} {lp.pkg_function_name(fn)}({', '.join(params)}):"]
        lines += reg._docstring(getattr(fn, "doc", None), "    ") or [
            f'    """Package function `{pf.qualified_name(fn)}`."""']
        return lines + body, be.awaited_any

    def _pkg_async(self, model) -> frozenset:
        """`id()`s of the package functions that are `async def` here."""
        return self._functions(model)[0]

    def _functions(self, model) -> Tuple[frozenset, str]:
        """Colour, then render, the package functions.

        Sync form: none is coloured. Async form: a `target function` is, for
        the reason every operation is (`emit_operation`); an unqualified one
        is exactly when its body awaits -- directly, or by calling one that
        does. That is a fixed point, since a function can call itself: start
        from the `target` ones, re-render, add each body that now awaits,
        until nothing changes.
        """
        key = id(model)
        if key not in self._functions_memo:
            fns = list(model.functions)
            col = frozenset()
            if self.await_style == "async":
                col = frozenset(id(f) for f in fns
                                if getattr(f, "is_target", False))
                while True:
                    grown = col | {id(f) for f in fns
                                   if self.emit_function(f, model, col)[1]}
                    if grown == col:
                        break
                    col = frozenset(grown)
            text = ""
            if fns:
                text = ("# ----- Package functions the model calls. -----\n\n"
                        + "\n\n\n".join(
                            "\n".join(self.emit_function(f, model, col)[0])
                            for f in fns))
            self._functions_memo[key] = (col, text)
        return self._functions_memo[key]

    def _components_text(self, model) -> str:
        return "\n\n\n".join(self._component_texts(model))

    def _component_texts(self, model) -> List[str]:
        """`emit_component` of each of `_class_nodes`, rendered once."""
        key = id(model)
        if key not in self._components_memo:
            self._components_memo[key] = [
                self.emit_component(node, model)
                for node in self._class_nodes(model)]
        return self._components_memo[key]

    @staticmethod
    def _class_nodes(model) -> List[Any]:
        """A node per class to emit: the tree's, plus base classes nothing
        instantiates (`OpModel.classes`), each base before its subclasses --
        Python evaluates `class Der(Base)` when the module loads."""
        import types
        by_type = {}
        for n in model.components:
            by_type.setdefault(id(n.dtype), n)
        classes = getattr(model, "classes", None) or [
            n.dtype for n in model.components]
        return [by_type.get(id(c)) or types.SimpleNamespace(dtype=c)
                for c in classes]

    # -- one component -------------------------------------------------------

    def emit_component(self, node, model) -> str:
        """One component class: constructor, register accessors, operations."""
        comp = node.dtype
        if ci.in_hierarchy(model.ctx, comp):
            return self.emit_hier_component(node, model)
        name = class_name(getattr(comp, "name", ""))
        base = (DEFAULT_EXECUTOR if xtr.is_executor(comp, self._tm(model))
                else "object")
        lines = [f"class {name}({base}):"]
        lines += reg._docstring(getattr(comp, "doc", None), "    ") or [
            f'    """Programming API for `{getattr(comp, "name", name)}`."""']
        lines.append("")
        lines += self.emit_constructor(node, model)
        init = self.emit_init(node, model)
        if init:
            lines.append("")
            lines += init
        for fn in model.super_blocks(comp):
            lines.append("")
            lines += self.emit_super_block(fn, comp, model)
        bind = self.emit_bind(node, model)
        if bind:
            lines.append("")
            lines += bind
        # Under `reg_api == "objects"` bodies call the group objects instead.
        accs = [] if self.reg_api == "objects" else reg.lower_accessors(
            comp, self.await_style, desc=self._delegated_desc(model))
        if accs:
            lines.append("")
            lines.append("    # ----- Register accessors, offsets folded. -----")
            lines += accs
        subs = self.emit_sub_accessors(comp)
        if subs:
            lines.append("")
            lines += subs
        for fn in model.operations(comp):
            lines.append("")
            lines += self.emit_operation(fn, comp, model)
        for fn in model.solve_functions(comp):
            lines.append("")
            lines += self.emit_solve_function(fn, comp, model)
        for entry in model.entries_of(comp):
            lines.append("")
            lines += self.emit_entry(entry, comp, model)
        return "\n".join(lines)

    # -- component inheritance, rendered natively -----------------------------

    @staticmethod
    def _declared(model, comp):
        """``(base, fields, functions)`` as *comp* DECLARES them: its base
        component (or None) and its own members, `super` intact
        (`comp_inherit.declared`)."""
        dec = ci.declared(model.ctx, comp)
        if dec is None:
            return (None, list(getattr(comp, "fields", None) or []),
                    list(getattr(comp, "functions", None) or []))
        return dec.base, list(dec.fields), list(dec.functions)

    def _data_names(self, model, comp) -> List[str]:
        view = self._view(self._declared(model, comp)[1])
        return [f.name for f in self._data_members(view)]

    @staticmethod
    def _view(fields):
        """A component-shaped object holding just *fields*, for the member
        walks (`sub_components`, `channel_fields`, ...) over declared ones."""
        import types
        return types.SimpleNamespace(fields=list(fields), functions=[],
                                     name="", super=None)

    def _chain(self, model, comp) -> List[Any]:
        out = []
        while comp is not None and all(comp is not c for c in out):
            out.append(comp)
            comp = self._declared(model, comp)[0]
        return out

    def _contested(self, model, decl, name) -> bool:
        """Is data field *name* declared both by *decl* and by another class
        on a line of inheritance through it? Then each lives under its own
        attribute (`naming.field_storage`)."""
        if any(name in self._data_names(model, c)
               for c in self._chain(model, decl)[1:]):
            return True
        return any(c is not decl and any(decl is x for x in self._chain(model, c))
                   and name in self._data_names(model, c)
                   for c in getattr(model, "classes", ()) or ())

    def _storage_map(self, model, comp) -> Dict[str, str]:
        """``{field: attribute}`` for every data field *comp* sees: the
        nearest declaration up its chain, under its own attribute when that
        name is contested."""
        out: Dict[str, str] = {}
        for c in self._chain(model, comp):
            for n in self._data_names(model, c):
                if n not in out:
                    out[n] = (field_storage(c.name, n)
                              if self._contested(model, c, n) else mangle(n))
        return out

    def emit_hier_component(self, node, model) -> str:
        """A component in an inheritance hierarchy, as a Python class derived
        from its base component's class (LRM 17.1, Table 27).

        It emits only what the component DECLARES; everything else is
        inherited by method resolution. Functions are virtual, as Python's
        methods are, and `super` is Python's `super()`. Construction is split
        so each class adds its part: `_pss_construct` (state, base's first)
        and `_pss_ctor` (the PSS constructor, which a derived one may shadow
        and reach with `super.initialize(...)`). Init blocks shadow per kind
        (`_pss_init_down`, `_pss_init_up`), and `super;` in one is the base's.
        A field a base and a derived class both declare is two fields
        (`naming.field_storage`), each read by its own class's code and
        exposed by a property.
        """
        comp = node.dtype
        tm = self._tm(model)
        base, own_fields, own_fns = self._declared(model, comp)
        view = self._view(own_fields)
        name = class_name(getattr(comp, "name", ""))
        if base is not None:
            parent = class_name(getattr(base, "name", ""))
        elif xtr.is_executor(comp, tm):
            parent = DEFAULT_EXECUTOR
        else:
            parent = "object"
        lines = [f"class {name}({parent}):"]
        lines += reg._docstring(getattr(comp, "doc", None), "    ") or [
            f'    """Programming API for `{getattr(comp, "name", name)}`."""']

        # -- __init__: the effective constructor's signature ----------------
        ctor = model.ctor(comp)
        cparams = [mangle(a.arg) for a in (ctor.args.args if ctor else [])]
        lines += ["", "    def __init__(" + ", ".join(
            ["self", f"{IMPORTS_PARAM}: {impapi.import_api_name(model)}"]
            + cparams) + "):",
            f"        self.{IMPORTS_ATTR} = {IMPORTS_PARAM}",
            f"        self.{CONSTRUCT_METHOD}()"]
        if ctor is not None:
            lines.append(f"        self.{CTOR_METHOD}({', '.join(cparams)})")
        if model.is_root(comp) and model.initializes(comp):
            lines.append(f"        self.{INIT_METHOD}()")
        if model.is_root(comp) and xtr.has_executors(model):
            lines.append(f"        self.{BIND_METHOD}("
                         f"{DEFAULT_EXECUTOR}(self.{IMPORTS_ATTR}))")

        # -- _pss_construct: this class's own state -------------------------
        lines += ["", f"    def {CONSTRUCT_METHOD}(self):"]
        if base is not None:
            lines.append(f"        super().{CONSTRUCT_METHOD}()")
        else:
            if xtr.has_executors(model):
                own = "self" if xtr.is_executor(comp, tm) else "None"
                lines.append(f"        self.{EXECUTOR_ATTR} = {own}")
        lines += self._bind_groups(view, model=model)
        for f in channel_fields(view):
            self._check_channel(f)
            arg = (f"self.{IMPORTS_ATTR}.event"
                   if self.await_style == "async" else "")
            lines.append(f"        self.{mangle(f.name)} = "
                         f"{_chan_value(f, arg)}")
        storage = self._storage_map(model, comp)
        init = self._initializer_emitter(comp, model)
        for f in self._data_members(view):
            lines.append(f"        self.{storage.get(f.name, mangle(f.name))}"
                         f" = {self._initial_value(f, init)}")
        for sub in sub_components(view):
            lines.append(f"        self.{mangle(sub.name)} = "
                         f"{self._sub_storage(sub, model)}")
        if lines[-1] == f"    def {CONSTRUCT_METHOD}(self):":
            lines.append("        pass")

        # -- _pss_ctor: the constructor this class declares -----------------
        own_ctor = next((f for f in own_fns
                         if model.func_kind(f) is FuncKind.CONSTRUCTOR), None)
        if own_ctor is not None:
            lines += ["", "    def " + CTOR_METHOD + "(" + ", ".join(
                ["self"] + [mangle(a.arg) for a in own_ctor.args.args])
                + "):"]
            # Every group it has, inherited ones included: a constructor that
            # shadows its base's does not run it (C++ binds the same way).
            body: List[str] = self._bind_groups(comp, own_ctor, model,
                                                others=False, build=False)
            be = self._emitter(self.ctor_emitter_cls, own_ctor, comp, model)
            body += be.stmts(own_ctor.body, 2)
            lines += _suite(body)
        elif base is not None and ctor is not None and \
                self._bind_groups(view):
            # The constructor is the base's; this class binds its own groups
            # after it.
            params = [mangle(a.arg) for a in ctor.args.args]
            lines += ["", "    def " + CTOR_METHOD + "(" + ", ".join(
                ["self"] + params) + "):",
                f"        super().{CTOR_METHOD}({', '.join(params)})"]
            lines += self._bind_groups(view, ctor, model, others=False,
                                      build=False)

        # -- init blocks: one method per kind this class declares -----------
        for kind in INIT_EXEC_KINDS:
            blocks = [f for f in own_fns if exec_kind(f) == kind]
            if not blocks:
                continue
            body = []
            for fn in blocks:
                body += self._init_body(fn, comp, model)
            lines += (["", f"    def {init_kind_method(kind)}(self):"]
                      + _suite(body))
        if model.initializes(comp):
            lines += ["", f"    def {INIT_METHOD}(self):"]
            if model.init_blocks(comp, "init_down"):
                lines.append(f"        self.{init_kind_method('init_down')}()")
            for sub in sub_components(comp):
                if not model.initializes(sub.dtype):
                    continue
                if self._sub_count(sub) is not None:
                    lines += [f"        for _c in self.{mangle(sub.name)}:",
                              f"            _c.{INIT_METHOD}()"]
                else:
                    lines.append(
                        f"        self.{mangle(sub.name)}.{INIT_METHOD}()")
            if model.init_blocks(comp, "init_up"):
                lines.append(f"        self.{init_kind_method('init_up')}()")
            if lines[-1].endswith(f"def {INIT_METHOD}(self):"):
                lines.append("        pass")
        bind = self.emit_bind(node, model)
        if bind:
            lines += [""] + bind

        # -- register accessors and sub-component access: its own ----------
        groups = {f.name for f in own_fields if field_is_reg_group(f)}
        accs = [] if self.reg_api == "objects" else reg.lower_accessors(
            comp, self.await_style, desc=self._delegated_desc(model),
            groups=groups)
        if accs:
            lines += ["", "    # ----- Register accessors, offsets folded. -----"]
            lines += accs
        subs = self.emit_sub_accessors(view)
        if subs:
            lines += [""] + subs

        # -- a field declared by a base and a derived class: a property -----
        for f in self._data_members(view):
            attr = storage.get(f.name, mangle(f.name))
            if attr == mangle(f.name):
                continue
            n = mangle(f.name)
            lines += ["", "    @property",
                      f"    def {n}(self):",
                      f"        return self.{attr}",
                      "", f"    @{n}.setter",
                      f"    def {n}(self, value):",
                      f"        self.{attr} = value"]

        # -- operations: those it declares ----------------------------------
        for fn in own_fns:
            if model.func_kind(fn) is FuncKind.EXPORT_OP:
                lines.append("")
                lines += self.emit_operation(fn, comp, model)
            elif model.func_kind(fn) is FuncKind.EXPORT_SOLVE:
                lines.append("")
                lines += self.emit_solve_function(fn, comp, model)
        for entry in model.entries_of(comp):
            lines.append("")
            lines += self.emit_entry(entry, comp, model)
        return "\n".join(lines)

    def emit_entry(self, entry, comp, model) -> List[str]:
        """An exported action, as a method of the component it runs in.

        No parameters and no result (`export_action.py`). Its body is the
        action's `exec body` in the component's scope, so it renders exactly
        as an operation does.
        """
        lines = self.emit_operation(entry.function, comp, model)
        lines.insert(1, f'        """Exported action `{entry.action}`."""')
        # The base actions' bodies its `super;` reaches, each a method of its
        # own so that its locals and a `return` stay its own.
        for fn in entry.supers:
            sup = self.emit_operation(fn, comp, model)
            sup.insert(1, f'        """`super;` of `{entry.action}`: the body '
                          f'of `{fn.metadata["super_of"]}`."""')
            lines += [""] + sup
        # The action's functions, each a private method (`AF_PREFIX`).
        for fn in entry.helpers:
            af = self.emit_operation(fn, comp, model)
            af.insert(1, f'        """Function `{fn.metadata["action_function"]}`'
                         f' of `{entry.action}`."""')
            lines += [""] + af
        return lines

    def emit_constructor(self, node, model) -> List[str]:
        """`__init__`: the import API, the base, the model's fields, the body.

        The base is bound HERE, from the constructor's first address-typed
        argument, and the model's own `regs.set_handle(...)` may then override
        it from the body below. Both exist because models legitimately do it
        both ways: the bundled example declares an empty constructor and says
        the binding is the generator's job, the WB DMA model states it itself,
        and emitting only one of the two breaks a working model.

        The first ADDRESS-TYPED argument, not the first argument:
        `initialize(int id, addr_handle_t bank)` would otherwise bind the base
        to the channel number.
        """
        comp = node.dtype
        ctor = model.ctor(comp)
        # ANNOTATED, and on every component class rather than only the root: a
        # sub-component is constructed with its parent's object, so the type it
        # takes is the same type. `_sub_ctor_call` passes `self._imports`
        # straight down, and an unannotated child would be the one place a
        # checker stopped following the seam.
        params = ["self", f"{IMPORTS_PARAM}: {impapi.import_api_name(model)}"] \
            + [mangle(a.arg) for a in (ctor.args.args if ctor else [])]
        lines = [f"    def __init__({', '.join(params)}):",
                 f"        self.{IMPORTS_ATTR} = {IMPORTS_PARAM}"]
        if xtr.has_executors(model):
            # Recorded by `set_executor` in an init block, and resolved over
            # the tree afterwards (`emit_bind`). An executor is its own.
            own = "self" if xtr.is_executor(comp, self._tm(model)) else "None"
            lines.append(f"        self.{EXECUTOR_ATTR} = {own}")
        # Each register group at 0 until its `set_handle` runs, except the one
        # the implicit binding gives the constructor's address
        # (`group_binding`).
        lines += self._bind_groups(comp, ctor, model)
        for f in channel_fields(comp):
            self._check_channel(f)
            # The async channel is built on the PLATFORM's event, not on one
            # this module picks. That is what lets the same generated model run
            # under `asyncio.run()` and inside a cocotb simulation -- see
            # `share/py/pssc_rt_async.py`.
            arg = (f"{IMPORTS_PARAM}.event" if self.await_style == "async"
                   else "")
            lines.append(f"        self.{mangle(f.name)} = "
                         f"{_chan_value(f, arg)}")
        init = self._initializer_emitter(comp, model)
        for f in self._data_members(comp):
            lines.append(f"        self.{mangle(f.name)} = "
                         f"{self._initial_value(f, init)}")
        for sub in sub_components(comp):
            lines.append(f"        self.{mangle(sub.name)} = "
                         f"{self._sub_storage(sub, model)}")
        if ctor is not None:
            be = self.ctor_emitter_cls(ctor, comp, model,
                                       imports=model.imports,
                                       ctor_names=model.ctor_names,
                                       await_style=self.await_style,
                                       pkg_async=self._pkg_async(model))
            be.line_directives = self.line_directives
            be.reg_objects = self.reg_api == "objects"
            be.demand = self._demand(model)
            lines += be.stmts(ctor.body, 2)
        if model.is_root(comp) and model.initializes(comp):
            # The tree is built; initialize it (`emit_init`).
            lines.append(f"        self.{INIT_METHOD}()")
        if model.is_root(comp) and xtr.has_executors(model):
            # Initialized; every `set_executor` has run. Resolve the rest.
            lines.append(f"        self.{BIND_METHOD}("
                         f"{DEFAULT_EXECUTOR}(self.{IMPORTS_ATTR}))")
        return lines

    def emit_bind(self, node, model) -> List[str]:
        """`_pss_bind`: this component's executor, then its subtree's.

        LRM 21.7.2.6: a component that assigned no executor gets its parent's,
        and one with no executor anywhere above it gets the default -- the
        platform. Run once, by the root, after `_pss_init`: an `init_up` may
        assign an executor after the children's blocks have run, so the
        answer is not known until the whole pass is over.
        """
        if not xtr.has_executors(model):
            return []
        comp = node.dtype
        lines = [f"    def {BIND_METHOD}(self, inherited):",
                 f"        if self.{EXECUTOR_ATTR} is None:",
                 f"            self.{EXECUTOR_ATTR} = inherited"]
        for sub in sub_components(comp):
            # A child whose constructor the model never called is still None
            # (`_sub_storage`): it has nothing to run, so nothing to bind.
            built = model.ctor(sub.dtype) is None
            call = f"{BIND_METHOD}(self.{EXECUTOR_ATTR})"
            if self._sub_count(sub) is not None:
                lines.append(f"        for _c in self.{mangle(sub.name)}:")
                lines += ([f"            _c.{call}"] if built else
                          ["            if _c is not None:",
                           f"                _c.{call}"])
            elif built:
                lines.append(f"        self.{mangle(sub.name)}.{call}")
            else:
                lines += [f"        if self.{mangle(sub.name)} is not None:",
                          f"            self.{mangle(sub.name)}.{call}"]
        return lines

    @staticmethod
    def _tm(model):
        return getattr(getattr(model, "ctx", None), "type_map", None) or {}

    def _delegated_desc(self, model):
        """The descriptor a register accessor passes to its executor, or None
        for a model without executors (the accessors call the seam)."""
        if not xtr.has_executors(model):
            return None
        tm = self._tm(model)
        return lp.default_value(xtr.mem_access_desc(tm), tm)

    def emit_init(self, node, model) -> List[str]:
        """`_pss_init`: this component's `exec init_down`, then each
        sub-component's `_pss_init`, then its `exec init_up`.

        That is the order LRM 20.1.2 requires -- a parent's init_down before
        any child's, a parent's init_up after every child's -- walked depth
        first, which 20.1.3 names as one of the legal orders. Sub-components go
        in declaration order and array elements by index; the LRM leaves
        siblings unordered, and a fixed order is one answer it allows.

        A separate pass rather than the tail of `__init__`, because a parent's
        init_down writes into its children (`s.a = 1`) and a child's runs after
        that: the whole tree has to exist before either does. The ROOT's
        constructor starts the pass once its tree is built.

        Empty -- no method -- for a subtree that declares no init blocks.
        """
        comp = node.dtype
        if not model.initializes(comp):
            return []
        lines = [f"    def {INIT_METHOD}(self):"]
        body: List[str] = []
        for fn in model.init_blocks(comp, "init_down"):
            body += self._init_body(fn, comp, model)
        for sub in sub_components(comp):
            if not model.initializes(sub.dtype):
                continue
            if self._sub_count(sub) is not None:
                body += [f"        for _c in self.{mangle(sub.name)}:",
                         f"            _c.{INIT_METHOD}()"]
            else:
                body.append(f"        self.{mangle(sub.name)}.{INIT_METHOD}()")
        for fn in model.init_blocks(comp, "init_up"):
            body += self._init_body(fn, comp, model)
        return lines + _suite(body)

    def emit_super_block(self, fn, comp, model) -> List[str]:
        """A base component's exec block, as the method `super;` calls."""
        return ([f"    def {mangle(fn.name)}(self):",
                 f'        """`super;`: `exec {exec_kind(fn)}` of '
                 f'`{fn.metadata.get("inherited_from", "?")}`."""']
                + self._init_body(fn, comp, model)[1:])

    def _init_body(self, fn, comp, model) -> List[str]:
        """An init block's statements. Solve context, like the constructor's
        body, so the constructor's emitter renders them."""
        be = self._emitter(self.ctor_emitter_cls, fn, comp, model)
        return [f"        # exec {exec_kind(fn)}"] + be.stmts(fn.body, 2)

    def emit_operation(self, fn, comp, model) -> List[str]:
        """One exported operation, as a method.

        THE seam a mid-weight extension wraps to put a trace call, a lock or a
        prologue around every generated operation.
        """
        params = ["self"] + [mangle(a.arg) for a in fn.args.args]
        tm = getattr(getattr(model, "ctx", None), "type_map", None) or {}
        if xtr.drops_descriptor(fn, comp, tm):
            # A PSS 2.x-style override (PSS162): the delegated call and
            # `super.<prim>(...)` pass a descriptor it does not declare.
            params.append("_mem_access_desc=None")
        # EVERY exported operation is coloured in the async form, not only the
        # ones whose bodies happen to reach the seam. A PSS `target function`
        # is a thing that may consume time; whether this particular one does
        # today is a property of its body, and a caller writing `await
        # dut.arm()` should not have to re-check that when the body changes.
        # It is also the requirement stated for the two APIs: a target function
        # is async in the export API exactly when it is in the import API.
        lines = [f"    {def_kw(self.await_style)} "
                 f"{mangle(fn.name)}({', '.join(params)}):"]
        lines += reg._docstring(getattr(fn, "doc", None), "        ")
        be = self._emitter(self.body_emitter_cls, fn, comp, model)
        lines += be.emit(fn.body, 2)
        return lines

    def emit_solve_function(self, fn, comp, model) -> List[str]:
        """A solve function other than the constructor, as a private method.

        Not an operation: only solve context -- the constructor, another solve
        function -- may call one (22.2.3). So it is never a coroutine, and
        its body is rendered as the constructor's is."""
        params = ["self"] + [mangle(a.arg) for a in fn.args.args]
        lines = [f"    def {lp.solve_method(fn.name)}({', '.join(params)}):"]
        lines += reg._docstring(getattr(fn, "doc", None), "        ")
        be = self._emitter(self.ctor_emitter_cls, fn, comp, model)
        lines += be.emit(fn.body, 2)
        return lines

    def _emitter(self, cls, fn, comp, model):
        """An emitter for *fn* in *comp*; configured for native inheritance
        when *comp* is in a hierarchy (`emit_hier_component`)."""
        be = cls(fn, comp, model, imports=model.imports,
                 ctor_names=model.ctor_names, await_style=self.await_style,
                 pkg_async=self._pkg_async(model))
        be.line_directives = self.line_directives
        be.reg_objects = self.reg_api == "objects"
        be.demand = self._demand(model)
        if ci.in_hierarchy(model.ctx, comp):
            base = self._declared(model, comp)[0]
            be.native = True
            be.super_base = base
            be.field_storage = self._storage_map(model, comp)
            be.super_storage = (self._storage_map(model, base)
                                if base is not None else {})
        return be

    def emit_sub_accessors(self, comp) -> List[str]:
        """Named access to a sub-component array, and its size.

        The list is a plain attribute already, so this is one method, not a
        wrapper layer: `dut.ch(2)` reads better than `dut.ch[2]` at a call site
        that also says `dut.ch_size()`, and it is the spelling the C and C++
        APIs use.
        """
        out: List[str] = []
        for sub in sub_components(comp):
            n = self._sub_count(sub)
            if n is None:
                continue
            out += [
                "    # ----- Sub-component access. -----",
                f"    def {mangle(sub.name)}_size(self):",
                f"        return {n}",
                f"    def {mangle(sub.name)}_at(self, i):",
                f"        return self.{mangle(sub.name)}[i]",
            ]
        return out

    # -- helpers -------------------------------------------------------------

    @staticmethod
    def _addr_arg(ctor):
        """The constructor's first address-handle argument, or ``None``."""
        if ctor is None:
            return None
        for a in ctor.args.args:
            dt = a.annotation
            cn = _dt_name(dt)
            if cn == "DataTypeChandle":
                return mangle(a.arg)
            if cn == _DT_STRUCT and \
                    (getattr(dt, "name", "") or "").split("::")[-1] == "addr_handle_t":
                return mangle(a.arg)
        return None

    def _bind_groups(self, comp, ctor=None, model=None,
                     others: bool = True, build: bool = True) -> List[str]:
        """`self._pss_base_<g> = ...` for the register groups of *comp*.

        With *ctor*, the group `group_binding` binds implicitly (a component's
        only group, when its constructor binds none) takes the constructor's
        address parameter. Every other group is 0 until its `set_handle` runs,
        or skipped when *others* is false. A group nothing binds never gets
        here: `OpModelTarget.check` refused it.

        Under `reg_api == "objects"` each group is instead an object of its
        generated class, `self.<g> = <cls>(<port>, <base>)` when *build*, or
        moved by `set_handle` when not (a constructor of the native-
        inheritance path, after `_pss_construct` built it); it holds its own
        base, so no `_pss_base_<g>` attribute is kept.
        """
        implicit = None
        if ctor is not None:
            implicit = model.binding(comp).implicit
        objects = self.reg_api == "objects"
        out = []
        for f in getattr(comp, "fields", None) or []:
            if not field_is_reg_group(f):
                continue
            if implicit is not None and implicit[0] == f.name:
                val = mangle(implicit[1])
            elif others:
                val = "0"
            else:
                continue
            if not objects:
                out.append(f"        self.{group_base(f.name)} = {val}")
            elif build:
                out.append(f"        self.{mangle(f.name)} = "
                           f"{reg.group_class_name(f.datatype)}("
                           f"{self._group_port(model)}, {val})")
            else:
                out.append(f"        self.{mangle(f.name)}.set_handle({val})")
        return out

    def _group_port(self, model) -> str:
        """What a register group object's accesses go through: the imports
        object, or the component's executor with a fresh descriptor each
        access (as `_delegated_desc` gives the flat accessors)."""
        desc = self._delegated_desc(model) if model is not None else None
        if desc is None:
            return f"self.{IMPORTS_ATTR}"
        return f"ExecutorPort(self, lambda: {desc})"

    @staticmethod
    def _data_members(comp) -> List[Any]:
        """Component fields that become instance attributes.

        Register groups are excluded because the constructor builds them
        itself too: in the package layout each is a register group object
        (`_bind_groups`); in the legacy module layout a group has no runtime
        representation -- an access folds to a constant offset from its
        group's base (`naming.group_base`).
        Channels and sub-components are excluded because the constructor builds
        them itself, above.

        What is left is the component's actual state, and it MUST be here:
        without it `self.caps` has nowhere to resolve to and the first operation
        that reads it raises AttributeError.
        """
        subs = {s.name for s in sub_components(comp)}
        chans = {f.name for f in channel_fields(comp)}
        return [f for f in getattr(comp, "fields", [])
                if f.name not in subs and f.name not in chans
                and not field_is_reg_group(f)]

    def _initial_value(self, f, be) -> str:
        """A field's initial value, defaults included, rendered by *be*.

        A default is part of a field's MEANING, not a convenience:
        `wb_dma_ch_caps_s` declares every capability true, and a model that read
        back all-false would silently refuse the operations those capabilities
        gate -- a driver reporting that the device cannot do things it can.
        A struct's own field defaults live in its class (`_pss_defaults`), so a
        struct-typed field is simply a new value of it.

        An initializer is an assignment (LRM 8.7.2): `bit[8] x = 300;` holds
        44, and `int x = -1;` is an expression, folded like any other.
        """
        iv = getattr(f, "initial_value", None)
        if iv is not None:
            return self._init_expr(be, iv, f.datatype)
        if _dt_name(f.datatype) == "DataTypeRef" \
                and be.types.resolve(f.datatype) is f.datatype:
            # Typed by a template parameter the IR does not specialize --
            # `addr_region_s<TRAIT>.trait`. There is no type to make a value
            # of; `None` says so, loudly, to anything that reads through it.
            return "None"
        return lp.default_value(f.datatype, be.types._tm)

    @staticmethod
    def _init_expr(be, e, dtype) -> str:
        """One initializer, converted to *dtype*."""
        if _dt_name(e) == "ExprRefUnresolved":
            return mangle(e.name)      # a package-scope constant
        if _dt_name(e) == "ExprList" and e.elts:
            return be.array_literal(e, be.types.resolve(dtype))
        return be.convert_to(e, be.types.of_datatype(dtype))

    @staticmethod
    def _sub_count(sub):
        """How many instances of a sub-component member there are, or ``None``.

        ``None`` means a SCALAR instance, not an unknown count: `SubComp.size`
        is None exactly when the field is not an array.
        """
        return sub.size

    def _sub_storage(self, sub, model) -> str:
        """Storage for a sub-component member: a list for an array, else one.

        A sub-component whose type declares a CONSTRUCTOR starts as `None`,
        because the model's own body below is what builds it, with arguments
        only the model knows. A member the model never constructs stays `None`,
        which fails loudly at the first use -- unlike C, where the embedded
        storage is simply zeroed and an unconstructed child reads as base 0.

        A type with NO constructor gives the model nothing to call, and a PSS
        component instance exists whether or not anything constructs it -- so
        it is built here, with no arguments.
        """
        n = self._sub_count(sub)
        if model.ctor(sub.dtype) is None:
            obj = (f"{class_name(getattr(sub.dtype, 'name', ''))}"
                   f"(self.{IMPORTS_ATTR})")
            return (f"[{obj} for _ in range({n})]" if n is not None else obj)
        return f"[None] * {n}" if n is not None else "None"

    @staticmethod
    def _check_channel(f) -> None:
        from ..progseq_model import channel_dtype
        dt = channel_dtype(f)
        depth = int(getattr(dt, "depth", 1) or 1)
        if depth != 1:
            raise Refusal(
                f"channel '{f.name}' has depth {depth}; this target implements "
                f"only depth-1 channels (share/py/pssc_rt.py). A deeper channel "
                f"is a ring buffer, which is a different type per capacity and "
                f"which nothing in scope declares.", f)

    # -- disk ----------------------------------------------------------------

    def generate(self, model) -> List[Path]:
        """Write `package_modules`. The ONE method here that touches disk.

        A file whose sections all render empty is not written, except an
        `__init__.py` or the `py.typed` marker.

        A relpath that is absolute or climbs out with `..` is refused before
        anything is written: a derived target adds files INSIDE the output.
        """
        root = Path(self.output_dir(model))
        files = self.package_modules(model)
        for rel, _ in files:
            p = PurePosixPath(rel)
            if p.is_absolute() or ".." in p.parts or not p.parts:
                raise ValueError(
                    f"op-model-py: file path {rel!r} must be relative and "
                    f"stay inside {root}")
        paths: List[Path] = []
        for rel, secs in files:
            text = self.emit_file(secs, model)
            keep = PurePosixPath(rel).name in ("__init__.py", "py.typed")
            if not text and not keep:
                continue
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            paths.append(path)
        return paths
