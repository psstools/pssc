"""The code fingerprint and the ``uptodate:`` hook (``pssc.dvflow.fingerprint``).

dv-flow restores a task's last output without calling it while the task's
params and inputs are unchanged. A change to pssc (or a runtime file it
copies out) was therefore invisible to every flow; the hook makes dv-flow
ask whether the code changed too.
"""
import asyncio
import os
import types
from pathlib import Path

from pssc.dvflow import fingerprint as fp

from .conftest import requires_dfm


def test_text_by_content_binary_by_stat(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "lib.so").write_bytes(b"\0" * 8)
    base = fp.files_fingerprint([str(tmp_path)])
    # a touch changes nothing for text: a checkout must not rebuild
    os.utime(tmp_path / "a.py", ns=(1, 1))
    assert fp.files_fingerprint([str(tmp_path)]) == base
    (tmp_path / "a.py").write_text("x = 2\n")
    edited = fp.files_fingerprint([str(tmp_path)])
    assert edited != base
    # a rebuilt extension is seen by its mtime, not hashed (47 MB)
    os.utime(tmp_path / "lib.so", ns=(2, 2))
    assert fp.files_fingerprint([str(tmp_path)]) != edited
    (tmp_path / "b.sv").write_text("// new file\n")
    assert fp.files_fingerprint([str(tmp_path)]) not in (base, edited)


def test_code_fingerprint_covers_the_share_files():
    """The runtime SV a task copies out is inside the fingerprinted
    packages, so editing it invalidates the task."""
    import pssc
    share = Path(pssc.__file__).parent / "share" / "sv" / "pssvm_pkg.sv"
    dirs = fp._package_dirs("pssc")
    assert any(str(share).startswith(d) for d in dirs)
    assert fp.code_fingerprint() == fp.code_fingerprint()


def test_hook():
    now = fp.code_fingerprint()
    run = lambda m: asyncio.run(fp.UpToDate(types.SimpleNamespace(memento=m)))
    assert run({"code": now}) is True
    assert run({"code": "stale"}) is False
    assert run({"hash": "x"}) is False          # an old memento re-runs once
    assert run(None) is False


def test_every_pssc_task_has_the_hook():
    text = (Path(fp.__file__).parent / "flow.yaml").read_text()
    runs = text.count("run: pssc.dvflow.")
    assert runs and text.count("uptodate: pssc.dvflow.fingerprint.UpToDate") == runs


_MODEL = """\
component pss_top {
    action Entry { exec body { } }
}
"""


@requires_dfm
def test_a_code_change_reruns_a_task_dvflow_would_skip(tmp_path, monkeypatch):
    """The bug: same sources, same params, different pssc -> dv-flow
    restored the old output. With the hook it runs the task again."""
    from dv_flow.mgr import TaskSetRunner
    from dv_flow.mgr.task_graph_builder import TaskGraphBuilder
    from pssc.dvflow import common
    from .conftest import _make_loader

    rundir = str(tmp_path / "rundir")
    (tmp_path / "model.pss").write_text(_MODEL)

    def run():
        builder = TaskGraphBuilder(_make_loader([]), rundir)
        runner = TaskSetRunner(rundir)
        runner.builder = builder
        src = builder.mkTaskNode(
            "std.FileSet", name="pss_src", type="pssSource",
            base=str(tmp_path), include=["model.pss"], needs=[])
        node = builder.mkTaskNode("pssc.SvNative", name="task", needs=[src],
                                  export_action=["Entry"])
        return asyncio.run(runner.run(node))

    log = Path(rundir)
    assert run().changed is True
    assert run().changed is False                     # unchanged: skipped
    compiled = [p.stat().st_mtime_ns for p in log.rglob("pssc_compile.log")]
    assert compiled

    other = lambda *a, **k: "0" * 32                  # "pssc was edited"
    monkeypatch.setattr(fp, "code_fingerprint", other)
    monkeypatch.setattr(common, "code_fingerprint", other)
    assert run().changed is True
    again = [p.stat().st_mtime_ns for p in log.rglob("pssc_compile.log")]
    assert again != compiled                          # it really recompiled
