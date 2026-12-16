"""`--allow`: pssparser's language extensions, passed through pssc.

pssparser decides what an extension accepts (`packages/pssparser/docs/extensions.rst`);
pssc passes the enabled set to it, and shows every use as a warning even
though it shows no other front-end warning.
"""
import pytest

from pssc import driver
from pssc.cli import main

# The last constraint of the block has no ';' (PSS151).
NO_SEMI = """component pss_top {
    action A {
        rand bit[8] x;
        constraint { x < 10 }
    }
}
"""

ALLOWED_IN_SOURCE = """component pss_top {
    @pssp_ext_pkg::allow {.id = "semicolon-optional"}
    action A {
        rand bit[8] x;
        constraint { x < 10 }
    }
    @pssp_ext_pkg::allow {.id = "semicolon-optional"}
    action B {
        rand bit[8] y;
    }
}
"""


def _src(tmp_path, text=NO_SEMI):
    p = tmp_path / "m.pss"
    p.write_text(text)
    return str(p)


def test_without_allow_the_error_names_the_extension(tmp_path, capsys):
    assert main(["parse", _src(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "error:" in err and "[PSS151]" in err
    assert "extension 'semicolon-optional' accepts it" in err


def test_allow_accepts_it_and_reports_the_use(tmp_path, capsys):
    path = _src(tmp_path)
    assert main(["parse", "--allow", "semicolon-optional", path]) == 0
    err = capsys.readouterr().err
    assert f"{path}:4:29: warning:" in err
    assert "(accepted: extension 'semicolon-optional') [PSS151]" in err


def test_an_unknown_name_is_a_user_error(tmp_path, capsys):
    assert main(["parse", "--allow", "no-such-ext", _src(tmp_path)]) == 1
    assert "--allow: 'no-such-ext' is not a language extension" \
        in capsys.readouterr().err


def test_compile_passes_it_through(tmp_path, capsys):
    path = _src(tmp_path)
    out = tmp_path / "out"
    assert main(["compile", "-t", "python", "-o", str(out), "-q",
                 "--allow", "semicolon-optional", path]) == 0
    assert "[PSS151]" in capsys.readouterr().err


def test_the_api_takes_it_from_opts_and_returns_the_warnings(tmp_path):
    import argparse
    res = driver.compile(_src(tmp_path), target="python",
                         output_dir=str(tmp_path / "out"),
                         opts=argparse.Namespace(allow=["semicolon-optional"]))
    assert res.ok
    assert len(res.warnings) == 1 and "[PSS151]" in res.warnings[0]


def test_translate_takes_allow(tmp_path):
    ctx = driver.translate(_src(tmp_path), allow=["semicolon-optional"])
    assert not ctx.errors
    assert len(ctx.warnings) == 1 and "[PSS151]" in ctx.warnings[0]
    with pytest.raises(driver.CompileError) as exc:
        driver.translate(_src(tmp_path))
    assert "[PSS151]" in exc.value.errors[0]


def test_a_source_allow_needs_no_option_and_an_unused_one_is_reported(
        tmp_path, capsys):
    path = _src(tmp_path, ALLOWED_IN_SOURCE)
    assert main(["parse", path]) == 0
    err = capsys.readouterr().err
    assert f"{path}:5:29: warning:" in err and "[PSS151]" in err
    assert f"{path}:7:5: warning:" in err and "[PSSP208]" in err


def test_a_clean_model_prints_no_warning(tmp_path, capsys):
    path = _src(tmp_path, NO_SEMI.replace("x < 10 }", "x < 10; }"))
    assert main(["parse", path]) == 0
    assert capsys.readouterr().err == ""


def test_every_source_reading_subcommand_has_it():
    from pssc.cli import build_parser
    sub = build_parser()._subparsers._group_actions[0].choices
    for name in ("compile", "parse", "cuts", "test", "build"):
        opts = [o for a in sub[name]._actions for o in a.option_strings]
        assert "--allow" in opts, name


def test_a_replay_line_carries_it():
    import argparse
    from pssc.testing.cmd import replay_options
    ns = argparse.Namespace(allow=["semicolon-optional"])
    assert replay_options(ns) == ["--allow", "semicolon-optional"]


def test_pssc_test_collects_with_it(tmp_path):
    from pssc.testing.cmd import collect
    path = _src(tmp_path)
    coll = collect([path], allow=["semicolon-optional"])
    assert coll.allow == ["semicolon-optional"]
    with pytest.raises(driver.CompileError):
        collect([path])


# Feedback testcase 21: a PSS 2.x-style executor override, without the
# defaulted mem_access_desc_s parameter of the PSS 3.x prototype (PSS162).
LEGACY_OVERRIDE = """import addr_reg_pkg::*;
import executor_pkg::*;
struct core_trait_s : executor_trait_s { }
component core_c : executor_c<core_trait_s> {
    function bit[32] read32(addr_handle_t hndl) { return 0; }
    function void write32(addr_handle_t hndl, bit[32] data) { }
}
"""


def test_a_legacy_override_is_an_error_without_allow(tmp_path, capsys):
    assert main(["parse", _src(tmp_path, LEGACY_OVERRIDE)]) == 1
    err = capsys.readouterr().err
    assert "[PSS162]" in err and "override-fewer-params" in err


def test_override_fewer_params_accepts_a_legacy_override(tmp_path, capsys):
    path = _src(tmp_path, LEGACY_OVERRIDE)
    assert main(["parse", "--allow", "override-fewer-params", path]) == 0
    err = capsys.readouterr().err
    assert err.count("warning:") == 2 and err.count("[PSS162]") == 2
    assert "error:" not in err


# `[tool.pssc.language] allow` in pyproject.toml: the project's extensions,
# which --allow adds to.
def _project(tmp_path, monkeypatch, allow):
    (tmp_path / "pyproject.toml").write_text(
        f"[tool.pssc.language]\nallow = {allow}\n")
    monkeypatch.chdir(tmp_path)


def test_config_allow_enables_the_extension(tmp_path, monkeypatch, capsys):
    _project(tmp_path, monkeypatch, '["semicolon-optional"]')
    assert main(["parse", _src(tmp_path)]) == 0
    assert "(accepted: extension 'semicolon-optional') [PSS151]" \
        in capsys.readouterr().err


def test_config_allow_and_cli_allow_are_merged(tmp_path, monkeypatch, capsys):
    _project(tmp_path, monkeypatch, '["semicolon-optional"]')
    src = tmp_path / "both.pss"
    src.write_text(LEGACY_OVERRIDE + NO_SEMI)
    assert main(["parse", "--allow", "override-fewer-params",
                 "--allow", "semicolon-optional", str(src)]) == 0
    err = capsys.readouterr().err
    assert "[PSS151]" in err and "[PSS162]" in err and "error:" not in err
    assert driver.merge_allow(["override-fewer-params", "semicolon-optional"]) \
        == ["semicolon-optional", "override-fewer-params"]


def test_config_allow_unknown_name_is_a_user_error(tmp_path, monkeypatch,
                                                   capsys):
    _project(tmp_path, monkeypatch, '["no-such-ext"]')
    assert main(["parse", _src(tmp_path)]) == 1
    assert "'no-such-ext' is not a language extension" \
        in capsys.readouterr().err


def test_config_allow_of_the_wrong_type_is_a_user_error(tmp_path, monkeypatch,
                                                        capsys):
    _project(tmp_path, monkeypatch, "3")
    assert main(["parse", _src(tmp_path)]) == 1
    assert "[tool.pssc.language] allow must be a list" \
        in capsys.readouterr().err


def test_no_config_means_no_extension(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert driver.project_allow() == []
    (tmp_path / "pyproject.toml").write_text("[tool.other]\nx = 1\n")
    assert driver.project_allow() == []
