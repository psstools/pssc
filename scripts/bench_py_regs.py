#!/usr/bin/env python3
"""Size and speed of the op-model-py package form against the module form
(plan 7.4).

One generic model is compiled twice: `--py-layout package` (register
objects) and `--py-layout module` (per-register methods, the 0.4.x form).
The model is a flat bank of registers placed by one `match` (as in
tests/progseq/test_large_offset_match.py `_bank`) plus a nested group array,
so that a register is reached through two indices. For each form this
prints:

- lines of the root module, and how many per-register methods it holds;
- cold import time in a fresh interpreter (median of N);
- time per read_val / write_val / write_val_masked on a no-op bus, for a
  scalar register and a doubly indexed one, through a generated target
  function (`timeit`, best of R).

    PYTHONPATH=src python scripts/bench_py_regs.py [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import tempfile
import timeit
from pathlib import Path

#: Registers in the flat bank, and the shape of the nested array.
BANK = 256
BLOCKS, PER_BLOCK = 16, 8

_HEAD = "import std_pkg::*;\nimport addr_reg_pkg::*;\n"


def model_text(bank=BANK, blocks=BLOCKS, per_block=PER_BLOCK):
    fields = "\n".join(f"  reg_c<bit[32], READWRITE, 32> WORD_{i};"
                       for i in range(bank))
    cases = "\n".join(f'      ["WORD_{i}"]: return {i * 4};'
                      for i in range(bank))
    return _HEAD + f"""
pure component bank_c : reg_group_c {{
{fields}
  function bit[64] get_offset_of_instance(string name) {{
    match (name) {{
{cases}
      default: return -1;
    }}
  }}
}}

pure component blk_regs_c : reg_group_c {{
  reg_c<bit[32], READWRITE, 32> R[{per_block}];
  function bit[64] get_offset_of_instance(string name) {{ return -1; }}
  function bit[64] get_offset_of_instance_array(string name, int index) {{
    match (name) {{ ["R"]: return index * 4; default: return -1; }}
  }}
}}

pure component top_regs_c : reg_group_c {{
  blk_regs_c blk[{blocks}];
  function bit[64] get_offset_of_instance(string name) {{ return -1; }}
  function bit[64] get_offset_of_instance_array(string name, int index) {{
    match (name) {{ ["blk"]: return index * 0x100; default: return -1; }}
  }}
}}

component pss_top {{
  bank_c regs;
  top_regs_c g;
  solve function void initialize(addr_handle_t a, addr_handle_t b) {{
    regs.set_handle(a);
    g.set_handle(b);
  }}
  target function bit[32] s_read() {{ return regs.WORD_{bank // 2}.read_val(); }}
  target function void s_write(bit[32] v) {{ regs.WORD_{bank // 2}.write_val(v); }}
  target function void s_masked(bit[32] v) {{
    regs.WORD_{bank // 2}.write_val_masked(0xff, v);
  }}
  target function bit[32] n_read(int i, int j) {{ return g.blk[i].R[j].read_val(); }}
  target function void n_write(int i, int j, bit[32] v) {{
    g.blk[i].R[j].write_val(v);
  }}
  target function void n_masked(int i, int j, bit[32] v) {{
    g.blk[i].R[j].write_val_masked(0xff, v);
  }}
}}
"""


class NullBus(object):
    """Answers every access and does nothing: the cost measured is the
    generated code's, not the bus's."""

    def read8(self, addr): return 0
    def read16(self, addr): return 0
    def read32(self, addr): return 0
    def read64(self, addr): return 0
    def write8(self, addr, data): pass
    def write16(self, addr, data): pass
    def write32(self, addr, data): pass
    def write64(self, addr, data): pass


def compile_form(src, out, layout):
    from pssc import driver
    driver.compile([str(src)], target="op-model-py", opts=argparse.Namespace(
        output_dir=str(out), progseq_root="pss_top", py_layout=layout,
        py_await="sync"))


def root_module(out, layout):
    """The file holding the root class."""
    pkg = Path(out) if layout == "module" else Path(out) / "pss_top"
    for f in sorted(pkg.glob("*.py")):
        if re.search(r"^class PssTop\b", f.read_text(), re.M):
            return f
    raise SystemExit(f"no root class under {pkg}")


def size(out, layout):
    path = root_module(out, layout)
    text = path.read_text()
    accessors = len(re.findall(r"^\s+def (?:_pss_)?(?:regs|g)_\w*(?:read|write)",
                               text, re.M))
    files = sorted(Path(out).rglob("*.py"))
    return {"root_module": str(path.relative_to(out)),
            "root_lines": text.count("\n"),
            "per_register_methods": accessors,
            "all_lines": sum(f.read_text().count("\n") for f in files),
            "files": len(files)}


_IMPORT = """
import sys, time
sys.path.insert(0, {path!r})
t = time.perf_counter()
import {name}
print(time.perf_counter() - t)
"""


def cold_import(out, layout, n):
    code = _IMPORT.format(path=str(out), name="pss_top")
    times = []
    for _ in range(n):
        r = subprocess.run([sys.executable, "-B", "-c", code], check=True,
                           capture_output=True, text=True)
        times.append(float(r.stdout.strip()))
    return statistics.median(times)


def load(out):
    from pssc.testing import load_py_model
    return load_py_model(out).PssTop(NullBus(), 0x10000, 0x20000)


def speed(top, number, repeat):
    calls = {
        "scalar read_val": lambda: top.s_read(),
        "scalar write_val": lambda: top.s_write(5),
        "scalar write_val_masked": lambda: top.s_masked(5),
        "indexed read_val": lambda: top.n_read(3, 5),
        "indexed write_val": lambda: top.n_write(3, 5, 5),
        "indexed write_val_masked": lambda: top.n_masked(3, 5, 5),
    }
    return {k: min(timeit.repeat(f, number=number, repeat=repeat)) / number
            * 1e9 for k, f in calls.items()}


def run(work, imports=7, number=20000, repeat=5):
    work = Path(work)
    src = work / "bench.pss"
    src.write_text(model_text())
    res = {"registers": BANK + BLOCKS * PER_BLOCK}
    for layout in ("module", "package"):
        out = work / layout
        compile_form(src, out, layout)
        r = size(out, layout)
        r["cold_import_s"] = cold_import(out, layout, imports)
        r["ns_per_call"] = speed(load(out), number, repeat)
        res[layout] = r
    return res


def report(res):
    lines = [f"registers: {res['registers']}"]
    for layout in ("module", "package"):
        r = res[layout]
        lines.append(f"\n[{layout}] root {r['root_module']}: "
                     f"{r['root_lines']} lines, "
                     f"{r['per_register_methods']} per-register methods; "
                     f"{r['files']} files, {r['all_lines']} lines in all")
        lines.append(f"  cold import: {r['cold_import_s'] * 1e3:.1f} ms")
        for k, v in r["ns_per_call"].items():
            lines.append(f"  {k:26s} {v:8.0f} ns")
    m, p = res["module"]["ns_per_call"], res["package"]["ns_per_call"]
    lines.append("\npackage - module (ns):")
    for k in m:
        lines.append(f"  {k:26s} {p[k] - m[k]:+8.0f}  (x{p[k] / m[k]:.2f})")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", help="also write the results here")
    ap.add_argument("--imports", type=int, default=7)
    ap.add_argument("--number", type=int, default=20000)
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as work:
        res = run(work, imports=args.imports, number=args.number)
    print(report(res))
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
