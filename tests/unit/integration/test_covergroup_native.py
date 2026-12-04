"""Tests for native covergroup parsing -> IR (no text scanner / annotations).

``covergroup { coverpoint ...; cross ...; } name;`` is parsed by pssparser into
a ``Covergroup`` AST node (with ``CovergroupCoverpoint`` / ``CovergroupCross``
children) and lowered by ast2ir into ``CovergroupDef``. There is no longer a
``_remove_covergroup_blocks`` text strip or a PssAnnotation side-channel.
"""
import pytest
from pssc import Parser, AstToIrTranslator, load_pss

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _action_ir(pss: str, qual: str, short: str):
    parser = Parser()
    parser.parses([("t.pss", pss)])
    root = parser.link()
    ctx = AstToIrTranslator().translate(root)
    return parser, ctx, (ctx.type_map.get(qual) or ctx.type_map.get(short))


CG_PSS = """
component pss_top {
    action draw_shape {
        rand bit[2] color;
        rand bit[2] shape;
        covergroup {
            coverpoint color;
            coverpoint shape;
            cross_color : cross color, shape;
        } cXs_cg;
    }
}
"""


def test_covergroup_not_an_annotation():
    """covergroup is parsed natively; there is no annotation side-channel."""
    parser = Parser()
    parser.parses([("t.pss", CG_PSS)])
    assert not hasattr(parser, "annotations")


def test_covergroup_lowers_to_ir():
    """The covergroup reaches the action IR with correct name/coverpoints/cross."""
    _p, _ctx, action_ir = _action_ir(CG_PSS, "pss_top::draw_shape", "draw_shape")
    assert action_ir is not None
    assert len(action_ir.covergroups) == 1
    cg = action_ir.covergroups[0]
    assert cg.instance_name == "cXs_cg"
    cp_names = sorted(cp.name for cp in cg.coverpoints)
    assert cp_names == ["color", "shape"]
    assert len(cg.crosses) == 1
    cx = cg.crosses[0]
    assert cx.name == "cross_color"
    assert set(cx.coverpoints) == {"color", "shape"}


def test_covergroup_labeled_coverpoint():
    """A labeled coverpoint uses its label as the coverpoint name."""
    pss = """
    component pss_top {
        action a {
            rand bit[2] x;
            covergroup { cp_x : coverpoint x; } cg;
        }
    }
    """
    _p, _ctx, action_ir = _action_ir(pss, "pss_top::a", "a")
    assert action_ir is not None and len(action_ir.covergroups) == 1
    cg = action_ir.covergroups[0]
    assert [cp.name for cp in cg.coverpoints] == ["cp_x"]
    # The target is an IR expression (the action's field), not a callable.
    target = cg.coverpoints[0].target
    assert not callable(target)
    assert getattr(target, "attr", None) == "x"
    assert cg.parent and cg.parent.endswith("a") and cg.inline


def test_covergroup_sv_samples_the_field():
    """The SV target samples the labeled coverpoint's field, not its label."""
    from pssc.targets.sv.lower_coverage import lower_action_covergroups

    class _Ctx:
        @staticmethod
        def mangle_name(n):
            return n.replace("::", "__")

        @staticmethod
        def safe_field_name(n):
            return n

    pss = """
    component pss_top {
        action a {
            rand bit[2] x;
            covergroup { cp_x : coverpoint x; } cg;
        }
    }
    """
    _p, _ctx, action_ir = _action_ir(pss, "pss_top::a", "a")
    lines = lower_action_covergroups(_Ctx(), "pss_top::a", action_ir)
    assert "    cp_x: coverpoint x;" in lines


def test_covergroup_parse_succeeds_with_cross():
    """End-to-end load_pss with a covergroup+cross parses + builds a class."""
    ns = load_pss(CG_PSS)
    assert any("draw_shape" in k for k in ns.keys())


BINS_PSS = """
component pss_top {
  action A {
    rand bit[4] x; rand bit[2] a; rand bit b; rand bool en;
    covergroup {
      cp_x: coverpoint x iff (en) {
        bins two = [2];
        bins mid = [4..7];
        bins lo = [..3];
        bins v[] = [8..10];
        bins h[2] = [11..14] with (cp_x % 2 == 0);
        bins odd[] = cp_x with (cp_x % 2 == 1);
        illegal_bins bad = [15];
        ignore_bins other = default;
      }
      cp_a: coverpoint a;
      cp_b: coverpoint b { bins z = [0]; }
      ab: cross cp_a, cp_b iff (en) { ignore_bins ig = ab with (cp_a == 0); }
    } cs;
  }
}
"""


def _const(e):
    return getattr(e, "value", None)


def test_covergroup_bins_reach_ir():
    """F4.3: value, range, open-range, array, with, illegal, ignore and default
    bins reach the IR as plain data (LRM 19.3)."""
    from zuspec.ir.core.coverage import BinKind
    _p, ctx, action_ir = _action_ir(BINS_PSS, "pss_top::A", "A")
    assert not getattr(ctx, "errors", [])
    cg = action_ir.covergroups[0]
    assert cg.loc is not None and cg.loc.line == 5
    cp_x, cp_a, cp_b = cg.coverpoints
    assert cp_x.iff.attr == "en" and cp_a.iff is None
    bins = {b.name: b for b in cp_x.bins}
    assert list(bins) == ["two", "mid", "lo", "v", "h", "odd", "bad", "other"]
    assert [_const(v) for v in bins["two"].values] == [2]
    (mid,) = bins["mid"].values
    assert (_const(mid.lower), _const(mid.upper)) == (4, 7)
    (lo,) = bins["lo"].values
    assert lo.lower is None and _const(lo.upper) == 3
    assert bins["v"].array and bins["v"].array_size is None
    assert bins["h"].array and _const(bins["h"].array_size) == 2
    assert bins["h"].with_expr is not None
    # `bins odd[] = cp_x with (...)`: every coverpoint value, filtered;
    # the coverpoint's name stands for the candidate value.
    assert bins["odd"].values == [] and bins["odd"].with_expr.lhs.lhs.attr == "cp_x"
    assert bins["bad"].kind is BinKind.ILLEGAL
    assert bins["other"].kind is BinKind.IGNORE and bins["other"].is_default
    assert cp_x.auto_bins is False and cp_a.auto_bins is True
    assert [b.name for b in cp_b.bins] == ["z"]
    assert all(b.loc is not None for b in cp_x.bins)


def test_covergroup_cross_bins_reach_ir():
    """F4.3: a cross keeps its coverpoint names, iff and select bins."""
    from zuspec.ir.core.coverage import BinKind
    _p, _ctx, action_ir = _action_ir(BINS_PSS, "pss_top::A", "A")
    (cx,) = action_ir.covergroups[0].crosses
    assert cx.coverpoints == ["cp_a", "cp_b"] and cx.iff.attr == "en"
    (ig,) = cx.bins
    assert ig.name == "ig" and ig.kind is BinKind.IGNORE
    assert ig.select.lhs.attr == "cp_a"


@pytest.mark.parametrize("case", ["action_cg_post_solve", "bins_forms", "cross"])
def test_covergroup_corpus_cases_reach_ir(case):
    """The pss-corpus cov/* cases translate without errors, bins intact."""
    import pathlib
    import re
    corpus = (pathlib.Path(__file__).resolve().parents[3] / "packages" /
              "pss-corpus" / "compliance" / "cov" / case / "test.pss")
    if not corpus.exists():
        pytest.skip("pss-corpus not present")
    src = corpus.read_text().replace("import std_pkg::*;", "")
    src = re.sub(r"message\([^;]*\);", "", src)
    _p, ctx, action_ir = _action_ir(src, "pss_top::A", "A")
    assert not getattr(ctx, "errors", [])
    (cg,) = action_ir.covergroups
    assert cg.parent == "pss_top::A" and cg.instance_name == "cs"
    nbins = {cp.name: [b.name for b in cp.bins] for cp in cg.coverpoints}
    expected = {
        "action_cg_post_solve": {"cp_y": ["lo", "hi"]},
        "bins_forms": {"cp_x": ["two", "mid", "v", "other"]},
        "cross": {"cp_a": ["lo", "hi"], "cp_b": ["z", "o"]},
    }[case]
    assert nbins == expected
    if case == "cross":
        assert [(c.name, c.coverpoints) for c in cg.crosses] == [("ab", ["cp_a", "cp_b"])]


def test_covergroup_sampled_after_the_body_on_bc():
    """F4.4: the action samples its covergroup once, when it completes (after
    post_solve and its body); the
    image's COVG section describes the bins and round-trips."""
    import pathlib
    import sys
    root = pathlib.Path(__file__).resolve().parents[3]
    corpus = (root / "packages" / "pss-corpus" / "compliance" / "cov" /
              "action_cg_post_solve" / "test.pss")
    if not corpus.exists():
        pytest.skip("pss-corpus not present")
    for d in (root / "tests" / "compliance", root / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import Op, ZbcModel
    from zuspec.be.bc.run import RunOpts, run

    diags = []
    _outcome, _detail, model = pssc_bc.lower([str(corpus)], "pss_top::B", diags)
    assert model is not None, diags
    samples = [(c.name, i) for c in model.coros
               for i, ins in enumerate(c.code) if ins.op == Op.COV_SAMPLE]
    assert len(samples) == 1
    coro = next(c for c in model.coros if c.name == samples[0][0])
    ops = [ins.op for ins in coro.code]
    solve = max(i for i, op in enumerate(ops) if op in (Op.SOLVE, Op.SOLVE_NODE))
    assert solve < samples[0][1] and coro.code[samples[0][1]].args[0] == 0

    (cg,) = model.covgs
    assert cg["name"] == "pss_top::A::cs"
    (cp,) = cg["coverpoints"]
    assert [(b["name"], b["values"]) for b in cp["bins"]] == [
        ("lo", [[0, 7]]), ("hi", [[8, 15]])]
    assert ZbcModel.from_bytes(model.to_bytes()).covgs == model.covgs

    r = run(model, None, None, 1,
            RunOpts(solve_backend=NativeBlobBackend(), out=lambda _l: None))
    assert r.ok, r.error
    # y = x + 1 is set in post_solve: a sample before it would see y == 0
    assert r.cov_samples == [(0, [3]), (0, [4]), (0, [13])]
    # F4.5: binned against the COVG doc
    assert r.covergroups["pss_top::A::cs"]["samples"] == 3
    assert r.covergroups["pss_top::A::cs"]["coverpoints"]["cp_y"]["bins"] == {
        "lo": 2, "hi": 1}


_STRUCT_ENUM_CG = """
enum if_e { IF0, IF1 };
enum mode_e { M_NORM, M_HW, M_LL };
struct cfg_s { rand if_e src_if; rand if_e dst_if; rand mode_e mode; rand bit[12] sz; }
component pss_top {
  action A {
    rand cfg_s cfg;
    constraint { cfg.src_if == IF1; cfg.mode == M_LL; cfg.sz == 300; }
    covergroup {
      cp_src: coverpoint cfg.src_if;
      cp_dst: coverpoint cfg.dst_if;
      cp_mode: coverpoint cfg.mode;
      cp_sz: coverpoint cfg.sz { bins small = [0..255]; bins big = [256..4095]; }
      x_if: cross cp_src, cp_dst;
    } cs;
  }
}
"""


def test_struct_field_and_enum_coverpoints(tmp_path):
    """F4.7: coverpoints on struct fields (``cfg.mode``); an enum coverpoint
    gets one automatic bin per enumerator, also in a cross."""
    import pathlib
    import sys
    root = pathlib.Path(__file__).resolve().parents[3]
    for d in (root / "tests" / "compliance", root / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.run import RunOpts, run

    src = tmp_path / "se.pss"
    src.write_text(_STRUCT_ENUM_CG)
    diags = []
    _outcome, _detail, model = pssc_bc.lower([str(src)], "pss_top::A", diags)
    assert model is not None, diags
    model = ZbcModel.from_bytes(model.to_bytes())
    (cg,) = model.covgs
    assert cg["coverpoints"][2]["items"] == [["M_NORM", 0], ["M_HW", 1], ["M_LL", 2]]

    r = run(model, None, None, 1,
            RunOpts(solve_backend=NativeBlobBackend(), out=lambda _l: None))
    assert r.ok, r.error
    rep = r.covergroups["pss_top::A::cs"]
    cps = rep["coverpoints"]
    assert cps["cp_src"]["bins"] == {"auto[IF0]": 0, "auto[IF1]": 1}
    assert cps["cp_mode"]["bins"] == {"auto[M_NORM]": 0, "auto[M_HW]": 0, "auto[M_LL]": 1}
    assert cps["cp_sz"]["bins"] == {"small": 0, "big": 1}
    x = rep["crosses"]["x_if"]["bins"]
    assert list(x) == ["<auto[IF0],auto[IF0]>", "<auto[IF0],auto[IF1]>",
                       "<auto[IF1],auto[IF0]>", "<auto[IF1],auto[IF1]>"]
    assert sum(x.values()) == 1 and x["<auto[IF0],auto[IF0]>"] == 0


_WIDE_CG = """
component pss_top {
  action A {
    rand bit[4] a; rand bit[4] b; rand bit[4] c; rand bit[4] d;
    constraint { a == 1; b == 2; c == 3; d == 4; }
    covergroup {
      cp_a: coverpoint a { bins v[] = [0..7]; }
      cp_b: coverpoint b iff (a == 1) { bins v[] = [0..7]; }
      cp_c: coverpoint c { bins v[] = [0..7]; }
      cp_d: coverpoint d { bins v[] = [0..7]; }
    } cs;
  }
}
"""


def test_wide_covergroup_samples_and_raises_cov_event(tmp_path):
    """F4.6a: a covergroup with more sampled values than an instruction has
    inline arguments stages them with ARG; each sample is a ``cov`` trace
    record carrying the same values."""
    import pathlib
    import sys
    root = pathlib.Path(__file__).resolve().parents[3]
    for d in (root / "tests" / "compliance", root / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import Op, ZbcModel
    from zuspec.be.bc.run import RunOpts, run
    from zuspec.be.bc.trace import events as ev
    from zuspec.be.bc.trace.sink import CallbackSink

    src = tmp_path / "wide.pss"
    src.write_text(_WIDE_CG)
    diags = []
    _outcome, _detail, model = pssc_bc.lower([str(src)], "pss_top::A", diags)
    assert model is not None, diags
    (ins,) = [i for c in model.coros for i in c.code if i.op == Op.COV_SAMPLE]
    assert ins.args == (0, 5)              # a, b, iff(b), c, d
    model = ZbcModel.from_bytes(model.to_bytes())

    seen = []
    r = run(model, None, None, 1,
            RunOpts(solve_backend=NativeBlobBackend(), out=lambda _l: None,
                    events=CallbackSink(seen.append), watch=ev.EV_COV))
    assert r.ok, r.error
    assert r.cov_samples == [(0, [1, 2, 1, 3, 4])]
    assert [(e.kind, e.detail) for e in seen if e.kind == ev.COV] == [
        ("cov", {"covg": 0, "values": [1, 2, 1, 3, 4]})]
    cps = r.covergroups["pss_top::A::cs"]["coverpoints"]
    assert {n: [b for b, k in cp["bins"].items() if k] for n, cp in cps.items()} == {
        "cp_a": ["v[1]"], "cp_b": ["v[2]"], "cp_c": ["v[3]"], "cp_d": ["v[4]"]}


_CG_TYPE = """
covergroup cg_t(bit[4] v, bit f) {
  cp_v: coverpoint v { bins lo = [0..7]; bins hi = [8..15]; }
  cp_f: coverpoint f;
}
component pss_top {
  action A {
    rand bit[4] x;
    rand bit[4] y;
    rand bit f;
    cg_t cx(x, f);
    cg_t cy(.f(f), .v(y));
  }
}
"""


def test_covergroup_type_expands_per_instance():
    """Each instance of a covergroup type (LRM 19.2) is the type's
    coverpoints with every parameter bound to the instance's field."""
    _p, ctx, a = _action_ir(_CG_TYPE, "pss_top::A", "A")
    assert not ctx.errors
    got = [(cg.name, cg.type_name, cg.parent,
            [(cp.name, cp.target.attr) for cp in cg.coverpoints])
           for cg in a.covergroups]
    assert got == [
        ("cx", "cg_t", "pss_top::A", [("cp_v", "x"), ("cp_f", "f")]),
        ("cy", "cg_t", "pss_top::A", [("cp_v", "y"), ("cp_f", "f")])]


@pytest.mark.parametrize("inst, msg", [
    ("cg_t cz(x);", "takes 2 argument(s) (v, f)"),
    ("cg_t cz(x, f, y);", "takes 2 argument(s) (v, f)"),
])
def test_covergroup_instance_bad_args(inst, msg):
    pss = _CG_TYPE.replace("cg_t cy(.f(f), .v(y));", inst)
    _p, ctx, _a = _action_ir(pss, "pss_top::A", "A")
    assert any(msg in str(e) for e in ctx.errors), ctx.errors
