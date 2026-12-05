"""op-model-py's package layout: options, tree, imports, naming, hooks.

Plan: docs/design/py-package-reg-objects-plan.md, phase 3.
"""

import argparse

import pytest

from pssc.driver import CompileError
from pssc.targets.py_progseq_tgt import PyProgSeqTarget


def _opts(**kw):
    return argparse.Namespace(**kw)


# --- 3.1: the options -------------------------------------------------------

def test_the_reg_api_defaults_to_the_one_that_goes_with_the_layout():
    tgt = PyProgSeqTarget()
    assert tgt.layout_for(_opts(py_layout="module")) == ("module", "methods")


def test_module_with_register_objects_is_refused():
    with pytest.raises(CompileError, match="needs --py-layout package"):
        PyProgSeqTarget().layout_for(
            _opts(py_layout="module", py_reg_api="objects"))


def test_no_core_copy_with_the_package_layout_is_refused():
    with pytest.raises(CompileError, match="--no-core-copy"):
        PyProgSeqTarget().layout_for(
            _opts(py_layout="package", progseq_core_copy=False))


def test_no_core_copy_with_the_module_layout_is_accepted():
    assert PyProgSeqTarget().layout_for(
        _opts(py_layout="module", progseq_core_copy=False)) == \
        ("module", "methods")


def test_abi_settings_name_layout_reg_api_and_await():
    assert PyProgSeqTarget().abi_settings(
        _opts(py_layout="module", py_await="async")) == {
            "py_layout": "module", "py_reg_api": "methods",
            "py_await": "async"}
