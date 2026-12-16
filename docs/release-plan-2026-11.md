# Release plan: PSS-development work, 2026-11

Get the uncommitted PSS work in every repo committed and pushed, get CI green,
then cut releases. Three phases, done in order; each phase is complete for
every repo before the next starts.

1. **Commit and push** (dependency order, leaves first)
2. **Monitor CI and fix**
3. **Bump versions, tag, release** (dependency order again)

Rules that apply throughout:

- Nothing is pushed or tagged without the user's explicit go-ahead for that
  step. Commits are prepared and shown first.
- Forgejo is the origin. GitHub mirrors it about every 5 min. **A tag is the
  only thing that releases**; a branch push never publishes. The tag *is* the
  version (CI fails a tag that disagrees with the source).
- Which forge publishes a tag comes from `sync-policy.toml`
  (`git-sync release-authority <org>/<repo>`). Never edit a workflow to change it.
- No rebase or force-push to clear a sync conflict; merge on the Forgejo side.
- No host names or tailnet addresses in any tracked file (CI checks it).
- pssc's dev deps (`ivpm.yaml`) are fetched from **GitHub `main`** of each
  sibling. So pssc CI sees a dependency's change only after it is pushed *and*
  mirrored. Push leaves first and wait one sync cycle before pushing dependents.

## Inventory (surveyed 2026-11-24)

| Repo (org) | Branch | Dirty (M/D/??) | Unpushed | Last tag | Source version | Version source |
|---|---|---|---|---|---|---|
| pssc (psstools) | main | 171 M, 3 D, 91 ?? | 0 | v0.3.0 (+2 commits) | 0.3.0 | `src/pssc/__version__.py` BASE |
| pssparser (psstools) | master | 3 M | 0 | v3.6.0 (+1 commit) | tag-stamped | CI writes tag into BASE |
| pss-corpus (psstools) | main | 15 M, 43 ?? | 0 | none | checker 0.1.0 | not released |
| agent-skills-pss (psstools) | main | clean | **1** | v0.1.0 (+2) | tag-stamped | `__about__.py` placeholder |
| zuspec-ir-core | main | 17 M, 7 ?? | 0 | v0.3.0 (+9) | 0.3.0 | `__version__.py` BASE |
| zuspec-be-bc | main | 45 M, 43 ?? | 0 | v0.1.1 (+1) | 0.1.1 | `__version__.py` BASE |
| zuspec-be-py | main | 5 M, 1 ?? | 0 | v0.2.0 | 0.2.0 | `__version__.py` BASE |
| zuspec-rt-core | main | 1 M | 0 | v0.1.0 (+1) | 0.1.0 | `__version__.py` BASE |
| zuspec-rt-eng | main | 27 M, 2 ?? | 0 | v0.1.0 (+1) | 0.1.0 | `__version__.py` BASE |
| zuspec-solver | main | 3 M, 2 ?? | 0 | v0.1.1 | 0.1.1 | `__version__.py` BASE |
| dv-solve (fvutils) | main | 8 M, 3 ?? | 0 | v0.5.0 on GitHub/PyPI (Forgejo: v0.2.3) | 0.5.0 | `__version__.py` BASE |

Clean and in step with upstream, so out of scope: zuspec-be-sv, zuspec-be-sw,
zuspec-dataclasses, zuspec-synth, covsight(-core), dv-flow-*, pyastbuilder,
pytest-dfm, sphinx-*, svdep.

### Dependency order

```
level 0:  dv-solve   zuspec-ir-core   zuspec-rt-core   pssparser   pss-corpus
level 1:  zuspec-solver (ir-core, dv-solve)   zuspec-rt-eng (rt-core)   zuspec-be-py (ir-core)
level 2:  zuspec-be-bc (ir-core, solver, dv-solve, rt-core, rt-eng)
level 3:  pssc (pssparser, ir-core, be-py, be-sv, be-sw, be-bc, dv-solve)
level 4:  agent-skills-pss (its CLI reference is generated from `pssc --help`)
```

Push and release in this order. pss-corpus is a test dependency of pssc
(`tests/compliance`) and is pushed in level 0.

## Open questions (settle before Phase 3)

- [x] **dv-solve version.** Released through 0.5.0: GitHub has v0.2.5, v0.3.0,
      v0.4.0, v0.4.1 and v0.5.0, and PyPI has 0.5.0. Those tags are **missing
      on Forgejo** (origin stops at v0.2.3), so dv-solve releases from GitHub and
      the tags never synced back (`git-sync status`: `GH_NEW=5`). GitHub `main`
      also had one commit Forgejo lacked (`37d5929`, MSVC atomics), which
      doesn't overlap the uncommitted files. Local `main` was fast-forwarded
      to it (2026-11-24) and is now 1 ahead of Forgejo. The 1.0 push carries
      it. **Next release: 0.6.0** (bump BASE from 0.5.0).
      Every other in-scope repo is "all aligned" except pssparser (`GH_NEW=1`:
      the old tag v3.0.7 exists only on GitHub; no branch change to merge).
- [x] **Release authority: GitHub for all 11 repos** (`git-sync
      release-authority`, 2026-11-24). Ten take the default; pssparser has an
      explicit `github` entry. So watch the publish jobs in GitHub Actions.
      (The comment in pssc's `.forgejo/workflows/ci.yml` saying pssparser
      publishes from Forgejo is stale.) `git-sync` is at
      `/srv/forgejo/bin/git-sync` and is not on PATH.
- [x] **zuspec-be-py had no `.forgejo/workflows`.** Added
      `.forgejo/workflows/ci.yml`, a copy of zuspec-be-sv's delegation check
      (only the header differs). YAML parses, the internal-identifier grep is
      clean, and its delegation check passes locally. It goes in be-py's
      Phase 1 commit. After the push, confirm the repo's Actions unit is on
      (`has_actions`), or Forgejo ignores the file silently.
- [ ] **Which repos get a release.** Proposed below. pss-corpus is not
      released.
- [x] **C-in-simulator exploration: dropped for now.** It is not committed:
      leave `docs/design/be-bc-sim-interface-review.md` untracked (written
      after the exploration started, possibly by the other live session).
      `docs/design/be-bc-survey.md` (finished, M9 status) is committed.
- [x] **Deleted `src/pssc/share/sv/pssvm/*.sv`: intentional.** The SV
      package moved to zuspec-be-bc `share/sv` (`cli.sv_pssvm_dir`). The
      pssvm/sim tests (`test_pssvm_pkg`, `test_pssvm_shim`, `test_sv_vm_target`,
      `test_sim_tb`, `test_devenv_sim_channel`, sims included) pass once
      `completion_a.pss` is restored (see next item).
- [x] **`examples/op_model/tests/completion_a.pss`** had a stray edit (`uuu`,
      `transfer_single_start(cfg)!;`) that broke 14 tests. Reverted to HEAD
      2026-11-24 (user confirmed it was a mistake).

## Phase 1: Commit and push

For each repo, in dependency order:

1. `git status`: sort the untracked files into source/tests/docs, which are
   committed, and run output, scratch and repro, which are ignored or removed.
   In pssc check `pssunit-ctrf.json`, `repro/`, `node_modules`, the top-level
   `*.md` notes (`reg_mem_access.md`, `testing_and_debugging_pss.md`) and
   `pssc-debug.wp.md` (the packet file, probably not tracked).
2. Group the changes into a few coherent commits (by feature, not one blob).
   Show the user the proposed grouping and messages.
3. Run the repo's local test suite. Log to a file; report only pass/fail.
   For pssc: `pytest tests/unit`, `tests/progseq -k golden`, `tests/compliance`
   (the strict `expected/*.toml` lists must not drift).
4. Commit. **Push only on the user's go-ahead.**
5. After pushing each level, wait for the mirror (`git-sync status <org>/<repo>`)
   before pushing the next level.

| Step | Repo | Status |
|---|---|---|
| 1.0 | dv-solve | ✅ 60f34b2, 723b4cd pushed |
| 1.1 | zuspec-ir-core | ✅ 4 commits → 2023e46 pushed |
| 1.2 | zuspec-rt-core | ✅ 70f0297 pushed |
| 1.3 | pssparser | ✅ 8effb1b pushed (PSS137 float imports; marker text in 4 places still says no float, follow-up) |
| 1.4 | pss-corpus | ✅ 5 commits → 2e0083a pushed |
| 1.5 | zuspec-solver | ✅ 4c7bdac pushed |
| 1.6 | zuspec-rt-eng | ✅ e2cb90d pushed. 13 local fails in tests/test_events.py: C engine lacks defs/uses on stmt events |
| 1.7 | zuspec-be-py | ✅ 3 commits → 78433b9 pushed (incl. Forgejo workflow) |
| 1.8 | zuspec-be-bc | ✅ 6 commits → 35103ef pushed (589 passed) |
| 1.9 | pssc | ✅ 8 commits 840a1ce..e848916 + this status update, pushed. Local: unit 4924 pass / 3 fail (2 from this change: archived-note banner on be-bc-survey.md and pss-mock-executor.md; ast2ir.py:230 and bc_session.py:475/591 hand-kept IR field skip lists; 1 pre-existing: ir-core `Base.anchor` not in NON_CHILD_FIELDS). Golden fails are env-only (no package metadata → "(unknown version)"). Compliance: 212 op-model-py/sv fails, pre-existing at base (activity refusal → compile_error vs expected UNSUPPORTED) |
| 1.10 | agent-skills-pss (push only; 1 commit waiting) | ✅ pushed |

## Phase 2: Monitor CI and fix

Each repo runs CI on both forges. Watch both, because the Forgejo workflows are
not copies of the GitHub ones.

```bash
gh run list -R <org>/<repo> --branch main -L 3      # GitHub side
git-sync status <org>/<repo>                        # mirror aligned?
```

- Fix a failure in the repo that owns it, as a new commit (no amend or
  force-push once pushed), and push again in order. If a dependency's fix
  changes behaviour, re-run its dependents.
- A failure caused by a dependency that GitHub has not mirrored yet is a
  timing problem, not a defect. Re-run after the sync.
- Record each failure and its fix in the table.

| Repo | GitHub CI | Forgejo CI | Notes / fixes |
|---|---|---|---|
| dv-solve | ⏳ | ☐ | `Test` was already failing before (8f87fee, 38901d2) |
| zuspec-ir-core | ✅ | ☐ | |
| zuspec-rt-core | ✅ | ☐ | |
| pssparser | ⏳ | ☐ | |
| pss-corpus | n/a | ☐ | |
| zuspec-solver | ✅ | ☐ | |
| zuspec-rt-eng | ✅ | ☐ | (local test_events.py fails; not run in CI?) |
| zuspec-be-py | ✅ | ☐ (new delegation check; Actions unit not yet checked, needs an API token) | |
| zuspec-be-bc | ⏳ | ☐ | previous commit 0576baa already failed |
| pssc | ⏳ | ☐ | expect: 2 unit fails from this change + 212 compliance fails already present at base |
| agent-skills-pss | ✅ | ☐ | 1a18804 was already on Forgejo; the packages/ clone tracks a local checkout |

Exit criterion: every repo green on `main` on both forges.

## Phase 3: Bump versions and tag

In dependency order. Release a dependency, confirm it is on PyPI, and only
then release the next level, because each dependent's floor must name a
version that exists.

Per repo:

1. Set BASE in `__version__.py`. pssparser and agent-skills-pss skip this
   because the tag stamps their version.
2. Raise the dependency floors (`pyproject.toml` `dependencies`) to the
   versions just released, wherever the code needs the new features.
3. Add release notes or a changelog entry where the repo keeps one.
4. Commit as `Release X.Y.Z`. On the user's go-ahead, push and wait for CI to
   go green.
5. On the user's go-ahead, run `git tag vX.Y.Z && git push origin vX.Y.Z`.
6. Watch the publish job on the authoritative forge, then confirm
   `pip index versions <pkg>` shows the release.

Proposed versions (minor bump for feature work, patch for fixes; confirm):

| Repo | Now | Proposed | Floors to raise |
|---|---|---|---|
| dv-solve | 0.5.0 (released) | **0.6.0** | none |
| zuspec-ir-core | 0.3.0 | 0.4.0 (new pss_lower passes: icl, cones, infer, flow_checks, plan) | none |
| zuspec-rt-core | 0.1.0 | 0.1.1 | none |
| pssparser | 3.6.0 | 3.7.0 (action-declared functions, LINT412) | none |
| zuspec-solver | 0.1.1 | 0.1.2 or 0.2.0 (array inputs/rand) | ir-core, dv-solve |
| zuspec-rt-eng | 0.1.0 | 0.2.0 | rt-core |
| zuspec-be-py | 0.2.0 | 0.3.0 (coverage defs) | ir-core |
| zuspec-be-bc | 0.1.1 | 0.2.0 | ir-core, solver, rt-core, rt-eng, dv-solve |
| pssc | 0.3.0 | 0.4.0 | pssparser, ir-core, be-py, be-bc, dv-solve |
| agent-skills-pss | 0.1.0 | 0.2.0 (pssunit skill) | none |
| pss-corpus | none | not released | none |

| Step | Repo | Version | Tag pushed | On PyPI |
|---|---|---|---|---|
| 3.0 | dv-solve | 0.6.2 (v0.6.0 and v0.6.1 tagged, never published: macOS arm64 wheels failed, a retired runner label then a CMake test registration, fixed 2a88d93) | ✅ | ✅ |
| 3.1 | zuspec-ir-core | 0.4.0 (d37178d) | ✅ | ✅ |
| 3.2 | zuspec-rt-core | 0.2.0, not 0.1.1: new image sections (a36199d) | ✅ | ✅ |
| 3.3 | pssparser | 3.7.1 (3980f17): v3.7.0 (6a33be5) built but npm refused its token; publishing moved to npm trusted publishing (4f6b207) | ✅ | ✅ |
| 3.4 | zuspec-solver | 0.2.0 (dv-solve>=0.6.2: handle.py, array builder) | ✅ | ✅ |
| 3.5 | zuspec-rt-eng | 0.2.0 (ec0b200; rt-core>=0.2.0) | ✅ | ✅ |
| 3.6 | zuspec-be-py | 0.3.0 (c7d1053; ir-core>=0.4.0) | ✅ | ✅ |
| 3.6b | zuspec-be-sw | 0.2.2 (1d95c04): pssc needs deefeda; GCC 14 fix 0e7f440 | ✅ | ✅ |
| 3.7 | zuspec-be-bc | 0.2.0 | ✅ | ✅ |
| 3.8 | pssc | 0.4.1: v0.4.0 (b463d2c) failed the tag check, `BASE = ` written with spaces | ✅ | ✅ |
| 3.9 | agent-skills-pss | 0.2.0 (ef1df66: the pssunit CLI reference regenerated from pssc 0.4.1) | ✅ | ✅ |

zuspec-be-sv is not released: pssc's SV tests pass 446/446 against 0.2.0,
and be-sv HEAD would need ir-core 0.4.0 (2026-12-02 survey).

## Status

- 2026-11-24: Plan written from a survey of the working trees. Nothing
  committed, pushed or tagged.
- 2026-11-24: Open questions settled except the remaining version choices
  (dv-solve 0.6.0 agreed). zuspec-be-py Forgejo
  workflow added (uncommitted). completion_a.pss reverted. dv-solve
  fast-forwarded to GitHub main. Release authority is GitHub everywhere.
  Next: start 1.0.
- 2026-12-02: Phase 3 started (user: full chain, after pssc main b485eb9
  carried the detached-comment fixes). Re-survey: every repo clean and
  mirrored; GitHub red on dv-solve (Windows tests, being fixed on main by
  another session) and be-sw (GCC 14 on the runner; fixed, 0e7f440).
  Every package in the chain is needed by a dependent (survey of symbols
  used at HEAD vs each last tag); be-sw joins, be-sv does not.
- 2026-12-02: Published dv-solve 0.6.2, zuspec-ir-core 0.4.0, zuspec-rt-core
  0.2.0, pssparser 3.7.1, zuspec-solver 0.2.0, zuspec-rt-eng 0.2.0,
  zuspec-be-py 0.3.0, zuspec-be-sw 0.2.2, zuspec-be-bc 0.2.0. pssparser now
  publishes to npm by trusted publishing (no NPM_TOKEN). Floor check: pssc
  at its release commit, every dependency at its floor from PyPI (uv
  --resolution lowest-direct) plus the test extra, imported from the
  wheel: no floor or packaging failure; what failed needs covsight, the
  dev checkout's sibling paths, or was a test bug (fixed, 55c6f02).
  Open: pssc's coverage commands need covsight, which no extra declares.
- 2026-12-02: Phase 3 done. pssc 0.4.1 (370e8fc; v0.4.0 failed its tag
  check, nothing published) and agent-skills-pss 0.2.0 on PyPI. Every release of
  the chain is published; zuspec-be-sv stays 0.2.0.
- 2026-12-07: pssc 0.5.0 (fd16021, the C-engine release) was tagged and
  published before the op-model-py package branch merged (8a936cc), so the
  package layout is NOT in 0.5.0, although the merged release notes said
  it was. **pssc 0.6.0 carries it**: `BASE="0.6.0"`, the package notes moved
  under `## 0.6.0` (the 0.5.0 section is what shipped), the module escape
  hatch now goes in 0.7, and the `PyOpModelBackend` hooks are
  `since="0.6.0"` (code and `docs/override-surface.json`). Dependency
  floors are unchanged: every dependency is at its released tag with no
  commits since, and PyPI has each of them (checked 2026-12-07). No
  dependency release is needed. Also fixed a stale test
  (`test_other_op_model_targets_still_refuse_add_region`: op-model-c
  accepts add_region since 6871aee; CI does not run pytest, so it never
  surfaced). To release, after review: commit, then
  `git tag v0.6.0 && git push origin main v0.6.0`; GitHub publishes
  (release authority), watch its Actions run.
  Test run for 0.6.0 (tests/unit in six slices, the 6 GB session cgroup
  kills one process over the whole suite; tests/progseq `-k "golden or
  op_model_py or py_"`): everything passes except two pre-existing
  failures that also fail at v0.5.0 (fd16021) and the branch tip, so they
  are not from this change: `test_ir_types.py` expected a typedef in a
  component to be refused (translated since 4df076e; stale row removed
  here), and `test_sim_tb.py::test_sim_inferred_actions_match_standalone_dpi_native[shapes]`
  (the DPI-native run reports `write2 o.v=9` where the standalone run has
  8; added in e09c38f; open, not investigated). The untracked
  `py-reg-fields-plan.md` (in docs/design, never committed) fails `test_doc_references` until it
  gets the archived-note banner or an allow-list entry.
- 2026-12-11: pssc 0.7.0: `pssc build -o OUT` (PR #44, e002161);
  `--image` stays as a hidden, deprecated alias. The `--py-layout module`
  escape hatch is NOT removed, against the 0.6.0 notes; it moves to 0.8
  (release notes and progseq.rst updated). Gate for #44: the unit suite
  (one shard re-run per file under the 6 GB cgroup) and T1 probes pass;
  every compliance and unit failure also fails on main 427a479 with the
  same counts (most are `No module named 'z3'` in the packet venv). The
  hands-on labs 01 and 14 and the platform system cases pass on it.
- 2026-12-15: pssc 0.8.0 with pssparser 3.9.0, zuspec-ir-core 0.6.0,
  zuspec-be-sv 0.3.1 and zuspec-be-bc 0.4.0: language extensions
  (`--allow`, `[tool.pssc.language] allow`, override-fewer-params) and
  `replicate` on bc. The `--py-layout module` escape hatch is again NOT
  removed; it moves to 0.9. Gate: the full unit suite on parse-relax, 3873
  passed, the 18 failures all failing on main as well; progseq
  executor/golden 89 passed; be-bc unit 626 passed.
