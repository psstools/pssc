"""Strings on bc (bc procedural gaps G1, decision B-D1).

A string is its index in the interned table, and bc makes no string at run
time, so ``==`` / ``!=`` and an equality ``match`` pattern compare indices.
Ordering is not a string operation (7.6), and a range pattern on a string
would compare indices, so both are located errors, as is an import that would
pass a string to the platform.
"""
import pytest
from pssparser.parser import ParseException

from zuspec.be.bc.lower.errors import LoweringError, PssSemanticError

from .test_activity_bc_runs import trace

_SRC = """\
import std_pkg::*;
function bool is_sz(string name) { return name == "sz"; }
function int code(string name) {
    match (name) {
        ["csr"]:        return 0;
        ["sz", "adr"]:  return 4;
        default:        return -1;
    }
}
%s
component pss_top {
    string tag = "sz";
    action T {
        string mine = "x";
        exec body { %s }
    }
}
"""


def _run(body: str, decls: str = ""):
    return trace(_SRC % (decls, body))


@pytest.mark.parametrize("expr,want", [
    ('"a" == "a"', "1"), ('"a" == "b"', "0"), ('"a" != "b"', "1"),
    ('is_sz("sz")', "1"), ('is_sz("s")', "0"), ('is_sz("")', "0"),
    ('mine == "x"', "1"), ('comp.tag == "sz"', "1"), ('comp.tag != mine', "1"),
])
def test_equality(expr, want):
    assert _run(f'bool r = {expr}; message(NONE, "%u", r);') == [want]


def test_a_local_assigned_from_another_compares_equal():
    assert _run('string s = mine; string t; t = s; bool r = t == "x"; '
                'string e; bool z = e == ""; message(NONE, "%u %u", r, z);') \
        == ["1 1"]


def test_match_on_a_string_takes_the_equal_arm_or_the_default():
    assert _run('message(NONE, "%d %d %d %d %d", code("csr"), code("sz"), '
                'code("adr"), code("ADR"), code("cs"));') == ["0 4 4 -1 -1"]


@pytest.mark.parametrize("body,exc,match", [
    # pssparser reports it (PSS131, Table 10) before bc's own check.
    ('bool r = "a" < "b";', ParseException, "operator '<' takes numeric operands, not string"),
    ('bool r = mine == 1;', PssSemanticError, "only with a string"),
    ('match (mine) { ["a".."c"]: { } default: { } }', LoweringError,
     "range pattern on a string"),
])
def test_refused(body, exc, match):
    with pytest.raises(exc, match=match):
        _run(body)


_STRING_RET = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "struct named_t { string name; bit[8] id; }\n"
    "package api { import function string name(int i);\n"
    "    import function named_t named(int i); }",
    'string n = name(3); named_t m = named(5);\n'
    'message(NONE, "n=%s %d %s %d m=%s %d %d", n, n.size(), n.upper(), n == "c3",\n'
    '        m.name, m.id, m.name == name(5));')


def _string_ret_lines(monkeypatch=None):
    """Run :data:`_STRING_RET` on the Python engine: ``name(i)`` answers
    ``f"c{i}"``, ``named(i)`` the struct ``(f"c{i}", i)``. With
    *monkeypatch*, the host stages each string with ``HostCall.ret_string``
    and completes with 0 (the SV hosts' way); else it completes with the
    ``str`` itself."""
    from zuspec.be.bc.interp import NativeBlobBackend, run_model
    from zuspec.be.bc.interp.extern import RecordingImportProvider
    from zuspec.be.bc.interp import host
    from .test_activity_bc_runs import _lower
    staged = []
    if monkeypatch is not None:
        sync = host.run_sync

        def run_sync(call, *a, **k):
            done = call.complete

            def complete(req_id, v):
                leaves = v if isinstance(v, tuple) else (v,)
                for i, x in enumerate(leaves):
                    if isinstance(x, str):
                        call.ret_string(req_id, x, i)
                        staged.append(x)
                v = tuple(0 if isinstance(x, str) else x for x in leaves)
                done(req_id, v if len(v) > 1 else v[0])
            call.complete = complete
            return sync(call, *a, **k)
        monkeypatch.setattr(host, "run_sync", run_sync)
    rec = RecordingImportProvider({0: lambda a: f"c{a[0]}",
                                   1: lambda a: (f"c{a[0]}", a[0])})
    lines = []
    if monkeypatch is None:
        run_model(_lower(_STRING_RET), seed=1, solve_backend=NativeBlobBackend(),
                  import_provider=rec, out=lines.append)
    else:
        from zuspec.be.bc import run as bc_run
        bc_run.run(_lower(_STRING_RET), None, bc_run.SimplePlatform(None, rec), 1,
                   bc_run.RunOpts(host_abi=True, solve_backend=NativeBlobBackend(),
                                  out=lines.append)).check()
    return [ln.strip() for ln in lines if ln.strip()], staged


@pytest.mark.parametrize("staged", [False, True])
def test_import_returns_a_string_as_a_heap_string(staged, monkeypatch):
    """F6.3b2: an import's string result (and a struct's string field) is
    text from the host, made a heap string for the caller."""
    lines, seen = _string_ret_lines(monkeypatch if staged else None)
    assert lines == ["n=c3 2 C3 1 m=c5 5 1"]
    if staged:
        assert seen == ["c3", "c5", "c5"]


_STRING_RET_C = _STRING_RET.replace("%s %d %s %d m=", "%s %d m=").replace(
    "n.size(), n.upper(), ", "")


@pytest.mark.parametrize("engine", ["py", "c"])
def test_an_import_string_result_prints_compares_and_goes_back(engine):
    """No other string op, so the C engine runs it too: a text is kept, prints,
    compares by content (with a literal and with the same text returned again)
    and is an argument the host can read."""
    from pssc.testing import native
    from .test_activity_bc_runs import _lower
    src = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
        "struct named_t { string name; bit[8] id; }\n"
        "package api { import function string name(int i);\n"
        "    import function named_t named(int i);\n"
        "    import function int len(string s); }",
        'string n = name(3); string l = name(9); string e = name(0); named_t m = named(5);\n'
        'message(NONE, "n=%s %d %d l=%s %d e=[%s] %d m=%s %d %d %d", n, n == "c3", n != "c3",\n'
        '        l, l == "sz", e, e == "", m.name, m.id, m.name == name(5), n == m.name);\n'
        'message(NONE, "%d", len(n));')
    native.check_model(_lower(src))
    text = {0: "", 9: "sz"}
    name = lambda i: text.get(i, f"c{i}")
    lines, calls = _arity_calls(engine, src, {
        0: lambda a: name(a[0]), 1: lambda a: (name(a[0]), a[0]), 2: lambda a: 7})
    assert lines == ["n=c3 1 0 l=sz 1 e=[] 1 m=c5 5 1 0", "7"]


def test_the_c_engine_refuses_the_other_string_ops():
    """size() and upper() need the heap; the engine says so at load."""
    from zuspec.rt.eng.host import NativeError
    with pytest.raises(NativeError, match="heap ops"):
        _arity_calls("c", _STRING_RET, {0: lambda a: "c", 1: lambda a: ("c", 1)})


_ARITY = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "package api { import function int w3(int a, int b, int c);\n"
    "    import function int w5(int a, int b, int c, int d, int e); }",
    'int x = 4; message(NONE, "r=%d", w3(1, x, 3) + w5(x, 6, 7, 8, w3(9, 10, 11)));')


def _arity_calls(engine, src=_ARITY, fns=None, text=None):
    """Run *src* (default :data:`_ARITY`) on *engine* with imports that pack their args:
    the printed line and the recorded calls (F6.5b: more than two args are
    staged with ARG, the same in both engines). *fns*: other imports, by fn_id.
    *text*: a list the host's lookup of model strings is put in, the
    lookup itself (``HostCall.string`` / ``Engine.string``) appended."""
    from zuspec.be.bc.interp import NativeBlobBackend, run_model
    from zuspec.be.bc.interp.extern import Memory, RecordingImportProvider
    from .test_activity_bc_runs import _lower
    model = _lower(src)
    pack = lambda a: sum(v << (4 * i) for i, v in enumerate(a)) & 0xFFFF
    rec = RecordingImportProvider(fns or {i: pack for i in range(2)})
    lines = []
    if engine == "py":
        run_model(model, seed=1, solve_backend=NativeBlobBackend(),
                  import_provider=rec, out=lines.append)
        if text is not None:
            from types import SimpleNamespace
            from zuspec.be.bc.interp.host import HostCall
            text.append(HostCall(SimpleNamespace(model=model), None).string)
    else:
        from zuspec.be.bc.trace import binary, events as ev
        from zuspec.rt.eng.host import Engine, run_sync
        from pssc.testing import native
        from . import act_sweep
        symbol = act_sweep._symbol(model)
        data = bytearray()
        with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                    opts="verbosity=0") as eng:
            eng.trace(data.extend, ev.EV_MESSAGE)
            run_sync(eng.call(symbol, (), seed=1,
                              obj_slots=native._action_obj(model, symbol)),
                     Memory(), rec)
            if text is not None:
                look = eng.string
                # The engine is freed below: keep its answers (and one out of range).
                d = {i: look(i) for i in [*range(64), 10 ** 6]}
                text.append(d.__getitem__)
        lines = [d["detail"].get("text") for d in binary.read(bytes(data))[2]
                 if d["kind"] == "message"]
    return [ln.strip() for ln in lines if ln.strip()], [c["args"] for c in rec.calls]


@pytest.mark.parametrize("engine", ["py", "c"])
def test_imports_take_three_and_five_arguments(engine):
    lines, calls = _arity_calls(engine)
    assert calls == [[1, 4, 3], [9, 10, 11], [4, 6, 7, 8, 0xBA9]]
    assert lines == [f"r={0x341 + ((0x8764 | 0xBA9 << 16) & 0xFFFF)}"]


_STRUCT_ARG = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "struct in_t { bit[4] lo; bit[4] hi; }\n"
    "struct pair_t { in_t a; bit[4] b; }\n"
    "package api { import function int w(int x, pair_t p);\n"
    "    import function int v(in_t q); }",
    "pair_t p; p.a.lo = 1; p.a.hi = 2; p.b = 3; in_t q; q.lo = 5; q.hi = 6;\n"
    'message(NONE, "r=%d", w(4, p) + v(q) + v(p.a));')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_import_takes_struct_as_leaves(engine):
    """F6.4b: a struct argument reaches the host as one argument per field,
    nested fields flattened in declaration order."""
    lines, calls = _arity_calls(engine, _STRUCT_ARG)
    assert calls == [[4, 1, 2, 3], [5, 6], [1, 2]]
    assert lines == [f"r={0x3214 + 0x65 + 0x21}"]


_STRUCT_RET = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "struct in_t { bit[4] lo; bit[4] hi; }\n"
    "struct pair_t { in_t a; bit[4] b; }\n"
    "package api { import function pair_t g(int x);\n"
    "    import function in_t h(int x, int y, int z); }",
    "pair_t p = g(7); in_t q; q = h(1, 2, 3);\n"
    'message(NONE, "r=%d %d %d %d %d", p.a.lo, p.a.hi, p.b, q.lo, q.hi);')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_import_returns_struct_as_leaves(engine):
    """F6.4b2: the host answers a struct result with one value per leaf,
    in declaration order (also with staged arguments)."""
    lines, calls = _arity_calls(engine, _STRUCT_RET,
                                {0: lambda a: (a[0], a[0] - 1, a[0] - 2),
                                 1: lambda a: (a[1], a[2])})
    assert calls == [[7], [1, 2, 3]]
    assert lines == ["r=7 6 5 2 3"]


_STRING_ARG = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "package api { import function int note(string s, int x); }",
    'string t = "there"; message(NONE, "r=%d", note("hi", 3) + note(t, 4));')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_import_takes_string_as_table_index(engine):
    """F6.3a: a string argument reaches the host as its model-string index,
    which the host turns into text (Python VM and C engine alike)."""
    look = []
    lines, calls = _arity_calls(engine, _STRING_ARG,
                                {0: lambda a: a[1] * 10}, text=look)
    assert [(look[0](c[0]), c[1]) for c in calls] == [("hi", 3), ("there", 4)]
    assert look[0](10 ** 6) is None
    assert lines == ["r=70"]


def test_pssc_passes_text_to_the_platform_method():
    """pssc's import seam gives a Python platform the text of a string
    argument (the model's ``imports`` say which positions are strings)."""
    from types import SimpleNamespace
    from pssc.testing.vm import _Imports
    seen = []
    plat = SimpleNamespace(note=lambda s, x: seen.append((s, x)) or 0)
    model = SimpleNamespace(strings=["x", "hi"], imports={
        "note": {"fn_id": 0, "string_at": [0]}})
    _Imports(plat, model).call(0, [1, 3])
    assert seen == [("hi", 3)]
