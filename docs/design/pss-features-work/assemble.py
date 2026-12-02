"""Assemble docs/pss-features.md from the area files in this directory.

The area files ([a-i]-*.md) hold the per-clause tables; this script adds the
front matter (how to read, summary counts, 3.1 additions, known silent
misbehaviour) and demotes each area's headings one level. The page is
generated, not tracked: the Sphinx build (`docs/conf.py`) writes it and
publishes it beside the HTML. To read it from a checkout, run:

    python docs/design/pss-features-work/assemble.py [OUT]

SURVEYED is the commit the area files were checked against, not the commit
the page is built at; move it when a re-survey lands.
"""
import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(ROOT, "docs", "pss-features.md")
SURVEYED = "d34d561"
WORDS = ["yes", "partial", "refused", "no", "untested", "n/a"]

AREAS = [
    ("a-lexical-types.md", "Lexical conventions, data types and templates", "4, 7, 10",
     "Matrix cases run behind op-model-c's gate, so where op-model-c refuses a "
     "model (strings, collections, references) the matrix says nothing about bc "
     "and other tests are cited. Paths under `packages/pssparser/tests/` are the "
     "front end's own tests, in the pssparser checkout."),
    ("b-expressions.md", "Expressions", "8",
     "An expression in a constraint is lowered to the solver, not to bytecode, "
     "so constraint-context rows (`EX-CON.*`) are listed separately from "
     "procedural ones. `tests/unit/integration/test_pss_*_constraints_rt.py` run "
     "the zuspec.dataclasses solver, not bc, and are not cited for bc."),
    ("c-model-structure.md", "Components, actions, flow and resource objects, pools, "
     "inheritance, extension, packages, compile-time statements", "9, 12, 17, 18, 19",
     "Component structure, component functions, constants, packages and "
     "`compile if` are in the op-model profile; actions, flow objects, "
     "resources and pools are not."),
    ("d-activities.md", "Activities", "11",
     "Every op-model cell is `n/a`: an action with an activity is not an "
     "op-model entry, and exporting one is refused "
     "(`tests/progseq/test_op_model_entry.py::test_an_action_with_an_activity_is_refused`)."),
    ("e-constraints-inference.md", "Constraints, randomization and inference", "13, 14",
     "Most bc tests lower with the root action as the only export, as the "
     "corpus adapter does. `pssc test`/`pssc run` export every action, which "
     "matters for stream inference (INF.5). The op-model profile never solves; "
     "all four targets refuse a procedural `randomize` with its line."),
    ("f-coverage.md", "Coverage", "15, 16",
     "On bc each covergroup is sampled by a `COV_SAMPLE` at the action's sample "
     "point and binned by the host; the SV bench writes `cov` records that the "
     "same binner reads. Some binning evidence is be-bc's own tests "
     "(`packages/zuspec-be-bc/tests/`), which bin hand-written bin descriptions; "
     "pssc's tests check the IR they are built from."),
    ("g-exec-functions-proc.md", "Exec blocks, functions and procedural code", "20",
     "A matrix REFUSAL counts for bc only when the shared front end (pssparser "
     "or ast2ir) makes it; an op-model gate message says nothing about bc. "
     "Exported actions (`--export-action`) are rendered by op-model-py and "
     "op-model-sv; op-model-c/cpp refuse every entry."),
    ("h-core-library.md", "Core library: messages, files, errors, random, float, "
     "annotations, executors, channels", "21.1-21.9, Annex C.1, C.2, C.4",
     "`endianness_e`, `packed_s`, `sizeof_s` and memory delegation to executors "
     "are under memory and registers."),
    ("i-memory-registers.md", "Memory, address spaces and registers",
     "21.10-21.14, Annex C.3",
     "Allocation is solve-time, so address "
     "spaces and claims are `n/a` on op-model except where a region handle is "
     "used as a plain address."),
]

FRONT = """\
# PSS 3.1 feature support

Every feature of the Portable Test and Stimulus Standard 3.1 (Accellera,
November 2026), and the combinations the LRM or the compliance corpus treats
as distinct, with what pssc supports and the test that shows it. Each row
names its LRM clause.

Surveyed 2026-12-01 at commit `{commit}`. The tables are built from the
area files in `docs/design/pss-features-work/` by `assemble.py` there; edit
those, not this page.

## How to read this page

### Columns

- **bc**: the stimulus engine. `pssc test` / `pssc run` compile the model
  to a bytecode image and run it on be-bc's Python interpreter (pyvm), with
  the constraint solver. This is pssc's full-language back end, and the
  column every feature is aimed at. The same image runs in a SystemVerilog
  simulation through be-bc's bench, with pyvm or the native C engine. The C
  engine is not tracked as a separate implementation: it is to be aligned
  with pyvm later, and until then it refuses an image it cannot run.
- **op-model**: the operation-model profile (targets `op-model-c`,
  `op-model-cpp`, `op-model-py`, `op-model-sv`). It turns a component
  tree's functions, procedural code, registers, memory access and exported
  actions into a callable API for driver and firmware code. It is a
  **profile, not a full PSS implementation**: activities, randomization,
  flow objects, resources, pools, inference and coverage are outside it by
  design, and those rows are `n/a`, not `no`. One word means all four
  targets agree; otherwise the cell lists them (`Py: yes; C, C++, SV:
  refused`).

The legacy style targets (`c-host`, `sv-native`, `sv-dpi`, `python`, ...) are
not covered here.

### Status words

| Word | Meaning |
|---|---|
| `yes` | Supported, and a named test checks the behaviour (a trace, a value, a corpus PASS), not just that it compiles |
| `partial` | Some forms supported and tested; Notes say which are not |
| `refused` | Rejected with a diagnostic that names the source line, and a test checks the refusal |
| `no` | Not supported and not cleanly refused: an error with no location, a crash, or silently wrong or ignored |
| `untested` | Appears to work (accepted, runs), but no test checks it |
| `n/a` | Outside that column's profile, or nothing to execute |

Two refinements:

- **Rule rows** describe a model the LRM makes illegal. There `yes` means
  pssc diagnoses it with a location and a test checks the diagnostic.
  `untested` means the diagnostic exists but no test pins it, and `no`
  means it is accepted or the error has no location.
- A legal feature refused with a location but with no test pinning the
  refusal is `no`, with a note. Only a tested refusal earns `refused`.

### Evidence

- `tests/.../test_x.py::test_name` is a pytest test in this repository.
  `packages/<pkg>/tests/...` is a test in that package's own checkout
  (pssparser for the front end, be-bc for the engine).
- `tests/progseq/matrix/test_m_<area>.py::<case>` is a construct-matrix
  case. One hand-written trace is checked on op-model C, C++, Python and
  SV and on pyvm (bc); a strict xfail names its defect. pyvm runs behind
  op-model-c's gate, so a case op-model-c refuses says nothing about bc.
- A dotted id such as `act.atomic.body.001` is a test of the pss-corpus
  executable tier (`packages/pss-corpus/compliance/`), whose checker gives
  the verdict. bc passes all 197. Each test's verdict per back end is in
  `docs/design/pss-features-work/corpus-index.tsv`. The corpus has no
  op-model-c/cpp lane.
- "Probe" in Notes means a one-off run of a scratch model while surveying.
  It explains a `no` or an `untested` and is never the evidence for `yes`.

## Summary

Rows per status on **bc**:

{summary}

All columns, all areas:

{totals}

## New in PSS 3.1

The additions listed in the LRM's front matter, with the rows that cover
them.

| 3.1 addition | LRM | Rows | bc | op-model |
|---|---|---|---|---|
{new31}

## Silently wrong today

These rows are worse than a refusal: the model is accepted and does
something other than what the LRM says, with no diagnostic. They are the
first thing to fix or to refuse.

{silent}

"""

# (title, LRM, [row ids]) -- the LRM front-matter list of 3.1 additions.
NEW31 = [
    ("Formatting string literals in a solve context (triple-quoted, mustache)", "4.7.1", ["EX-TQS.1-4"]),
    ("Annotation types, implementation- and model-level annotations", "7.13", ["ANN.1", "ANN.6", "ANN.12"]),
    ("Array-slice syntax with `in`", "8.5.9", ["EX-IN.4", "EX-CON.7"]),
    ("Array-slice syntax with `unique`", "8.5.9, 13.1.10", ["CS.25"]),
    ("`instance` semantics for component ref fields", "9.1.5", ["DT-MUT.3", "COMP.22", "COMP.23"]),
    ("`mutable` attributes in components", "9.1.6", ["DT-MUT.2"]),
    ("Action overriding in component subtypes", "9.2.2", ["ACT.9"]),
    ("Inline non-rand action attribute values on a traversal", "11.3.1.2", ["ACT-INIT.1"]),
    ("Multi-dimensional arrays of action handles", "11.3.2", ["ACT-HARR.4"]),
    ("Generic constraints", "13.1.2", ["GC.1", "GC.2", "GC.11"]),
    ("Soft constraints and their priority", "13.1.12", ["CS.36", "CS.39", "CS.46", "CS.47"]),
    ("Exported functions", "20.4.2", ["FN-EXPORT.1"]),
    ("Exec block tags (code-generation dedup)", "20.5.4", ["EXEC-TT.6"]),
    ("`message` on both solve and target platforms", "21.1.3", ["LIB-MSG.3b"]),
    ("Grouping realizations of executors (target execution units)", "21.8", ["LIB-TEU.1", "LIB-TEU.2"]),
    ("Target-time communication between executors (channels)", "21.9", ["LIB-CHAN.1a", "LIB-CHAN.2"]),
    ("Sharing an address claim between overlapping actions", "21.11", ["MEM-CLAIM.15"]),
    ("Negative offsets in `make_handle_from_claim`/`_from_handle`", "21.13.4", ["DT-ADDR.2s", "DT-ADDR.3s"]),
    ("`mem_access_desc_s` argument to the access functions", "21.13.9", ["LIB-MEM.6", "LIB-MEM.6x"]),
    ("Register base types for register collections", "21.14", ["DT-REG.7"]),
    ("Symbolic representation of registers in target code", "21.14.6", ["LIB-REG.11"]),
]

# (row ids, what goes wrong) -- curated from the area files' Notes and Gaps.
SILENT = [
    (["CS.25", "EX-IN.12"], "`unique arr[a..b]` (3.1) is accepted and not enforced: duplicates inside the slice."),
    (["DT-ADDR.2s", "DT-ADDR.3s"], "`sub=true` (3.1 negative offsets) is ignored on bc: the handle is the address plus the offset."),
    (["FN-IMPORT.4"], "An import function's `output`/`inout` parameter is passed by value on bc; the host's write is lost."),
    (["DT-LIST.14"], "A list parameter is passed by value on bc (a test pins it); LRM 20.3.2 passes collections by handle."),
    (["DT-STR.1"], "On bc an uninitialized `string` attribute can read the model's first string literal instead of `\"\"`."),
    (["ACT-REP.7", "ACT-X.14"], "`replicate` directly in a `select` becomes one branch that runs every copy."),
    (["ACT-CF.16"], "Activity `match` with several matching choices always takes the first."),
    (["ACT-TRAV.12"], "`a; a;` on one handle runs it twice; the traverse-once rule is enforced only with a `with`."),
    (["ACT-NAME.3"], "A parent constraint through a named sub-activity (`b1.my_seq.a.x == 7`) is ignored."),
    (["EX-CTX.3", "EX-CON.11"], "A struct literal compared through a traversed handle (`op.s == {.a = 3}`) is dropped from the constraint."),
    (["INH.9"], "`comp.foo()` in a base component's action runs the base function on a derived instance (Ex 241)."),
    (["FN-VIRT.5"], "An inherited body calls a shadowing static function instead of its own."),
    (["OVR.5"], "op-model-py ignores a component type override."),
    (["COV-BIN.4"], "Coverage bin `[v..]` is read as the single value `v`."),
    (["COV-BIN.6"], "Sized array bins drop duplicate values."),
    (["COV-X.5"], "Cross bins `with` are evaluated on the sampled values, not on the coverpoint bins (Ex 210)."),
    (["COV-CP.6"], "A coverpoint's declared data type is ignored."),
    (["COV-SMP.2", "COV-SMP.3"], "Covergroups in buffers, streams, states and resources are never sampled."),
    (["TPL.12"], "Template declaration rules (defaults last, legal value-parameter types) are not checked."),
]


def cells(line):
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def rows(path):
    for line in open(path):
        if line.startswith("| ") and not line.startswith("| ID"):
            c = cells(line)
            if len(c) == 7:
                yield c


def anchor(area_file):
    return "area-" + area_file[0]


def main(out_path=OUT):
    commit = SURVEYED
    by_id = {}
    summary = ["| Area | LRM | Rows | " + " | ".join(WORDS) + " |",
               "|---|---|---|" + "---|" * len(WORDS)]
    totals = {k: collections.Counter() for k in ("bc", "op-model")}
    for f, title, lrm, _ in AREAS:
        cnt = collections.Counter()
        n = 0
        for c in rows(os.path.join(HERE, f)):
            n += 1
            by_id.setdefault(c[0], (f, c))
            cnt[c[3]] += 1
            totals["bc"][c[3]] += 1
            totals["op-model"][c[4] if c[4] in WORDS else "mixed"] += 1
        summary.append(f"| [{title}](#{anchor(f)}) | {lrm} | {n} | "
                       + " | ".join(str(cnt[w]) for w in WORDS) + " |")
    cols = WORDS + ["mixed"]
    tot = ["| Column | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for k, cnt in totals.items():
        tot.append(f"| {k} | " + " | ".join(str(cnt[w]) for w in cols) + " |")
    tot.append("")
    tot.append("`mixed` is an op-model cell where the four targets differ.")

    def ref(i):
        f, _ = by_id[i]
        return f"[{i}](#{anchor(f)})"

    new31 = []
    for title, lrm, ids in NEW31:
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise SystemExit(f"NEW31 {title}: no row {missing}")
        st = [by_id[i][1] for i in ids]
        col = lambda k: " / ".join(dict.fromkeys(s[k] for s in st))
        new31.append(f"| {title} | {lrm} | {', '.join(ref(i) for i in ids)} | "
                     f"{col(3)} | {col(4)} |")

    silent = []
    for ids, text in SILENT:
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise SystemExit(f"SILENT {text}: no row {missing}")
        silent.append(f"- {text} ({', '.join(ref(i) for i in ids)})")

    out = [FRONT.format(commit=commit, summary="\n".join(summary),
                        totals="\n".join(tot), new31="\n".join(new31),
                        silent="\n".join(silent))]
    for f, title, lrm, note in AREAS:
        out.append(f'<a id="{anchor(f)}"></a>\n\n## {title} (LRM {lrm})\n\n{note}\n')
        body = open(os.path.join(HERE, f)).read()
        body = body[body.index("\n## "):]          # drop the area's own preamble
        body = re.sub(r"^(#+) ", lambda m: "#" + m.group(1) + " ", body, flags=re.M)
        out.append(body.strip() + "\n")
    with open(out_path, "w") as fp:
        fp.write("\n".join(out))
    return len(by_id)


if __name__ == "__main__":
    out_path = sys.argv[1] if len(sys.argv) > 1 else OUT
    print(f"wrote {out_path}: {main(out_path)} rows")
