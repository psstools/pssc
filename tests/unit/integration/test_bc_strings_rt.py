"""Strings built at run time (F6.3b1, LRM 7.6, 8.6.3, 24.1): sub-strings,
size/find/find_last/lower/upper and format_string() make heap strings, and
``==``/``!=`` compare their contents."""
import pytest

from pssc import cli

# LRM Example 7, minus its list parts (F6.10a)
_EXAMPLE_7 = """\
import std_pkg::*;
component pss_top {
  action A {
    string hello_str = "Hello, world, and good bye!";
    int n=1, m=7, k=11;
    string s1, s2, s3, s4, s7, s8;
    int str_size, n1, n2, n3, n4, n5;
    exec post_solve {
      s1 = hello_str[..4];
      s2 = hello_str[m..k];
      s3 = hello_str[m..];
      s4 = hello_str[1];
      str_size = hello_str.size();
      n1 = hello_str.find("world");
      n2 = hello_str.find("earth");
      n3 = hello_str.find("o");
      n4 = hello_str.find("o", 6);
      n5 = hello_str.find_last("o");
      s7 = hello_str.lower();
      s8 = hello_str.upper();
      message(LOW, "[%s][%s][%s][%s] %d %d %d %d %d %d", s1, s2, s3, s4,
              str_size, n1, n2, n3, n4, n5);
      message(LOW, "%s|%s", s7, s8);
      if (s1 != "Hello") { error("s1 != Hello"); }
      if (s4 == "e" && s2 == "world") { message(LOW, "compare ok"); }
      s1 = format_string("%s=%d", s2.upper(), n1);
      if (s1 == "WORLD=7") { message(LOW, "format ok: %s", s1); }
    }
  }
}
"""


def _run(tmp_path, monkeypatch, capsys, text):
    (tmp_path / "x.pss").write_text(text)
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["run", "x.pss", "--root", "pss_top::A", "--seed", "1"])
    out = capsys.readouterr()
    return rc, out.out + out.err


def test_example_7_string_methods(tmp_path, monkeypatch, capsys):
    rc, out = _run(tmp_path, monkeypatch, capsys, _EXAMPLE_7)
    assert rc == 0, out
    assert "[Hello][world][world, and good bye!][e] 27 7 -1 4 8 20" in out
    assert "hello, world, and good bye!|HELLO, WORLD, AND GOOD BYE!" in out
    assert "compare ok" in out
    assert "format ok: WORLD=7" in out


def test_a_substring_out_of_range_is_a_run_time_error(tmp_path, monkeypatch, capsys):
    rc, out = _run(tmp_path, monkeypatch, capsys,
                   "import std_pkg::*;\ncomponent pss_top {\n  action A {\n"
                   '    string s = "Hello";\n    string t;\n'
                   "    exec post_solve { t = s[2..100]; }\n  }\n}\n")
    assert rc != 0
    assert "index out of range: [2..100] (size 5)" in out


@pytest.mark.parametrize("decl, call, msg", [
    ("list<int> l = {1};", 'l.join(",")', "join() needs a list<string>, not a list<int[32]>"),
    ('list<string> l = {"a"};', "l.str_from_chars()",
     "str_from_chars() needs a list<bit[8]>, not a list<string>"),
])
def test_a_list_to_string_method_on_the_wrong_list_is_refused_at_its_line(
        decl, call, msg, tmp_path, monkeypatch, capsys):
    rc, out = _run(tmp_path, monkeypatch, capsys,
                   "import std_pkg::*;\ncomponent pss_top {\n  action A {\n"
                   "    string s;\n"
                   f"    exec post_solve {{ {decl} s = {call}; }}\n"
                   "  }\n}\n")
    assert rc != 0
    assert "x.pss:5:" in out
    assert msg in out


def test_a_file_named_by_a_built_string_opens(tmp_path, monkeypatch, capsys):
    rc, out = _run(tmp_path, monkeypatch, capsys,
                   "import std_pkg::*;\ncomponent pss_top {\n  action A {\n"
                   "    int n = 3;\n    string name;\n"
                   "    exec post_solve {\n"
                   '      name = format_string("out_%d.txt", n);\n'
                   "      file_handle_t h = file_open(name, file_option_e::TRUNCATE);\n"
                   '      file_write(h, "hi"); file_close(h);\n'
                   '      message(LOW, "exists %d %d", file_exists(name),\n'
                   '              file_exists(name.upper()));\n'
                   "    }\n  }\n}\n")
    assert rc == 0, out
    assert (tmp_path / "out_3.txt").read_text() == "hi"
    assert "exists 1 0" in out
