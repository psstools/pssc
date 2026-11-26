"""`pssc build --image --export-action`, `--root` candidates and `pssc
image ls` (docs/design/pssvm-in-practice.md §3.0.7; pssvm plan steps 3, 4).

The exported set is flagged on the image's ENTRY rows
(``ZBC_ENTRY_F_EXPORTED``, with the fixed fields), and the root candidates
are its ROOT rows; every action keeps its ENTRY row (pssunit runs by
them)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pssc import cli
from pssc.devenv import build_cmd, image_cmd

REPO = Path(__file__).resolve().parents[2]

# §3.0.1's model
DMA = """\
import addr_reg_pkg::*;

package dma_pkg {
    enum xfer_mode_e { MEM2MEM, MEM2PERIPH };
    function bit[8] num_channels();
    import solve  function num_channels;
    function void wait_done(bit[8] ch);
    import target function wait_done;
}

component dma_c {
    import dma_pkg::*;

    resource chan_r { }
    pool [4] chan_r chan_p;
    bind chan_p *;

    addr_handle_t base;

    solve function void initialize(addr_handle_t base) {
        this.base = base;
    }

    export target function ack_irq;
    target function void ack_irq(bit[8] ch) {
        write32(make_handle_from_handle(base, 0x10), 1 << ch);
    }

    action xfer_a {
        lock chan_r     ch;
        rand bit[32]    src, dst;
        rand bit[16]    sz;
        rand xfer_mode_e mode;
        constraint { sz in [1..4096]; src[1:0] == 0; dst % 4 == 0; }

        exec body {
            addr_handle_t r = make_handle_from_handle(comp.base, 0x100 + 0x20*ch.instance_id);
            write32(make_handle_from_handle(r, 0x0), src);
            wait_done(ch.instance_id);
        }
    }

    action par_xfer_a {
        rand bit[16] total;
        xfer_a x1, x2;
        constraint { x1.sz + x2.sz == total; }
        activity { parallel { x1; x2; } }
    }
}

export target dma_c::xfer_a(bit[16] sz);
export target dma_c::par_xfer_a(bit[16] total);
"""

# Two roots' worth of components in a package, an abstract action, and an
# action of a sub-component.
MULTI = """\
package dma_pkg {
    component sub_c {
        action poke_a { exec body { } }
    }
    component dma_c {
        sub_c sub;
        bit[32] base;
        solve function void initialize(bit[32] base) { this.base = base; }
        abstract action base_a { rand bit[16] sz; }
        action xfer_a : base_a {
            rand bit[32] src;
            exec body { }
        }
        action xfer_b { exec body { } }
    }
    component uart_c {
        action xfer_a { exec body { } }
    }
}
export dma_pkg::dma_c::xfer_a(bit[16] sz);
"""


@pytest.fixture
def src(tmp_path):
    (tmp_path / "dma.pss").write_text(DMA)
    (tmp_path / "multi.pss").write_text(MULTI)
    return tmp_path


def _build(src, model, root, *argv, json_out=False):
    out = src / f"{model}.zbc"
    args = ["build", "--api", "--image", str(out), "--root", root,
            str(src / f"{model}.pss"), *argv]
    if json_out:
        args.append("--json")
    return cli.main(args), out


def _catalog(out):
    return image_cmd.catalog(str(out))


def _exported(out):
    """qname -> fixed fields of each exported ENTRY row of the image's own
    root."""
    model, _ = build_cmd.read(str(out))
    return {e.qname: e.fixed for e in model.entries.values()
            if e.kind == "action" and e.exported}


def test_export_statements_are_the_exported_set(src, capsys):
    rc, out = _build(src, "dma", "dma_c", json_out=True)
    assert rc == 0
    s = json.loads(capsys.readouterr().out)
    assert s["exports"] == ["dma_c::xfer_a", "dma_c::par_xfer_a"]
    assert s["skipped"] == []
    assert _exported(out) == {"dma_c::xfer_a": ["sz"],
                              "dma_c::par_xfer_a": ["total"]}
    model, _ = build_cmd.read(str(out))
    (root,) = model.roots
    assert root["type"] == "dma_c"
    assert root["api_hash"] == model.api_hash
    # addr_handle_t is chandle in the IR (as in the op-model manifest)
    assert root["ctor"] == {"name": "initialize",
                            "params": [{"name": "base", "type": "chandle"}]}
    assert "pssc.exports" not in model.meta


def test_image_ls_text(src, capsys):
    rc, out = _build(src, "dma", "dma_c")
    assert rc == 0
    capsys.readouterr()
    assert cli.main(["image", "ls", str(out)]) == 0
    model, _ = build_cmd.read(str(out))
    h = f"{model.api_hash:016x}"[:8]
    assert capsys.readouterr().out == (
        "roots:\n"
        f"  dma_c                      (api {h})   initialize(chandle base)\n"
        "exported actions:\n"
        "  dma_c::xfer_a              roots: dma_c     fixed: sz\n"
        "  dma_c::par_xfer_a          roots: dma_c     fixed: total\n")


def test_image_ls_json(src, capsys):
    rc, out = _build(src, "multi", "dma_pkg::dma_c",
                     "--export-action", "*")
    assert rc == 0
    capsys.readouterr()
    assert cli.main(["image", "ls", str(out), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(doc, json.loads(
        (REPO / "docs/schemas/pssc.image-catalog-1.json").read_text()))
    assert doc["schema"] == image_cmd.SCHEMA == "pssc.image-catalog/1"
    model, _ = build_cmd.read(str(out))
    assert doc["roots"] == [{
        "name": "dma_pkg::dma_c", "api_hash": f"{model.api_hash:016x}",
        "ctor": {"name": "initialize",
                 "params": [{"name": "base", "type": "bit[32]"}]}}]
    r = ["dma_pkg::dma_c"]
    assert doc["actions"] == [
        {"name": "dma_pkg::dma_c::xfer_a", "roots": r, "fixed": ["sz"]},
        {"name": "dma_pkg::dma_c::xfer_b", "roots": r, "fixed": []},
        {"name": "dma_pkg::sub_c::poke_a", "roots": r, "fixed": []}]


def test_patterns_skip_abstract_and_actions_not_under_the_root(src, capsys):
    rc, out = _build(src, "multi", "dma_pkg::dma_c",
                     "--export-action", "*", json_out=True)
    assert rc == 0
    cap = capsys.readouterr()
    s = json.loads(cap.out)
    assert s["exports"] == ["dma_pkg::dma_c::xfer_a",
                            "dma_pkg::dma_c::xfer_b",
                            "dma_pkg::sub_c::poke_a"]
    assert s["skipped"] == [
        {"name": "dma_pkg::dma_c::base_a", "by": "*", "reason": "abstract"},
        {"name": "dma_pkg::uart_c::xfer_a", "by": "*",
         "reason": "not under root dma_pkg::dma_c"}]
    # the PSS export statement and the pattern add up: the statement's
    # fixed fields stay
    assert _exported(out)["dma_pkg::dma_c::xfer_a"] == ["sz"]
    # nothing is removed from the image: every action keeps its entry
    model, _ = build_cmd.read(str(out))
    acts = {e.qname for e in model.entries.values() if e.kind == "action"}
    assert acts == {"dma_pkg::dma_c::xfer_a", "dma_pkg::dma_c::xfer_b",
                    "dma_pkg::sub_c::poke_a"}


def test_text_build_reports_skipped_matches(src, capsys):
    rc, _ = _build(src, "multi", "dma_pkg::dma_c", "--export-action",
                   "dma_pkg::dma_c::*")
    assert rc == 0
    cap = capsys.readouterr()
    assert "2 exported action(s)" in cap.out
    assert ("dma_pkg::dma_c::base_a: matched by dma_pkg::dma_c::*, not "
            "exportable: abstract") in cap.err


def test_pattern_and_name_forms(src, capsys):
    rc, out = _build(src, "multi", "dma_pkg::dma_c",
                     "--export-action", "sub_c::*",
                     "--export-action", "dma_c::xfer_b", json_out=True)
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["exports"] == [
        "dma_pkg::dma_c::xfer_a", "dma_pkg::sub_c::poke_a",
        "dma_pkg::dma_c::xfer_b"]
    assert set(_exported(out)) == {"dma_pkg::dma_c::xfer_a",
                                   "dma_pkg::sub_c::poke_a",
                                   "dma_pkg::dma_c::xfer_b"}


def test_a_plain_name_is_resolved_among_the_actions_under_the_root(src, capsys):
    """``uart_c::xfer_a`` is not under ``dma_c``, so it does not make
    ``xfer_a`` ambiguous (owner follow-up to step 3)."""
    rc, out = _build(src, "multi", "dma_pkg::dma_c",
                     "--export-action", "xfer_a", json_out=True)
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["exports"] == [
        "dma_pkg::dma_c::xfer_a"]
    assert set(_exported(out)) == {"dma_pkg::dma_c::xfer_a"}


def test_a_plain_name_is_ambiguous_across_root_candidates(src, capsys):
    rc, out = _build(src, "multi", "dma_pkg::dma_c", "--root",
                     "dma_pkg::uart_c", "--export-action", "xfer_a")
    assert rc == 2
    assert ("xfer_a is ambiguous: dma_pkg::dma_c::xfer_a, "
            "dma_pkg::uart_c::xfer_a") in capsys.readouterr().err
    assert not out.exists()


def test_several_root_candidates(src, capsys):
    rc, out = _build(src, "multi", "dma_pkg::dma_c", "--root",
                     "dma_pkg::uart_c", "--export-action", "*::xfer_a",
                     json_out=True)
    assert rc == 0
    s = json.loads(capsys.readouterr().out)
    assert s["roots"] == ["dma_pkg::dma_c", "dma_pkg::uart_c"]
    assert s["exports"] == ["dma_pkg::dma_c::xfer_a", "dma_pkg::uart_c::xfer_a"]
    assert s["skipped"] == []
    doc = _catalog(out)
    assert [r["name"] for r in doc["roots"]] == s["roots"]
    assert doc["roots"][1]["ctor"] is None
    assert doc["actions"] == [
        {"name": "dma_pkg::dma_c::xfer_a", "roots": ["dma_pkg::dma_c"],
         "fixed": ["sz"]},
        {"name": "dma_pkg::uart_c::xfer_a", "roots": ["dma_pkg::uart_c"],
         "fixed": []}]
    # each candidate's image is complete: its own tree, entries and hash
    model, _ = build_cmd.read(str(out))
    uart = model.root_model("dma_pkg::uart_c")
    assert uart.root_types() == ["dma_pkg::uart_c"]
    assert json.loads(uart.meta[build_cmd.IMAGE])["root"] == "dma_pkg::uart_c"
    assert {e.qname for e in uart.entries.values() if e.kind == "action"} == {
        "dma_pkg::uart_c::xfer_a"}
    assert doc["roots"][1]["api_hash"] == f"{uart.api_hash:016x}"
    assert uart.api_hash != model.api_hash


def test_a_root_pattern(src, capsys):
    rc, out = _build(src, "multi", "dma_pkg::*_c", json_out=True)
    assert rc == 0
    # sub_c is a component too: a pattern selects every match
    assert json.loads(capsys.readouterr().out)["roots"] == [
        "dma_pkg::dma_c", "dma_pkg::sub_c", "dma_pkg::uart_c"]


def test_the_image_carries_types_and_apis(src, capsys):
    rc, out = _build(src, "dma", "dma_c")
    assert rc == 0
    model, _ = build_cmd.read(str(out))
    by = {c["qname"]: c for c in model.classes}
    assert by["dma_c"]["kind"] == "component"
    assert by["dma_c"]["methods"] == [["ack_irq", "dma_c::ack_irq"],
                                      ["initialize", "dma_c::initialize"]]
    x = by["dma_c::xfer_a"]
    assert x["kind"] == "action" and x["coro"] == model.entries["xfer_a"].coro
    names = [f[0] for f in x["fields"]]
    assert names[:4] == ["ch.instance_id", "src", "dst", "sz"]
    # src and dst are bit[32]: 4 bytes each, aligned
    off = {f[0]: (f[2], f[3]) for f in x["fields"]}
    assert off["src"][1] == 4 and off["src"][0] % 4 == 0
    assert off["sz"][1] == 2
    apis = {a["name"]: a for a in model.apis}
    assert apis["mem"]["id"] == 0 and apis["dma_pkg"]["kind"] == "user"
    assert model.imports["wait_done"]["api"] == apis["dma_pkg"]["id"]
    assert model.imports["wait_done"]["target"]
    assert model.imports["num_channels"]["solve"]


@pytest.mark.parametrize("spec, msg", [
    ("nope_c::*", "--export-action 'nope_c::*' matches no action"),
    ("base_a", "--export-action base_a: dma_pkg::dma_c::base_a cannot be "
               "exported: abstract"),
    ("uart_c::xfer_a", "--export-action uart_c::xfer_a: "
                       "dma_pkg::uart_c::xfer_a cannot be exported: not "
                       "under root dma_pkg::dma_c"),
    ("xfer_c", "action xfer_c not found; closest: dma_pkg::dma_c::xfer_a"),
])
def test_build_errors(src, capsys, spec, msg):
    rc, out = _build(src, "multi", "dma_pkg::dma_c", "--export-action", spec)
    assert rc == 2
    assert msg in capsys.readouterr().err
    assert not out.exists()


def test_image_ls_on_an_image_without_root_rows(src, capsys):
    """An image with no ROOT rows and nothing exported lists the root its
    ``pssc.image`` document names, alone."""
    rc, out = _build(src, "dma", "dma_c")
    assert rc == 0
    from zuspec.be.bc.model import ZbcModel
    model = ZbcModel.from_bytes(out.read_bytes())
    model.roots = []
    for e in model.entries.values():
        e.exported = False
    out.write_bytes(model.to_bytes())
    capsys.readouterr()
    assert cli.main(["image", "ls", str(out)]) == 0
    text = capsys.readouterr().out
    assert text.startswith("roots:\n  dma_c ")
    assert text.endswith("exported actions:\n  (none)\n")


def test_image_ls_missing_file(tmp_path, capsys):
    assert cli.main(["image", "ls", str(tmp_path / "no.zbc")]) == 2
    assert "no.zbc" in capsys.readouterr().err
