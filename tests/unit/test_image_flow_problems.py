"""A saved image keeps lowering's static refusals (flow_problems).

A parallel whose branches lock and share a one-instance pool has no legal
schedule (LRM 15.1/15.2); pyvm refuses it at the entry's first solve with
lowering's message. The image carries that message (zbc_act problems0), so
a reloaded model refuses it with the same text.
"""

from __future__ import annotations

import pytest

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """
resource chan_r {}
resource pause_r {}

component pss_top {
    pool [4] chan_r chans;
    bind chans *;
    pool [1] pause_r pause;
    bind pause *;

    action use_a {
        lock  chan_r  ch;
        share pause_r p;
    }

    action pause_a {
        lock pause_r p;
    }

    action par_a {
        activity {
            parallel {
                do use_a;
                do pause_a;
            }
        }
    }

    action ok_a {
        activity {
            do use_a;
            do pause_a;
        }
    }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    p = tmp_path_factory.mktemp("flowprob") / "m.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top")


def _error(m, action):
    entry = next(i for i, c in enumerate(m.coros) if c.name == action)
    try:
        bc_session.run(m, entry, 1, out=lambda line: None)
    except Exception as e:
        return str(e)
    return None


def test_the_image_refuses_as_the_lowered_model(model):
    from zuspec.be.bc.model import ZbcModel
    img = ZbcModel.from_bytes(model.to_bytes())
    want = _error(model, "par_a")
    assert want and "parallel" in want and "m.pss:" in want
    assert _error(img, "par_a") == want


def test_an_entry_without_problems_still_runs_from_the_image(model):
    from zuspec.be.bc.model import ZbcModel
    img = ZbcModel.from_bytes(model.to_bytes())
    assert _error(model, "ok_a") is None
    assert _error(img, "ok_a") is None
