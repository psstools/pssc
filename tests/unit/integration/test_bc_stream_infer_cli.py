"""Inference through `pssc run` (INF.5, X.14, X.15): every action is
exported, so an action whose stream end has no partner of its own (one that
only serves as an inferred partner) must not stop the others from lowering.
Run as the root, it is refused at its first solve, at its stream reference."""

import re

import pytest

from pssc import cli

SRC = """\
import std_pkg::*;
component pss_top {
  stream str_s { rand bit[8] v; }
  pool str_s sp;
  bind sp *;
  buffer buf_s { rand bit[8] w; }
  pool buf_s bp;
  bind bp *;

  action send {
    output str_s o;
    exec body { message(NONE, "send %d", o.v); }
  }
  action receive {
    input str_s i;
    exec body { message(NONE, "receive %d", i.v); }
  }
  action other { exec body { message(NONE, "other"); } }
  action mk { output buf_s b; exec body { message(NONE, "mk %d", b.w); } }
  action use { input buf_s b; exec body { message(NONE, "use %d", b.w); } }

  action t_seq      { activity { do send; } }
  action t_schedule { activity { schedule { do send; do other; } } }
  action t_parallel { activity { parallel { do send; do other; } } }
  action t_replicate { activity { replicate (3) { do send; } } }
  action t_buf_schedule { activity { schedule { do use; do use; } } }
}
"""


@pytest.fixture
def src(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "a.pss"
    p.write_text(SRC)
    return str(p)


def _run(capsys, src, root, seed):
    rc = cli.main(["run", src, "--root", root, "--seed", str(seed),
                   "--platform", "fake"])
    out = capsys.readouterr()
    return rc, out.out, out.err


def _values(out, name):
    return [int(v) for v in re.findall(r"^%s (\d+)$" % name, out, re.M)]


@pytest.mark.parametrize("root,sends", [("t_seq", 1), ("t_schedule", 1),
                                        ("t_parallel", 1), ("t_replicate", 3)])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_stream_partner_is_inferred_under_pssc_run(src, capsys, root, sends, seed):
    rc, out, err = _run(capsys, src, "pss_top::" + root, seed)
    assert rc == 0, out + err
    sent, got = _values(out, "send"), _values(out, "receive")
    assert len(sent) == sends
    # each inferred receive reads the value its send wrote
    assert sorted(got) == sorted(sent)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_buffer_producer_is_inferred_in_a_schedule_under_pssc_run(src, capsys, seed):
    rc, out, err = _run(capsys, src, "pss_top::t_buf_schedule", seed)
    assert rc == 0, out + err
    made, used = _values(out, "mk"), _values(out, "use")
    assert len(used) == 2 and len(made) >= 1
    assert set(used) <= set(made)


def test_a_stream_end_with_no_partner_is_refused_as_root_at_its_reference(src, capsys):
    rc, out, err = _run(capsys, src, "pss_top::receive", 1)
    assert rc != 0
    text = out + err
    assert "stream input 'i'" in text
    assert "a.pss:" in text and "nowhere" not in text
