"""expect_changed names: full keys, bare section names, bare file names."""

import pytest

from pssc import testing


def _fake_compare(monkeypatch, diffs, keys):
    monkeypatch.setattr(testing, "_compare",
                        lambda target, baseline, **kw: (dict(diffs), set(keys)))
    monkeypatch.setattr(testing, "_diff_text", lambda *a, **kw: "")


_FILES = ["pkg/__init__.py", "pkg/_rt/__init__.py", "pkg/regs.py"]


def test_a_bare_file_name_in_two_folders_is_refused(monkeypatch):
    _fake_compare(monkeypatch, {"pkg/__init__.py": "changed"}, _FILES)
    with pytest.raises(ValueError) as e:
        testing.assert_differs_from_baseline(
            "a", "b", expect_changed=["__init__.py"])
    assert "pkg/__init__.py" in str(e.value)
    assert "pkg/_rt/__init__.py" in str(e.value)


def test_a_full_key_names_one_file(monkeypatch):
    _fake_compare(monkeypatch, {"pkg/__init__.py": "changed"}, _FILES)
    diffs = testing.assert_differs_from_baseline(
        "a", "b", expect_changed=["pkg/__init__.py"])
    assert diffs == {"pkg/__init__.py": "changed"}


def test_a_unique_bare_file_name_still_works(monkeypatch):
    _fake_compare(monkeypatch, {"pkg/regs.py": "changed"}, _FILES)
    testing.assert_differs_from_baseline("a", "b", expect_changed=["regs.py"])


def test_a_bare_section_name_covers_every_file_as_before(monkeypatch):
    keys = ["x.h:impl", "x.c:impl", "x.c:decls"]
    _fake_compare(monkeypatch, {"x.h:impl": "changed", "x.c:impl": "changed"},
                  keys)
    testing.assert_differs_from_baseline("a", "b", expect_changed=["impl"])
    with pytest.raises(AssertionError):
        testing.assert_differs_from_baseline(
            "a", "b", expect_changed=["x.h:impl"])


def test_a_bare_section_name_in_a_package_is_refused(monkeypatch):
    keys = ["pkg/api.py:imports", "pkg/regs.py:imports", "pkg/regs.py:body"]
    _fake_compare(monkeypatch, {"pkg/regs.py:imports": "changed"}, keys)
    with pytest.raises(ValueError, match="pkg/api.py:imports"):
        testing.assert_differs_from_baseline("a", "b", expect_changed=["imports"])
    testing.assert_differs_from_baseline(
        "a", "b", expect_changed=["pkg/regs.py:imports"])
