"""F8.11: an activity that traverses an abstract action is a located error
(LRM 10.2.3 "Abstract actions may not be traversed directly"), not a
traceback. Over-subscribed lock claims are in test_bc_resource_arrays.py."""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from pssc import driver
from pssc.testing import bc_session, sources

HEAD = """\
component pss_top {
  abstract action AB { rand bit[4] y; }
  action AC : AB { exec body { } }
"""


def _translate(tmp_path, body):
    p = tmp_path / "m.pss"
    p.write_text(HEAD + body + "}\n")
    return driver.translate([str(x) for x in sources.all_sources([str(p)])])


def test_do_of_an_abstract_action_is_a_located_error(tmp_path):
    c = _translate(tmp_path, "  action T { activity { do AB; } }\n")
    msgs = [str(e) for e in c.errors]
    assert any("line 4" in m and "'AB' is an abstract action, which may not be "
               "traversed directly" in m for m in msgs), msgs


def test_do_of_a_derived_action_is_fine(tmp_path):
    c = _translate(tmp_path, "  action T { activity { do AC; } }\n")
    assert not c.errors, c.errors
    bc_session.lower(c, "pss_top", debug=True)


def test_a_handle_of_an_abstract_action_is_a_located_error(tmp_path):
    c = _translate(tmp_path, "  action T { AB h; activity { h; } }\n")
    assert not c.errors, c.errors
    with pytest.raises(UnsupportedConstructError,
                       match=r"m\.pss:4: traversal of handle 'h': 'pss_top::AB' "
                             r"is an abstract action, which may not be "
                             r"traversed directly"):
        bc_session.lower(c, "pss_top", debug=True)
