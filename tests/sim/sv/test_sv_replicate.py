"""`replicate` under `parallel` on the SV targets (replicate-design §3.8, P6).

A replicate that is a branch of `parallel`/`schedule` runs its copies as
separate processes: one forked process per copy (`fork ... join_none` in a
loop, then `wait fork`), each with its own action handle and its own copy of
the index. Before P6 sv-pure lowered it as `repeat`, one branch holding a loop.
"""
import pytest

import pssc
from ._verilator import HAVE_VERILATOR, verilator_build_run


def _compile_pure(tmp_path, pss_text, export):
    src = tmp_path / "model.pss"
    src.write_text(pss_text)
    out = tmp_path / "out"
    res = pssc.compile(src, target="sv-pure", output_dir=str(out),
                       export_actions=[export], raise_on_error=False)
    return res, out


_RAND_COUNT = """import std_pkg::*;
component pss_top {
    action L { exec body { message(NONE, "L_RUN"); } }
    action T {
        rand bit[4] n;
        constraint n in [1..3];
        constraint n == 3;
        activity { parallel { replicate (n) { do L; } } }
    }
}
"""

_INDEXED = """import std_pkg::*;
component pss_top {
    action L {
        rand bit[8] x;
        exec body { message(NONE, "L_X=%d", x); }
    }
    action T {
        activity { parallel { replicate (i: 3) { do L with { x == i + 10; }; } } }
    }
}
"""


def test_sv_pure_parallel_replicate_forks_per_copy(tmp_path):
    """Each copy is its own `fork ... join_none`, then `wait fork`; each copy
    declares its own handle in the fork's scope."""
    res, out = _compile_pure(tmp_path, _RAND_COUNT, "T")
    assert not res.errors, res.errors
    gen = (out / "zsp_gen_pkg.sv").read_text()
    assert "join_none" in gen and "wait fork;" in gen, gen
    assert "repeat (n)" not in gen, gen
    fork_scope = gen.split("for (int _rk = 0; _rk < n; _rk++)", 1)[1]
    assert fork_scope.split("begin", 2)[1].count("_anon0;") == 1, gen


@pytest.mark.skipif(not HAVE_VERILATOR, reason="verilator not available")
def test_sv_pure_parallel_replicate_runs_count_copies(tmp_path):
    res, out = _compile_pure(tmp_path, _RAND_COUNT, "T")
    assert not res.errors, res.errors
    rc, log = verilator_build_run(out, top_module="zsp_test_top")
    assert rc == 0, f"build/run failed:\n{log}"
    assert log.count("L_RUN") == 3 and "ZSP_PURE_DONE" in log, log


def test_sv_pure_parallel_replicate_index_per_copy(tmp_path):
    """The index is copied in the fork's scope, so each copy keeps the value
    of its own iteration, not the loop's final value. (Structure only: sv-pure
    does not lower `do L with {...}` yet, so a run cannot show the values.)"""
    res, out = _compile_pure(tmp_path, _INDEXED, "T")
    assert not res.errors, res.errors
    gen = (out / "zsp_gen_pkg.sv").read_text()
    fork_scope = gen.split("for (int _rk = 0; _rk < 3; _rk++)", 1)[1]
    head = fork_scope.split("begin", 2)[1]
    assert "fork" in head and "automatic int i = _rk;" in head, gen


# -- sv-native (design D8): a constant count is N fork branches; any other
#    count under parallel is refused, located.

def _compile_native(tmp_path, pss_text, export):
    src = tmp_path / "model.pss"
    src.write_text(pss_text)
    out = tmp_path / "out"
    pssc.compile(src, target="sv-native", output_dir=str(out),
                 export_actions=[export])
    return out


def test_sv_native_parallel_replicate_constant_count_is_n_branches(tmp_path):
    """`replicate (i: 3)` under parallel: three branches of the parallel's
    fork, each binding its own `i` and declaring its own handle."""
    out = _compile_native(tmp_path, _INDEXED, "T")
    gen = (out / "zsp_gen_pkg.sv").read_text()
    t_cls = gen.split("class pss_top__T extends", 1)[1]
    body = t_cls.split("virtual task body();", 1)[1].split("endtask", 1)[0]
    for k in range(3):
        assert f"automatic int i = {k};" in body, body
    assert body.count("fork") == 1 and "for (" not in body, body
    assert body.count("= new();") == 3, body


@pytest.mark.skipif(not HAVE_VERILATOR, reason="verilator not available")
def test_sv_native_parallel_replicate_lints(tmp_path):
    import subprocess
    out = _compile_native(tmp_path, _INDEXED, "T")
    files = (out / "zsp_filelist.f").read_text().split()
    r = subprocess.run(["verilator", "--lint-only", "--timing", "-Wno-fatal",
                        *files], cwd=out, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_sv_native_parallel_replicate_rand_count_is_refused(tmp_path):
    """A rand count would need a dynamic fork: refused at the count, not
    dropped (before, the action's activity silently vanished)."""
    from pssc.driver import CompileError
    with pytest.raises(CompileError) as ei:
        _compile_native(tmp_path, _RAND_COUNT, "T")
    errs = " ".join(ei.value.errors)
    assert "non-constant count under parallel" in errs, errs
    assert "model.pss:8:" in errs, errs


# -- labeled replicates (`R[]`): the label alone changes nothing; a reference
#    to a copy (`R[k].l.x`) is refused on both targets, at the referencing
#    statement (neither keeps a handle per copy).

_LABELED = """import std_pkg::*;
component pss_top {
    action L { exec body { message(NONE, "L_RUN"); } }
    action T {
        rand bit[4] n;
        constraint n in [1..3];
        constraint n == 3;
        activity { parallel { replicate (n) R[]: { l: do L; } } }
    }
}
"""

_LABEL_WITH = """import std_pkg::*;
component pss_top {
    action L { rand bit[4] x; exec body { message(NONE, "L_X=%d", x); } }
    action T {
        activity {
            replicate (3) R[]: { l: do L; }
            do L with { x == R[1].l.x; }
        }
    }
}
"""

_LABEL_BIND = """import std_pkg::*;
component pss_top {
    buffer B { rand bit[4] v; }
    pool B bp;
    bind bp *;
    action P { output B o; }
    action C { input B i; }
    action T {
        activity {
            parallel { replicate (2) R[]: { p: do P; } }
            c: do C;
            bind R[1].p.o c.i;
        }
    }
}
"""


@pytest.mark.skipif(not HAVE_VERILATOR, reason="verilator not available")
def test_sv_pure_labeled_replicate_runs_count_copies(tmp_path):
    """`R[]` with no reference to a copy: forked per copy, as unlabeled."""
    res, out = _compile_pure(tmp_path, _LABELED, "T")
    assert not res.errors, res.errors
    gen = (out / "zsp_gen_pkg.sv").read_text()
    assert "join_none" in gen and "wait fork;" in gen, gen
    rc, log = verilator_build_run(out, top_module="zsp_test_top")
    assert rc == 0, f"build/run failed:\n{log}"
    assert log.count("L_RUN") == 3 and "ZSP_PURE_DONE" in log, log


@pytest.mark.parametrize("target", ["sv-pure", "sv-native"])
@pytest.mark.parametrize("model,line", [(_LABEL_WITH, 7), (_LABEL_BIND, 12)],
                         ids=["with", "bind"])
def test_sv_replicate_label_ref_is_refused(tmp_path, target, model, line):
    """Before, sv-pure dropped the `with` / `bind` silently and sv-native
    wrote `R[1].l.x` into the SV verbatim."""
    from pssc.driver import CompileError
    src = tmp_path / "model.pss"
    src.write_text(model)
    with pytest.raises(CompileError) as ei:
        pssc.compile(src, target=target, output_dir=str(tmp_path / "out"),
                     export_actions=["T"], raise_on_error=False)
    errs = " ".join(ei.value.errors)
    assert "labeled replicate" in errs, errs
    assert f"model.pss:{line}:" in errs, errs


# P6.4: copies of a rand-count replicate under parallel lock at once, so the
# count is limited by the pool (as ir-core `_lock_limits` does for be-bc, P5.7).
_LOCKS = """import std_pkg::*;
component pss_top {
    resource R { }
    pool[2] R rp;
    bind rp *;
    action L { lock R r; exec body { message(NONE, "L_RUN"); } }
    action T {
        rand bit[4] n;
        constraint n in [1..3];
        constraint n >= %d;
        activity { parallel { replicate (n) { do L; } %s } }
    }
}
"""


@pytest.mark.parametrize("other,limit", [("", 2), ("do L;", 1)],
                         ids=["alone", "beside_a_lock"])
def test_sv_pure_parallel_replicate_count_limited_by_pool(tmp_path, other, limit):
    """`count <= (pool size - other branches' locks) / locks per copy`."""
    res, out = _compile_pure(tmp_path, _LOCKS % (1, other), "T")
    assert not res.errors, res.errors
    gen = (out / "zsp_gen_pkg.sv").read_text()
    assert f"(n <= {limit});" in gen, gen


@pytest.mark.skipif(not HAVE_VERILATOR, reason="verilator not available")
def test_sv_pure_parallel_replicate_pool_limit_runs(tmp_path):
    """n in [2..3] with a pool of 2: the solver picks 2, both copies run.
    Before P6.4, n == 3 was legal and the third copy's claim found no
    instance."""
    res, out = _compile_pure(tmp_path, _LOCKS % (2, ""), "T")
    assert not res.errors, res.errors
    rc, log = verilator_build_run(out, top_module="zsp_test_top")
    assert rc == 0, f"build/run failed:\n{log}"
    assert log.count("L_RUN") == 2 and "ZSP_PURE_DONE" in log, log
