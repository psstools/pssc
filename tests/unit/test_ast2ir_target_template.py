"""A target-template exec block (`exec body C = \"\"\"...\"\"\"`, LRM 20.5)
lowers to one `ir.StmtTargetCode` instead of being refused (c-gen-plan W9).
Its text is kept verbatim and each `{{e}}` becomes the expression it names.
"""
from __future__ import annotations

import zuspec.ir.core as ir

from pssc import driver


def _translate(tmp_path, body):
    p = tmp_path / "m.pss"
    p.write_text("import std_pkg::*;\ncomponent pss_top {\n"
                 "  action xfer_a {\n"
                 "    rand bit[32] in [0..3] ch;\n"
                 "    rand bit[32] in [1..16] words;\n"
                 f"{body}\n"
                 "  }\n}\n")
    return p, driver.translate([str(p)])


def test_template_body_lowers_to_target_code(tmp_path):
    _, ctx = _translate(tmp_path, '''    exec body C = """
        dma_copy(&dev, {{ch}}, 0x100, {{words}});
    """;''')
    assert ctx.errors == []
    fn = next(f for f in ctx.type_map["pss_top::xfer_a"].functions
              if f.name == "body")
    assert fn.is_async and fn.metadata["exec_kind"] == "body"
    [stmt] = fn.body
    assert isinstance(stmt, ir.StmtTargetCode)
    assert stmt.lang == "C" and stmt.loc.line == 6
    text = [p for p in stmt.parts if isinstance(p, str)]
    refs = [p.attr for p in stmt.parts if not isinstance(p, str)]
    assert text == ["\n        dma_copy(&dev, ", ", 0x100, ", ");\n    "]
    assert refs == ["ch", "words"]


def test_template_without_references_is_one_string(tmp_path):
    _, ctx = _translate(tmp_path, '    exec body C = "do_it();";')
    assert ctx.errors == []
    fn = next(f for f in ctx.type_map["pss_top::xfer_a"].functions
              if f.name == "body")
    assert fn.body[0].parts == ["do_it();"]


def test_template_directive_is_refused_with_its_line(tmp_path):
    p, ctx = _translate(tmp_path, '''    exec body C = """
        {% if (ch == 0) %}first();{%%}
    """;''')
    assert any(e.startswith(f"{p}:7:") and "template directive" in e
               for e in ctx.errors), ctx.errors
