"""T-G1: release bytecode is unchanged by the debug work.

Every compliance and construct-matrix model, lowered in release, must give the
same ``.zbc`` bytes as ``data/release_zbc_sha256.json`` (see ``release_zbc``).
The snapshot was taken with zuspec-be-bc and zuspec-ir-core at their HEAD; the
only difference from those images is the ENTRY section (kind 16) every image
now carries, the COMP section (kind 21) of each model with components, and the
MSG section (kind 22) of each model with messages or strings, and the IMPORT
section (kind 26) of each model with imports, and the ACT section (kind 27) of
each model with activations (P4.10a). Format 2.0 (pssvm plan step 4)
renumbered the ``pss`` opcodes, set the header's extension bits and added the
API, CLASS and ROOT sections and the IMPORT signatures; the snapshot was
retaken then, after checking that every model decodes to the same coroutines,
code (by opcode name), entries and tables as before. pssvm plan step 8a
added each import's declared ``params``/``returns`` to its IMPORT signature
and an enum's name to its descriptor; retaken after checking that, with
those two left out, all 688 models give the old bytes. The compliance
models were then read through absolute paths, which 185 images name, so
the snapshot held only in the checkout it was taken in; they are read
relative to the corpus now, retaken after checking that two checkouts at
different paths give the same hashes, and that the old way reproduced the
old snapshot in the checkout it came from. Two models were retaken when
value-returning target imports became blocking: apart from checksums, only
each import's blocking flag differs. Regenerate only for an
intentional change to release bytecode::

    PYTHONPATH=./src python tests/unit/release_zbc.py --write
"""
import json

import pytest

from . import release_zbc


@pytest.mark.slow
@pytest.mark.golden
def test_release_zbc_unchanged():
    with open(release_zbc.SNAPSHOT) as fp:
        want = json.load(fp)
    got = release_zbc.collect()
    assert sorted(got) == sorted(want), "models added or removed: regenerate the snapshot"
    moved = sorted(k for k in want if got[k] != want[k])
    assert not moved, f"release .zbc changed for {len(moved)} models: {moved[:10]}"
