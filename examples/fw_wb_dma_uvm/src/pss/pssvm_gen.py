"""dv-flow task: the SystemVerilog model API from THIS repo's pssc.

The bench's own `pssc.OpModelSv` task belongs to the pssc installed in the
fw-wb-dma packages. This one runs the pssc this example lives in, as a
subprocess with that repo's Python (`PSSC_ROOT`, `PSSC_PYTHON`; env.sh sets
both), on target `op-model-sv-vm --with-gen`. The package it writes holds the
generated model AND the pyvm facade, and `<root>_root_sel::create` picks one
at run time from `+pssvm.impl=gen|vm` (default gen).

Output, in compile order: `zsp_rt_bc_pkg.sv` (the generic runtime; one of
its two variants, below) with the `.svh` files it includes, `pssvm_pkg.sv`
(its PSS face), `pssvm_uvm_pkg.sv` (the report catcher that forwards
uvm_error to the engine; the env compiles UVM first), `pssc_reg_pkg.sv`,
`<package>.sv`. All are copied from this repo (the runtime from be-bc or
rt-eng, its PSS face from pssc's `share/sv`) into the run directory, which is the FileSet's include directory.

Which `zsp_rt_bc_pkg.sv` is copied chooses the interpreter (design
pssvm-in-practice.md §2.1); the SV that uses it is the same. By default
(`dpi` on) it is pyvm's variant: pyhdl-if's `pyhdl_if.sv` and DPI library
(from the `hdl_if` of the Python running dv-flow) come first.

With `native` on (dpi then off), it is the C engine's variant (zuspec-rt-eng)
and the image holds no Python: the engine library (`pssc sv-pssvm-path
--lib`) is linked in pyhdl-if's place.
"""
import asyncio
import hashlib
import os
import shutil


#: The code of THIS repo (`PSSC_ROOT`) that shapes these tasks' output: pssc,
#: its parser and engine packages (the runtime SV files the tasks copy out
#: live in them). dv-flow restores a task's last output without calling it
#: while its params and inputs are unchanged, so a task records this
#: fingerprint in its memento and names `UpToDate` as its `uptodate:` hook
#: (pssc `dvflow/fingerprint.py`).
_CODE_DIRS = ("src/pssc", "packages/pssparser/python/pssparser",
              "packages/zuspec-ir-core/src/zuspec/ir/core",
              "packages/zuspec-be-bc/src/zuspec/be/bc",
              "packages/zuspec-solver/src/zuspec/solver",
              "packages/zuspec-rt-core/src/zuspec/rt/core",
              "packages/zuspec-rt-eng/src/zuspec/rt/eng",
              "packages/dv-solve/src/dv_solve")
_code_fp = None


def _code():
    """The fingerprint of `_CODE_DIRS` under `PSSC_ROOT` and of this file,
    by pssc's `files_fingerprint` (loaded from that tree, not from the pssc
    dv-flow imports). Once per process."""
    global _code_fp
    if _code_fp is None:
        import importlib.util
        root = os.environ.get("PSSC_ROOT", "")
        spec = importlib.util.spec_from_file_location(
            "_pssc_fingerprint",
            os.path.join(root, "src/pssc/dvflow/fingerprint.py"))
        fp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fp)
        _code_fp = fp.files_fingerprint(
            [os.path.join(root, d) for d in _CODE_DIRS]
            + [os.path.abspath(__file__)])
    return _code_fp


async def UpToDate(ctxt):
    """dv-flow `uptodate:` hook: up to date only while the code that made
    the output is unchanged."""
    m = ctxt.memento
    return isinstance(m, dict) and m.get("code") == _code()


def _params(input, name, default):
    v = getattr(input.params, name, None)
    return default if v in (None, "") else v


def _sources(input):
    out = []
    for fs in input.inputs:
        if getattr(fs, "filetype", None) != "pssSource":
            continue
        for f in fs.files:
            out.append(f if os.path.isabs(f) else os.path.join(fs.basedir, f))
    return out


async def _engine_lib(py, root):
    """The C engine's DPI library, built (and cached) by pssc on demand."""
    env = dict(os.environ, PSSC_NO_DAEMON="1",
               PYTHONPATH=os.path.join(root, "src"))
    proc = await asyncio.create_subprocess_exec(
        py, "-m", "pssc", "sv-pssvm-path", "--lib", env=env,
        stdout=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate()
    return out.decode().strip() if proc.returncode == 0 else None


async def OpModelSvVm(ctxt, input):
    from dv_flow.mgr import FileSet, TaskDataResult
    root = os.environ.get("PSSC_ROOT")
    py = os.environ.get("PSSC_PYTHON")
    if not root or not py:
        print("pssvm_gen: PSSC_ROOT/PSSC_PYTHON unset (source env.sh)")
        return TaskDataResult(status=1, changed=True)
    rundir = input.rundir
    os.makedirs(rundir, exist_ok=True)
    rootc = _params(input, "root", "wb_dma_c")
    pkg = _params(input, "package_name", rootc + "_pkg")
    srcs = _sources(input)
    # `verbatim`: the bench names enum items as the model does (WB_DMA_DONE).
    items = _params(input, "enum_items", "verbatim")
    argv = ["compile", *srcs, "-t", "op-model-sv-vm", "--with-gen",
            "--sv-enum-items", items, "--root", rootc,
            "--package-name", pkg, "-o", rundir]

    h = hashlib.md5(" ".join(argv).encode())
    for f in srcs:
        with open(f, "rb") as fp:
            h.update(fp.read())
    share = os.path.join(root, "packages/zuspec-be-bc/src/zuspec/be/bc/share/sv")
    native = _params(input, "native", False)
    dpi = _params(input, "dpi", True) and not native
    h.update(b"dpi" if dpi else b"")
    h.update(b"native" if native else b"")
    # the runtime: (name in the run directory, source), in compile order
    variant = (os.path.join(root, "packages/zuspec-rt-eng/src/zuspec/rt/eng/"
                            "share/sv/zsp_rt_bc_pkg.sv") if native else
               os.path.join(share, "zsp_rt_bc_pkg.sv"))
    rt = [("zsp_rt_bc_pkg.sv", variant)]
    rt += [(f, os.path.join(share, f)) for f in
           ("zsp_rt_bc_common.svh", "zsp_rt_bc_if.svh", "zsp_rt_bc_defaults.svh")]
    # the PSS face is pssc's
    pssc_sv = os.path.join(root, "src/pssc/share/sv")
    rt += [(f, os.path.join(pssc_sv, f)) for f in ("pssvm_pkg.sv", "pssvm_uvm_pkg.sv")]
    for _, f in rt:
        with open(f, "rb") as fp:
            h.update(fp.read())
    sig = h.hexdigest()

    files = [n for n, _ in rt if n.endswith(".sv")] + ["pssc_reg_pkg.sv", pkg + ".sv"]
    out = [FileSet(src=input.name, filetype="systemVerilogSource",
                   basedir=rundir, files=files, incdirs=[rundir])]
    if native:
        lib = await _engine_lib(py, root)
        if lib is None:
            print("pssvm_gen: `pssc sv-pssvm-path --lib` failed")
            return TaskDataResult(status=1, changed=True)
        out.append(ctxt.mkDataItem("hdlsim.SimElabArgs", dpilibs=[lib]))
    if dpi:
        import hdl_if
        hshare = os.path.join(hdl_if.share(), "dpi")
        lib = hdl_if.get_entry()
        out = [FileSet(src=input.name, filetype="systemVerilogSource",
                       basedir=hshare, files=["pyhdl_if.sv"], incdirs=["."],
                       defines=["HAVE_PYHDL_IF"]),
               *out]
        # The library rides an elab-args item, not a systemVerilogDPI
        # FileSet: the image links it either way, but hdlsim's Verilator run
        # task rejects a DPI FileSet that reaches it through the image.
        out.append(ctxt.mkDataItem("hdlsim.SimElabArgs", dpilibs=[lib]))
    prev = input.memento or {}
    if (not input.changed and prev.get("sig") == sig
            and prev.get("code") == _code()
            and all(os.path.isfile(os.path.join(rundir, f)) for f in files)):
        return TaskDataResult(changed=False, output=out, memento=prev)

    env = dict(os.environ, PSSC_NO_DAEMON="1",
               PYTHONPATH=os.path.join(root, "src"))
    with open(os.path.join(rundir, "pssc_compile.log"), "w") as logf:
        proc = await asyncio.create_subprocess_exec(
            py, "-m", "pssc", *argv, cwd=rundir, env=env,
            stdout=logf, stderr=asyncio.subprocess.STDOUT)
        rc = await proc.wait()
    if rc != 0:
        print("pssvm_gen: pssc failed; see %s/pssc_compile.log" % rundir)
        return TaskDataResult(status=1, changed=True)
    for n, f in rt:
        shutil.copy(f, os.path.join(rundir, n))
    return TaskDataResult(status=0, changed=True, output=out,
                          memento={"sig": sig, "code": _code()})


async def PssvmImage(ctxt, input):
    """The pyvm image of the same sources (`pssc build --api --image`), for
    the `+pssvm.impl=vm` test cells. Output: an `hdlsim.SimRunArgs` item with
    `+pssvm.impl=vm +pssvm.img=<rundir>/<root>.zbc`, so a run task that needs
    this one starts the model on the engine the image compiled with no
    other change, and a `zuspecImage` FileSet holding the image (for
    `SvApi`). Param `impl` (default `vm`; `native` for the C engine's
    image) adds `--native` to the build: `+pssvm.impl` is `vm` either way.
    Param `exports`: the `--export-action` names and patterns (pssvm-plan
    8d: the actions the bench runs through `pssc sv-api`'s package)."""
    from dv_flow.mgr import FileSet, TaskDataResult
    root = os.environ.get("PSSC_ROOT")
    py = os.environ.get("PSSC_PYTHON")
    if not root or not py:
        print("pssvm_gen: PSSC_ROOT/PSSC_PYTHON unset (source env.sh)")
        return TaskDataResult(status=1, changed=True)
    rundir = input.rundir
    os.makedirs(rundir, exist_ok=True)
    rootc = _params(input, "root", "wb_dma_c")
    img = os.path.join(rundir, rootc + ".zbc")
    srcs = _sources(input)
    impl = _params(input, "impl", "vm")
    argv = ["build", *srcs, "--root", rootc, "--api", "--image", img]
    if impl == "native":
        # no Python in the simulator: refuse Python doubles up front
        argv.append("--native")
    for spec in _params(input, "exports", []):
        argv += ["--export-action", spec]

    h = hashlib.md5(" ".join(argv).encode())
    for f in srcs:
        with open(f, "rb") as fp:
            h.update(fp.read())
    sig = h.hexdigest()
    out = [ctxt.mkDataItem("hdlsim.SimRunArgs",
                           plusargs=["pssvm.impl=vm", "pssvm.img=" + img]),
           FileSet(src=input.name, filetype="zuspecImage", basedir=rundir,
                   files=[rootc + ".zbc"])]
    prev = input.memento or {}
    if (not input.changed and prev.get("sig") == sig
            and prev.get("code") == _code() and os.path.isfile(img)):
        return TaskDataResult(changed=False, output=out, memento=prev)

    env = dict(os.environ, PSSC_NO_DAEMON="1",
               PYTHONPATH=os.path.join(root, "src"))
    with open(os.path.join(rundir, "pssc_build.log"), "w") as logf:
        proc = await asyncio.create_subprocess_exec(
            py, "-m", "pssc", *argv, cwd=rundir, env=env,
            stdout=logf, stderr=asyncio.subprocess.STDOUT)
        rc = await proc.wait()
    if rc != 0:
        print("pssvm_gen: pssc build failed; see %s/pssc_build.log" % rundir)
        return TaskDataResult(status=1, changed=True)
    return TaskDataResult(status=0, changed=True, output=out,
                          memento={"sig": sig, "code": _code()})


async def SvApi(ctxt, input):
    """The image's typed SV API (`pssc sv-api`; pssvm-plan 8d): the
    `zuspecImage` from `PssvmImage` -> `<root>_rt_pkg.sv`. Needs the model
    package task (`OpModelSvVm`) too, and outputs what that one does (the
    runtime, `pssvm_pkg`, `pssc_reg_pkg`, the model package, the DPI
    library) followed by `<root>_rt_pkg.sv`, which imports them: dv-flow
    orders a consumer's inputs by its graph, not by `needs`, so the order
    is stated in one output. Built from the pyvm image for every build: the
    package is plain SV over either runtime variant, and only the pyvm
    cells create a root with it."""
    from dv_flow.mgr import FileSet, TaskDataResult
    root = os.environ.get("PSSC_ROOT")
    py = os.environ.get("PSSC_PYTHON")
    if not root or not py:
        print("pssvm_gen: PSSC_ROOT/PSSC_PYTHON unset (source env.sh)")
        return TaskDataResult(status=1, changed=True)
    imgs = [os.path.join(fs.basedir, f) for fs in input.inputs
            if getattr(fs, "filetype", None) == "zuspecImage" for f in fs.files]
    if len(imgs) != 1:
        print("pssvm_gen.SvApi: expected one zuspecImage input, got %d" % len(imgs))
        return TaskDataResult(status=1, changed=True)
    rundir = input.rundir
    os.makedirs(rundir, exist_ok=True)
    pkg = _params(input, "package_name", "wb_dma_c_rt_pkg")
    sv = pkg + ".sv"
    model = [it for it in input.inputs
             if getattr(it, "filetype", None) not in ("zuspecImage", "pssSource")
             and getattr(it, "type", None) != "hdlsim.SimRunArgs"]
    out = [*model, FileSet(src=input.name, filetype="systemVerilogSource",
                           basedir=rundir, files=[sv])]
    h = hashlib.md5(pkg.encode())
    with open(imgs[0], "rb") as fp:
        h.update(fp.read())
    with open(os.path.join(root, "src/pssc/sv_api.py"), "rb") as fp:
        h.update(fp.read())
    sig = h.hexdigest()
    prev = input.memento or {}
    if (not input.changed and prev.get("sig") == sig
            and prev.get("code") == _code()
            and os.path.isfile(os.path.join(rundir, sv))):
        return TaskDataResult(changed=False, output=out, memento=prev)
    env = dict(os.environ, PSSC_NO_DAEMON="1",
               PYTHONPATH=os.path.join(root, "src"))
    with open(os.path.join(rundir, "pssc_sv_api.log"), "w") as logf:
        proc = await asyncio.create_subprocess_exec(
            py, "-m", "pssc", "sv-api", imgs[0], "--package", pkg, "-o", sv,
            cwd=rundir, env=env, stdout=logf, stderr=asyncio.subprocess.STDOUT)
        rc = await proc.wait()
    if rc != 0:
        print("pssvm_gen: pssc sv-api failed; see %s/pssc_sv_api.log" % rundir)
        return TaskDataResult(status=1, changed=True)
    return TaskDataResult(status=0, changed=True, output=out,
                          memento={"sig": sig, "code": _code()})


async def Check(ctxt, input):
    """The bench's "does it still link" gate, run by THIS repo's pssc
    (`pssc parse`) in place of the fw-wb-dma packages' `pssc.Check`, whose
    older front end rejects syntax the model now uses (`do X with { ...
    this.comp ... }`). Emits nothing; the task passes its inputs through."""
    from dv_flow.mgr import TaskDataResult
    root = os.environ.get("PSSC_ROOT")
    py = os.environ.get("PSSC_PYTHON")
    if not root or not py:
        print("pssvm_gen: PSSC_ROOT/PSSC_PYTHON unset (source env.sh)")
        return TaskDataResult(status=1, changed=True)
    rundir = input.rundir
    os.makedirs(rundir, exist_ok=True)
    srcs = _sources(input)
    if not srcs:
        print("pssvm_gen.Check: no pssSource inputs")
        return TaskDataResult(status=1, changed=True)
    env = dict(os.environ, PSSC_NO_DAEMON="1",
               PYTHONPATH=os.path.join(root, "src"))
    log = os.path.join(rundir, "pssc_parse.log")
    with open(log, "w") as logf:
        proc = await asyncio.create_subprocess_exec(
            py, "-m", "pssc", "parse", "-q", *srcs, cwd=rundir, env=env,
            stdout=logf, stderr=asyncio.subprocess.STDOUT)
        rc = await proc.wait()
    if rc != 0:
        print("pssvm_gen: pssc parse failed; see %s" % log)
        return TaskDataResult(status=1, changed=True)
    return TaskDataResult(status=0, changed=True, memento={"code": _code()})
