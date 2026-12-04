"""`pssc.sources`: a contributor registered by hand claims a source that is
not PSS, and `translate` parses its units in the file's place.

The installed-plugin path (entry points, `PSSC_NO_PLUGINS`, the CLI warning)
is in `test_plugin_integration.py`; these are the fast checks of the rules.
"""
from __future__ import annotations

import pytest

from pssc import driver, sources

TOP = """\
component pss_top {
    dev_c dev;
}
"""


@pytest.fixture
def registry():
    """An empty, already-discovered registry, put back afterwards."""
    saved = (list(sources._CONTRIBUTORS), list(sources._LOAD_ERRORS),
             list(sources._CALL_ERRORS), sources._discovered)
    sources._CONTRIBUTORS.clear()
    sources._LOAD_ERRORS.clear()
    sources._CALL_ERRORS.clear()
    sources._discovered = True
    try:
        yield sources
    finally:
        sources._CONTRIBUTORS[:] = saved[0]
        sources._LOAD_ERRORS[:] = saved[1]
        sources._CALL_ERRORS[:] = saved[2]
        sources._discovered = saved[3]


@pytest.fixture
def model(tmp_path):
    dev = tmp_path / "dev.lift"
    dev.write_text("not PSS at all\n")
    top = tmp_path / "top.pss"
    top.write_text(TOP)
    return [str(dev), str(top)]


def _claim_lift(path, opts):
    if not path.endswith(".lift"):
        return None
    return [(path + ".pss", "component dev_c { }\n")]


def test_an_unclaimed_source_is_read_as_pss(registry, model):
    with pytest.raises(driver.CompileError):
        driver.translate(model)


def test_a_claimed_source_is_parsed_in_its_place(registry, model):
    registry.register("lift", _claim_lift)
    ctx = driver.translate(model)
    assert not ctx.errors, ctx.errors


def test_the_contributor_sees_the_path_as_given_and_the_opts(registry, model):
    seen = []
    registry.register("spy", lambda p, o: seen.append((p, o.sources)))
    registry.register("tail", _claim_lift)
    driver.translate(model)
    assert seen == [(model[0], model), (model[1], model)]


def test_the_first_claim_in_name_order_wins(registry, model):
    registry.register("b", _claim_lift)
    registry.register("a", lambda p, o: [(p, "component dev_c { int x; }\n")]
                      if p.endswith(".lift") else None)
    _, claimed = sources.expand_sources(model, None)
    assert claimed == {model[0]: [(model[0], "component dev_c { int x; }\n")]}


def test_a_failing_contributor_is_reported_and_the_next_is_asked(
        registry, model):
    def boom(path, opts):
        raise RuntimeError("boom")
    registry.register("a-boom", boom)
    registry.register("b-lift", _claim_lift)
    ctx = driver.translate(model)
    assert not ctx.errors
    assert [e.entry_point for e in sources.source_errors()] == [
        "a-boom", "a-boom"]


def test_a_malformed_claim_is_reported_not_used(registry, model):
    registry.register("bad", lambda p, o: "component dev_c {}")
    _, claimed = sources.expand_sources(model, None)
    assert claimed == {}
    assert "returned str" in str(sources.source_errors()[0])


def test_a_parse_error_in_a_claimed_unit_shows_its_line(registry, model):
    registry.register("lift", lambda p, o: [(p + ".pss", "component {\n")]
                      if p.endswith(".lift") else None)
    with pytest.raises(driver.CompileError) as ei:
        driver.translate(model)
    assert any("dev.lift.pss" in m for m in ei.value.errors), ei.value.errors


def test_register_refuses_a_non_callable(registry):
    with pytest.raises(TypeError):
        registry.register("x", 42)
