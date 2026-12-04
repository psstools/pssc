"""A flow object's covergroups are sampled when the action that outputs it
completes (LRM 18.6 Table 23, plan 5b): buffer, stream and state objects, an
inferred producer, each element of an output array, and the covergroups of
a ``rand`` struct inside the object. A resource object's are sampled when
each action that locks or shares it starts (5b2)."""
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]


def _run(tmp_path, pss: str, action: str = "pss_top::T"):
    """Run ``action`` once on bc: its covergroup reports, by name."""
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
    return r.covergroups


def _hit(rep, cp="cp_v"):
    return {k for k, v in rep["coverpoints"][cp]["bins"].items() if v}


_KINDS = """
component pss_top {
  stream st_s { rand bit[4] v; covergroup { cp_v: coverpoint v; } cs; }
  state sx_s { rand bit[4] v; covergroup { cp_v: coverpoint v; } cs; }
  buffer b_s { rand bit[4] v; covergroup { cp_v: coverpoint v; } cs; }
  pool st_s sp; pool sx_s xp; pool b_s bp;
  bind sp *; bind xp *; bind bp *;
  action P { output st_s o; constraint { o.v == 2; } }
  action C { input st_s i; }
  action S { output sx_s o; constraint { o.v == 3; } }
  action BW { output b_s o; constraint { o.v == 4; } }
  action BR { input b_s i; }
  action T {
    activity { parallel { do P; do C; } do S; do BR; }
  }
}
"""


def test_buffer_stream_and_state_objects_are_sampled_by_their_producer(tmp_path):
    """The buffer's producer BW is inferred; it samples too."""
    cgs = _run(tmp_path, _KINDS)
    assert set(cgs) == {"pss_top::P::o.cs", "pss_top::S::o.cs",
                        "pss_top::BW::o.cs"}, set(cgs)
    assert _hit(cgs["pss_top::P::o.cs"]) == {"auto[2]"}
    assert _hit(cgs["pss_top::S::o.cs"]) == {"auto[3]"}
    assert _hit(cgs["pss_top::BW::o.cs"]) == {"auto[4]"}


_ARRAY = """
component pss_top {
  struct s_s { rand bit[4] w; covergroup { cp_w: coverpoint w; } cw; }
  buffer b_s {
    rand bit[4] v;
    rand s_s s;
    covergroup { cp_v: coverpoint v; } cs;
  }
  pool b_s bp;
  bind bp *;
  action BW {
    output b_s o[2];
    constraint { o[0].v == 4; o[1].v == 5; o[0].s.w == 6; o[1].s.w == 7; }
  }
  action T { activity { do BW; } }
}
"""


def test_each_element_of_an_output_array_and_its_struct_are_sampled(tmp_path):
    cgs = _run(tmp_path, _ARRAY)
    assert _hit(cgs["pss_top::BW::o[0].cs"]) == {"auto[4]"}
    assert _hit(cgs["pss_top::BW::o[1].cs"]) == {"auto[5]"}
    assert _hit(cgs["pss_top::BW::o[0].s.cw"], "cp_w") == {"auto[6]"}
    assert _hit(cgs["pss_top::BW::o[1].s.cw"], "cp_w") == {"auto[7]"}


_RESOURCE = """
component pss_top {
  resource r_s {
    rand bit[4] v;
    covergroup { cp_v: coverpoint v; cp_id: coverpoint instance_id { bins id[] = [0..1]; } } cs;
  }
  pool[2] r_s rp;
  bind rp *;
  action L { lock r_s r; }
  action SH { share r_s r; }
  action T {
    activity {
      do L with { r.v == 5; r.instance_id == 0; }
      do L with { r.v == 6; r.instance_id == 1; }
      do SH with { r.instance_id == 0; }
    }
  }
}
"""


def test_resource_object_is_sampled_by_each_claimer(tmp_path):
    """A locked or shared resource is sampled when each claimer starts
    (LRM Table 23: before the first action that references it; bc keeps
    no per-instance flag, so it samples once per claim)."""
    cgs = _run(tmp_path, _RESOURCE)
    assert set(cgs) == {"pss_top::L::r.cs", "pss_top::SH::r.cs"}, set(cgs)
    assert _hit(cgs["pss_top::SH::r.cs"]) == {"auto[5]"}  # instance 0's v
    assert _hit(cgs["pss_top::L::r.cs"]) == {"auto[5]", "auto[6]"}
    assert len(_hit(cgs["pss_top::L::r.cs"], "cp_id")) == 2


_NONRAND = """
component pss_top {
  struct s_s { bit[4] w = 3; covergroup { cp_w: coverpoint w; } cw; }
  buffer b_s { rand bit[4] v; s_s s; }
  resource r_s { s_s s; }
  pool b_s bp;
  pool r_s rp;
  bind bp *;
  bind rp *;
  action A {
    s_s s;
    s_s k;
    exec body { s.w = 9; }
  }
  action BW { output b_s o; }
  action L { lock r_s r; }
  action T { activity { do A; do BW; do L; } }
}
"""


def test_non_rand_struct_is_sampled_with_its_context(tmp_path):
    """A struct's covergroups are sampled with the context that holds it
    (LRM Table 23 "Data structures", plan 5c), ``rand`` or not: an action's
    when it completes, so the body's value is seen; a flow object's with
    the object, a resource's with its claimer."""
    cgs = _run(tmp_path, _NONRAND)
    assert _hit(cgs["pss_top::A::s.cw"], "cp_w") == {"auto[9]"}
    assert _hit(cgs["pss_top::A::k.cw"], "cp_w") == {"auto[3]"}
    assert _hit(cgs["pss_top::BW::o.s.cw"], "cp_w") == {"auto[3]"}
    assert _hit(cgs["pss_top::L::r.s.cw"], "cp_w") == {"auto[3]"}


# LRM 18.7.1, Example 184 (5b3): a per_instance flow object covergroup is
# collected per pool: the inferred producers' samples go to pss_top.b1_p's.
# bc infers one P_a, whose buffer all 10 C_a read (a buffer may have many
# consumers); the LRM text counts 10.
_EX184 = """
enum mode_e { M0, M1, M2 }
buffer b1 {
  rand mode_e mode;
  covergroup { option.per_instance = true; coverpoint mode; } cs;
}
component pss_top {
  pool b1 b1_p;
  bind b1_p *;
  action P_a { output b1 b1_out; }
  action C_a { input b1 b1_in; }
  action entry { activity { repeat (10) { do C_a; } } }
}
"""


def test_flow_object_is_collected_per_pool_ex184(tmp_path):
    cgs = _run(tmp_path, _EX184, "pss_top::entry")
    assert "pss_top.b1_p.cs" in cgs, set(cgs)
    assert cgs["pss_top.b1_p.cs"]["samples"] >= 1
    assert cgs["pss_top.b1_p.cs"].get("type") == "b1::cs", cgs["pss_top.b1_p.cs"].get("type")
    assert (cgs.get("pss_top::P_a::b1_out.cs") or {}).get("samples", 0) == 0


_TWO_POOLS = """
component pss_top {
  buffer b_s {
    rand bit[4] v;
    covergroup { option.per_instance = true; cp_v: coverpoint v; } cs;
  }
  resource r_s {
    rand bit[4] v;
    covergroup { option.per_instance = true; cp_v: coverpoint v; } cs;
  }
  pool b_s bp;
  pool b_s bq;
  pool[1] r_s rp;
  bind bp { P1.o, C1.i };
  bind bq { P2.o, C2.i };
  bind rp *;
  action P1 { output b_s o; constraint { o.v == 1; } }
  action P2 { output b_s o; constraint { o.v == 2; } }
  action C1 { input b_s i; }
  action C2 { input b_s i; }
  action L { lock r_s r; constraint { r.v == 5; } }
  action T { activity { do P1; do C1; do P2; do C2; do P1; do C1; do L; } }
}
"""


def test_each_pool_has_its_own_collection(tmp_path):
    cgs = _run(tmp_path, _TWO_POOLS)
    assert _hit(cgs["pss_top.bp.cs"]) == {"auto[1]"}, set(cgs)
    assert cgs["pss_top.bp.cs"]["samples"] == 2
    assert _hit(cgs["pss_top.bq.cs"]) == {"auto[2]"}
    assert cgs["pss_top.bq.cs"]["samples"] == 1
    assert _hit(cgs["pss_top.rp.cs"]) == {"auto[5]"}


_SUB_POOLS = """
buffer b_s {
  rand bit[4] v;
  covergroup { option.per_instance = true; cp_v: coverpoint v; } cs;
}
component sub_c {
  pool b_s bp;
  bind bp *;
  action BW { output b_s o; }
}
component pss_top {
  sub_c s1, s2;
  action T {
    activity {
      do sub_c::BW with { comp == this.comp.s1; }
      do sub_c::BW with { comp == this.comp.s2; }
      do sub_c::BW with { comp == this.comp.s2; }
    }
  }
}
"""


def test_pool_is_chosen_by_the_producers_component_instance(tmp_path):
    cgs = _run(tmp_path, _SUB_POOLS)
    assert cgs["pss_top.s1.bp.cs"]["samples"] == 1, set(cgs)
    assert cgs["pss_top.s2.bp.cs"]["samples"] == 2
