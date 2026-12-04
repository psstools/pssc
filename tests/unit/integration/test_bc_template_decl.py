"""Template declaration rules (TPL.12, LRM 10.3) that were accepted: each is
now refused at the parameter's line."""
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]


def _lower(tmp_path, decl: str, use: str):
    """(model, diagnostics text) of lowering ``pss_top::A`` on bc, where A
    has a field of type ``use`` and ``decl`` declares the template."""
    for d in (_ROOT / "tests" / "compliance", _ROOT / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    src = tmp_path / "t.pss"
    src.write_text(decl + "\ncomponent pss_top {\n  action A { rand " + use + " f; }\n}\n")
    diags = []
    _outcome, detail, model = pssc_bc.lower([str(src)], "pss_top::A", diags)
    return model, (detail or "") + "".join(str(d) for d in diags)


@pytest.mark.parametrize("decl,use,want", [
    ("struct s_s <int A = 1, int B> { rand bit[8] x; }", "s_s<1, 2>",
     "t.pss:1:28: template parameter 'B' has no default"),
    ("struct s_s <chandle C> { rand bit[8] x; }", "s_s<0>",
     "t.pss:1:21: template parameter 'C': a value parameter may not be a chandle"),
    ("struct s_s <int A, bool W = A > 1> { rand bit[8] x; }", "s_s<1>",
     "t.pss:1:25: template parameter 'W': a '>' in its default value must be inside parentheses"),
    ("struct s_s <int A, bool W = A > 1, int C = 2> { rand bit[8] x; }", "s_s<1>",
     "t.pss:1:25: template parameter 'W': a '>'"),
], ids=["default_not_last", "chandle_value", "bare_gt", "bare_gt_not_last"])
def test_template_declaration_rule_is_refused(tmp_path, decl, use, want):
    model, msg = _lower(tmp_path, decl, use)
    assert model is None, "expected a refusal"
    assert want in msg, msg


@pytest.mark.parametrize("decl,use", [
    ("struct s_s <int A, bool W = (A > 1)> { rand bit[8] x; }", "s_s<1>"),
    ("struct s_s <int A, int B = 2> { rand bit[8] x; }", "s_s<1>"),
], ids=["parenthesized_gt", "default_last"])
def test_legal_template_declaration_lowers(tmp_path, decl, use):
    model, msg = _lower(tmp_path, decl, use)
    assert model is not None, msg
