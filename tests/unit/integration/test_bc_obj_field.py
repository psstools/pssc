"""A bench reads a finished action's solved fields by name (pssc full-PSS
plan F5.6).

After a call on an action entry is DONE, and before it ends, ``obj_field(h,
name)`` (C: ``pssvm_call_field``) reads field ``name`` of the call's action
object, as the ENTRY's object layout names it; an unknown name, or a call
not yet DONE, is the call's error. Python shim and C engine alike.
"""
import pytest

from .test_activity_bc_runs import _lower

_SRC = """\
component pss_top {
    action T {
        rand bit[8] a;
        rand int b;
        constraint { a == 7; b == a + 3; }
    }
}
"""


def _shim():
    import importlib.util
    from pathlib import Path

    import zuspec.be.bc as bc
    spec = importlib.util.spec_from_file_location(
        "pssvm_dpi_shim", Path(bc.__file__).parent / "share/py/pssvm_dpi_shim.py")
    shim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shim)
    return shim


def test_the_python_shim_reads_a_done_actions_fields_by_name():
    from zuspec.be.bc.model import ZbcModel
    eng = _shim().Engine()
    eng.load_model(ZbcModel.from_container(_lower(_SRC).to_container()))
    h = eng.call_start("pss_top::T")
    assert h > 0, eng.errors
    assert eng.obj_field(h, "a") == 0 and "before the call is done" in eng.errors[h]
    assert eng.run(h) == 0, eng.errors
    assert (eng.obj_field(h, "a"), eng.obj_field(h, "b")) == (7, 10)
    assert eng.obj_field(h, "nope") == 0 and "no field 'nope'" in eng.errors[h]
    eng.call_end(h)


def test_the_c_engine_reads_a_done_actions_fields_by_name():
    from zuspec.rt.eng import host as nhost
    from zuspec.rt.eng.host import Engine, HostStateError, NativeError

    from pssc.testing import native
    model = _lower(_SRC)
    e = model.entries["T"]           # qname pss_top::T
    with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                opts="verbosity=0") as eng:
        call = eng.call("pss_top::T", obj_slots=len(e.obj))
        with pytest.raises(HostStateError):
            call.field("a")
        r = call.run()
        assert r.status == nhost.DONE, r.error
        assert (call.field("a"), call.field("b")) == (7, 10)
        with pytest.raises(NativeError, match="no field 'nope'"):
            call.field("nope")
        call.end()
