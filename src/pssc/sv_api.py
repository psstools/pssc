"""``pssc sv-api``: an image's typed SystemVerilog API, from the image alone
(``docs/design/pssvm-in-practice.md`` §3.0.1-3.0.2; pssvm-plan step 8c).

The package it writes runs on ``pssvm_pkg`` (pssc's PSS face of the
runtime) over ``zsp_rt_bc_pkg``, either variant. For each root candidate
``T`` of the image it holds:

* ``T_imp_if extends pss_mem_if``: the imports the testbench implements --
  the image's import API (``RootApi.import_api``: every user import it
  declares, reached or not), a target import a task, a solve import a
  function;
* ``T_imp_base #(BaseT = pssvm_void)``: every import as a backstop that
  reports it is not implemented, so a testbench overrides what it has;
  ``BaseT`` lets the implementation also be a ``uvm_object``;
* ``T_exp_if``: a task per exported global function (``export target
  function f;`` at package scope; a component function cannot be exported
  yet), whose first argument is the context it is called in (``input chandle
  ctxt``, LRM 20.4.2: what ``executor().get_context()`` gave the testbench,
  or null for the scenario being served or the only one live), and per
  exported action (its export's parameters typed; a wildcard
  export takes none), and ``vm()``;
* ``T_rt::create(pssvm_if vm, T_imp_if imp, <constructor args>)``: makes
  ``T`` the root of ``vm``, refused (null, an error event) when the image
  declares an import the package does not serve, or serves with another
  signature (the refusal names each), or when an entry the package types
  (an exported action or function, the constructor) is missing or has
  another signature. An image that adds or changes other actions, or
  declares fewer imports, keeps working: the bench runs its actions by
  name.

It reads ENTRY, IMPORT (names and declared types), ROOT and the enum
descriptors; never the PSS sources. Names follow op-model-sv's, so one
testbench serves both (``pss_mem_if`` is ``pssc_reg_pkg``'s; enum items are
prefixed by ``enum_names.prefixed_item``).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .image_api import RootApi, root_rows
from .targets.enum_names import prefixed_item
from .targets.sv.lower_progseq import mangle

#: host imports the testbench still implements: the memory back door
#: (``pssvm_dpi_shim.BENCH_IMPORTS``)
BENCH_IMPORTS = ("pssunit_pkg::mem_peek", "pssunit_pkg::mem_poke")


class SvApiError(ValueError):
    """An image this generator cannot give a typed API for."""


def _short(qname: str) -> str:
    return qname.rsplit("::", 1)[-1]


def _sv_type(d: dict, what: str, enums: Dict[str, dict]) -> str:
    """The SV type of a value of descriptor ``d`` (op-model-sv's
    ``sv_type`` on the declared type)."""
    k = d.get("kind")
    w, signed = int(d.get("width") or 32), bool(d.get("signed"))
    if k == "bool":
        return "bit"
    if k == "int":
        if signed and w == 32:
            return "int"
        sign = " signed" if signed else ""
        return f"bit{sign}" if w == 1 else f"bit{sign} [{w - 1}:0]"
    if k == "enum":
        name = d.get("enum")
        if not name:
            raise SvApiError(f"{what}: the image does not name its enum type "
                             f"(rebuild it with this pssc)")
        enums.setdefault(_short(name), d)
        return _short(name)
    if k == "chandle":
        # LRM table D.7; an addr_handle_t is an address (pssc_reg_pkg's)
        return "addr_handle_t" if d.get("addr") else "chandle"
    if k == "string":
        return "string"
    raise SvApiError(f"{what}: a {k} value has no typed SV form here yet")


def _is_handle(d: dict) -> bool:
    """An SV ``chandle``, which no cast converts to or from an integer."""
    return d.get("kind") == "chandle" and not d.get("addr")


def _zero(d: dict) -> str:
    """What a backstop returns for a result of descriptor ``d``."""
    return "null" if _is_handle(d) else "0"


def _word(d: dict, expr: str) -> str:
    """``expr`` (of descriptor ``d``) as the 64-bit word the engine takes."""
    if _is_handle(d):
        return f"zsp_rt_bc_from_handle({expr})"
    return f"64'({expr})"


def _from_word(d: dict, t: str, word: str) -> str:
    """The engine's 64-bit word ``word`` as SV type ``t``."""
    if _is_handle(d):
        return f"zsp_rt_bc_to_handle({word})"
    if d.get("kind") == "enum" or t in ("int", "addr_handle_t"):
        return f"{t}'({word})"
    return f"{word}[$bits({t})-1:0]"


#: the functions of ``pss_out_if`` (pssc_reg_pkg.sv), which every import
#: object has: a user's import of such a name gets a ``_`` after it
OUT_FNS = ("pss_print", "pss_message", "pss_fatal")


def _imp_name(name: str) -> str:
    """Import ``name`` as a method of ``<root>_imp_if``."""
    return name + "_" if name in OUT_FNS else mangle(name)


class _Root(RootApi):
    """What the package declares for one root candidate: the image's
    ``RootApi``, each type checked to have an SV form."""

    def __init__(self, row: dict, model, enums: Dict[str, dict]):
        super().__init__(row, model, mangle)
        self.name = mangle(_short(self.qname))
        # the bench back door (pssunit_pkg mem_poke/mem_peek) is a host
        # import RootApi leaves out; the testbench implements it here
        bench = [(n, s) for n, s in (model.imports or {}).items()
                 if s.get("qname") in BENCH_IMPORTS]
        if bench:
            self.import_api = sorted(
                self.import_api + bench,
                key=lambda x: x[1].get("qname") or x[0])
        for n, s in self.import_api:
            if "params" not in s:
                raise SvApiError(f"import {n}: the image does not carry its "
                                 f"parameters (rebuild it with this pssc)")
            for p, d in s["params"]:
                _sv_type(d, f"import {n}, parameter {p}", enums)
            if s.get("returns"):
                _sv_type(s["returns"], f"import {n}, result", enums)
        for e in self.exports() + (
                [self.ctor_entry] if self.ctor_entry else []):
            for p, d in e.params:
                _sv_type(d, f"{e.qname}, parameter {p}", enums)
            if e.returns:
                _sv_type(e.returns, f"{e.qname}, result", enums)


def emit(model, *, image: str = "", package: Optional[str] = None) -> str:
    """The package text for image ``model`` (a ``ZbcModel``); ``image``
    names it in the header."""
    rows = root_rows(model)
    if not rows:
        raise SvApiError("the image has no root component")
    enums: Dict[str, dict] = {}
    roots = [_Root(r, model.root_model(r["type"]), enums) for r in rows]
    seen: Dict[str, str] = {}
    for r in roots:
        if r.name in seen:
            raise SvApiError(f"root candidates {seen[r.name]} and {r.qname} "
                             f"would both be {r.name}_rt")
        seen[r.name] = r.qname
    pkg = package or f"{roots[0].name}_rt_pkg"
    out: List[str] = [
        f"// {pkg} -- generated by pssc sv-api from {image or 'an image'}.",
        "// Do not edit. Compile after zsp_rt_bc_pkg (either variant),",
        "// pssvm_pkg and pssc_reg_pkg.",
        f"package {pkg};",
        "  import zsp_rt_bc_pkg::*;",
        "  import pssvm_pkg::*;",
        "  import pssc_reg_pkg::*;",
        ""]
    if enums:
        out.append("  // ---- types -----------------------------------------"
                   "------------------")
        for name in sorted(enums):
            items = ", ".join(f"{prefixed_item(name, n)} = {v}"
                              for n, v in enums[name].get("items") or ())
            out.append(f"  typedef enum {{{items}}} {name};")
        out.append("")
    for r in roots:
        out += _root(r, enums)
    out.append("endpackage")
    return "\n".join(out) + "\n"


def _params(params, enums, what) -> List[Tuple[str, str, dict]]:
    return [(mangle(p), _sv_type(d, f"{what}, parameter {p}", enums), d)
            for p, d in params]


def _import_proto(name: str, sig: dict, enums) -> str:
    ps = _params(sig["params"], enums, f"import {name}")
    ret = sig.get("returns")
    rt = _sv_type(ret, f"import {name}, result", enums) if ret else None
    args = ", ".join(f"input {t} {p}" for p, t, _ in ps)
    if sig.get("blocking"):
        if rt:
            args = ", ".join([f"output {rt} status"] + ([args] if args else []))
        return f"task {_imp_name(name)}({args})"
    return f"function {rt or 'void'} {_imp_name(name)}({args})"


def _root(r: _Root, enums) -> List[str]:
    T = r.name
    lines: List[str] = [
        f"  // ==== {r.qname} " + "=" * max(0, 60 - len(r.qname)),
        "",
        "  // The imports the testbench implements (memory: pss_mem_if; print(),",
        "  // message() and fatal(): pss_out_if).",
        f"  interface class {T}_imp_if extends pss_mem_if, pss_out_if;"]
    for n, s in r.import_api:
        lines.append(f"    pure virtual {_import_proto(n, s, enums)};")
    lines += ["  endclass", "",
              "  // Every import as a backstop that reports it is not",
              "  // implemented: extend it and override what the testbench has.",
              "  // PSS output goes to the log, and fatal() ends the simulation.",
              f"  virtual class {T}_imp_base #(type BaseT = pssvm_void) extends BaseT",
              f"      implements {T}_imp_if;",
              "    // `name` reaches BaseT (a uvm_object's name).",
              '    function new(string name = "");',
              "      super.new(name);",
              "    endfunction",
              ""]
    for w in (8, 16, 32, 64):
        for rd in (True, False):
            op = "read" if rd else "write"
            lines += [
                f"    virtual task {op}{w}(addr_handle_t addr, "
                f"{'output ' if rd else ''}bit [{w - 1}:0] data);",
                f'      $display("PSSVM-ERROR: {T}_imp_base: {op}{w} of %0h is '
                f'not implemented", addr);'
                + ("\n      data = 0;" if rd else ""),
                "    endtask"]
    lines += ["    virtual function void pss_print(string text);",
              '      $display("%s", text);',
              "    endfunction",
              "    virtual function void pss_message(int level, string text);",
              '      $display("%s", text);',
              "    endfunction",
              "    virtual function void pss_fatal(int status, string text);",
              '      $display("PSS fatal (status %0d): %s", status, text);',
              "      $finish;",
              "    endfunction"]
    for n, s in r.import_api:
        proto = _import_proto(n, s, enums)
        lines.append(f"    virtual {proto};")
        lines.append(f'      $display("PSSVM-ERROR: {T}_imp_base: import {n} '
                     f'is not implemented");')
        ret = s.get("returns")
        if ret and not s.get("blocking"):
            lines.append(f"      return {_zero(ret)};")
        elif ret:
            lines.append(f"      status = {_zero(ret)};")
        lines.append("    endtask" if s.get("blocking") else "    endfunction")
    lines += ["  endclass", ""]

    # the engine's requests, on the testbench's import object
    lines += [
        "  // The engine's accesses and imports, on the import object.",
        f"  class {T}_vm_plat extends zsp_rt_bc_platform_if;",
        f"    {T}_imp_if pss_imp;",
        "    // `pss_imp` again: Verilator looks a method up in the first of the",
        "    // interface classes that one extends only.",
        "    pss_out_if pss_out;",
        "    zsp_rt_bc pss_eng;",
        "",
        f"    function new({T}_imp_if imp, zsp_rt_bc eng);",
        "      pss_imp = imp;",
        "      pss_out = imp;",
        "      pss_eng = eng;",
        "    endfunction",
        ""]
    # each request publishes its action run first (pssvm::stim_id())
    for w in (8, 16, 32, 64):
        lines += [f"    virtual task read{w}(longint unsigned addr, output bit "
                  f"[{w - 1}:0] data); pssvm::set_stim_id(stim_id); "
                  f"pss_imp.read{w}(addr, data); endtask",
                  f"    virtual task write{w}(longint unsigned addr, bit "
                  f"[{w - 1}:0] data); pssvm::set_stim_id(stim_id); "
                  f"pss_imp.write{w}(addr, data); endtask"]
    lines += ["",
              "    virtual function void print_text(string text); "
              "pss_out.pss_print(text); endfunction",
              "    virtual function void message_text(int level, string text); "
              "pss_out.pss_message(level, text); endfunction",
              "    // 1: reported here, so the listeners do not report it again.",
              "    virtual function bit fatal_text(int status, string text); "
              "pss_out.pss_fatal(status, text); return 1; endfunction",
              "",
              "    virtual task call_import(zsp_rt_bc_req req, output longint "
              "unsigned ret);",
              "      ret = 0;",
              "      pssvm::set_stim_id(stim_id);",
              "      case (req.name)"]
    solve_arms: List[str] = []
    for n, s in r.import_api:
        args = []
        for i, (p, t, d) in enumerate(_params(s["params"], enums, f"import {n}")):
            args.append(f"pss_eng.string_at(int'(req.args[{i}]))"
                        if t == "string" else _from_word(d, t, f"req.args[{i}]"))
        ret = s.get("returns")
        rt = _sv_type(ret, f"import {n}", enums) if ret else None
        call = f"pss_imp.{_imp_name(n)}"
        if s.get("blocking") and rt:
            # a string goes back as text, in ret_s; `ret` is then ignored
            to = "req.ret_s[0] = r" if rt == "string" else f"ret = {_word(ret, 'r')}"
            body = f"begin {rt} r; {call}({', '.join(['r'] + args)}); {to}; end"
        elif rt == "string":
            body = f"req.ret_s[0] = {call}({', '.join(args)});"
        elif rt:
            body = f"ret = {_word(ret, f'{call}({chr(44).join(args)})')};"
        else:
            body = f"{call}({', '.join(args)});"
        lines.append(f'        "{n}": {body}')
        if not s.get("blocking"):
            solve_arms.append(f'        "{n}": {body}')
    lines += ["        default: super.call_import(req, ret);",
              "      endcase",
              "    endtask"]
    if solve_arms:
        lines += ["",
                  "    // The solve imports, for construction (`create`), where no",
                  "    // time passes.",
                  "    virtual function bit call_solve_import(zsp_rt_bc_req req, "
                  "output longint unsigned ret);",
                  "      ret = 0;",
                  "      pssvm::set_stim_id(stim_id);",
                  "      case (req.name)",
                  *solve_arms,
                  "        default: return super.call_solve_import(req, ret);",
                  "      endcase",
                  "      return 1;",
                  "    endfunction"]
    lines += [
              "  endclass",
              ""]

    # the export API
    def ctxt_name(e) -> str:
        """The context argument's name: a PSS parameter may be `ctxt` too."""
        taken = {p for p, _, _ in _params(e.params, enums, e.qname)}
        return "pss_ctxt" if "ctxt" in taken else "ctxt"

    def fn_proto(e) -> str:
        ps = _params(e.params, enums, e.qname)
        args = [f"input {t} {p}" for p, t, _ in ps]
        if e.returns:
            args.insert(0, f"output {_sv_type(e.returns, e.qname, enums)} status")
        if e.kind == "function":
            args.insert(0, f"input chandle {ctxt_name(e)}")
        return f"task {r.method[e.qname]}({', '.join(args)})"

    lines += [f"  // What the testbench calls: the exported global functions and",
              f"  // a task per exported action (a traversal returns nothing). A",
              f"  // function's first argument is the context it is called in, as",
              f"  // executor().get_context() gave it; null: the scenario being",
              f"  // served, or the only one live.",
              f"  interface class {T}_exp_if;"]
    for e in r.functions + r.actions:
        lines.append(f"    pure virtual {fn_proto(e)};")
    lines += ["    // The VM it runs on, for the by-name API.",
              "    pure virtual function pssvm_if vm();",
              "  endclass",
              "",
              f"  class {T}_exp_vm implements {T}_exp_if;",
              "    protected pssvm_vm pss_vm;",
              "",
              "    function new(pssvm_vm vm);",
              "      pss_vm = vm;",
              "    endfunction",
              ""]
    for e in r.functions + r.actions:
        lines.append(f"    virtual {fn_proto(e)};")
        lines.append("      longint unsigned pss_args[$];")
        if e.kind == "function":
            lines.append("      longint unsigned pss_ret;")
        for p, t, d in _params(e.params, enums, e.qname):
            if t == "string":
                raise SvApiError(f"{e.qname}: a string parameter has no "
                                 f"typed SV form here yet")
            lines.append(f"      pss_args.push_back({_word(d, p)});")
        if e.kind == "function":
            lines.append(f'      pss_vm.call_fn("", "{e.qname}", '
                         f"pss_args, pss_ret, "
                         f"zsp_rt_bc_from_handle({ctxt_name(e)}));")
            if e.returns:
                t = _sv_type(e.returns, e.qname, enums)
                lines.append(f"      status = {_from_word(e.returns, t, 'pss_ret')};")
        else:
            lines.append(f'      pss_vm.run_action("{e.qname}", pss_args);')
        lines.append("    endtask")
    lines += ["    virtual function pssvm_if vm();",
              "      return pss_vm;",
              "    endfunction",
              "  endclass",
              ""]

    # the factory
    ctor = r.ctor_entry
    cps = _params(ctor.params, enums, ctor.qname) if ctor else []
    cargs = "".join(f", input {t} {p}" for p, t, _ in cps)
    lines += [
        f"  // Makes {r.qname} the root of a loaded image.",
        f"  class {T}_rt;",
        f"    // Construct {r.qname} as the root of `vm`"
        + (f" ({ctor.qname.rpartition('::')[2]}())" if ctor else "")
        + " and serve its",
        "    // requests with `imp`. A function: construction calls solve imports",
        "    // only. null, with an error event and vm.error(), when the image is",
        "    // not the one this package was generated from or the VM has a root.",
        f"    static function {T}_exp_if create(pssvm_if vm, {T}_imp_if imp{cargs});",
        "      pssvm_vm pss_v;",
        f"      {T}_vm_plat pss_plat;",
        f"      {T}_exp_vm pss_e;",
        "      if (vm == null || !$cast(pss_v, vm)) begin",
        f'        $display("PSSVM-ERROR: {T}_rt::create: not a VM loaded by '
        f'pssvm::load");',
        "        return null;",
        "      end",
        "      pss_plat = new(imp, pss_v.runtime());",
        f'      if (!pss_v.make_root("{r.qname}", pss_plat, "{r.import_hash}",',
        f'                           "{";".join(f"{q} {h}" for q, h in r.import_sigs.items())}"))',
        "        return null;"]
    # the typed actions and functions this package calls, each checked
    # against the image's entry of that name: an image may add entries
    typed = [e for e in r.exports() + ([ctor] if ctor else []) if e.hash]
    if typed:
        lines.append("      begin")
        lines.append("        string pss_ents[$];")
        for e in typed:
            lines.append(f'        pss_ents.push_back("{e.symbol} {e.hash}");')
        lines.append("        if (!pss_v.check_entries(pss_ents)) return null;")
        lines.append("      end")
    if ctor:
        lines.append("      begin")
        lines.append("        longint unsigned pss_args[$];")
        for p, t, d in cps:
            lines.append(f"        pss_args.push_back({_word(d, p)});")
        lines.append(f'        if (!pss_v.call_now("{ctor.qname.rpartition("::")[2]}", '
                     f"pss_args)) return null;")
        lines.append("      end")
    lines += ["      pss_e = new(pss_v);",
              "      return pss_e;",
              "    endfunction",
              "  endclass",
              ""]
    return lines


def write(image_path: str, output: Optional[str] = None,
          package: Optional[str] = None) -> str:
    """Read image ``image_path`` and return (and write to ``output``, if
    given) its package."""
    from pathlib import Path
    from zuspec.be.bc.model import ZbcModel
    model = ZbcModel.from_bytes(Path(image_path).read_bytes())
    text = emit(model, image=Path(image_path).name, package=package)
    if output:
        Path(output).write_text(text)
    return text
