"""std_pkg solve-time I/O on bc (F6.11): ``print()`` writes its formatted
line at any verbosity (Python VM and C engine); file functions; ``urandom()``
draws the same seeded numbers on both engines. ``print`` is a solve function,
so it is called from ``exec post_solve``."""
import pytest

from .test_bc_strings import _SRC, _arity_calls


def _post_solve(body: str, decls: str = "") -> str:
    return _SRC.replace("exec body", "exec post_solve") % (decls, body)


@pytest.mark.parametrize("engine", ["py", "c"])
def test_print_formats_at_any_verbosity(engine):
    src = _post_solve('int v = 5; message(HIGH, "hidden"); print("p=%d %s", v, "ok"); '
                      'std_pkg::print("plain");')
    lines, _ = _arity_calls(engine, src, {})
    assert lines == ["p=5 ok", "plain"]


_WRITE = ('file_handle_t h = file_open("out.txt", file_option_e::TRUNCATE); '
          'file_write(h, "a=%d ", 3); file_write(h, "%s\\n", "end"); file_close(h); '
          'file_handle_t g = file_open("out.txt", file_option_e::APPEND); '
          'file_write(g, "more"); file_close(g); '
          'file_handle_t n = file_open("missing.txt", file_option_e::READ); '
          'print("x=%d %d %d %d", file_exists("out.txt"), file_exists("nope.txt"), '
          'n == nullfilehandle, h != g);')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_file_open_write_close_exists(engine, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    lines, _ = _arity_calls(engine, _post_solve(_WRITE), {})
    assert (tmp_path / "out.txt").read_text() == "a=3 end\nmore"
    assert lines == ["x=1 0 1 1"]


@pytest.mark.parametrize("engine", ["py", "c"])
def test_a_write_to_a_closed_file_stops_the_run(engine, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = _post_solve('file_handle_t h = file_open("o.txt", file_option_e::TRUNCATE); '
                      'file_close(h); file_write(h, "late");')
    with pytest.raises(Exception, match="not an open file|run-time error"):
        _arity_calls(engine, src, {})


_READ = ('file_handle_t h = file_open("in.txt", file_option_e::READ); '
         'string a = file_read(h, 4); string b = file_read(h); string c = file_read(h); '
         'file_close(h); print("[%s][%s][%s] %d", a, b, c, b.size());')


def test_file_read_reads_size_chars_then_the_rest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "in.txt").write_text("head\ntail\n")
    lines, _ = _arity_calls("py", _post_solve(_READ), {})
    assert lines == ["[head][\ntail\n][] 6"]


_LINES = ('list<string> l = file_read_lines("in.txt"); l.push_back("x"); '
          'file_write_lines("out.txt", l, file_option_e::TRUNCATE); '
          'file_write_lines("app.txt", l, file_option_e::APPEND); '
          'foreach (s : l) { print("<%s>", s); } '
          'print("%d %s", file_read_lines("out.txt").size(), '
          'file_read_lines("app.txt")[0]);')


def test_file_read_and_write_lines(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "in.txt").write_text("a b\n\nc")
    (tmp_path / "app.txt").write_text("old")
    lines, _ = _arity_calls("py", _post_solve(_LINES), {})
    assert lines == ["<a b>", "<>", "<c>", "<x>", "4 old"]
    assert (tmp_path / "out.txt").read_text() == "a b\n\nc\nx\n"
    # APPEND to a file that does not end in a newline starts a new line (24.2)
    assert (tmp_path / "app.txt").read_text() == "old\na b\n\nc\nx\n"


@pytest.mark.parametrize("call, said", [
    ('file_handle_t h = file_open("in.txt", file_option_e::TRUNCATE); '
     'string s = file_read(h);', "not opened for reading"),
    ('list<string> l = file_read_lines("nope.txt");', "file_read_lines.*nope.txt"),
    ('list<string> l; file_write_lines("o.txt", l, file_option_e::READ);',
     "TRUNCATE or APPEND")])
def test_file_read_errors_stop_the_run(call, said, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(Exception, match=said):
        _arity_calls("py", _post_solve(call), {})


def test_file_write_lines_wants_a_list_of_strings():
    from zuspec.be.bc.lower.errors import PssSemanticError
    src = _post_solve('list<int> l; file_write_lines("o.txt", l, file_option_e::TRUNCATE);')
    with pytest.raises(PssSemanticError, match="list<string>"):
        _arity_calls("py", src, {})


def test_the_c_engine_refuses_file_read_as_the_heap(tmp_path, monkeypatch):
    # heap.md s.9: no heap in the C engine until M14, so file_read* is refused
    # up front, naming the heap, even where no HEAP op follows
    monkeypatch.chdir(tmp_path)
    src = _post_solve('file_handle_t h = file_open("in.txt", file_option_e::READ); '
                      'string s = file_read(h);')
    with pytest.raises(Exception, match="heap"):
        _arity_calls("c", src, {})


_FORMAT = ('int v = -5; string t = format("v=%d x=%x %s", v, 255, "ok"); '
           'string u = std_pkg::format("[%s] %d", t, t.size()); print("%s|%s", t, u);')


def test_format_returns_the_text_print_would_give():
    # LIB-MSG.2 (21.1.2): format() is print() into a string, a heap string
    lines, _ = _arity_calls("py", _post_solve(_FORMAT), {})
    assert lines == ["v=-5 x=ff ok|[v=-5 x=ff ok] 12"]


def test_the_c_engine_refuses_format_as_the_heap():
    with pytest.raises(Exception, match="heap"):
        _arity_calls("c", _post_solve('string t = format("v=%d", 5);'), {})


_RAND = ('bit[32] a = urandom(); bit[32] b = urandom(); bit[32] r = urandom_range(1, 4); '
         'bit[32] s = std_pkg::urandom_range(9, 7); bit[32] w = urandom_range(0, 0xFFFFFFFF); '
         'print("%x %x %x %x %x", a, b, r, s, w);')


def _rand_lines(engine, where):
    src = _SRC % ("", _RAND) if where == "body" else _post_solve(_RAND)
    lines, _ = _arity_calls(engine, src, {})
    return lines


@pytest.mark.parametrize("where", ["body", "post_solve"])
def test_urandom_same_seeded_numbers_on_both_engines(where):
    py, c = _rand_lines("py", where), _rand_lines("c", where)
    assert py == c and len(py) == 1
    a, b, r, s, w = (int(v, 16) for v in py[0].split())
    assert a != b and 1 <= r <= 4 and 7 <= s <= 9 and 0 <= w < 1 << 32
    assert _rand_lines("py", where) == py          # the seed fixes them


@pytest.mark.parametrize("engine", ["py", "c"])
@pytest.mark.parametrize("call, said", [
    ('fatal(3, "doom \\"q\\" %d", 7);', 'fatal (status 3): doom "q" 7'),
    ('error("bad %d", 2);', "error: bad 2")])
def test_error_and_fatal_stop_the_run_with_their_text(engine, call, said):
    import re
    with pytest.raises(Exception, match=re.escape(said)):
        _arity_calls(engine, _SRC % ("", call), {})
