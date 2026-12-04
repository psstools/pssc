"""`comments.executable`: a body as an analysis sees it."""
import zuspec.ir.core as ir
from zuspec.ir.core.provenance import Provenance

from pssc.targets.comments import COMMENT_ONLY, executable, is_comment_only


def _note(text):
    return ir.StmtPass(comment=text,
                       provenance=Provenance(pass_name=COMMENT_ONLY))


def test_executable_drops_only_the_comment_only_statements_in_order():
    a, b = ir.StmtPass(), ir.StmtBreak()
    body = [_note("lead"), a, _note("mid"), b, _note("tail")]
    assert executable(body) == [a, b]
    assert [s is t for s, t in zip(executable(body), (a, b))] == [True, True]
    assert len(body) == 5                       # not changed in place


def test_a_body_of_only_comments_is_empty():
    assert executable([_note("x")]) == []
    assert executable([]) == [] and executable(None) == []


def test_a_plain_pass_is_a_statement():
    assert not is_comment_only(ir.StmtPass())
    assert not is_comment_only(ir.StmtPass(
        provenance=Provenance(pass_name="other")))
    assert executable([ir.StmtPass()]) != []
