"""The C engine names each action run and knows which are in flight, as
pyvm does (c-engine-catchup-plan A10c1; pyvm vm.py `_stim_id`,
`spawn_child`, `in_flight`): at the second probe() import of a top action
traversing two leaves, both list the top run and the leaf run. A bench
report there is blamed and logged as pyvm does (A10c2, `VM.bench_report`)."""
import json
import sys

import pytest

from .test_c_engine_catalog import _build, _engines
from .test_c_engine_handles import _C, _Py
from .test_sim_tb import BENCH_PSS, PAR_PSS

pytest.importorskip("zuspec.rt.eng.host")


def _image(d, pss):
    (d / "m.pss").write_text(pss)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::top_a"], d / "m.zbc")


def _report(flight):
    """A failing report tagged with the oldest run, an untagged warning."""
    return [json.dumps({"severity": "error", "id": "sb", "msg": "bad pss#%s." % flight[0],
                        "keys": {"addr": "0x100"}}),
            json.dumps({"severity": "warning", "id": "w", "msg": "late"})]


def _py_flight(py, x):
    r = x.new("pss_top")
    c = x.start(x.new("pss_top::top_a", r))
    seen = []
    line = sys.modules[type(py).__module__].attribution_line
    for _ in range(2):
        x.run(c)
        seen.append(list(py.session.vm.in_flight()))
        py.complete(c, py.take(c), 0)
    for js in _report(seen[-1]):
        d = json.loads(js)
        b = py.session.vm.bench_report("bench", d["severity"], d["msg"], d["id"],
                                       time=5, keys=d.get("keys"))
        seen.append([b["verdict"] == "fail", line(b) if b["verdict"] == "fail" else ""])
    return seen


def _c_flight(c, x):
    r = x.new("pss_top")
    call = x.start(x.new("pss_top::top_a", r))
    seen = []
    for _ in range(2):
        call.run()
        seen.append(c.in_flight())
        q = call.take()
        assert q.stim_id in seen[-1]
        call.complete(q.req_id, 0)
    for js in _report(seen[-1]):
        r, line = c.report("bench", 5, js)
        seen.append([r == 1, line])
    assert c.bench_failed() == 1
    return seen


@pytest.mark.parametrize("pss", [BENCH_PSS, PAR_PSS], ids=["seq", "par"])
def test_in_flight_ids_match_pyvm(tmp_path, pss):
    py, c = _engines(_image(tmp_path, pss))
    want = _py_flight(py, _Py(py))
    got = _c_flight(c, _C(c, py.session.seed))
    assert got == want
    assert want[1][-1] in ("top_a#0.l2#0", "top_a#0.l1#0")
