"""Host-fed channels in the image (pssc full-PSS plan F5.5a).

Every scalar ``channel_c`` instance is a row of the image's EVENT section, in
slot order: the row index is the id a bench gives ``notify(N_CHAN, id,
value)``, and ``event_id(path)`` finds it (-1 when the image has no channel
there), on the Python and the C engine alike.
"""
from zuspec.be.bc.model import ZbcModel

from .test_activity_bc_runs import _lower

_SRC = """\
import std_pkg::*;
import sync_pkg::*;
component sub_c { channel_c<bit[8], 3> c; }
component pss_top {
    channel_c<int, 2> c;
    sub_c s;
    action T { exec body { comp.c.put(1); } }
}
"""


def test_each_channel_is_an_event_row_with_its_slots():
    model = _lower(_SRC)
    assert model.events == [
        {"path": "c", "kind": 2, "width": 32, "signed": True,
         "count": 0, "head": 1, "buf": 2, "depth": 2},
        {"path": "s.c", "kind": 2, "width": 8, "signed": False,
         "count": 4, "head": 5, "buf": 6, "depth": 3}]
    assert ZbcModel.from_container(model.to_container()).events == model.events


def test_an_image_without_channels_has_no_event_section():
    model = _lower(_SRC.replace("channel_c<int, 2> c;", "int c;")
                   .replace("comp.c.put(1);", "").replace("channel_c<bit[8], 3> c;", ""))
    assert model.events == []
    assert ZbcModel.from_container(model.to_container()).events == []


def test_the_python_shim_finds_a_channel_by_path():
    import importlib.util
    from pathlib import Path

    import zuspec.be.bc as bc
    spec = importlib.util.spec_from_file_location(
        "pssvm_dpi_shim", Path(bc.__file__).parent / "share/py/pssvm_dpi_shim.py")
    shim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shim)
    eng = shim.Engine()
    eng.session = type("S", (), {"model": ZbcModel.from_container(_lower(_SRC).to_container())})()
    assert [eng.event_id(p) for p in ("c", "s.c", "s", "")] == [0, 1, -1, -1]


def test_the_c_engine_finds_a_channel_by_path():
    from zuspec.rt.eng.host import Engine

    from pssc.testing import native
    model = _lower(_SRC)
    with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                opts="verbosity=0") as eng:
        assert [eng.event_id(p) for p in ("c", "s.c", "s", "")] == [0, 1, -1, -1]


# F5.5b: a bench puts on a host-fed channel; a get() waiting on it receives it.
_GET = """\
import std_pkg::*;
import sync_pkg::*;
component pss_top {
    channel_c<bit[8], 2> c;
    int got;
    action T { exec body { comp.got = comp.c.get(); } }
}
"""


class _Feeder:
    """At each WAIT EVENT, puts the next of ``values`` on channel 0."""
    memory = imports = None

    def __init__(self, *values):
        self.values = list(values)

    def wait_event(self, host):
        if not self.values:
            return False
        host.notify(2, 0, self.values.pop(0))
        return True


def test_a_host_put_wakes_a_waiting_get_on_the_python_engine():
    from zuspec.be.bc import run as R
    r = R.run(_lower(_GET), None, _Feeder(0x142))
    assert r.verdict == "ok", r.error
    assert r.cobj.get_field_name("got") == 0x42     # masked to bit[8]


def test_a_get_nobody_feeds_is_still_a_deadlock():
    from zuspec.be.bc import run as R
    r = R.run(_lower(_GET), None, _Feeder())
    assert "deadlock" in str(r.error)


def test_a_host_put_on_a_full_channel_or_no_channel_is_an_error():
    import pytest
    from zuspec.be.bc.interp.host import HostCall, HostStateError
    from zuspec.be.bc.interp.vm import VM
    model = _lower(_GET.replace("comp.got = comp.c.get();", "comp.c.put(1); comp.c.put(2);"))
    vm = VM(model, out=lambda l: None)
    call = HostCall(vm, vm.root_frame(model.entry_coro, 0))
    with pytest.raises(HostStateError, match="no host-fed channel 1"):
        call.notify(2, 1, 0)
    assert call.run().status_name == "DONE"
    call.notify(2, 0, 3)
    from zuspec.be.bc.interp.ops_proc import VMError
    with pytest.raises(VMError, match="host put on full channel c"):
        call._take_notes()


def _c_run(src, *values):
    """Run ``src`` on the C engine, putting the next of ``values`` on channel
    0 at each WAIT EVENT: the last request and the component's slots."""
    from zuspec.rt.eng import host as nhost
    from zuspec.rt.eng.host import Engine

    from pssc.testing import native
    model = _lower(src)
    values = list(values)
    with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                opts="verbosity=0") as eng:
        eng.share_tree()        # comp_slots reads the initial tree
        call = eng.call()
        while True:
            r = call.run()
            if r.status == nhost.WAIT and r.on == "EVENT" and values:
                call.notify(nhost.N_CHAN, 0, values.pop(0))
                continue
            return r, eng.comp_slots()


def test_a_host_put_wakes_a_waiting_get_on_the_c_engine():
    r, slots = _c_run(_GET, 0x142)
    assert r.status_name == "DONE", r.error
    assert slots[4] == 0x42     # got: after the channel's count, head, buf[2]


def test_a_host_put_on_a_full_channel_is_an_error_on_the_c_engine():
    # c is full while T waits on d; the host's put on c ends the call
    r, _ = _c_run(_GET.replace("int got;", "int got; channel_c<int, 1> d;")
                  .replace("comp.got = comp.c.get();",
                           "comp.c.put(1); comp.c.put(2); comp.got = comp.d.get();"), 3)
    assert r.status_name == "ERROR"
    assert "host put on full channel c" in str(r.error)
