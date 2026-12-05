"""`pssc.testing.load_py_model` / `load_py_runtime`: the one way tests load
what op-model-py generated, independent of its layout."""
import json
import sys

import pytest

from pssc.testing import (compile_op_model, load_py_model, load_py_runtime,
                          py_source_texts)


@pytest.fixture
def outcome(tmp_path):
    out = tmp_path / "a"
    with compile_op_model("op-model-py", output_dir=out, py_layout="module") as o:
        yield o


def test_the_generated_module_loads_with_the_runtime_beside_it(outcome):
    before = sys.modules.get("pssc_rt")
    mod = load_py_model(outcome.out_dir)
    rt = load_py_runtime(model=mod)
    assert hasattr(rt, "MemoryBus")
    # Nothing leaks: neither the runtime nor the output dir stays importable.
    assert sys.modules.get("pssc_rt") is before
    assert str(outcome.out_dir) not in sys.path


def test_two_outputs_load_side_by_side_each_with_its_own_runtime(outcome, tmp_path):
    with compile_op_model("op-model-py", output_dir=tmp_path / "b",
                          py_layout="module") as other:
        a, b = load_py_model(outcome.out_dir), load_py_model(other.out_dir)
        assert a is not b and a.__name__ != b.__name__
        ra, rb = load_py_runtime(model=a), load_py_runtime(model=b)
        assert ra is not rb
        assert ra.__file__.startswith(str(outcome.out_dir))


def test_the_manifest_names_the_entry_point(outcome, tmp_path):
    doc = {"files": [{"name": n, "role": "runtime" if n.startswith("pssc_rt")
                      else "generated"} for n in outcome.names]}
    path = tmp_path / "m.json"
    path.write_text(json.dumps(doc))
    plain = load_py_model(outcome.out_dir).__file__
    assert load_py_model(outcome.out_dir, manifest=path).__file__ == plain
    assert load_py_model(outcome.out_dir, manifest=doc).__file__ == plain


def test_no_async_runtime_is_refused_by_name(outcome):
    mod = load_py_model(outcome.out_dir)
    with pytest.raises(LookupError, match="async"):
        load_py_runtime(model=mod, which="async")


def test_source_texts_leave_the_runtime_out(outcome):
    texts = py_source_texts(outcome.out_dir)
    assert texts and not any(k.startswith("pssc_rt") for k in texts)


def test_a_directory_with_two_modules_is_refused(outcome):
    (outcome.out_dir / "extra.py").write_text("")
    with pytest.raises(RuntimeError, match="not 1"):
        load_py_model(outcome.out_dir)
