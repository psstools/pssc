"""The ``pssc-bc-sim`` adapter: a compliance test on bc, run in a simulator.

Lane S1 of the simulation plan: the image ``pssc-bc`` lowers (:func:`pssc_bc.lower`,
the same outcome mapping up to the run) is written to a ``.zbc`` file and run
by be-bc's generic bench (``share/sv/tb``, top ``pssvm_tb``) in Verilator, on
the C engine over DPI-C -- no Python in the simulation. The bench runs the
image's own entry (``+pssvm.tb.entry``) once; one build serves every test
(:func:`build`), only the image changes.

``message()`` text reaches the bench's output channel as ``PSSVM-OUT: msg``
lines; those texts, in order, are the log. Every run records the engine's
debug events (``+pssvm.tb.opts=..,trace=sim.pstrace``); :func:`trace_diff`
compares them with a standalone run of the same engine (lane S2). With a
*fuzz* seed the bench draws each access's latency and a delay before each
import returns from that seed (``+pssvm.tb.fuzz``, M8d3): the records must not
change, only their times. Run outcome:

==============================================  =============
``PSSVM-ENTRY: PASS``                           ok
``PSSVM-ERROR`` naming an unsat solve           solve_fail
any other engine error, no PASS line, a crash   runtime_error
==============================================  =============
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from zuspec.be.bc.bench import plusargs as bench_plusargs

try:
    from . import diagnostics, pssc_bc
except ImportError:                                   # run as a script
    import diagnostics
    import pssc_bc

TOOL = "pssc"
TARGET = "bc-sim"
VERBOSITY = pssc_bc.VERBOSITY
_MSG = "PSSVM-OUT: msg "
TRACE = "sim.pstrace"
_REPO = Path(__file__).resolve().parents[3]
FUZZ_RANGE = (0x1, 0x40)                              # +pssvm.tb.fuzz <lo>:<hi>


def fuzz_seeds() -> List[int]:
    """The timing-fuzz seeds ``PSSC_SIM_FUZZ`` (``1,2,3``) asks for; none: off."""
    return [int(s) for s in os.environ.get("PSSC_SIM_FUZZ", "").split(",") if s.strip()]


def verilator() -> Optional[str]:
    v = shutil.which("verilator")
    if v:
        return v
    v = _REPO / "packages" / "verilator" / "bin" / "verilator"
    return str(v) if v.exists() else None


def _bench_args(d: Path, lib: Path) -> List[str]:
    from pssc import cli
    return ["--binary", "--timing", "--timescale", "1ns/1ns", "-Wno-fatal",
            "-o", "simv", "--Mdir", "obj", f"+incdir+{cli.sv_rt_bc_dir()}",
            str(cli.sv_rt_bc_pkg("c")), str(d / "pssvm_pkg.sv"),
            str(d / "tb" / "pssvm_tb_pkg.sv"), str(d / "tb" / "pssvm_tb.sv"),
            "-LDFLAGS", str(lib), "-LDFLAGS", f"-Wl,-rpath,{lib.parent}",
            "--top-module", "pssvm_tb"]


def bench_key(tool: str, args: Sequence[str]) -> str:
    """What the bench is built from: the Verilator binary, its arguments (the
    engine library's path is keyed by its C sources) and the SV sources. Images
    are not part of it -- they are loaded at run time (``+pssvm.img=``)."""
    h = hashlib.sha256()
    for part in [tool, *args]:
        h.update(part.encode() + b"\0")
    for a in args:
        if a.endswith(".sv"):
            h.update(Path(a).read_bytes())
        elif a.startswith("+incdir+"):       # the runtime's .svh files
            for f in sorted(Path(a[len("+incdir+"):]).glob("*.svh")):
                h.update(f.read_bytes())
    return h.hexdigest()


def build(work: str) -> str:
    """Build the bench (C engine over DPI-C) under *work*; returns the simv path.

    The build is stamped with :func:`bench_key` (``obj/bench.key``); a later
    call on the same *work* with an unchanged key reuses the simv as is."""
    from pssc import cli
    from pssc.testing.native import engine_lib
    d = cli.sv_pssvm_dir()
    lib = Path(engine_lib(solver=True))         # action roots randomize
    tool = verilator()
    args = _bench_args(d, lib)
    key = bench_key(tool, args)
    simv = os.path.join(work, "obj", "simv")
    stamp = os.path.join(work, "obj", "bench.key")
    if os.path.exists(simv) and os.path.exists(stamp) and open(stamp).read() == key:
        return simv
    env = dict(os.environ, PATH=str(Path(tool).parent) + os.pathsep + os.environ["PATH"])
    r = subprocess.run([tool, *args], cwd=work, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError("bench build failed:\n" + r.stderr[-3000:])
    with open(stamp, "w") as fp:
        fp.write(key)
    return simv


def run(sources: Sequence[str], root: str, seed: int, out_dir: str, simv: str,
        fuzz: Optional[int] = None) -> str:
    """Run *root* from *sources* once with *seed* in *simv*; write log.txt +
    outcome.json (and sim.log, the simulator's output). Returns the outcome.
    *fuzz*: randomize the bench's timing with that seed."""
    os.makedirs(out_dir, exist_ok=True)
    lines: List[str] = []
    diags: List[dict] = []
    outcome, detail, model = pssc_bc.lower(sources, root, diags)
    if model is not None:
        outcome, detail = _sim(model, seed, out_dir, simv, lines, diags, fuzz)
    with open(os.path.join(out_dir, "log.txt"), "w") as fp:
        fp.write("".join(line + "\n" for line in lines))
    diagnostics.write(out_dir, outcome, detail, diags, seed_honored=True, tool=TOOL,
                      tool_version=pssc_bc._version(), target=TARGET)
    return outcome


def _sim(model, seed, out_dir, simv, lines, diags, fuzz=None):
    img = os.path.join(out_dir, "model.zbc")
    try:
        data = model.to_bytes()
    except ValueError as e:                           # no image record for it yet
        return "unsupported", str(e)
    with open(img, "wb") as fp:
        fp.write(data)
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)                       # no Python in the simulation
    timing = [] if fuzz is None else [f"+pssvm.tb.fuzz={fuzz:x}:{FUZZ_RANGE[0]:x}:{FUZZ_RANGE[1]:x}"]
    try:
        r = subprocess.run(
            [simv, f"+pssvm.img={img}", "+pssvm.tb.entry=.",
             f"+pssvm.tb.opts=seed={seed},verbosity={VERBOSITY},trace={TRACE}",
             *bench_plusargs(model), *timing],        # the image's regions (F7.6a)
            cwd=out_dir, capture_output=True, text=True, timeout=120, env=env)
    except subprocess.TimeoutExpired:
        return "runtime_error", "the simulation timed out"
    with open(os.path.join(out_dir, "sim.log"), "w") as fp:
        fp.write(r.stdout + r.stderr)
    errors = []
    passed = False
    for ln in r.stdout.splitlines():
        if ln.startswith(_MSG):
            lines.append(ln[len(_MSG):])
        elif ln.startswith("PSSVM-ERROR"):
            errors.append(ln)
            diags.extend(diagnostics.from_pssvm_error(ln))
        elif ln.startswith("PSSVM-ENTRY: PASS"):
            passed = True
    if passed and r.returncode == 0:
        bad = _write_coverage(model, out_dir)
        if bad:
            # an illegal covergroup bin hit fails the run at the bin (F4.8c)
            diags.extend(diagnostics._diag(h) for h in bad if h.get("line"))
            return "runtime_error", "\n".join(h["message"] for h in bad)
        return "ok", ""
    detail = "\n".join(errors) or f"simulation exit {r.returncode}:\n{r.stdout[-2000:]}"
    if "unsat" in detail:
        return "solve_fail", detail
    return "runtime_error", detail


def _write_coverage(model, out_dir: str) -> None:
    """``coverage.json`` (as pssc-bc writes it) from the simulated run's
    ``cov`` trace records (F4.6): the C engine records each sample, the host
    bins them against the image's covergroup descriptions. Returns the
    illegal bins hit (``cov.covergroup.illegal_hits``)."""
    covgs = getattr(model, "covgs", None)
    path = os.path.join(out_dir, TRACE)
    if not covgs or not os.path.exists(path):
        return []
    from zuspec.be.bc.cov.covergroup import bin_samples, illegal_hits, samples_from_trace
    from zuspec.be.bc.trace import binary
    with open(path, "rb") as fp:
        samples = samples_from_trace(binary.read(fp.read())[2])
    report = bin_samples(covgs, samples)
    with open(os.path.join(out_dir, "coverage.json"), "w") as fp:
        json.dump(pssc_bc.coverage_export(report), fp, indent=1)
    return illegal_hits(covgs, report)


def standalone_trace(model, seed: int) -> bytes:
    """The binary trace of *model*'s own entry run once with *seed* on the C
    engine outside a simulator, as the bench runs it: the same library, the
    same options, imports answered 0 (the bench's default) and memory a
    sparse RAM that reads 0 where nothing was written (the bench's)."""
    from zuspec.be.bc.interp.extern import Memory
    from zuspec.rt.eng.host import Engine, run_sync
    from pssc.testing.native import _action_obj, engine_lib

    class _Zero:
        def call(self, fn_id, args):
            return 0

    entry = next((n for n, e in model.entries.items()
                  if e.coro == model.entry_coro), "")
    data = bytearray()
    with Engine(engine_lib(solver=True), model.to_bytes(),
                opts=f"seed={seed},verbosity={VERBOSITY}") as eng:
        eng.trace(data.extend)
        try:
            run_sync(eng.call("", seed=seed, obj_slots=_action_obj(model, entry)),
                     Memory(), import_provider=_Zero())
        except Exception:                             # the trace up to the error
            pass
    return bytes(data)


def trace_diff(out_dir: str, seed: int):
    """The first difference between the simulated run's trace in *out_dir*
    and a standalone C run's (be-bc ``trace.steps.diff``; None: none), and
    whether every event record is the same too (time and wall stamps aside).
    A test that never reached the simulator (a compile diagnostic) has none."""
    from zuspec.be.bc.model import ZbcModel as Model
    from zuspec.be.bc.trace import binary, steps
    if not os.path.exists(os.path.join(out_dir, TRACE)):
        return None, True
    with open(os.path.join(out_dir, "model.zbc"), "rb") as fp:
        model = Model.from_bytes(fp.read())
    with open(os.path.join(out_dir, TRACE), "rb") as fp:
        sim = binary.read(fp.read())[2]
    alone = binary.read(standalone_trace(model, seed))[2]
    d = steps.diff(steps.steps(sim), steps.steps(alone))
    return d, [_plain(r) for r in sim] == [_plain(r) for r in alone]


def _plain(rec):
    return {k: v for k, v in rec.items() if k not in ("t", "time", "wall")}


if __name__ == "__main__":                            # pragma: no cover
    sys.exit("pssc-bc-sim runs in-process only (test_compliance_bc_sim.py)")
