"""A comment changes no analysis (`comments.executable`).

Under ``keep_detached_comments`` a block may end in, hold in its middle (a
merged nested `{ }` or exec block), or consist only of a comment-only
statement (`comments.is_comment_only`). Every analysis must give the answer
it gives without the comment; only an emitter looks at it.

ONE model, written twice from one template: with a note in every kind of
block, and without. Both compile with the option on, and must agree on
everything but the notes themselves -- bindings, offsets, the manifest,
export entries, the generated text with its notes removed, and the bus trace
of every op-model target, which is also written out by hand. C++ is not
among them: it lowers no `exec init_down` yet, and the merged exec block is
one of the slots.

covers=
  B1 `group_binding._pure` (a trailing note made a constructor impure),
  B2 `_check_offset_fns` (a note-only `get_offset_of_path` was implemented),
  B3 `scalar_offset`/`_OffsetEval` (a note-only `get_offset_of_instance`
     was refused instead of taking the dense layout),
  B4 `_check_atomic` (a note-only `exec pre_solve` was refused),
  B5 `_is_marker` (a marker action with a note stopped being one),
  B6 op-model-sv `_initialize_def` (a note-only constructor left its group
     unbound),
  B7 op-model-py `_pss_ctor` (a note-only constructor was a syntax error),
  SV `enter_block` (a merged note hoisted the declarations after it),
  `effect_seq` repeat-while (the until-test went after the trailing note;
     op-model-c in the "statement" read form),
  `_OffsetEval.result` (a note-only `get_offset_of_instance_array` was
     refused for another reason than an empty one).
"""
import argparse
import itertools
import json
import re

import pytest

from pssc import driver, targets
from pssc.targets import export_action

from . import trace_harness as th

#: Every ``@`` is a slot for a note: a detached comment on its own line,
#: closing the block it stands in.
TEMPLATE = '''
pure component g_c : reg_group_c {
  reg_c<bit[32], READWRITE, 32> A;
  reg_c<bit[32], READWRITE, 32> B;
  function bit[64] get_offset_of_instance(string name) {
    match (name) {
      ["A"]: return 0x0;
      ["B"]: return 0x8;
      default: return -1;
    }
    @
  }
}

// Its offset function is only a note: the dense layout.
pure component d_c : reg_group_c {
  reg_c<bit[32], READWRITE, 32> X;
  reg_c<bit[32], READWRITE, 32> Y;
  function bit[64] get_offset_of_instance(string name) {
    @
  }
}

// Its get_offset_of_path is only a note: not implemented.
pure component p_c : reg_group_c {
  reg_c<bit[32], READWRITE, 32> P;
  function bit[64] get_offset_of_instance(string name) {
    if (name == "P") {
      return 0x4;
      @
    }
    return -1;
  }
  function bit[64] get_offset_of_path(list<node_s> path) {
    @
  }
}

// A constructor of only a note binds its one group implicitly.
component sub_c {
  d_c regs;
  solve function void initialize(addr_handle_t b) {
    @
  }
}

// A constructor of only a note, and nothing to bind, in a derived class:
// op-model-py renders it as a method of its own (`_pss_ctor`).
component leaf_base_c {
  int n;
}
component leaf_c : leaf_base_c {
  solve function void initialize() {
    @
  }
}

component pss_top {
  g_c g;
  p_c p;
  sub_c s;
  leaf_c l;
  int count;
  int steps;

  exec init_down {
    count = 1;
    @
  }
  exec init_down {
    steps = 2;
    @
  }

  solve function void initialize(addr_handle_t base, addr_handle_t b2,
                                 addr_handle_t b3) {
    g.set_handle(base);
    p.set_handle(b3);
    s.initialize(b2);
    l.initialize();
    @
  }

  target function void kick(bit[32] v) {
    g.A.write_val(v);
    @
  }

  target function void run() {
    g.A.write_val(1);
    {
      g.B.write_val(2);
      @
    }
    if (count == 1) {
      {
        @
      }
      bit[32] y = 5;
      g.A.write_val(y);
    }
    if (count == 0) {
      g.A.write_val(9);
      @
    } else if (count == 1) {
      kick(4);
      @
    } else {
      // Not empty: an empty `else` is dropped, and one holding only a note
      // is kept to carry it (test_comment_propagation), a difference by
      // design. The empty block holding a note is the match's default.
      g.A.write_val(9);
      @
    }
    int i = 0;
    while (i < steps) {
      s.regs.X.write_val(i);
      i += 1;
      @
    }
    repeat (2) {
      s.regs.Y.write_val(5);
      @
    }
    bit[32] j = 0;
    repeat {
      j += 1;
      s.regs.Y.write_val(j);
      @
    } while (s.regs.Y.read_val() < 2);
    bit[32] vals[2] = {7, 8};
    foreach (vals[k]) {
      g.B.write_val(vals[k]);
      @
    }
    match (count) {
      [1]: {
        p.P.write_val(6);
        @
      }
      default: {
        @
      }
    }
    @
  }
}
'''

BASE, B2, B3 = 0x1000, 0x2000, 0x3000

#: Hand-written, from the PSS: `g` at BASE (A 0x0, B 0x8), `s.regs` at B2
#: by the implicit binding (dense: X 0x0, Y 0x4), `p` at B3 (P 0x4);
#: `count` is 1 and `steps` 2 after the two merged init blocks.
TRACE = [
    "write 32 0x1000 0x1", "write 32 0x1008 0x2",       # nested { }
    "write 32 0x1000 0x5",                              # if, hoisting
    "write 32 0x1000 0x4",                              # else if: kick
    "write 32 0x2000 0x0", "write 32 0x2000 0x1",       # while
    "write 32 0x2004 0x5", "write 32 0x2004 0x5",       # repeat
    "write 32 0x2004 0x1", "read 32 0x2004 0x1",        # repeat ... while
    "write 32 0x2004 0x2", "read 32 0x2004 0x2",
    "write 32 0x1008 0x7", "write 32 0x1008 0x8",       # foreach
    "write 32 0x3004 0x6",                              # match
]

_NOTE = re.compile(r"\bnote \d+\b")


def source(notes: bool) -> str:
    """TEMPLATE with a numbered note in every slot, or with none."""
    n = itertools.count()
    return re.sub(r"(?m)^(\s*)@$",
                  lambda m: f"{m.group(1)}// note {next(n)}" if notes else "",
                  TEMPLATE)


def _without_notes(text: str) -> list:
    """*text*'s lines, less the notes and blank lines: what must not
    differ. A note is a whole line of its own on every target."""
    return [ln for ln in text.splitlines()
            if ln.strip() and not _NOTE.search(ln)]


def test_every_slot_is_a_note():
    with_, without = source(True), source(False)
    assert "@" not in with_ and "@" not in without
    assert len(_NOTE.findall(with_)) == TEMPLATE.count("@\n")


# --- the analyses -------------------------------------------------------------

def _model(tmp_path, notes):
    p = tmp_path / f"m_{notes}.pss"
    p.write_text("import std_pkg::*;\nimport addr_reg_pkg::*;\n"
                 + source(notes))
    tgt = targets.get("op-model-c")
    ctx = driver.translate([str(p)], prelude=tgt.prelude(argparse.Namespace()),
                           keep_detached_comments=True)
    return tgt.build_model(ctx, argparse.Namespace(
        progseq_root="pss_top", output_dir=str(tmp_path)))


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    return {n: _model(tmp_path_factory.mktemp(f"m{n}"), n)
            for n in (False, True)}


def _bindings(model):
    out = {}
    for comp in model.comp_dtypes:
        b = model.binding(comp)
        out[comp.name] = (dict(b.params), b.pure_bindings,
                          dict(b.conflicts), b.implicit)
    return out


def test_bindings_agree(models):
    """B1: a trailing note leaves the constructor pure; B6's sub-component
    binds its group implicitly either way."""
    assert _bindings(models[True]) == _bindings(models[False])
    b = models[True].binding(next(c for c in models[True].comp_dtypes
                                  if c.name.endswith("pss_top")))
    assert b.pure_bindings
    assert models[True].handle_params() == models[False].handle_params()


def test_state_uses_agree(models):
    def uses(model):
        return {(c.name, fn.name): model.state_uses(fn)
                for c in model.comp_dtypes
                for fn in (getattr(c, "functions", None) or [])
                if fn.name in ("run", "kick")}
    assert uses(models[True]) == uses(models[False])


# --- the manifest and the generated text --------------------------------------

_TARGETS = ("c", "py", "sv")
_TEXT = (".c", ".h", ".py", ".sv", ".svh")


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    """``{(target, notes): (generated text, manifest)}``."""
    out = {}
    for tgt in _TARGETS:
        for notes in (False, True):
            d = tmp_path_factory.mktemp(f"gen_{tgt}_{notes}")
            man = d / "manifest.json"
            o = th.compile_model(d, source(notes), tgt,
                                 keep_detached_comments=True,
                                 progseq_manifest=str(man))
            text = "\n".join(p.read_text() for p in sorted(o.iterdir())
                             if p.suffix in _TEXT
                             and not p.name.startswith("pssc_"))
            out[(tgt, notes)] = (text, json.loads(man.read_text()))
    return out


@pytest.mark.parametrize("target", _TARGETS)
def test_the_manifest_agrees(generated, target):
    """Offsets, strides, handle parameters: B2 and B3 (a refusal would
    have stopped the compile), and everything the manifest reports."""
    assert generated[(target, True)][1] == generated[(target, False)][1]


@pytest.mark.parametrize("target", _TARGETS)
def test_the_notes_are_all_that_differs(generated, target):
    """The generated text, less its notes, is the note-free build's: B6
    and B7's constructors, SV's hoisting, effect_seq's order, and anything
    a survey missed."""
    with_, without = generated[(target, True)][0], generated[(target, False)][0]
    assert _NOTE.search(with_), "the option kept no note"
    assert _without_notes(with_) == _without_notes(without)


# --- the bus trace ------------------------------------------------------------

@pytest.fixture(scope="module")
def traces(tmp_path_factory):
    """``{(target, notes): trace}``, every build finished at once."""
    from pssc.targets.op_model import OpModelTarget
    builds, keys = [], []
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(OpModelTarget, "keep_detached_comments", True)
        for tgt in _TARGETS:
            if th.available(tgt):
                continue
            for notes in (False, True):
                d = tmp_path_factory.mktemp(f"trace_{tgt}_{notes}")
                builds.append(th.prepare(tgt, d, source(notes),
                                         args=(BASE, B2, B3)))
                keys.append((tgt, notes))
    finally:
        mp.undo()
    return dict(zip(keys, th.run_many(builds)))


@pytest.mark.parametrize("target", [
    pytest.param("c", marks=pytest.mark.c_toolchain),
    "py",
    pytest.param("sv", marks=pytest.mark.sim)])
@pytest.mark.parametrize("notes", [False, True], ids=["plain", "notes"])
def test_the_trace_is_the_hand_written_one(traces, target, notes):
    """The same accesses at the same addresses: B3's dense layout and B6's
    binding are addresses, and B7's Python must import to run at all."""
    why = th.available(target)
    if why:
        pytest.skip(why)
    got = traces[(target, notes)]
    if isinstance(got, BaseException):
        raise got
    assert got == TRACE


# --- export entries -----------------------------------------------------------

ACTIONS = '''
package m_pkg {
  // A marker: an action outside any component that adds nothing.
  abstract action marker_a {
    exec body {
      @
    }
  }
}

component pss_top {
  int count;
  action Ent : m_pkg::marker_a {
    exec pre_solve {
      @
    }
    exec body {
      comp.count = 1;
      @
    }
  }
}
'''


def _entries(tmp_path, notes):
    n = itertools.count()
    src = re.sub(r"(?m)^(\s*)@$",
                 lambda m: f"{m.group(1)}// note {next(n)}" if notes else "",
                 ACTIONS)
    p = tmp_path / f"a_{notes}.pss"
    p.write_text(src)
    ctx = driver.translate([str(p)], keep_detached_comments=True)
    return [(e.name, [f.name for f in e.functions])
            for e in export_action.entry_points(ctx, ["pss_top::Ent"])]


def test_export_entries_agree(tmp_path):
    """B4: a note-only `exec pre_solve` is no solve exec. B5: a marker
    whose body is only a note is still a marker."""
    assert _entries(tmp_path, True) == _entries(tmp_path, False)


# --- the statement read form (`effect_seq`) -----------------------------------

@pytest.mark.c_toolchain
@pytest.mark.parametrize("notes", [False, True], ids=["plain", "notes"])
def test_the_statement_read_form_agrees(tmp_path, monkeypatch, notes):
    """`effect_seq` sequences every read into a statement; a
    `repeat ... while` read becomes the test at the end of the body, which
    goes before the body's trailing note, not after it."""
    from pssc.targets.c_progseq_tgt import CProgSeqTarget
    from pssc.targets.op_model import OpModelTarget
    why = th.available("c")
    if why:
        pytest.skip(why)
    monkeypatch.setattr(CProgSeqTarget, "reg_read_form", "statement")
    monkeypatch.setattr(OpModelTarget, "keep_detached_comments", True)
    text = {}
    for n in (False, True):
        (tmp_path / f"t{n}").mkdir()
        o = th.compile_model(tmp_path / f"t{n}", source(n), "c")
        text[n] = "\n".join(p.read_text() for p in sorted(o.iterdir())
                            if p.suffix in _TEXT
                            and not p.name.startswith("pssc_"))
    assert _without_notes(text[True]) == _without_notes(text[False])
    # The repeat ... while body's note is still its last line: removing
    # the notes, above, cannot see where one went.
    src = source(True).splitlines()
    k = next(i for i, ln in enumerate(src) if ln.strip().startswith("} while"))
    note = _NOTE.search(src[k - 1]).group(0)
    lines = [ln.strip() for ln in text[True].splitlines() if ln.strip()]
    at = next(i for i, ln in enumerate(lines) if re.search(rf"\b{note}\b", ln))
    assert lines[at + 1].startswith("}"), lines[at - 3:at + 3]
    (tmp_path / "run").mkdir()
    assert th.run("c", tmp_path / "run", source(notes),
                  args=(BASE, B2, B3)) == TRACE


# --- an array offset function -------------------------------------------------

ARRAY = '''
pure component a_c : reg_group_c {
  reg_c<bit[32], READWRITE, 32> R[2];
  function bit[64] get_offset_of_instance_array(string name, int index) {
    @
  }
}

component pss_top {
  a_c a;
  solve function void initialize(addr_handle_t base) {
    a.set_handle(base);
  }
  target function void run() {
    a.R[0].write_val(1);
  }
}
'''


def test_a_note_only_array_offset_function_is_an_empty_one(tmp_path):
    """Both are refused (an array offset has no dense fallback), and for
    the same reason: the function returns no offset."""
    msgs = []
    for notes in (False, True):
        n = itertools.count()
        src = re.sub(r"(?m)^(\s*)@$",
                     lambda m: (f"{m.group(1)}// note {next(n)}"
                                if notes else ""), ARRAY)
        (tmp_path / str(notes)).mkdir()
        with pytest.raises(driver.CompileError) as e:
            th.compile_model(tmp_path / str(notes), src, "py",
                             keep_detached_comments=True)
        msgs.append(str(e.value.errors).replace(str(tmp_path / str(notes)), ""))
    assert msgs[1] == msgs[0]
    assert "returns no offset" in msgs[0]
