# PSS 3.1 feature list: plan, conventions and status

Goal: `docs/pss-features.md`, a user-facing list of every PSS 3.1 feature
(and the combinations that matter), each marked with what pssc supports and
the test that proves it, with LRM section references. Hand-curated; it
supersedes, for users, the generated probe page `docs/pss-feature-support.md`
(`scripts/lrm_sweep.py`, 2026-11-20, which only says "ran without error").

Source of truth for the language: `Portable_Test_Stimulus_Standard_v3.1.md`
(repo root; PDF conversion, no markdown headings -- find a clause with
`grep -n '^11\.3\.2 ' Portable_Test_Stimulus_Standard_v3.1.md`, and skip the
table of contents near the top, lines ~169-1000). The earlier audit used the
August public-review draft; check clause numbers against 3.1 final.

## Work items (one area file each, in this directory)

| Area file | LRM | Status |
|---|---|---|
| `a-lexical-types.md` | 4, 7 (incl. 7.13), 10 | done (173 rows) |
| `b-expressions.md` | 8 | done (2026-12-01) |
| `c-model-structure.md` | 9, 12, 17, 18, 19 | done (156 rows) |
| `d-activities.md` | 11 | done 2026-12-01 (111 rows) |
| `e-constraints-inference.md` | 13, 14 | done (153 rows) |
| `f-coverage.md` | 15, 16 | done (108 rows) |
| `g-exec-functions-proc.md` | 20 | done 2026-12-01 (127 rows) |
| `h-core-library.md` | 21.1-21.9, Annex C.1/C.2/C.4 | done (92 rows) |
| `i-memory-registers.md` | 21.10-21.14, Annex C.3 | done 2026-12-01 |
| assemble `docs/pss-features.md` | all | done (`assemble.py`, 1166 rows) |

## Columns

- **bc** -- the stimulus engine: `pssc test` / the compiled image run by the
  Python VM (pyvm). This is the full-language back end.
- **op-model** -- the operation-model PROFILE (targets op-model-c, -cpp, -py,
  -sv): a component tree's functions, procedural code, registers, memory and
  exported actions turned into a callable API. It deliberately does not cover
  activities, randomization, flow objects, resources, inference or coverage;
  those rows are `n/a` here, never `no`. Write one cell as `yes` when all four
  agree, else per target, e.g. `C, C++, Py: yes; SV: refused`.

The native C engine is NOT tracked (owner, 2026-12-01): it is to be aligned
with pyvm later and is not an independent implementation, so it gets no
column and no Notes. The legacy style targets (c-host, sv-native, sv-dpi,
python) get no column either.

## Status words (exactly these)

| Word | Meaning |
|---|---|
| `yes` | Supported; a named test checks the BEHAVIOUR (a trace, a value, a corpus PASS), not just that it compiled |
| `partial` | Some forms supported (tested); Notes say which forms are not |
| `refused` | Rejected with a located diagnostic, and a test checks the refusal |
| `no` | Not supported and not cleanly refused (crash, unlocated error, silently dropped) |
| `untested` | Appears to work (accepted, lowered) but no test checks behaviour |
| `n/a` | Not part of that column's profile, or nothing to execute (pure declaration) |

Front-end-only features (parsing, name resolution, compile-time checks) are
`yes` on every applicable column when the front end handles them and a test
shows it.

## Evidence rules

- Every `yes`/`partial`/`refused` cites at least one test, as
  `path/to/test_x.py::test_name` (repo-relative), a matrix case
  (`tests/progseq/matrix/test_m_<area>.py::<case>`), or a corpus test id
  (`act.atomic.body.001`). VERIFY each cited name exists (grep). Never cite a
  test you did not find.
- Corpus: `corpus-index.tsv` here lists all 197 executable-tier tests with LRM
  clauses, features tested, and the verdict per back end (bc, bc-sim,
  op-model-py, op-model-sv; PASS or the expected-list entry). bc passes all of
  them. There is no op-model-c/cpp corpus run.
- Matrix: `tests/progseq/matrix/` runs constructs on op-model c/cpp/py/sv and
  pyvm/native; a case's expectation may be a strict xfail or `Refused(...)`.
  `matrix-coverage.txt` counts MAPPED sub-constructs, which includes
  refusals and `coverage.yaml` dispositions (`open` = not proved). Read the
  case, not the count.
- Earlier audit: `docs/design/construct-test-audit/01-lrm-inventory.md`
  (sub-construct IDs DT-*, EX-*, FN-*, ST-*, LIB-*, ...) and catalogs 02-06.
  Reuse those IDs where a row matches; give new rows IDs of the same shape
  (area prefix + `.n`).
- Status ledger `docs/design/full-pss-implementation-plan.md` §0/§1 is a
  2026-11-20 snapshot; much has landed since (M9). Trust tests over it.
- Located refusals: `tests/progseq/matrix/test_m_refusals.py`,
  `test_m_neg.py`, `tests/unit/test_located_errors.py`,
  `tests/unit/integration/test_flow_refusals.py`, registries
  (`test_activity_registry.py`, `test_type_body_registry.py`,
  `test_constraint_stmt_registry.py`, `tests/unit/ir/test_ir_kind_registry.py`).
- When unsure whether something works, you MAY run ONE targeted test or a tiny
  probe (`direnv exec . python -m pytest -q path::name > LOG 2>&1`, log in the
  scratchpad, read `tail`). No suite-wide runs, no simulator builds.
  `pssc test`/`pssc run` on a probe .pss in your scratchpad is fine.

## Area file format

```
## <LRM clause> <Title>          (one section per LRM clause, 2nd/3rd level)

| ID | Feature | LRM | bc | op-model | Evidence | Notes |
|---|---|---|---|---|---|---|
```

Feature = one user-recognisable construct or rule (e.g. "`replicate` with an
iteration label", "`soft` constraint priority"), not a grammar production.
Include the 3.1 NEW features from the LRM's front-matter list explicitly.
After the per-clause tables add `### Combinations` for interactions the LRM or
the corpus treats as distinct (e.g. resources x `replicate` x `select`,
inference x stream x `schedule`), with the same columns. End with
`### Gaps` -- a short bullet list of the `no`/`untested` rows and any
evidence you could not find.

## Status log

- 2026-12-01: plan written; corpus-index.tsv and matrix-coverage.txt generated.
- 2026-12-01: e-constraints-inference.md written (153 rows; bc: 109 yes, 3 partial, 9 refused, 20 untested, 12 no).
- 2026-12-01: a-lexical-types.md written (173 rows; citations verified by script; probes noted as such).
- 2026-12-01: c-model-structure.md written (156 rows; bc: 107 yes, 7 partial, 2 refused, 16 no, 21 untested, 3 n/a).
- 2026-12-01: all areas in. Reconciled: CS.25 (`unique` slice) is `no` -- a
  re-run reproduced duplicates (seeds 1, 5), agreeing with EX-IN.12. Evidence
  paths expanded to repo-relative; 2305 citations re-verified (each `test_*`
  is a `def`; matrix cases and corpus ids exist). Duplicate ids renamed
  (ST-RAND.1s in e, ST-CIF.1p in g). The "bc in SV" corpus lane is the C
  engine over DPI-C; test_sim_tb also runs pyvm in the bench.
- Assembled `docs/pss-features.md` (`python docs/design/pss-features-work/assemble.py`);
  linked from `docs/index.rst`. Doc tests pass.
- Follow-ups found (not done): `coverage.yaml` IP-61/IP-98/EXEC-KIND.12 are
  stale (bc runs `super;`/`executor()`); `docs/randomization.rst` says
  `unique` over arrays is unsupported; `docs/coverage.rst` claims open
  ranges work; `pssc run` refuses floats that `pssc test` accepts; the
  `docs/pss-feature-support.md` sweep page (2026-11-20) is stale.
- 2026-12-01: owner: focus on bc's Python interpreter; the C engine is to be
  aligned later, not tracked as its own implementation. Dropped the
  "bc in SV" column (it was mostly the C engine over DPI-C) and every
  C-engine/bc-sim remark from Notes and Evidence (originals kept in the
  scratchpad only; 10 notes that lost unrelated text were restored by hand).
  Area preambles still describe the old column; assemble.py drops them.
