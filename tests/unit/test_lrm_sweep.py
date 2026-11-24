"""The LRM sweep (``scripts/lrm_sweep.py``) and the page it generates."""
import importlib.util
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _sweep():
    spec = importlib.util.spec_from_file_location(
        "lrm_sweep", os.path.join(_ROOT, "scripts", "lrm_sweep.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_supported_probe_runs_end_to_end():
    sw = _sweep()
    r = sw.sweep_one(os.path.join(sw.PROBES, "typedef_cast.pss"))
    assert (r["stage"], r["error"], r["root"]) == ("run", "", "pss_top::Entry")
    assert r["ref"] == "Syntax 17, 18"


def test_a_refused_construct_stops_at_its_stage_with_the_reason():
    sw = _sweep()
    r = sw.sweep_one(os.path.join(sw.PROBES, "ref_type.pss"))
    assert r["stage"] == "link"
    assert r["error"].startswith("ast2ir: ") and "reference" in r["error"]


def test_a_root_without_actions_runs_a_sub_component_test():
    sw = _sweep()
    r = sw.sweep_one(os.path.join(sw.CORPUS, "language-ref", "flow_basic.pss"))
    assert r["root"] == "pss_top::dma_c::stream_test"
    assert r["stage"] in sw.STAGES


def test_the_page_lists_every_swept_file():
    """The generated page is not stale in its inputs: a new probe or corpus
    example means rerunning ``scripts/lrm_sweep.py``."""
    sw = _sweep()
    with open(sw.DOC) as fp:
        page = fp.read()
    missing = [os.path.basename(p) for _g, p in sw.inputs()
               if f"| `{os.path.basename(p)}` |" not in page]
    assert not missing, "rerun scripts/lrm_sweep.py; missing: %s" % missing
