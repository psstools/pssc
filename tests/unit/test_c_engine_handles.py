"""The C engine's object handles answer as the Python engine's do
(c-engine-catchup-plan A3a): a root's tree, sub-instances, action objects
called and read after their call, release, and the same refusal messages
(be-bc interp/handles.py ``Handles``)."""
import json

import pytest

from .test_c_engine_catalog import _build, _engines

pytest.importorskip("zuspec.rt.eng.host")

SMALL = """\
component sub_c {
    action go { rand bit[8] v; constraint v < 100; }
    function bit[8] twice(bit[8] x) { return x + x; }
}
component pss_top {
    sub_c s1, s2;
    action xfer {
        rand bit[16] sz;
        rand bit[4] ch;
        constraint sz > 10;
    }
}
"""


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    d = tmp_path_factory.mktemp("handles")
    (d / "m.pss").write_text(SMALL)
    return _build(d, ["m.pss", "--api", "--root", "pss_top", "--root", "sub_c",
                      "--export-action", "pss_top::xfer",
                      "--export-action", "sub_c::go"], d / "m.zbc")


class _Py:
    """pyvm through pssc's SV face (pssvm_dpi_shim), as values or messages."""

    def __init__(self, eng):
        self.e = eng

    def _msg(self, h=0):
        return json.loads(self.e.error(h) or "{}").get("message", "?")

    def new(self, t, parent=0):
        h = self.e.new_obj(t, parent)
        return h if h else self._msg()

    def sub(self, p, path):
        h = self.e.sub(p, path)
        return h if h else self._msg()

    def release(self, h):
        return "ok" if self.e.release_obj(h) == 0 else self._msg()

    def pin(self, h, path, text):
        return "ok" if self.e.pin(h, path, text) == 0 else self._msg()

    def field(self, h, name):
        self.e.errors.pop(0, None)
        v = self.e.field(h, name)
        return self._msg() if self.e.error(0) else v

    def start(self, h, method="", args=()):
        for v in args:
            self.e.push_arg(v)
        c = self.e.call_obj(h, method)
        return c if c else self._msg()

    def run(self, c):
        return self.e.run(c)

    def result(self, c):
        return self.e.result(c)

    def end(self, c):
        self.e.call_end(c)


class _C:
    """The C engine through ctypes (rt-eng host.py Engine)."""

    def __init__(self, eng, seed):
        self.e, self.seed, self.n = eng, seed, 0

    def _try(self, fn, *a):
        from zuspec.rt.eng.host import NativeError
        try:
            return fn(*a)
        except NativeError as x:
            return x.args[0].get("message", "?") if x.args and isinstance(
                x.args[0], dict) else str(x)

    def new(self, t, parent=0):
        seed = self.seed
        if parent:      # the shim's _obj_seed: the first action takes the root
            from zuspec.be.bc.determinism import fork_seed  # seed; a refused new
            seed = self.seed if self.n == 0 else fork_seed(self.seed, self.n)
            self.n += 1                                     # takes one too
        return self._try(self.e.new_obj, t, parent, seed)

    def sub(self, p, path):
        return self._try(self.e.sub, p, path)

    def release(self, h):
        r = self._try(self.e.release_obj, h)
        return "ok" if r is None else r

    def pin(self, h, path, text):
        r = self._try(self.e.pin, h, path, text)
        return "ok" if r is None else r

    def field(self, h, name):
        return self._try(self.e.obj_field, h, name)

    def start(self, h, method="", args=()):
        return self._try(self.e.call_obj, h, method, args)

    def run(self, c):
        return c.run().status

    def result(self, c):
        return c.result

    def end(self, c):
        c.end()


def _lt(v, n):
    """``v < n`` for a value; a message stays itself."""
    return v < n if isinstance(v, int) else v


def _script(x):
    """The same handle ops on either engine; each result in order."""
    out = []
    o = out.append
    o(x.new("nope"))                         # no such root candidate
    r = x.new("pss_top")
    o(r)
    o(x.new("pss_top"))                      # the tree is live
    o(x.sub(r, "s1"))
    s2 = x.sub(r, "s2")
    o(s2)
    o(x.sub(r, "s9"))                        # no such instance
    o(x.new("pss_top::nope", r))             # no such action entry
    a = x.new("pss_top::xfer", r)
    o(a)
    o(x.field(a, "sz"))                      # no call has run
    c = x.start(a)
    o(not isinstance(c, str))
    o(x.release(a))                          # a call runs on it
    o(x.start(a))                            # a call already runs on it
    o(x.release(r))                          # calls are live
    o(x.field(a, "sz"))                      # still running
    o(x.run(c))
    o(_lt(-x.field(a, "sz"), -10))
    o(_lt(x.field(a, "ch"), 16))
    o(x.field(a, "nope"))                    # no such field
    x.end(c)
    sz = x.field(a, "sz")                    # still read after call_end
    o(x.release(a))
    o(x.field(a, "sz"))                      # released
    o(x.release(a))
    o(x.field(99, "sz"))                     # no handle
    o(x.field(s2, "sz"))                     # not an action object
    g = x.new("sub_c::go", s2)
    o(g)                                     # handles are not reused
    c = x.start(g)
    o(x.run(c))
    o(_lt(x.field(g, "v"), 100))
    x.end(c)
    o(x.start(g, "nope"))                    # an action object has no method
    o(x.start(s2, "nope"))                   # no such function
    o(x.start(s2, "twice", (1, 2)))          # wrong argument count
    c = x.start(s2, "twice", (21,))
    o(x.run(c))
    o(x.result(c))
    x.end(c)
    o(x.release(s2))
    o(x.sub(s2, "x"))                        # released
    o(x.release(r))
    o(x.field(g, "v"))                       # the root's release took it
    o(x.new("pss_top"))                      # a new tree after the release
    return out, sz


def test_handles_match_pyvm(small):
    py, c = _engines(small)
    want, py_sz = _script(_Py(py))
    got, c_sz = _script(_C(c, py.session.seed))
    assert got == want
    assert c_sz == py_sz
    assert any("was released" in str(w) for w in want)
    assert any("a call runs on it" in str(w) for w in want)
    assert 42 in want and "takes 1 arguments, not 2" in str(want)



@pytest.fixture(scope="module")
def pins(tmp_path_factory):
    """pyvm's 8a model (test_pssvm_overrides.py)."""
    from .test_pssvm_overrides import MODEL
    d = tmp_path_factory.mktemp("pins")
    (d / "m.pss").write_text(MODEL)
    return _build(d, ["m.pss", "--api", "--root", "p::top_c", "--root", "p::w_c",
                      "--export-action", "*"], d / "m.zbc")


def _pin_script(x):
    """Field overrides (c-engine-catchup-plan A4) on pyvm's 8a model: each
    refusal, then the values pinned calls solve to."""
    out = []
    o = out.append
    r = x.new("p::top_c")
    w1 = x.sub(r, "w1")
    a = x.new("p::w_c::xfer_a", w1)
    for path, text in [("nope", "1"), ("sz", "abc"), ("sz", "65536"),
                       ("sz", "-1"), ("flag", "maybe"), ("mode", "C"),
                       ("mode", "1"), ("sz", "16'hzz"), ("sz", "0x1_0000"),
                       ("sz", "010"), ("t$", "1")]:
        o(x.pin(a, path, text))
    o(x.pin(r, "sz", "1"))                   # not an action object
    for path, text in [("sz", "16'h40"), ("flag", "TRUE"), ("mode", "p::mode_e::B")]:
        o(x.pin(a, path, text))
    c = x.start(a)
    o(x.pin(a, "sz", "12"))                  # a call runs on it
    o(x.run(c))
    o([x.field(a, n) for n in ("sz", "mode", "flag", "t")])
    x.end(c)
    for path, text in [("sz", "0b1_1111"), ("mode", "0"), ("flag", "0")]:
        o(x.pin(a, path, text))
    c = x.start(a)
    o(x.run(c))
    o([x.field(a, n) for n in ("sz", "mode", "flag", "t")])
    x.end(c)
    p = x.new("p::w_c::par_a", w1)
    o(x.pin(p, "x1", "1"))                   # a sub-action: no override
    b = x.new("p::w_c::xfer_a", w1)
    o(x.pin(b, "sz", "200"))                 # the constraints reject it
    c = x.start(b)
    o(x.run(c))
    x.end(c)
    return out


def test_pins_match_pyvm(pins):
    py, c = _engines(pins)
    want = _pin_script(_Py(py))
    got = _pin_script(_C(c, py.session.seed))
    assert got == want
    assert [64, 4, 1, 1] in want and [31, 0, 0, 1] in want
    assert want[-1] == -1


def _sub_pin_script(x):
    """A sub-action's field (``x1.sz``) pinned through its compound."""
    r = x.new("p::top_c")
    p = x.new("p::w_c::par_a", x.sub(r, "w1"))
    out = [x.pin(p, "total", "50"), x.pin(p, "x1.sz", "7")]
    c = x.start(p)
    out.append(x.run(c))
    out.append([x.field(p, n) for n in ("total", "x1.sz", "x2.sz")])
    x.end(c)
    return out


def test_sub_action_pins_match_pyvm(pins):
    py, c = _engines(pins)
    want = _sub_pin_script(_Py(py))
    assert want[-1] == [50, 7, 43]
    assert _sub_pin_script(_C(c, py.session.seed)) == want


HOOKS = """\
import sync_pkg::*;
component count_c {                  // a count that target code may change
    channel_c<int> ch;
    function int get() {
        int v = 0;
        if (ch.try_get(v)) { (void)ch.try_put(v); }
        return v;
    }
    function void set(int k) {
        int v = 0;
        (void)ch.try_get(v);
        (void)ch.try_put(k);
    }
    function void add(int k) { set(get() + k); }
}
import function void note(bit[16] v);
component sub_c {
    action go { }
}
component pss_top {
    sub_c s1;
    count_c rs;
    count_c re;
    exec run_start { rs.add(1); note(seen()); }
    exec run_end { re.add(1); note(seen()); }
    function bit[16] seen() { return rs.get() * 16 + re.get(); }
    action xfer {
        rand bit[4] v;
        exec body { comp.rs.add(1); note(comp.seen()); }
    }
}
"""


@pytest.fixture(scope="module")
def hooks(tmp_path_factory):
    d = tmp_path_factory.mktemp("hooks")
    (d / "m.pss").write_text(HOOKS)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer"], d / "m.zbc")


def _note(x, c):
    """Answer the call's next ``note``: its argument."""
    if isinstance(x, _C):
        q = c.take()
        v = q.args[0]
        c.complete(q.req_id, 0)
    else:
        rid = x.e.take(c)
        v = x.e.req_arg(c, rid, 0)
        x.e.complete(c, rid, 0)
    return v


def _hooks_script(x):
    """Run hooks: each action runs ``exec run_start`` before its body and
    ``exec run_end`` after it, on its own copy of the tree, also when two
    overlap; the initial tree stays as creation left it."""
    out = []
    o = out.append

    def seen(r):
        c = x.start(r, "seen")
        x.run(c)
        v = x.result(c)
        x.end(c)
        return v

    r = x.new("pss_top")
    a, b = x.new("pss_top::xfer", r), x.new("pss_top::xfer", r)
    for h in (a, a):                         # one after another
        c = x.start(h)
        while x.run(c) == 1:
            o(_note(x, c))
        x.end(c)
        o(("seen", seen(r)))
    live = {"a": x.start(a), "b": x.start(b)}
    while live:                              # side by side, one note each
        for n, c in list(live.items()):
            if x.run(c) == 1:
                o((n, _note(x, c)))
            else:
                x.end(live.pop(n))
    o(("seen", seen(r)))
    o(x.start(r, "$run_end"))                # not an entry
    o(x.start(x.sub(r, "s1"), "$run_end"))
    return out


def test_run_hooks_match_pyvm(hooks):
    py, c = _engines(hooks)
    want = _hooks_script(_Py(py))
    one = [0x10, 0x20, 0x21]                 # run_start, body, run_end
    assert want[:-2] == (one + [("seen", 0)]) * 2 + [
        (n, v) for v in one for n in "ab"] + [("seen", 0)]
    assert all(isinstance(w, str) and "$run_end" in w for w in want[-2:]), want
    assert _hooks_script(_C(c, py.session.seed)) == want


def _roots(x):
    return [x.e.root_candidate(i) for i in range(3)]


def _switch_script(x):
    """``new`` of another root candidate switches the engine to that root's
    image (A9d; the shim's ``_switch_root``), only while no tree is live;
    the catalog still lists every candidate; and back again."""
    out = []
    o = out.append
    r = x.new("pss_top")
    o(x.new("sub_c"))                        # the tree of pss_top is in use
    o(x.release(r))
    s = x.new("sub_c")
    o(s)
    o(_roots(x))
    o(x.sub(s, "s1"))                        # sub_c has no instances
    o(x.new("pss_top::xfer", s))             # not an entry of sub_c's image
    g = x.new("sub_c::go", s)
    o(g)
    c = x.start(g)
    o(x.run(c))
    o(_lt(x.field(g, "v"), 100))
    x.end(c)
    c = x.start(s, "twice", (21,))
    o(x.run(c))
    o(x.result(c))
    x.end(c)
    o(x.new("pss_top"))                      # the tree of sub_c is in use
    o(x.release(s))
    r = x.new("pss_top")                     # back to the image's own root
    o(r)
    o(_roots(x))
    o(x.sub(r, "s2"))
    return out


def test_switch_root_matches_pyvm(small):
    py, c = _engines(small)
    want = _switch_script(_Py(py))
    assert any("is in use" in str(w) for w in want)
    assert 42 in want and ["pss_top", "sub_c", ""] in want
    assert _switch_script(_C(c, py.session.seed)) == want
