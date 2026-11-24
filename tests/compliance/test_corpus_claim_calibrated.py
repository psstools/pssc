"""The corpus's address-claim disjointness test tests disjointness (F7.3).

``mem.claim.disjoint.001`` is run on bc with the constraint that keeps the
second claim off the first dropped (pssc ``bc_session._place_claims``), over
the seeds the corpus runs it with. It must report an overlap on at least one:
a region in which no seed overlaps would prove nothing about the constraint.
"""
import pytest

from pss_corpus import discover

from conftest import CORPUS

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

TESTS = {t.id: t for t in discover(f"{CORPUS}/compliance")}


def test_claims_without_the_disjoint_constraint_overlap_on_some_seed(
        tmp_path, monkeypatch):
    from adapters import pssc_bc
    from pssc.testing import bc_session

    place = bc_session._place_claims

    def no_disjoint(ctx, root, claims):
        place(ctx, root, claims)
        for t in ctx.type_map.values():
            for g in getattr(t, "functions", None) or ():
                if (g.metadata or {}).get("_claim_alloc") == "d":
                    # size, region, alignment: the disjoint term goes
                    assert len(g.body) == 4
                    g.body = g.body[:3]
    monkeypatch.setattr(bc_session, "_place_claims", no_disjoint)
    t = TESTS["mem.claim.disjoint.001"]
    seen = []
    for seed in t.seeds:
        out = tmp_path / str(seed)
        pssc_bc.run(t.sources, t.root, seed, str(out))
        seen += [l for l in (out / "log.txt").read_text().splitlines()
                 if "chk cl" in l]
    assert len(seen) == len(t.seeds), seen
    assert any("dis=0" in l for l in seen), seen
