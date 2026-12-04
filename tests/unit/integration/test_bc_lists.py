"""Lists in procedural code on bc (F6.10a, LRM 7.9.3): methods, ``[]``,
``in``, ``==``, foreach, and value copies; a list local lives on bc's heap
(spec/heap.md) and is freed when it leaves scope."""
import pytest

from pssc import cli

_LISTS = """\
import std_pkg::*;
component pss_top {
  action A {
    exec post_solve {
      list<int> l;
      list<int> m = {1, 2, 3};
      list<string> names = {"a", "bb"};
      int sum = 0;
      l.push_back(10);
      l.push_back(20);
      l.push_front(5);
      l.insert(1, 7);
      message(LOW, "size %d: %d %d %d %d", l.size(), l[0], l[1], l[2], l[3]);
      l.delete(1);
      l[0] = l[0] + 1;
      message(LOW, "pop %d %d size %d", l.pop_front(), l.pop_back(), l.size());
      if (10 in l && !(11 in l)) { message(LOW, "in ok"); }
      l = m;
      l.push_back(4);
      if (m == {1, 2, 3} && l != m && m.size() == 3) { message(LOW, "copy ok"); }
      foreach (e : l) { sum += e; }
      foreach (m[i]) { m[i] = m[i] * 10; }
      message(LOW, "sum %d m %d %d %d", sum, m[0], m[1], m[2]);
      names.push_back("ccc");
      foreach (n : names) {
        if (n == "bb") { continue; }
        message(LOW, "name %s %d", n, n.size());
      }
      if ("ccc" in names) { message(LOW, "str in ok"); }
      l.clear();
      message(LOW, "cleared %d", l.size());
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


def test_list_methods_index_in_eq_foreach(tmp_path, monkeypatch, capsys):
    rc, out = _run(tmp_path, monkeypatch, capsys, _LISTS)
    assert rc == 0, out
    for want in ("size 4: 5 7 10 20", "pop 6 20 size 1", "in ok", "copy ok",
                 "sum 10 m 10 20 30", "name a 1", "name ccc 3", "str in ok",
                 "cleared 0"):
        assert want in out, (want, out)
    assert "name bb" not in out


_MAPS_SETS = """\
import std_pkg::*;
component pss_top {
  action A {
    exec post_solve {
      map<string, int> m;
      map<int, int> sq = {3: 9, 1: 1};
      set<int> s = {5, 2};
      int total = 0;
      m["b"] = 2;
      m["a"] = 1;
      m.insert("c", 3);
      m["b"] = 20;
      message(LOW, "map %d %d %d size %d", m["a"], m["b"], m["c"], m.size());
      m.delete("a");
      if ("b" in m.keys() && !("a" in m.keys()) && 20 in m.values()) { message(LOW, "map in ok"); }
      foreach (m[k]) { message(LOW, "key %s %d", k, m[k]); }
      foreach (v : sq) { total += v; }
      list<int> vs = sq.values();
      set<string> ks = m.keys();
      message(LOW, "total %d vs %d %d keys %d", total, vs[0], vs[1], ks.size());
      s.insert(9);
      s.insert(2);
      s.delete(5);
      foreach (e : s) { message(LOW, "elem %d", e); }
      if (s == {9, 2} && 9 in s && !(5 in s)) { message(LOW, "set ok"); }
      list<int> l = {4, 4, 1};
      set<int> u = l.to_set();
      list<int> back = u.to_list();
      message(LOW, "uniq %d %d %d", u.size(), back[0], back[1]);
      map<int, int> sq2 = sq;
      sq2[7] = 49;
      if (sq2 != sq && sq == {1: 1, 3: 9}) { message(LOW, "map copy ok"); }
      m.clear();
      message(LOW, "cleared %d", m.size());
    }
  }
}
"""


def test_maps_and_sets(tmp_path, monkeypatch, capsys):
    """Maps and sets (7.9.4, 7.9.5): insertion order, keys()/values()/
    to_list()/to_set(), ``in``, order-free ``==``, foreach over both."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _MAPS_SETS)
    assert rc == 0, out
    for want in ("map 1 20 3 size 3", "map in ok", "key b 20\n", "key c 3",
                 "total 10 vs 9 1 keys 2", "elem 2\n", "elem 9", "set ok",
                 "uniq 2 4 1", "map copy ok", "cleared 0"):
        assert want in out, (want, out)
    assert out.index("key b") < out.index("key c")
    assert out.index("elem 2") < out.index("elem 9")


_CONVERT = """\
import std_pkg::*;
component pss_top {
  action A {
    exec post_solve {
      string hello_str = "Hello, World! Hello, PSS!";
      list<int> int_l = hello_str.find_all("o");
      list<string> str_l1 = hello_str.split(", ");
      list<string> str_l2 = "abc123abcabc456".split("abc");
      list<string> str_l3 = {"ABC", "XYZ", "123"};
      list<bit[8]> codes = "Hello".chars();
      list<bit[8]> abc = {65, 66, 67, 68, 69};
      string s9 = str_l3.join("::");
      message(LOW, "find_all %d: %d %d %d", int_l.size(), int_l[0], int_l[1], int_l[2]);
      message(LOW, "split %d [%s] [%s] [%s]", str_l1.size(), str_l1[0], str_l1[1], str_l1[2]);
      message(LOW, "split2 %d [%s] [%s] [%s] [%s]", str_l2.size(), str_l2[0], str_l2[1],
              str_l2[2], str_l2[3]);
      message(LOW, "join [%s] [%s]", s9, str_l3.join(""));
      message(LOW, "chars %d %d %d", codes.size(), codes[0], codes[4]);
      message(LOW, "from_chars [%s]", abc.str_from_chars());
      message(LOW, "chain [%s]", "a-b-c".split("-").join("+"));
      if ("Hello".chars().str_from_chars() == "Hello") { message(LOW, "round ok"); }
    }
  }
}
"""


def test_string_list_conversions(tmp_path, monkeypatch, capsys):
    """LRM Example (7.6.3) string/list conversions: find_all, split, chars,
    join, str_from_chars, and a temporary list between two of them."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _CONVERT)
    assert rc == 0, out
    for want in ("find_all 3: 4 8 18", "split 3 [Hello] [World! Hello] [PSS!]",
                 "split2 4 [] [123] [] [456]", "join [ABC::XYZ::123] [ABCXYZ123]",
                 "chars 5 72 111", "from_chars [ABCDE]", "chain [a+b+c]", "round ok"):
        assert want in out, (want, out)


_ARRAY_CONVERT = """\
import std_pkg::*;
component pss_top {
  action A {
    exec post_solve {
      array<string, 3> s = {"a", "b", "c"};
      array<string, 1> o = {"x"};
      array<bit[16], 3> c = {0x41, 0x142, 0x43};
      array<int, 3> d = {1, 2, 1};
      list<int> l = d.to_list();
      set<int> st = d.to_set();
      list<string> ls = s.to_list();
      message(LOW, "join %s|%s|%s|%s", s.join(","), o.join(","), s.join(""),
              c.str_from_chars());
      message(LOW, "conv %d %d %d %d %s", l.size(), st.size(), l[2], 2 in st, ls[1]);
    }
  }
}
"""


def test_array_conversions(tmp_path, monkeypatch, capsys):
    """Array join, str_from_chars (low 8 bits of each element), to_list and
    to_set (7.9.2.2; DT-ARR.11-13, DT-STR.10)."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _ARRAY_CONVERT)
    assert rc == 0, out
    for want in ("join a,b,c|x|abc|ABC", "conv 3 2 1 1 b"):
        assert want in out, (want, out)


_FUNCTIONS = """\
import std_pkg::*;
function list<int> dbl(list<int> a) {
  list<int> r;
  foreach (e : a) { r.push_back(e * 2); }
  a.push_back(99);
  return r;
}
function int total(list<int> a) {
  int s = 0;
  foreach (e : a) { s += e; }
  return s;
}
function list<int> upto(int n) {
  list<int> r;
  if (n == 0) { return r; }
  r = upto(n - 1);
  r.push_back(n);
  return r;
}
function map<string, int> counts(const list<string> w) {
  map<string, int> m;
  foreach (x : w) {
    if (x in m.keys()) { m[x] = m[x] + 1; } else { m[x] = 1; }
  }
  return m;
}
function set<int> early(const list<int> a) {
  set<int> s;
  foreach (e : a) {
    list<int> tmp = {e};
    if (e > 2) { return s; }
    s.insert(e);
  }
  return s;
}
component pss_top {
  action A {
    exec post_solve {
      list<int> x = {1, 2, 3};
      list<int> y = dbl(x);
      map<string, int> c = counts({"a", "b", "a"});
      list<int> u;
      message(LOW, "b %d %d %d tot %d", y.size(), y[2], x.size(), total(dbl(y)));
      message(LOW, "c %d %d", c["a"], c["b"]);
      u = upto(4);
      message(LOW, "u %d %d %d", u.size(), u[0], u[3]);
      message(LOW, "e %d", early({1, 2, 5, 6}).size());
      repeat (3) { y = dbl(y); }
      message(LOW, "r %d", y[0]);
    }
  }
}
"""


def test_collections_as_function_parameters_and_results(tmp_path, monkeypatch, capsys):
    """F6.10c: a collection parameter is a handle to the caller's (20.3.2;
    ``dbl`` grows ``x`` to 4, 1o), a result is a copy out; recursion, an
    early return from a loop, a call as a method's receiver."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _FUNCTIONS)
    assert rc == 0, out
    for want in ("b 3 6 4 tot 24", "c 2 1", "u 4 1 4", "e 2", "r 16"):
        assert want in out, (want, out)


_BY_HANDLE = """\
import std_pkg::*;
struct S { list<int> l; }
function void add(list<int> a, int v) { a.push_back(v); }
function void addr(list<int> a, int k) { if (k == 0) { return; } a.push_back(k); addr(a, k - 1); }
function void reset(list<int> a) { a = {7}; }
function void rr(list<int> a, int k) { if (k == 0) { a = {k}; return; } rr(a, k - 1); }
function int sum(const list<int> a) { int s = 0; foreach (e : a) { s += e; } return s; }
function void bump(list<int> a) { a[0] = a[0] + 10; }
function void mput(map<string, int> m) { m["z"] = 26; }
function void sadd(set<int> s) { s.insert(5); }
function void seta(array<int, 3> a) { a[1] = 5; }
function list<int> mk() { list<int> r = {1}; return r; }
function array<int, 3> mka() { array<int, 3> r; r[2] = 4; return r; }
component pss_top {
  list<int> cf;
  action A {
    exec post_solve {
      list<int> e; list<int> x = {1, 2}; S s; list<list<int>> ll = {{1}, {2}};
      map<string, int> m; set<int> st; S t; list<list<int>> kk = {{1}, {2}};
      array<int, 3> y;
      add(e, 4); add(x, 3);
      message(LOW, "add %d %d %d", e.size(), x.size(), x[2]);
      addr(e, 3); message(LOW, "rec %d %d", e.size(), e[3]);
      reset(x); message(LOW, "reset %d %d", x.size(), x[0]);
      bump(x); message(LOW, "bump %d", x[0]);
      add(s.l, 9); message(LOW, "fld %d", s.l.size());
      add(ll[1], 8); message(LOW, "elem %d %d", ll[1].size(), ll[1][1]);
      reset(ll[0]); message(LOW, "elemreset %d %d", ll[0].size(), ll[0][0]);
      mput(m); sadd(st); message(LOW, "ms %d %d", m["z"], st.size());
      add(comp.cf, 1); add(comp.cf, 2); message(LOW, "comp %d", comp.cf.size());
      add(mk(), 2); reset(mk()); addr(mk(), 2);
      message(LOW, "sum %d %d", sum(x), sum({1, 2, 3}));
      addr(t.l, 2); addr(kk[0], 2); rr(kk[1], 2); rr(t.l, 1);
      message(LOW, "crec %d %d %d %d", t.l.size(), kk[0].size(), kk[0][2], kk[1][0]);
      seta(y); message(LOW, "arr %d", y[1]);
      y = mka(); message(LOW, "ares %d %d", y[1], y[2]);
    }
  }
}
"""


def test_a_collection_parameter_is_the_callers(tmp_path, monkeypatch, capsys):
    """1o (DT-LIST.14, FN-PARAM.2a; 20.3.2): the callee changes the caller's
    list, map, set or array: a local, a struct field, a component field, an
    element of a list (also replaced whole), inlined and recursive (a CALL
    hands the handle back); an array result is a copy; a call result passed to a writing callee is
    freed after it."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _BY_HANDLE)
    assert rc == 0, out
    for want in ("add 1 3 3", "rec 4 1", "reset 1 7", "bump 17", "fld 1",
                 "elem 2 8", "elemreset 1 7", "ms 26 1", "comp 2", "sum 17 6",
                 "crec 1 3 1 0", "arr 5", "ares 0 4"):
        assert want in out, (want, out)


_STRUCTS = """\
import std_pkg::*;
struct S { list<int> l; int n; map<string, int> m; }
struct W { S s; set<int> k; }
struct D { list<int> l = {4, 5, 6}; int n; }
function void fill(S a, int k) {
  if (k == 0) { return; }
  a.l.push_back(k);
  fill(a, k - 1);
}
function S mk(int k) {
  S r;
  if (k == 0) { r.l.push_back(100); return r; }
  r = mk(k - 1);
  r.l.push_back(k);
  return r;
}
function void reset(S a) { a.l = {7}; }
component pss_top {
  action A {
    exec post_solve {
      S s; S t; S v; W w; S u; D d;
      s.l.push_back(3); s.l.push_back(4); s.n = 2;
      s.m["x"] = 7;
      t = s; t.l.push_back(5); t.m["y"] = 8;
      message(LOW, "copy %d %d %d %d %d", s.l.size(), t.l.size(), t.l[2], s.m.size(), t.m.size());
      w.s = t; w.s.l[0] = 9; w.k.insert(1);
      message(LOW, "nest %d %d %d", t.l[0], w.s.l[0], w.k.size());
      v = t;
      if (v == t && s != t) { message(LOW, "eq ok"); }
      repeat (2) { S r; r.l.push_back(1); message(LOW, "loop %d", r.l.size()); }
      fill(u, 3);
      message(LOW, "rec %d %d %d", u.l.size(), u.l[0], u.l[2]);
      u = mk(2);
      message(LOW, "ret %d %d %d", u.l.size(), u.l[0], u.l[2]);
      reset(u);
      message(LOW, "reset %d %d", u.l.size(), u.l[0]);
      s = {.l = {1, 2}, .n = 3};
      d = {.n = 1};
      message(LOW, "lit %d %d %d", s.l.size(), d.l.size(), d.l[2]);
    }
  }
}
"""


def test_collections_as_struct_fields(tmp_path, monkeypatch, capsys):
    """F6.10c1: a struct copy copies its collections; ``==`` compares their
    contents; a struct parameter is the caller's (by handle, 20.3.2), also
    in a recursive call; literals and initializers."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _STRUCTS)
    assert rc == 0, out
    for want in ("copy 2 3 5 1 2", "nest 3 9 1", "eq ok", "loop 1", "rec 3 3 1",
                 "ret 3 100 2", "reset 1 7", "lit 2 3 6"):
        assert want in out, (want, out)


_FIELDS = """\
import std_pkg::*;
struct S { list<int> l; int n; }
component sub_c { list<int> sl = {7, 8}; map<int, int> sm; }
component pss_top {
  sub_c sub;
  list<int> cl;
  set<int> cs = {1, 2};
  exec init_down { sub.sm[1] = 5; }
  action B {
    rand bit[4] v;
    list<int> al;
    set<int> ks;
    S s;
    list<int> il = {1, 2};
    exec post_solve {
      al.push_back(v); al.push_back(v + 1);
      ks.insert(3); s.l.push_back(9); il.push_back(3);
      comp.cl.push_back(v); comp.sub.sl.push_back(9); comp.cs.insert(3);
      message(LOW, "b %d %d %d %d %d", al.size(), ks.size(), s.l.size(), il.size(), comp.cl.size());
    }
  }
  action C {
    exec post_solve {
      message(LOW, "c %d %d %d %d", comp.sub.sl.size(), comp.sub.sl[2], comp.cs.size(), comp.sub.sm[1]);
    }
  }
  action A {
    B b1;
    activity { b1; repeat (2) { do B; } do C; }
  }
}
"""


def test_collections_as_action_and_component_fields(tmp_path, monkeypatch, capsys):
    """F6.10c1b: an action's list, map or set attribute (also inside a struct
    attribute) starts empty, or at its initializer, at each traversal, also
    when a loop traverses the same object again; a component's keeps its
    value across actions."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _FIELDS)
    assert rc == 0, out
    for want in ("b 2 1 1 3 1", "b 2 1 1 3 2", "b 2 1 1 3 3", "c 5 9 3 5"):
        assert want in out, (want, out)


_NESTED = """\
import std_pkg::*;
function list<list<int>> grow(list<list<int>> a) { a.push_back({7}); return a; }
component pss_top {
  map<string, list<int>> cm;
  action A {
    exec post_solve {
      list<list<int>> ll = {{1, 2}, {3}};
      list<list<int>> l2;
      set<list<int>> sl = {{1}, {1}, {2}};
      map<string, list<int>> m;
      list<int> a = {1, 2};
      int s = 0;
      foreach (e : ll) { foreach (x : e) { s += x; } }
      message(LOW, "a %d %d %d", ll.size(), s, sl.size());
      l2 = ll; l2.push_back({4});
      if (l2 != ll && ll == {{1, 2}, {3}}) { message(LOW, "eq ok"); }
      l2 = grow(ll);
      message(LOW, "f %d %d %d", ll.size(), l2.size(), l2[2][0]);
      list<int> p = l2.pop_back();
      message(LOW, "p %d %d", p[0], l2.size());
      ll.push_back(a); a.push_back(9);
      m["k"] = a; m["k"].push_back(4);
      ll[0].push_back(9); ll[1][0] = 8;
      message(LOW, "m %d %d %d %d %d %d", ll[0].size(), ll[0][2], ll[1][0], ll[2].size(),
              m["k"][3], a.size());
      comp.cm["z"] = {5, 6};
      message(LOW, "c %d", comp.cm["z"][1]);
    }
  }
}
"""


def test_nested_collections(tmp_path, monkeypatch, capsys):
    """F6.10c3: lists of lists, sets of lists, maps of lists: literals,
    copies (a pushed list is copied), ``==``, nested foreach, functions,
    pop, and changing an inner collection in place.
    ``grow`` pushes into the caller's ``ll`` (by handle, 1o)."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _NESTED)
    assert rc == 0, out
    for want in ("a 2 6 2", "eq ok", "f 3 3 7", "p 7 2", "m 3 9 8 1 4 3", "c 6"):
        assert want in out, (want, out)


_LIST_KEYS = """\
import std_pkg::*;
component pss_top {
  map<list<int>, int> cm;
  action A {
    exec post_solve {
      map<list<int>, int> m = {{1, 2}: 3};
      map<list<int>, list<int>> mm;
      set<list<int>> ks;
      list<int> k = {1, 2};
      list<int> k2 = {5};
      m[k2] = 7; k2.push_back(6);
      m[{1, 2}] = m[{1, 2}] + 1;
      message(LOW, "g %d %d %d", m[k], m[{5}], m.size());
      if (k in m.keys() && !(k2 in m.keys()) && {5} in m.keys()) { message(LOW, "in ok"); }
      mm[k] = {4}; mm[{1, 2}].push_back(8);
      message(LOW, "mm %d %d", mm[k].size(), mm[k][1]);
      ks = m.keys();
      message(LOW, "ks %d", ks.size());
      m.delete({5});
      foreach (m[kk]) { list<int> c = kk; message(LOW, "e %d %d %d", c.size(), c[1], m[kk]); }
      comp.cm[{9}] = 1; comp.cm[{9}] = 2;
      message(LOW, "c %d %d", comp.cm.size(), comp.cm[{9}]);
    }
  }
}
"""


def test_map_keyed_by_a_list(tmp_path, monkeypatch, capsys):
    """3h3 (COL.3): a list as a map key: literal and named keys, lookup,
    replace, ``in``, ``keys()``, ``delete`` and foreach; a key is held by
    value (``k2`` changed after the insert does not move its entry)."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _LIST_KEYS)
    assert rc == 0, out
    for want in ("g 4 7 2", "in ok", "mm 2 8", "ks 2", "e 2 2 4", "c 1 2"):
        assert want in out, (want, out)


_REF_LIST = """\
import std_pkg::*;
component sub_c { int id; function int twice() { return id * 2; } }
component pss_top {
  sub_c s1, s2;
  list<ref sub_c> cl;
  exec init_down { s1.id = 1; s2.id = 2; }
  exec init_up { cl.push_back(s2); cl.push_back(s1); }
  action A {
    exec post_solve {
      list<ref sub_c> l;
      map<int, ref sub_c> m;
      int t = 0;
      int i = 1;
      l.push_back(comp.s1); l.push_back(comp.s2);
      m[5] = comp.s2;
      foreach (c : l) { t += c.id; }
      message(LOW, "f %d %d", l.size(), t);
      message(LOW, "x %d %d %d", l[i].id, l[0].twice(), m[5].id);
      ref sub_c r = l[0];
      if (l[1] == comp.s2 && r.id == 1) { message(LOW, "eq ok"); }
      message(LOW, "c %d %d", comp.cl[0].id, comp.cl.size());
    }
  }
}
"""

_REF_LIST_MANY = """\
import std_pkg::*;
component sub_c { int id; }
component mid_c {
  sub_c s1;
  list<ref sub_c> cl;
  exec init_up { cl.push_back(s1); }
  action B {
    exec post_solve { message(LOW, "b %d", comp.cl[0].id); }
  }
}
component pss_top {
  mid_c m1, m2;
  action A { mid_c::B b1; }
}
"""


def test_list_of_component_references(tmp_path, monkeypatch, capsys):
    """3h4 (DT-REF.7): a list (and a map) of ``ref sub_c``: foreach, an
    index, a call and ``==`` through an element, and a component's list."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _REF_LIST)
    assert rc == 0, out
    for want in ("f 2 3", "x 2 2 2", "eq ok", "c 2 2"):
        assert want in out, (want, out)


def test_component_list_of_references_in_many_instances(tmp_path, monkeypatch, capsys):
    """A component's list of references is numbered from the root, like a
    ``ref`` field: read in an action of a component with two instances, it is
    refused with a location rather than read as a null reference."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _REF_LIST_MANY)
    assert rc != 0
    assert "x.pss:8" in out and "has 2 instances" in out, out


_CONSTRAINT = """\
import std_pkg::*;
component pss_top {
  list<int> vals = {3, 5, 7};
  list<int> none;
  action A {
    rand int x;
    list<int> loc;
    exec pre_solve { loc.push_back(4); loc.push_back(9); }
    constraint x in loc;
    exec post_solve { message(LOW, "A x=%d", x); }
  }
  action B {
    rand int x;
    constraint x in comp.vals;
    exec post_solve { message(LOW, "B x=%d", x); }
  }
  action C {
    rand int x;
    list<int> loc;
    exec pre_solve { loc.push_back(4); loc.push_back(9); loc.push_back(1); }
    constraint x >= 0 && x < loc.size();
    exec post_solve { message(LOW, "C x=%d", x); }
  }
  action R {
    activity { do A; do B; do C; }
  }
  action E {
    rand int x;
    constraint x in comp.none;
  }
}
"""


def _run_root(tmp_path, monkeypatch, capsys, text, root, seed):
    (tmp_path / "x.pss").write_text(text)
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["run", "x.pss", "--root", root, "--seed", str(seed)])
    out = capsys.readouterr()
    return rc, out.out + out.err


@pytest.mark.parametrize("root", ["A", "B", "C", "R"])
def test_constraint_reads_list_contents(tmp_path, monkeypatch, capsys, root):
    """``x in l`` and ``l.size()`` read the list's elements at solve time
    (F6.10d): an action-local list filled in pre_solve, a component's list;
    as the root and inside an activity."""
    import re
    allowed = {"A": {4, 9}, "B": {3, 5, 7}, "C": {0, 1, 2}}
    seen = {k: set() for k in allowed}
    for seed in range(1, 9):
        rc, out = _run_root(tmp_path, monkeypatch, capsys, _CONSTRAINT,
                            "pss_top::" + root, seed)
        assert rc == 0, out
        got = re.findall(r"([ABC]) x=(-?\d+)", out)
        assert got, out
        for k, v in got:
            assert int(v) in allowed[k], out
            seen[k].add(int(v))
    for k in (("A", "B", "C") if root == "R" else (root,)):
        assert len(seen[k]) > 1, seen       # not one fixed value


def test_constraint_in_empty_list_is_unsat(tmp_path, monkeypatch, capsys):
    rc, out = _run_root(tmp_path, monkeypatch, capsys, _CONSTRAINT, "pss_top::E", 1)
    assert rc != 0
    assert "satisfy the constraints in force: x in comp.none; with comp.none={}" in out, out


def test_c_engine_refuses_constraint_over_list(tmp_path):
    """The C engine has no heap (M14): an image whose constraint reads a
    component's list is refused up front, not solved without the list."""
    from pssc import driver
    from pssc.testing import runner
    from . import act_sweep
    (tmp_path / "x.pss").write_text("""\
import std_pkg::*;
component pss_top {
  list<int> vals = {3, 5, 7};
  action B {
    rand int x;
    constraint x in comp.vals;
  }
}
""")
    model = runner._build_image(driver.translate([str(tmp_path / "x.pss")]),
                                "pss_top").model
    _, exc = act_sweep.run_c(model, 1, 1)
    assert exc is not None and "heap ops" in str(exc), exc


_CONSTRAINT_D4 = """\
import std_pkg::*;
component pss_top {
  list<int> vals = {3, 5, 7};
  action S {
    rand int x;
    constraint x >= 0 && x < comp.vals.size();
    exec post_solve { message(LOW, "S x=%d", x); }
  }
  action T {
    rand int x;
    exec post_solve { message(LOW, "T x=%d", x); }
  }
  action W {
    list<int> loc;
    exec pre_solve { loc.push_back(21); loc.push_back(22); }
    activity { do T with { x in loc; }; do T with { x in comp.vals; }; }
  }
  action P {
    int k = 2;
    exec body {
      int y;
      list<int> l = {11, 12, 13};
      randomize y with { y in l; };
      message(LOW, "P y=%d", y);
      randomize y with { y >= 0 && y < l.size() + k; };
      message(LOW, "P y=%d", y);
      randomize y with { y in comp.vals; };
      message(LOW, "P y=%d", y);
      randomize y with { y in l; y != l[0]; y != l[k]; };
      message(LOW, "Q y=%d", y);
    }
  }
}
"""


@pytest.mark.parametrize("root", ["S", "W", "P"])
def test_constraint_list_reads_d4(tmp_path, monkeypatch, capsys, root):
    """``comp.l.size()``, an action's list in a ``do ... with``, and lists
    read by procedural ``randomize ... with`` (``in``, size(), ``l[i]``
    with a fixed index) all read the list's current elements (F6.10d4)."""
    import re
    allowed = {"S": [{0, 1, 2}],
               "W": [{21, 22}, {3, 5, 7}],
               "P": [{11, 12, 13}, {0, 1, 2, 3, 4}, {3, 5, 7}]}[root]
    seen = [set() for _ in allowed]
    for seed in range(1, 9):
        rc, out = _run_root(tmp_path, monkeypatch, capsys, _CONSTRAINT_D4,
                            "pss_top::" + root, seed)
        assert rc == 0, out
        got = [int(v) for v in re.findall(r"[STP] x?y?=(-?\d+)", out)]
        assert len(got) == len(allowed), out
        for i, v in enumerate(got):
            assert v in allowed[i], out
            seen[i].add(v)
        if root == "P":
            assert "Q y=12" in out, out
    assert all(len(s) > 1 for s in seen), seen


def test_randomize_with_reads_a_set_is_refused(tmp_path, monkeypatch, capsys):
    rc, out = _run_root(tmp_path, monkeypatch, capsys, """\
import std_pkg::*;
component pss_top {
  action M { exec body { int y; set<int> m; randomize y with { y in m; }; } }
}
""", "pss_top::M", 1)
    assert rc != 0
    assert "read 'm', a set<int[32]>; bc solves over a list of integers only" in out, out


_RAND_LIST = """\
import std_pkg::*;
component pss_top {
  action X {
    rand list<bit[8]> l;
    rand bit[8] n;
    exec pre_solve { l.push_back(0); l.push_back(0); l.push_back(0); }
    constraint foreach (e : l[i]) { e < 10; e > 3; }
    constraint n == l[1] + 100;
    exec post_solve { foreach (e : l) { print("X e=%d", e); } print("X n=%d", n); }
  }
  action O {
    rand list<int> l;
    exec pre_solve { repeat (4) { l.push_back(-1); } }
    constraint foreach (l[i]) { l[i] == i * 3 - 2; }
    exec post_solve { foreach (e : l) { print("O e=%d", e); } }
  }
  action E {
    rand list<bit[8]> l;
    constraint foreach (l[i]) { l[i] > 300; }
    exec post_solve { print("E size=%d", l.size()); }
  }
  action U {
    rand list<bit[8]> l;
    exec pre_solve { l.push_back(0); }
    constraint foreach (l[i]) { l[i] > 300; }
  }
  action T {
    X a; X b;
    activity { a; b; }
  }
  action W {
    X a;
    activity { a with { a.l[0] == 5; a.n > 104; }; }
  }
}
"""


@pytest.mark.parametrize("root", ["X", "T", "W"])
def test_rand_list_foreach_bounds_each_element(tmp_path, monkeypatch, capsys, root):
    """A ``rand list`` keeps the length pre_solve gave it; its elements are
    solved under ``foreach`` constraints, and ``l[1]`` reads one (F6.10e),
    as the action itself or as a node of an activity."""
    import re
    seen = set()
    for seed in range(1, 7):
        rc, out = _run_root(tmp_path, monkeypatch, capsys, _RAND_LIST,
                            "pss_top::" + root, seed)
        assert rc == 0, out
        es = [int(v) for v in re.findall(r"X e=(\d+)", out)]
        ns = [int(v) for v in re.findall(r"X n=(\d+)", out)]
        assert len(es) == 3 * len(ns) and ns, out
        assert all(3 < e < 10 for e in es), out
        assert ns == [es[3 * k + 1] + 100 for k in range(len(ns))], out
        if root == "W":
            assert es[0] == 5 and ns[0] > 104, out
        seen.update(es)
    assert len(seen) > 2, seen


def test_rand_list_index_orders_signed_elements(tmp_path, monkeypatch, capsys):
    rc, out = _run_root(tmp_path, monkeypatch, capsys, _RAND_LIST, "pss_top::O", 1)
    assert rc == 0, out
    assert "O e=-2\nO e=1\nO e=4\nO e=7" in out, out


def test_rand_list_empty_solves_nothing(tmp_path, monkeypatch, capsys):
    rc, out = _run_root(tmp_path, monkeypatch, capsys, _RAND_LIST, "pss_top::E", 1)
    assert rc == 0, out
    assert "E size=0" in out, out


def test_rand_list_unsat_element_fails(tmp_path, monkeypatch, capsys):
    rc, out = _run_root(tmp_path, monkeypatch, capsys, _RAND_LIST, "pss_top::U", 1)
    assert rc != 0, out
    assert "solving 'U': no values satisfy its constraints" in out, out


_RAND_LIST_PROC = """\
import std_pkg::*;
component pss_top {
  action P {
    list<int> f;
    exec body {
      list<bit[8]> l = {0, 0, 0, 0};
      int lim = 20;
      bit[8] x;
      randomize l, x with {
        foreach (l[i]) { l[i] < lim; if (i > 0) l[i] > l[i-1]; }
        foreach (e : l) e > 3;
        l[0] == 7; x == l[1] + 1;
      };
      foreach (e : l) { print("P e=%d", e); }
      print("P x=%d", x);
      f.push_back(0); f.push_back(0);
      randomize f with { foreach (f[i]) f[i] == i * 100 - 50; };
      foreach (e : f) { print("P f=%d", e); }
      randomize l;
      print("P n=%d", l.size());
    }
  }
}
"""


def test_rand_list_procedural_randomize(tmp_path, monkeypatch, capsys):
    """``randomize l with { foreach ... }`` in exec code solves the list's
    elements in place, keeping its length; a scalar target may read them,
    and a local the constraints read is pinned (F6.10e3)."""
    import re
    seen = set()
    for seed in range(1, 5):
        rc, out = _run_root(tmp_path, monkeypatch, capsys, _RAND_LIST_PROC,
                            "pss_top::P", seed)
        assert rc == 0, out
        es = [int(v) for v in re.findall(r"P e=(\d+)", out)]
        assert len(es) == 4 and es[0] == 7, out
        assert all(3 < e < 20 for e in es) and es == sorted(set(es)), out
        assert re.search(r"P x=(\d+)", out).group(1) == str(es[1] + 1), out
        assert "P f=-50\nP f=50\nP n=4" in out, out
        seen.update(es[1:])
    assert len(seen) > 3, seen


def test_rand_list_of_strings_is_refused(tmp_path, monkeypatch, capsys):
    src = """\
import std_pkg::*;
component pss_top {
  action B {
    exec body {
      list<string> s = {"a"};
      randomize s;
    }
  }
}
"""
    rc, out = _run_root(tmp_path, monkeypatch, capsys, src, "pss_top::B", 1)
    assert rc != 0, out
    assert "randomizes a list of integers only" in out, out


def test_c_engine_refuses_rand_list(tmp_path):
    """The C engine has no heap (M14): an action with a ``rand list`` is
    refused up front, not solved without its elements."""
    from pssc import driver
    from pssc.testing import native, runner
    from . import act_sweep
    (tmp_path / "x.pss").write_text(_RAND_LIST)
    model = runner._build_image(driver.translate([str(tmp_path / "x.pss")]),
                                "pss_top").model
    with pytest.raises(native.NativeUnsupported, match="random list"):
        act_sweep.run_c(model, 1, 1)
    # Its image marks the solve ZBC_SOLVE_ARRAYS, which an engine without
    # heap lists must refuse (F6.10f4a).
    from zuspec.be.bc.model import ZbcModel
    assert any(p.rand_arrays for p in ZbcModel.from_bytes(model.to_bytes()).problems)


def _image_runs(tmp_path, text, root, seed):
    """Run *root* in memory and from its .zbc image (pyvm both ways):
    ``(in-memory RunResult, lines, image RunResult, lines)``."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "compliance"))
    from adapters import pssc_bc
    from zuspec.be.bc import run
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import ZbcModel
    (tmp_path / "x.pss").write_text(text)
    outcome, detail, model = pssc_bc.lower([str(tmp_path / "x.pss")], root, [])
    assert outcome == "ok", detail
    got = []
    for m in (model, ZbcModel.from_bytes(model.to_bytes())):
        lines = []
        res = run.run(m, None, None, seed, run.RunOpts(
            solve_backend=NativeBlobBackend(), out=lines.append))
        got += [res, lines]
    return got


@pytest.mark.parametrize("text,root", [
    ("_RAND_LIST_PROC", "P"), ("_RAND_LIST", "X"), ("_RAND_LIST", "T"),
    ("_RAND_LIST", "O"), ("_CONSTRAINT", "A"), ("_CONSTRAINT", "C")])
def test_image_carries_lists_a_solve_reads(tmp_path, text, root):
    """A .zbc image carries a SOLVE that reads or solves lists
    (ZBC_SOLVE_ARRAYS, F6.10f4a): run from the image, rand lists,
    ``randomize l with {...}`` and ``x in l`` give what they give in memory."""
    for seed in (1, 2, 3):
        res, lines, ires, ilines = _image_runs(tmp_path, globals()[text],
                                               "pss_top::" + root, seed)
        assert res.ok and ires.ok, (res.error, ires.error)
        assert lines and ilines == lines


def test_image_refuses_activity_list_cone(tmp_path):
    """An activity constraint over a list needs the whole problem, which an
    image does not keep yet (F6.10f4b): a clear refusal, not a wrong solve."""
    res, lines, ires, _ = _image_runs(tmp_path, _RAND_LIST, "pss_top::W", 1)
    assert res.ok, res.error
    assert not ires.ok and "cannot carry that yet" in str(ires.error), ires.error


_STRUCT_LISTS = """\
import std_pkg::*;
struct S { int a; bit[8] b; }
component pss_top {
  action A {
    exec post_solve {
      list<S> l;
      S s;
      S t;
      s.a = 3; s.b = 4;
      l.push_back(s);
      s.a = 5;
      l.push_back(s);
      l[0].a = 10;
      message(LOW, "ls %d %d %d %d %d", l.size(), l[0].a, l[0].b, l[1].a, s.a);
      t = l[1];
      foreach (l[i]) { l[i].b = l[i].b + i; }
      list<S> m = l;
      m[0].a = 1;
      int sum = 0;
      foreach (e : l) { sum += e.a + e.b; }
      message(LOW, "lt %d %d %d %d", t.a, sum, m[0].a, l[0].a);
      if (l != m && l[1] == m[1] && !(s in l) && l[1] in m) { message(LOW, "leq ok"); }
      map<int, S> mp;
      mp[7] = s;
      mp[7].b = 9;
      set<S> st;
      st.insert(s);
      st.insert(t);
      message(LOW, "lm %d %d %d", mp[7].a, mp[7].b, st.size());
    }
  }
}
"""


def test_collections_of_structs(tmp_path, monkeypatch, capsys):
    """A list, map value and set of structs hold them by value (7.9; COL.5,
    Ex 13): a struct element is a nested heap list of its scalar leaves."""
    rc, out = _run(tmp_path, monkeypatch, capsys, _STRUCT_LISTS)
    assert rc == 0, out
    for want in ("ls 2 10 4 5 5", "lt 5 24 1 10", "leq ok", "lm 5 9 1"):
        assert want in out, (want, out)
