"""Packed structs and ``sizeof_s`` on bc (LRM 24.10, F7.5).

``sizeof_s<T>::nbytes`` / ``::nbits`` are constants of the specialization
pssparser builds for ``T``; the IR gets them folded, so an exec body or a
constraint uses them as numbers. ``read_struct``/``write_struct`` move a
packed struct with the accesses pssc's op-model targets make
(one of 8/16/32/64 bits, else power-of-two pieces; wider than 64 bits,
member by member). A bool is one bit, an enum as wide as its base type. A
big-endian struct puts its first field at the MSB and its most significant
byte first in memory (Figure 57).
"""
from __future__ import annotations

import pytest

from pssc.testing.cmd import collect
from pssc.testing.runner import Status, run

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

SUITE = """\
import std_pkg::*;
import addr_reg_pkg::*;
import pssunit_pkg::*;
struct le_s : packed_s<> { bit[6] A; bit[2] B; bit[9] C; bit[7] D; bit[6] E; }
struct k_s : packed_s<> { bit[2] kind; int data; }
struct t3_s : packed_s<> { bit[24] v; }
struct sg_s : packed_s<> { int[5] x; bit[3] y; }
struct w_s : packed_s<> { bit[32] a; bit[16] b; bit[8] c; bit[8] d; bit[64] e; }
struct in_s : packed_s<> { bit[4] lo; bit[4] hi; }
struct n_s : packed_s<> { in_s x; bit[8] y; }
struct wn_s : packed_s<> { bit[32] a; in_s b; int[8] c; bit[16] d; bit[64] e; }
enum e2_e : bit[2] { E_A, E_B, E_C }
struct bl_s : packed_s<> { bool f; e2_e k; bit[5] r; }
struct be_s : packed_s<BIG_ENDIAN> { bit[6] A; bit[2] B; bit[9] C; bit[7] D; bit[6] E; }
struct b3_s : packed_s<BIG_ENDIAN> { bit[20] v; }
struct bin_s : packed_s<BIG_ENDIAN> { bit[4] lo; bit[4] hi; }
struct bn_s : packed_s<BIG_ENDIAN> { bin_s x; bit[8] y; }
struct bw_s : packed_s<BIG_ENDIAN> { bit[32] a; bit[16] b; int[8] c; bin_s d; bit[64] e; }
component sz_f : fixture_c {
  rt_c rt;
  @pssunit_pkg::test
  function void t_sizes() {
    // LRM 24.10.2 and Example 303
    rt.check_eq_int(sizeof_s<int>::nbytes, 4, "int");
    rt.check_eq_int(sizeof_s<int[3:0]>::nbytes, 1, "int[3:0]");
    rt.check_eq_int(sizeof_s<bit>::nbytes, 1, "bit");
    rt.check_eq_int(sizeof_s<bit[33]>::nbytes, 5, "bit[33]");
    rt.check_eq_int(sizeof_s<array<int,10>>::nbytes, 40, "array");
    rt.check_eq_int(sizeof_s<k_s>::nbytes, 5, "k_s");
    rt.check_eq_int(sizeof_s<le_s>::nbytes, 4, "le_s");
    rt.check_eq_int(sizeof_s<le_s>::nbits, 30, "le_s bits");
  }
}
component pss_top {
  transparent_addr_space_c<> mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x1000; r.addr = 64'h40000000;
    (void)mem.add_region(r);
  }
  action C {
    rand transparent_addr_claim_s<> c;
    constraint c.size == sizeof_s<k_s>::nbytes;
    exec body {
      if (c.size != 5) { error("claim size %d", c.size); }
    }
  }
  action t_claim_sized : test_a { activity { do C; } }
  action RW {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 16;
    exec body {
      addr_handle_t h = make_handle_from_claim(c);
      le_s s; le_s r;
      // LRM Example 303 / Figure 55
      s.A = 5; s.B = 2; s.C = 300; s.D = 99; s.E = 33;
      write_struct(h, s);
      if (read32(h) != 32'h21C72C85) { error("packed %x", read32(h)); }
      if (read8(h) != 8'h85) { error("byte 0 %x", read8(h)); }
      read_struct(h, r);
      if (r.A != 5 || r.B != 2 || r.C != 300 || r.D != 99 || r.E != 33) {
        error("read back %d %d %d %d %d", r.A, r.B, r.C, r.D, r.E);
      }
    }
  }
  action t_rw_example_303 : test_a { activity { do RW; } }
  action R3 {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 16;
    exec body {
      addr_handle_t h = make_handle_from_claim(c);
      t3_s s; t3_s r;
      write32(h, 32'hAABBCCDD);
      s.v = 24'h123456;
      write_struct(h, s);
      if (read32(h) != 32'hAA123456) { error("3 bytes %x", read32(h)); }
      write8(make_handle_from_handle(h, 2), 8'h77);
      read_struct(h, r);
      if (r.v != 24'h773456) { error("read 3 bytes %x", r.v); }
    }
  }
  action t_rw_three_bytes : test_a { activity { do R3; } }
  action SG {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 16;
    exec body {
      addr_handle_t h = make_handle_from_claim(c);
      sg_s s; sg_s r;
      s.x = -3; s.y = 5;
      write_struct(h, s);
      if (read8(h) != 8'hBD) { error("signed %x", read8(h)); }
      read_struct(h, r);
      if (r.x != -3 || r.y != 5) { error("signed read %d %d", r.x, r.y); }
    }
  }
  action t_rw_signed : test_a { activity { do SG; } }
  action W {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 32;
    exec body {
      addr_handle_t h = make_handle_from_claim(c);
      w_s s; w_s r;
      s.a = 32'h11223344; s.b = 16'h5566; s.c = 8'h77; s.d = 8'h88;
      s.e = 64'h99AABBCCDDEEFF00;
      write_struct(h, s);
      if (read32(h) != 32'h11223344) { error("a %x", read32(h)); }
      if (read16(make_handle_from_handle(h, 4)) != 16'h5566) { error("b"); }
      if (read8(make_handle_from_handle(h, 7)) != 8'h88) { error("d"); }
      if (read64(make_handle_from_handle(h, 8)) != 64'h99AABBCCDDEEFF00) { error("e"); }
      read_struct(h, r);
      if (r.a != s.a || r.b != s.b || r.c != s.c || r.d != s.d || r.e != s.e) {
        error("wide read back");
      }
    }
  }
  action t_rw_wide : test_a { activity { do W; } }
  action N {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 32;
    exec body {
      addr_handle_t h = make_handle_from_claim(c);
      n_s s; n_s r; wn_s ws; wn_s wr;
      s.x.lo = 3; s.x.hi = 12; s.y = 8'hA5;
      write_struct(h, s);
      if (read16(h) != 16'hA5C3) { error("nested %x", read16(h)); }
      read_struct(h, r);
      if (r.x.lo != 3 || r.x.hi != 12 || r.y != 8'hA5) { error("nested read"); }
      ws.a = 32'hDEADBEEF; ws.b.lo = 1; ws.b.hi = 2; ws.c = -2; ws.d = 16'h1234;
      ws.e = 64'h0102030405060708;
      write_struct(h, ws);
      if (read8(make_handle_from_handle(h, 4)) != 8'h21) { error("wide nested b"); }
      if (read8(make_handle_from_handle(h, 5)) != 8'hFE) { error("wide nested c"); }
      if (read16(make_handle_from_handle(h, 6)) != 16'h1234) { error("wide nested d"); }
      read_struct(h, wr);
      if (wr.a != ws.a || wr.b.lo != 1 || wr.b.hi != 2 || wr.c != -2 || wr.d != ws.d
          || wr.e != ws.e) {
        error("wide nested read");
      }
    }
  }
  action t_rw_nested : test_a { activity { do N; } }
  action BL {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 16;
    exec body {
      addr_handle_t h = make_handle_from_claim(c);
      bl_s s; bl_s r;
      s.f = true; s.k = E_C; s.r = 31;
      write_struct(h, s);
      if (read8(h) != 8'hFD) { error("bool/enum %x", read8(h)); }
      write8(h, 8'h03);
      read_struct(h, r);
      if (!r.f || r.k != E_B || r.r != 0) { error("bool/enum read"); }
    }
  }
  action t_rw_bool_enum : test_a { activity { do BL; } }
  action BE {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 32;
    exec body {
      addr_handle_t h = make_handle_from_claim(c);
      be_s s; be_s r; b3_s s3; b3_s r3; bn_s sn; bn_s rn; bw_s sw; bw_s rw;
      // LRM Example 304 / Figure 57: bytes 16 96 63 84
      s.A = 5; s.B = 2; s.C = 300; s.D = 99; s.E = 33;
      write_struct(h, s);
      if (read32(h) != 32'h84639616) { error("big-endian %x", read32(h)); }
      if (read8(h) != 8'h16) { error("byte 0 %x", read8(h)); }
      read_struct(h, r);
      if (r.A != 5 || r.B != 2 || r.C != 300 || r.D != 99 || r.E != 33) {
        error("be read back %d %d %d %d %d", r.A, r.B, r.C, r.D, r.E);
      }
      // 20 bits in 3 bytes, don't-care bits at the LSB end
      write32(h, 32'hAABBCCDD);
      s3.v = 20'h12345;
      write_struct(h, s3);
      if (read32(h) != 32'hAA503412) { error("be 3 bytes %x", read32(h)); }
      write8(make_handle_from_handle(h, 2), 8'h7F);
      read_struct(h, r3);
      if (r3.v != 20'h12347) { error("be read 3 bytes %x", r3.v); }
      sn.x.lo = 3; sn.x.hi = 12; sn.y = 8'hA5;
      write_struct(h, sn);
      if (read16(h) != 16'hA53C) { error("be nested %x", read16(h)); }
      read_struct(h, rn);
      if (rn.x.lo != 3 || rn.x.hi != 12 || rn.y != 8'hA5) { error("be nested read"); }
      sw.a = 32'h11223344; sw.b = 16'h5566; sw.c = -2; sw.d.lo = 1; sw.d.hi = 2;
      sw.e = 64'h99AABBCCDDEEFF00;
      write_struct(h, sw);
      if (read32(h) != 32'h44332211) { error("be wide a %x", read32(h)); }
      if (read16(make_handle_from_handle(h, 4)) != 16'h6655) { error("be wide b"); }
      if (read8(make_handle_from_handle(h, 6)) != 8'hFE) { error("be wide c"); }
      if (read8(make_handle_from_handle(h, 7)) != 8'h12) { error("be wide d"); }
      if (read64(make_handle_from_handle(h, 8)) != 64'h00FFEEDDCCBBAA99) { error("be wide e"); }
      read_struct(h, rw);
      if (rw.a != sw.a || rw.b != sw.b || rw.c != -2 || rw.d.lo != 1 || rw.d.hi != 2
          || rw.e != sw.e) {
        error("be wide read");
      }
    }
  }
  action t_rw_big_endian : test_a { activity { do BE; } }
}
"""

# a refusal fails the whole model's lowering, so it has a model of its own
MIXED = """\
import std_pkg::*;
import addr_reg_pkg::*;
import pssunit_pkg::*;
struct le_s : packed_s<> { bit[8] a; }
struct be_s : packed_s<BIG_ENDIAN> { le_s x; bit[8] y; }
component pss_top {
  transparent_addr_space_c<> mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x1000; r.addr = 64'h40000000;
    (void)mem.add_region(r);
  }
  action M {
    rand transparent_addr_claim_s<> c;
    exec body {
      be_s s;
      write_struct(make_handle_from_claim(c), s);
    }
  }
  action t_mixed : test_a { activity { do M; } }
}
"""


# a struct wider than 64 bits is moved member by member, as pssc's op-model
# targets move it (packed_image ``access_plan``); what they refuse, bc refuses
WIDE_REFUSED = {
    "struct bad_s : packed_s<> { bit[4] a; bit[4] b; bit[64] c; }":
        "write_struct() of bad_s: 'a' is 4 bits; in a struct wider than 64",
    "struct bad_s : packed_s<> { bit[8] a; bit[32] b; bit[32] c; }":
        "write_struct() of bad_s: 'b' would be a 32-bit access at byte offset 1",
}


def _run(d, text):
    (d / "t.pss").write_text(text)
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(d)
        return {r.item.name: r for r in run(collect(["t.pss"]), seed=1,
                                            regressions=None)}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("packed"), SUITE)


def test_sizeof_s_gives_the_lrm_sizes(results):
    r = results["t_sizes"]
    assert r.status is Status.PASS, r.detail


def test_sizeof_s_sizes_a_claim_in_a_constraint(results):
    r = results["t_claim_sized"]
    assert r.status is Status.PASS, r.detail


def test_write_struct_lays_out_example_303(results):
    r = results["t_rw_example_303"]
    assert r.status is Status.PASS, r.detail


def test_three_byte_struct_stays_in_its_bytes(results):
    r = results["t_rw_three_bytes"]
    assert r.status is Status.PASS, r.detail


def test_signed_field_round_trips(results):
    r = results["t_rw_signed"]
    assert r.status is Status.PASS, r.detail


def test_big_endian_lays_out_figure_57(results):
    r = results["t_rw_big_endian"]
    assert r.status is Status.PASS, r.detail


def test_mixed_endianness_is_refused_at_the_call(tmp_path):
    r = _run(tmp_path, MIXED)["t_mixed"]
    assert r.status is Status.ERROR
    assert ("t.pss:17: write_struct() of be_s: 'x' is packed_s<LITTLE_ENDIAN> "
            "inside a packed_s<BIG_ENDIAN> struct") in r.detail, r.detail


def test_wide_struct_moves_member_by_member(results):
    r = results["t_rw_wide"]
    assert r.status is Status.PASS, r.detail


def test_nested_structs_round_trip(results):
    r = results["t_rw_nested"]
    assert r.status is Status.PASS, r.detail


def test_bool_and_enum_fields_take_their_packed_widths(results):
    r = results["t_rw_bool_enum"]
    assert r.status is Status.PASS, r.detail


@pytest.mark.parametrize("decl", list(WIDE_REFUSED))
def test_wide_struct_pssc_cannot_move_is_refused(tmp_path, decl):
    text = MIXED.replace(
        "struct be_s : packed_s<BIG_ENDIAN> { le_s x; bit[8] y; }", decl)
    r = _run(tmp_path, text.replace("be_s s;", "bad_s s;"))["t_mixed"]
    assert r.status is Status.ERROR
    assert "t.pss:17: " + WIDE_REFUSED[decl] in r.detail, r.detail
