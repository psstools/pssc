"""Exported actions with parameters (LRM 20.10, plan F2.3): ``export A1(bit[8]
mode);`` makes ``mode`` an argument of A1's image entry; a caller's value fixes
the field for that run, and the other fields are solved around it."""
import pytest

from pssc import driver
from pssc.testing import bc_session
from zuspec.be.bc import run
from zuspec.be.bc.lower.errors import LoweringError
from zuspec.be.bc.model import ZbcModel

PSS = """
import std_pkg::*;
component pss_top {
    action A1 {
        rand bit[8] mode;
        rand bit[8] val;
        bit[8] fixed;
        constraint { if (mode != 0) { val in [1..10]; } else { val in [100..110]; } }
        exec body { message(NONE, "A1 mode=%d val=%d", mode, val); }
    }
    export A1(bit[8] PARAM);
}
"""


def _model(tmp_path, param="mode"):
    f = tmp_path / "ex.pss"
    f.write_text(PSS.replace("PARAM", param))
    return bc_session.lower(driver.translate([str(f)]), "pss_top", debug=True)


def _run(m, seed, args):
    out = []
    run.run(m, "pss_top::A1", seed=seed, opts=run.RunOpts(args=args, out=out.append))
    (line,) = [l for l in out if "A1 mode=" in l]
    mode, val = (int(t.split("=")[1]) for t in line.split()[1:3])
    return mode, val


def test_entry_params(tmp_path):
    m = _model(tmp_path)
    (e,) = [e for e in m.entries.values() if e.kind == "action"
            and e.qname.endswith("A1")]
    assert [n for n, _ in e.params] == ["mode"]
    m2 = ZbcModel.from_bytes(m.to_bytes())
    (e2,) = [x for x in m2.entries.values() if x.qname == e.qname]
    assert [n for n, _ in e2.params] == ["mode"]


@pytest.mark.parametrize("reload", [False, True])
def test_args_pin_fields(tmp_path, reload):
    m = _model(tmp_path)
    if reload:
        m = ZbcModel.from_bytes(m.to_bytes())
    for seed in (1, 7, 99):
        mode, val = _run(m, seed, [0])
        assert mode == 0 and 100 <= val <= 110
        mode, val = _run(m, seed, [5])
        assert mode == 5 and 1 <= val <= 10
    # no args: the parameter is randomized like any rand field
    assert len({_run(m, s, [])[0] for s in (1, 7, 99, 12345)}) > 1


def test_wrong_arg_count(tmp_path):
    with pytest.raises(TypeError, match="takes 1 arguments"):
        _run(_model(tmp_path), 1, [0, 1])


def test_param_must_be_rand_field(tmp_path):
    with pytest.raises(LoweringError):
        _model(tmp_path, "fixed")


@pytest.mark.parametrize("seed", [1, 7, 99])
def test_c_engine_pins_args(tmp_path, seed):
    """The C engine pins an exported action's arguments as the Python engine
    does (F2.3b): ``mode`` is the caller's value, ``val`` solved around it."""
    from pssc.testing import native
    from zuspec.rt.eng import host as nhost
    m = _model(tmp_path)
    (e,) = [e for e in m.entries.values() if e.kind == "action"
            and e.qname.endswith("A1")]
    with nhost.Engine(native.engine_lib(solver=True), m.to_bytes()) as eng:
        for mode, lo, hi in ((0, 100, 110), (5, 1, 10), (0x105, 1, 10)):
            call = eng.call(e.qname, args=[mode], seed=seed, obj_slots=len(e.obj))
            nhost.run_sync(call)
            assert call.obj[0] == mode & 0xFF and lo <= call.obj[1] <= hi
        with pytest.raises(nhost.NativeError, match="takes 1 arguments, not 2"):
            eng.call(e.qname, args=[0, 1], obj_slots=len(e.obj))
