"""M8b6c: ``pssc test --plan-out DIR`` writes each test's realised plan as
``DIR/<test-id>.plan.json`` (Python engine only)."""

import json
from pathlib import Path

import pytest

from pssc import cli

_SRC = """\
import pssunit_pkg::*;
component p_f : fixture_c {
    action A { rand bit[8] x; constraint x < 10; }
    action B { rand bit[8] y; exec body { check_eq(y, 3); } }
    action t_sel : test_a {
        A a; B b;
        activity {
            a;
            select { b with { y == 3; }; do A with { x == 7; }; }
        }
    }
}
"""


def _test(tmp_path, monkeypatch, *argv):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "p.pss").write_text(_SRC)
    return cli.main(["test", "p.pss", "--no-ctrf", "--seed", "3", *argv])


def test_plan_out_writes_one_plan_per_test(tmp_path, monkeypatch):
    assert _test(tmp_path, monkeypatch, "--plan-out", "plans") == 0
    path = tmp_path / "plans" / "p_f.t_sel.plan.json"
    doc = json.loads(path.read_text())
    assert list(doc) == ["format", "version", "seed", "occurrences", "flow",
                         "resources", "order", "control"]
    assert (doc["format"], doc["version"], doc["seed"]) == ("pss-plan", "1.0", 3)
    occ = doc["occurrences"]
    assert occ[0]["type"].endswith("t_sel") and occ[0]["site"] is None
    assert occ[1]["path"] == "a" and "x" in occ[1]["fields"]
    sel = [c for c in doc["control"] if c["kind"] == "select"]
    assert len(sel) == 1 and sel[0]["value"] in (0, 1)
    # a ran before the select's branch
    assert [1, 2] in doc["order"]


def test_plan_out_refuses_the_c_engine(tmp_path, monkeypatch, capsys):
    rc = _test(tmp_path, monkeypatch, "--plan-out", "plans", "--engine", "c")
    assert rc not in (0, 1)
    err = capsys.readouterr()
    assert "--plan-out" in err.out + err.err
    assert "Python engine only" in err.out + err.err
    assert not (tmp_path / "plans").exists()


# M8b6d: the plan validates against the corpus's pss-plan 1.0 schema.
_SCHEMA = (Path(__file__).resolve().parents[3] / "packages" / "pss-corpus"
           / "checker" / "schema" / "plan-1.0.json")

_FLOW_SRC = """\
import pssunit_pkg::*;
component p_f : fixture_c {
    buffer buf_s { rand bit[8] v; }
    state st_s { rand bit[8] n; constraint initial -> n == 0; }
    stream str_s { rand bit[8] w; }
    resource ch_r { }
    pool buf_s buf_p; pool st_s st_p; pool str_s str_p; pool [2] ch_r ch_p;
    bind buf_p *; bind st_p *; bind str_p *; bind ch_p *;
    action P { output buf_s o; lock ch_r c; constraint o.v < 50; }
    action C { input buf_s i; }
    action W { input st_s r; output st_s s; constraint s.n == r.n + 1; }
    action SO { output str_s so; }
    action SI { input str_s si; }
    action t_flow : test_a {
        rand bit[8] k; constraint k in [1..3];
        P p; C c; W w1; SO so; SI si;
        activity {
            p; c; w1;
            if (k > 1) { do W; } else { do P; }
            repeat (k) { do W; }
            parallel { so; si; }
            select { do C; do W; }
        }
    }
}
"""


def _validator():
    if not _SCHEMA.is_file():
        pytest.skip("pss-corpus not checked out")
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(_SCHEMA.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


@pytest.mark.parametrize("src,test", [(_SRC, "t_sel"), (_FLOW_SRC, "t_flow")])
def test_plan_validates_against_corpus_schema(tmp_path, monkeypatch, src, test):
    v = _validator()
    monkeypatch.chdir(tmp_path)
    (tmp_path / "p.pss").write_text(src)
    assert cli.main(["test", "p.pss", "--no-ctrf", "--seed", "3",
                     "--plan-out", "plans"]) == 0
    doc = json.loads((tmp_path / "plans" / f"p_f.{test}.plan.json").read_text())
    errs = [e.message for e in v.iter_errors(doc)]
    assert errs == []
    if test == "t_flow":
        assert {f["kind"] for f in doc["flow"]} == {"buffer", "state", "stream"}
        assert doc["resources"] and doc["order"]
        assert {c["kind"] for c in doc["control"]} == {"select", "if", "repeat"}
        # a wrong-typed if outcome is refused
        bad = dict(doc, control=[{"occ": 0, "kind": "if", "scope": 0, "value": 2}])
        assert list(v.iter_errors(bad))
