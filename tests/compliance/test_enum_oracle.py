"""Enumeration oracle for bc's plans (activity design §9.3; F9.2).

For each tiny corpus model the checker lists every legal *structure* (the
type of each occurrence, the branch each select took, the inferred types;
not the order). bc then runs over many seeds, and

1. soundness: every run is legal (the checker's PASS), so its structure is
   one of the listed ones;
2. reachability: every listed structure is produced by some seed.

The spread over structures is printed (run with ``-s``), not gated.
"""
import collections
import os

import pytest

from conftest import CORPUS
from pss_corpus import PASS, check_run, discover
from pss_corpus.check import enumerate_structures

from adapters import pssc_bc

SEEDS = range(1, 41)

#: Models with structural choice, each <= 6 occurrences (generator:
#: the packet's notes m9a8b_gen.py).
MODELS = {
    "act.select.guard.enum.001": None,
    "flow.select.infer.enum.001": None,
    "flow.par.infer.enum.001": None,
    "resource.select.lock.enum.001": None,
}

#: Structures bc does not reach yet, by test id: {sorted type names: why}.
#: Strict both ways: one that starts being reached fails until removed.
UNREACHED = {
    "flow.par.infer.enum.001": {
        n: "by design: bc infers a producer inside its consumer's branch, so "
           "one buffer feeding both concurrent reads (legal, LRM 14.4) would "
           "need one branch to wait on another's inferred action (M9a8c)"
        for n in ("pss_top::read pss_top::read pss_top::w1",
                  "pss_top::read pss_top::read pss_top::w2")},
}

_BY_ID = {t.id: t for t in discover(os.path.join(CORPUS, "compliance"))}


def _params():
    for tid, why in MODELS.items():
        marks = [pytest.mark.xfail(strict=True, reason=why)] if why else []
        yield pytest.param(tid, marks=marks, id=tid)


def test_models_exist():
    assert not sorted(set(MODELS) - set(_BY_ID))


@pytest.mark.parametrize("tid", list(_params()))
def test_enum_oracle(tmp_path, tid):
    test = _BY_ID[tid]
    legal, cut = enumerate_structures(test, max_occ=6)
    assert not cut, f"{tid} is not tiny: runs longer than 6 occurrences"
    assert len(legal) > 1, f"{tid} has no structural choice"

    seen = collections.Counter()
    bad = []
    for seed in SEEDS:
        out = tmp_path / f"s{seed}"
        out.mkdir()
        pssc_bc.run(test.sources, test.root, seed, str(out))
        v = check_run(test, str(out), seed=seed)
        if v.verdict != PASS:
            bad.append(f"seed {seed}: {v.verdict}: {v.reason}")
            continue
        seen[v.structure] += 1

    print(f"\n{tid}: {len(legal)} legal structures, {len(SEEDS)} seeds")
    for key, order in legal.items():
        print(f"  {seen.get(key, 0):4d}  {' '.join(order)}")
    assert not bad, "illegal runs:\n" + "\n".join(bad)
    stray = set(seen) - set(legal)
    assert not stray, f"runs judged PASS outside the enumerated set: {stray}"
    known = UNREACHED.get(tid, {})
    missing = {" ".join(sorted(legal[k])) for k in legal if k not in seen}
    stale = sorted(set(known) - missing)
    assert not stale, f"now reached: remove from UNREACHED: {stale}"
    new = sorted(missing - set(known))
    assert not new, f"structures bc never reached in {len(SEEDS)} seeds: {new}"
