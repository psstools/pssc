"""list, map and set values live on bc's heap. Locals of scalar or string
elements work (F6.10a-b), also as function parameters and results (F6.10c);
also as struct fields and action or component fields (F6.10c1); a ``rand``
one or a collection of structs is still refused at its line (F6.9b); a
field used to be dropped while the run went on."""
import pytest

from pssc import cli

_CASES = {
    "local_list_of_struct_with_a_string": (
        "  struct S { int a; string n; }\n"
        "  action A {\n"
        "    exec post_solve {\n"
        "      list<S> l;\n"
        "    }\n"
        "  }\n", 6, "lists of struct S with a string or collection field (n)"),
}


@pytest.mark.parametrize("case", sorted(_CASES))
def test_a_collection_is_refused_at_its_line(case, tmp_path, monkeypatch, capsys):
    body, line, what = _CASES[case]
    (tmp_path / "x.pss").write_text(
        "import std_pkg::*;\ncomponent pss_top {\n" + body + "}\n")
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["run", "x.pss", "--root", "pss_top::A", "--seed", "1"])
    err = capsys.readouterr().err
    assert rc != 0
    if line is not None:            # a signature's refusal has no line yet
        assert f"x.pss:{line}:" in err
    assert f"{what} are not supported by bc yet" in err
    assert "PASS" not in err
