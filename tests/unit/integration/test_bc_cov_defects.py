"""Coverage results that were wrong with no diagnostic (plan 1r): each case is
an LRM example run on bc, binned against the image's COVG doc."""
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]


def _cov(tmp_path, pss: str, action: str = "pss_top::A", whole: bool = False):
    """Run ``action`` once on bc; the report of its only covergroup
    (``whole``: every covergroup's, by name)."""
    for d in (_ROOT / "tests" / "compliance", _ROOT / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.run import RunOpts, run

    src = tmp_path / "t.pss"
    src.write_text(pss)
    diags = []
    _outcome, _detail, model = pssc_bc.lower([str(src)], action, diags)
    assert model is not None, diags
    model = ZbcModel.from_bytes(model.to_bytes())
    r = run(model, None, None, 1,
            RunOpts(solve_backend=NativeBlobBackend(), out=lambda _l: None))
    assert r.ok, r.error
    if whole:
        return r.covergroups
    (rep,) = r.covergroups.values()
    return rep


def test_sized_array_bins_keep_duplicate_values(tmp_path):
    """COV-BIN.6, LRM 15.3.3.1 b: ``fixed[4] = [1..10, 1, 4, 7]`` is
    <1,2,3> <4,5,6> <7,8,9> <10,1,4,7>; 7 is in two bins."""
    rep = _cov(tmp_path, """
component pss_top {
  action A {
    rand bit[4] x;
    constraint { x == 7; }
    covergroup {
      cp_x: coverpoint x { bins fixed[4] = [1..10, 1, 4, 7]; }
    } cs;
  }
}
""")
    assert rep["coverpoints"]["cp_x"]["bins"] == {
        "fixed[0]": 0, "fixed[1]": 0, "fixed[2]": 1, "fixed[3]": 1}


def test_coverpoint_data_type_converts_the_sample(tmp_path):
    """COV-CP.6, LRM 15.3.1 b-c: ``bit[2] cp : coverpoint x`` samples x as a
    ``bit[2]``: 4 automatic bins, and x = 13 counts as 1."""
    rep = _cov(tmp_path, """
component pss_top {
  action A {
    rand bit[4] x;
    constraint { x == 13; }
    covergroup {
      bit[2] cp_x : coverpoint x;
    } cs;
  }
}
""")
    assert rep["coverpoints"]["cp_x"]["bins"] == {
        "auto[0]": 0, "auto[1]": 1, "auto[2]": 0, "auto[3]": 0}


def test_cross_with_bins_select_coverpoint_bins(tmp_path):
    """COV-X.5, LRM 15.4.3 Example 210: ``med_a_b = X with (cp_a==128 &&
    cp_b<=10)`` is the products <med, even[0..5]>, so a = 130, b = 2 hits it;
    automatic products a user bin selects are not kept."""
    rep = _cov(tmp_path, """
component pss_top {
  action A {
    rand bit[8] a, b;
    constraint { a == 130; b == 2; }
    covergroup {
      cp_a : coverpoint a {
        bins low[] = [0..127];
        bins med = [128..143];
        bins high = [144..255];
      }
      cp_b : coverpoint b {
        bins even[] = cp_b with (cp_b % 2 == 0);
      }
      X : cross cp_a, cp_b {
        bins small_a_b = X with (cp_a <= 10 && cp_b <= 10);
        bins med_a_b = X with (cp_a == 128 && cp_b <= 10);
      }
    } cs;
  }
}
""")
    bins = rep["crosses"]["X"]["bins"]
    assert bins["med_a_b"] == 1 and bins["small_a_b"] == 0
    assert "<med,even[2]>" not in bins and "<low[0],even[0]>" not in bins
    assert bins["<med,even[12]>"] == 0 and bins["<high,even[0]>"] == 0


def test_cross_on_variables_adds_implicit_coverpoints(tmp_path):
    """COV-X.3, LRM 15.4 Example 198: ``aXb : cross a, b`` on two variables
    crosses implicit coverpoints ``a`` and ``b`` with automatic bins."""
    rep = _cov(tmp_path, """
component pss_top {
  action A {
    rand bit[2] a; rand bit[2] b;
    constraint { a == 1; b == 2; }
    covergroup {
      aXb : cross a, b;
    } cg;
  }
}
""")
    assert rep["coverpoints"]["a"]["bins"] == {
        "auto[0]": 0, "auto[1]": 1, "auto[2]": 0, "auto[3]": 0}
    assert rep["coverpoints"]["b"]["bins"]["auto[2]"] == 1
    bins = rep["crosses"]["aXb"]["bins"]
    assert len(bins) == 16
    assert {k for k, v in bins.items() if v} == {"<auto[1],auto[2]>"}


def _refused(tmp_path, pss: str, action: str = "pss_top::A"):
    """The error diagnostics of lowering ``action`` (which must fail)."""
    for d in (_ROOT / "tests" / "compliance", _ROOT / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    src = tmp_path / "t.pss"
    src.write_text(pss)
    diags = []
    _outcome, detail, model = pssc_bc.lower([str(src)], action, diags)
    assert model is None, "expected a refusal"
    return detail + "".join(str(d) for d in diags)


def test_per_instance_true_bins(tmp_path):
    """COV-COL.2 (plan 5d): ``option.per_instance = true`` is accepted; the
    root action's own covergroup collects into ``A.cs`` (its instance) and
    leaves the per-type one empty (test_bc_cov_per_instance.py has the rest)."""
    cgs = _cov(tmp_path, """
component pss_top {
  action A {
    rand bit[2] x;
    constraint { x == 1; }
    covergroup {
      option.per_instance = true;
      cp_x: coverpoint x;
    } cs;
  }
}
""", whole=True)
    assert cgs["A.cs"]["coverpoints"]["cp_x"]["bins"]["auto[1]"] == 1, cgs
    assert cgs["pss_top::A::cs"]["samples"] == 0, cgs


def test_per_instance_false_still_bins(tmp_path):
    rep = _cov(tmp_path, """
component pss_top {
  action A {
    rand bit[2] x;
    constraint { x == 1; }
    covergroup {
      option.per_instance = false;
      cp_x: coverpoint x;
    } cs;
  }
}
""")
    assert rep["coverpoints"]["cp_x"]["bins"]["auto[1]"] == 1
