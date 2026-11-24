"""LRM example sweep (full-PSS plan F0.4).

Runs each LRM-style example and construct probe through pssc's bc pipeline
-- parse, link, ast2ir, lower, run (pyvm, dv-solve) -- and records the last
stage it reaches and the first error. Writes ``docs/pss-feature-support.md``,
the generated feature-support matrix::

    PYTHONPATH=./src python scripts/lrm_sweep.py            # rewrite the doc
    PYTHONPATH=./src python scripts/lrm_sweep.py --check    # print, no write

Inputs: the pss-corpus buckets in :data:`BUCKETS` (LRM-modelled examples)
and ``scripts/lrm_probes/*.pss`` (one small model per construct whose
support the plan's ledger left open). The root component is ``pss_top``, or
else one that no other component of the file instantiates; the action is
``Entry``, else the last one named ``*test*``, else the last compound one,
else the last one -- of the root, or of the other components of the file
when the root has none.
"""
import argparse
import os
import re
import signal
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
CORPUS = os.path.join(ROOT, "packages", "pss-corpus", "curated")
PROBES = os.path.join(_HERE, "lrm_probes")
DOC = os.path.join(ROOT, "docs", "pss-feature-support.md")

#: corpus buckets swept, in report order
BUCKETS = ("lrm31", "language-ref", "pss31")
#: pipeline stages, in order; "run" reached means the whole pipeline passed
STAGES = ("parse", "link", "ast2ir", "lower", "run")
#: seconds one model may take
TIMEOUT = 30


class _Timeout(Exception):
    pass


def _alarm(_sig, _frame):
    raise _Timeout(f"over {TIMEOUT} s")


def _first_line(e) -> str:
    text = str(e).strip().splitlines()
    msg = text[0] if text else ""
    msg = msg.replace(ROOT + os.sep, "")
    return f"{type(e).__name__}: {msg}"[:160]


def _lrm_ref(text: str) -> str:
    """The LRM section or Syntax numbers the file's header comment cites."""
    head = "\n".join(ln for ln in text.splitlines()[:20] if ln.lstrip().startswith("//"))
    m = re.search(r"(Syntax [0-9](?:[0-9, \-–]*[0-9])?)", head)
    if m:
        return m.group(1)
    m = re.search(r"\bLRM[ :]*([0-9][0-9.]*(?:[ ,]+[0-9][0-9.]*)*)", head)
    return f"LRM {m.group(1).strip(' ,')}" if m else ""


def _type_name(t) -> str:
    return getattr(t, "name", None) or type(t).__name__


def pick_root(ctx, text: str):
    """``(component, action)`` to run, or ``(None, None)``."""
    tm = ctx.type_map
    comps = [c for c in re.findall(r"\bcomponent\s+(\w+)", text) if c in tm]
    if not comps:
        return None, None
    if "pss_top" in comps:
        top = "pss_top"
    else:
        used = set()
        for c in comps:
            for f in getattr(tm[c], "fields", ()) or ():
                dt = getattr(f, "datatype", None) or getattr(f, "type", None)
                used.add(_type_name(dt).split("::")[-1] if dt is not None else "")
        tops = [c for c in comps if c not in used]
        top = (tops or comps)[-1]

    def actions(c):
        return [k for k, v in tm.items()
                if k.startswith(c + "::") and k.count("::") == 1
                and type(v).__name__ == "DataTypeClass"
                and re.search(r"\baction\s+%s\b" % re.escape(k.split("::")[-1]), text)
                and not getattr(v, "is_abstract", False)]

    # a top without actions runs one of its sub-components' (``<comp>::<action>``)
    acts = actions(top) or [a for c in comps if c != top for a in actions(c)]
    if not acts:
        return top, None
    short = lambda k: k.split("::")[-1]
    pick = ([a for a in acts if short(a) == "Entry"]
            or [a for a in acts if "test" in short(a)]
            or [a for a in acts if getattr(tm[a], "activity_ir", None)]
            or acts)[-1]
    return top, short(pick) if pick.startswith(top + "::") else pick


def sweep_one(path: str) -> dict:
    """Run one file; the result has ``stage`` (last stage passed, or "")."""
    import pssc
    from pssc.ast2ir import AstToIrTranslator
    from zuspec.ir.core.xf import PSSToScenarioPass
    from zuspec.be.bc.lower import lower_module
    from zuspec.be.bc.interp import NativeBlobBackend, run_model

    with open(path) as fp:
        text = fp.read()
    res = {"path": path, "ref": _lrm_ref(text), "stage": "", "error": "", "root": ""}
    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(TIMEOUT)
    stage = "parse"
    try:
        parser = pssc.Parser()
        parser.parse([path])
        res["stage"] = stage = "parse"
        stage = "link"
        linked = parser.link()
        res["stage"] = stage
        stage = "ast2ir"
        ctx = AstToIrTranslator().translate(linked, files=parser.file_map)
        if ctx.errors:
            res["error"] = f"ast2ir: {str(ctx.errors[0]).splitlines()[0][:150]}"
            return res
        res["stage"] = stage
        stage = "lower"
        comp, action = pick_root(ctx, text)
        if not action:
            res["error"] = "lower: no runnable action found"
            return res
        res["root"] = f"{comp}::{action}"
        # address claims are bound and placed as `pssc test` does (F7.3)
        from pssc.testing import bc_session
        claims = bc_session._bind_claims(ctx, comp)
        bc_session._refuse_alloc_modes(ctx, claims)
        if claims:
            bc_session._place_claims(ctx, comp, claims)
        module = PSSToScenarioPass(root=comp, exports=[action]).lower(ctx)
        model = lower_module(module, entry_action=action, solve_unconstrained=True)
        res["stage"] = stage
        stage = "run"
        run_model(model, seed=1, solve_backend=NativeBlobBackend(), out=lambda _: None)
        res["stage"] = stage
    except BaseException as e:      # noqa: BLE001 -- the first error is the result
        if isinstance(e, KeyboardInterrupt):
            raise
        res["error"] = f"{stage}: {_first_line(e)}"
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    return res


def inputs(buckets=BUCKETS, probes=True):
    """``(group, path)`` of every file swept, in report order."""
    for b in buckets:
        d = os.path.join(CORPUS, b)
        for f in sorted(os.listdir(d)):
            if f.endswith(".pss"):
                yield b, os.path.join(d, f)
    if probes:
        for f in sorted(os.listdir(PROBES)):
            if f.endswith(".pss"):
                yield "probes", os.path.join(PROBES, f)


def _cell(s: str) -> str:
    return s.replace("|", "\\|").replace("`", "'")


def render(results) -> str:
    n_ok = sum(r["stage"] == "run" for _g, r in results)
    out = [
        "# PSS feature support on bc (generated)",
        "",
        "Generated by `scripts/lrm_sweep.py`; do not edit. Each LRM-modelled",
        "example (pss-corpus `curated/` buckets) and each construct probe",
        "(`scripts/lrm_probes/`) is run through parse, link, ast2ir, lower and",
        "run (pyvm, dv-solve, seed 1). *Reached* is the last stage that passed:",
        "`run` means the whole pipeline ran without an error; it does not show",
        "that the construct did what the LRM says (nothing checks the output).",
        "*First error* is the stage that failed and its message. The plan's feature ledger",
        "(`docs/design/full-pss-implementation-plan.md` §1) is read from this table.",
        "",
        f"{n_ok} of {len(results)} models run end to end.",
    ]
    group = None
    for g, r in results:
        if g != group:
            group = g
            title = "Construct probes" if g == "probes" else f"Corpus bucket `{g}`"
            out += ["", f"## {title}", "",
                    "| File | LRM | Root | Reached | First error |",
                    "|---|---|---|---|---|"]
        name = os.path.basename(r["path"])
        out.append(f"| `{name}` | {_cell(r['ref'])} | {_cell(r['root'])} | "
                   f"{r['stage'] or '-'} | {_cell(r['error'])} |")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="print the table, do not write")
    ap.add_argument("--out", default=DOC, help="output file (default: %(default)s)")
    ap.add_argument("files", nargs="*", help="sweep only these files")
    args = ap.parse_args(argv)
    if args.files:
        todo = [("files", os.path.abspath(f)) for f in args.files]
    else:
        todo = list(inputs())
    results = [(g, sweep_one(p)) for g, p in todo]
    text = render(results)
    if args.check or args.files:
        sys.stdout.write(text)
    else:
        with open(args.out, "w") as fp:
            fp.write(text)
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
