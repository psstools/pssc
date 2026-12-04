"""``exec run_start`` / ``run_end`` on bc (LRM 22.1).

A component's run before the first and after the last exec body of the
test. An action's or a flow/resource object's run before the first and
after the last exec body of the whole *scenario*, so every action and object
in it must be solved before anything runs; bc solves each as it is
traversed, so these stay refused, located, naming the object's kind and why.
"""
import os
import tempfile

import pytest

import pssc
from pssc.ast2ir import AstToIrTranslator

from .test_activity_bc_runs import trace


def test_component_run_start_end_wrap_the_scenario():
    src = """\
import std_pkg::*;
component pss_top {
    exec run_start { message(NONE, "rs"); }
    exec run_end { message(NONE, "re"); }
    action A { exec body { message(NONE, "A"); } }
    action T { activity { do A; do A; } }
}
"""
    assert trace(src) == ["rs", "A", "A", "re"]


def _refusal(src):
    """The front end's errors for *src*, joined."""
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, ("import std_pkg::*;\n" + src).encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator().translate(parser.link(),
                                            files=parser.file_map)
    finally:
        os.unlink(fname)
    assert ctx.errors
    return "\n".join(map(str, ctx.errors))


@pytest.mark.parametrize("ek", ["run_start", "run_end"])
def test_an_actions_block_is_refused_with_why(ek):
    msg = _refusal("component pss_top { action T {\n"
                   f"    exec {ek} {{ message(NONE, \"x\"); }}\n"
                   "    exec body { } } }\n")
    assert f":3:5: 'exec {ek}' in action 'pss_top::T' is not supported" in msg
    assert "whole scenario (LRM 22.1)" in msg
    assert f"use the component's 'exec {ek}'" in msg


@pytest.mark.parametrize("kw,pool", [
    ("buffer", "pool b_t p; bind p *;"),
    ("stream", "pool b_t p; bind p *;"),
    ("state", "pool b_t p; bind p *;"),
    ("resource", "pool[1] b_t p; bind p *;"),
])
@pytest.mark.parametrize("ek", ["run_start", "run_end"])
def test_an_objects_block_names_its_kind(kw, pool, ek):
    msg = _refusal(f"{kw} b_t {{ exec {ek} {{ }} }}\n"
                   f"component pss_top {{ {pool} action T {{ }} }}\n")
    assert f"'exec {ek}' in {kw} object 'b_t' is not supported yet: " in msg
    assert "whole scenario (LRM 22.1)" in msg


def test_a_structs_block_is_refused_with_why():
    msg = _refusal("struct s_t { exec run_end { } }\n"
                   "component pss_top { action T { s_t s; } }\n")
    assert "'exec run_end' in struct 's_t' is not supported yet: it runs " \
           "after the last exec body" in msg
