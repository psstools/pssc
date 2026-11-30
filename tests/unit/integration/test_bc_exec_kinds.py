"""Every exec kind the front end makes runs on bc, or is a located error (M1d).

ast2ir turns each ``exec`` block into a function marked
``metadata["exec_kind"]`` (``AstToIrTranslator._EXEC_FUNCS``); ir-core
pss_lower fetches the kinds it lowers by name. A kind it never fetched was
dropped without a word: a component's ``exec run_start`` printed nothing and
the test passed. pss_lower now refuses any kind outside its
``LOWERED_EXEC_KINDS`` row at the block's location.

The cases are enumerated from ``_EXEC_FUNCS``, so a new exec kind is tested
as soon as ast2ir makes one.
"""
import pytest
from pssparser.parser import ParseException

from pssc.ast2ir import AstToIrTranslator
from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.ir.core.xf.pss_lower.lower import (LOWERED_EXEC_KINDS,
                                                REFUSED_EXEC_KINDS)
from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

#: The line of the exec block under test in each snippet.
_LINE = 3

_SNIPPET = {
    "component": """\
import std_pkg::*;
component pss_top {
    exec %s { message(NONE, "x"); }
    action T { exec body { message(NONE, "t"); } }
}
""",
    "action": """\
import std_pkg::*;
component pss_top { action T {
    exec %s { message(NONE, "x"); }
} }
""",
}

_CASES = sorted(
    (name, body)
    for name, _, bodies in AstToIrTranslator._EXEC_FUNCS.values()
    for body in bodies if body in _SNIPPET)


def test_cases_cover_both_bodies():
    assert {b for _, b in _CASES} == set(_SNIPPET)
    assert ("run_start", "component") in _CASES


@pytest.mark.parametrize("name,body", _CASES)
def test_exec_kind_runs_or_is_refused(name, body):
    src = _SNIPPET[body] % name
    if name in LOWERED_EXEC_KINDS[body]:
        lines = []
        run_model(_lower(src), seed=0, solve_backend=NativeBlobBackend(),
                  out=lines.append)
        got = [ln.strip() for ln in lines if ln.strip()]
        assert "x" in got, got
        return
    try:
        _lower(src)
    except ParseException as e:
        # pssparser knows where the kind is legal (LRM 22.1): a located error.
        assert "exec %s" % name in str(e) and ":%d:" % _LINE in str(e), e
        return
    except UnsupportedConstructError as e:
        assert "`exec %s`" % name in str(e)
        assert getattr(e.loc, "line", None) == _LINE, e.loc
        return
    pytest.fail("exec %s in a %s lowered, but nothing runs it" % (name, body))


def test_refused_kinds_are_made_by_the_front_end():
    made = {name for name, _, _ in AstToIrTranslator._EXEC_FUNCS.values()}
    assert set(REFUSED_EXEC_KINDS) <= made


_ORDER = """\
import std_pkg::*;
component sub_c {
    exec init_down { message(NONE, "id-sub"); }
    exec run_start { message(NONE, "rs-sub"); }
    exec run_end { message(NONE, "re-sub"); }
}
component pss_top {
    sub_c s1, s2;
    exec run_start { message(NONE, "rs-top"); }
    exec run_end { message(NONE, "re-top"); }
    action T { exec body { message(NONE, "body"); } }
}
"""

#: Construction, then run_start top-down, the root action, run_end
#: bottom-up (LRM exec block kinds).
_ORDER_WANT = ["id-sub", "id-sub", "rs-top", "rs-sub", "rs-sub", "body",
               "re-sub", "re-sub", "re-top"]


def _messages(model):
    lines = []
    run_model(model, seed=0, solve_backend=NativeBlobBackend(), out=lines.append)
    return [ln.strip() for ln in lines if ln.strip()]


def test_run_start_and_run_end_order():
    assert _messages(_lower(_ORDER)) == _ORDER_WANT


def test_run_hooks_survive_the_image():
    from zuspec.be.bc.model import ZbcModel
    model = _lower(_ORDER)
    again = ZbcModel.from_bytes(model.to_bytes())
    assert again.components.run_hooks
    assert _messages(again) == _ORDER_WANT


def test_run_end_only():
    """A tree with run_end but nothing to construct still has $comp_init
    (empty), so $run_start/$run_end sit where the COMP flag says."""
    src = _SNIPPET["component"] % "run_end"
    assert _messages(_lower(src)) == ["t", "x"]


# Target-template exec blocks (LRM 20.5) hold target text, not PSS
# statements: bc has nothing to run.  `exec body C` is skipped with a note
# at its line; the other forms are refused at their line by the front end.
_TT_FORMS = {
    "declaration": 'exec declaration C = """int x = {{v}};""";',
    "header": 'exec header C = """/* hdr */""";',
    "file": 'exec file """out_{{v}}.c""" = """hello""";',
    "body": 'exec body C = """foo();""";',
    "run_start": 'exec run_start C = """foo();""";',
}

_TT_SNIPPET = {
    "component": """\
import std_pkg::*;
component pss_top {
    int v = 3;
    %s
    action T { exec body { message(NONE, "t"); } }
}
""",
    "action": """\
import std_pkg::*;
component pss_top { action T {
    int v = 3;
    %s
} }
""",
}


def _front_end_errors(src):
    import os
    import tempfile
    import pssc
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator().translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    return [str(e) for e in ctx.errors]


@pytest.mark.parametrize("form", sorted(_TT_FORMS))
@pytest.mark.parametrize("where", sorted(_TT_SNIPPET))
def test_target_template_exec_is_refused_with_line(form, where):
    src = _TT_SNIPPET[where] % _TT_FORMS[form]
    try:
        errors = _front_end_errors(src)
    except ParseException as e:
        # pssparser rejects a form where LRM 22.1 does not allow it: located.
        assert ":4:" in str(e), e
        return
    if form == "body":
        # Since W9 the front end reads `exec body C`; bc skips it with a
        # note naming its line (decision D2), and the run goes on.
        assert errors == [], errors
        if where == "component":
            # A component's `exec body` is refused whatever it holds.
            with pytest.raises(Exception) as ei:
                _lower(src)
            assert ".pss:4:" in str(ei.value), ei.value
        else:
            msgs = _messages(_lower(src))
            assert len(msgs) == 1, msgs
            assert msgs[0].startswith("note: "), msgs
            assert ".pss:4: exec body C skipped" in msgs[0], msgs
        return
    hit = [e for e in errors if "target-template exec block" in e]
    assert hit, errors
    assert all(".pss:4:" in e for e in hit), hit  # file:line:col (bug 34)
    with pytest.raises(AssertionError, match="target-template exec block"):
        _lower(src)
