# op-model-py as a package, with register objects: implementation, test and documentation plan

Source: `request.md` (repo root, untracked, received 2026-12-04), items PY1–PY9.
Base: pssc `1c46eff` (0.4.1 + 14 commits). The request's line references were
checked against HEAD. They all hold, except that `call_fold = call_structural`
is now at `lower_progseq.py:2315` and `_group_call` spans 2317–2350.

**Vocabulary rule** (user, 2026-10-21, carried over from
`hal-plugin-requests-plan.md`): everything pssc ships or tests uses generic
names. The request's model names, its target name and its HAL/block names must
not appear in pssc tests, docs, examples or commit messages. `request.md` stays
untracked. Its `examples/amd_hal/write.pss` is not in this repo. Phase 1 writes
an equivalent generic model.

**Commit policy** (user, 2026-12-04, at handoff). Incremental local commits
are authorised: one or more per phase, each with the suites green and the
status table updated in the same commit. **No pushes, no tags.** The user
handles push and release mechanics.

## Status

| Phase | Content | State |
|-------|---------|-------|
| 0 | Rulings R-PY1..R-PY8 (§2) | **assumed as recommended** (handed off 2026-12-04 without explicit rulings). Version 0.5.0 assumed |
| 1 | Groundwork: golden version normalisation, manifest paths, the public loader, section keys | **done**: 1.1–1.5. progseq 3706 pass, only the 11 baseline failures; unit: only the baseline failures (below) |
| 2 | PY2a: the runtime becomes a package source (`share/py/_rt/`), helpers single-sourced; legacy output byte-identical | **done**: 2.1–2.3. `_rt` has `_bus`, `_chan`, `aio` (async channel is `AsyncChan1`), `errors`, `fmt`, `ints`, `strs`, `values`; `targets/py/pss_{format,int,str}.py` import from it. `errors`/`values` are copies of the backend's inline text with public names (not yet single-sourced; phase 3 decides). Inline text and goldens unchanged; progseq only the 11 baseline failures |
| 3 | PY1 + PY2b: package layout, `_rt` installed, `--py-layout`, module hook, stale-file removal | **done**: 3.1 done (options, combination checks, `abi_settings`); 3.2a done (`package_modules` is the one file list `generate`/`sections` use; module layout = one entry, output unchanged; relpaths outside the output refused); 3.2b done (package layout writes `__init__.py`, `py.typed`, `types.py`, `regs/`, `api.py`, `functions.py`, `executors.py`; imports decided per file by `targets/py/pkg_imports.py`, bodies keep the legacy helper spellings and import `_rt` public names under them); 3.2c done (one module per component class, named by `naming.component_modules`, base before derived and children before parents, so each imports its base and sub-components at run time); 3.3 done (`naming.package_name`, `component_module(s)`, `regs_module`). 3.4 done (`package_modules`, `insert_module`, `init_exports` published as provisional 0.5.0 in `docs/override-surface.json`; `insert_module` raises on an unknown anchor or a duplicate path). 3.5a done (`--py-layout package` accepted; `install_core` copies `share/py/_rt/*` to `<pkg>/_rt/` via the new `OpModelTarget.core_source` dest-to-source map, flat targets unchanged; `aio.py` copied in the sync form too, since `_rt/__init__` imports it; list is `PyProgSeqTarget.RT_FILES`). 3.5b done: `package` is the default (`PyProgSeqTarget.default_py_layout`); tests of the legacy single module pass `py_layout="module"`, the trace harness defaults to it; goldens renamed `py-legacy`/`py-legacy-async` (`--py-layout module --py-reg-api methods`; package goldens still to add in 3.8); pssvm's `gen-py` engine and the compliance adapter load either layout; the manifest's `settings` now carries `py_layout`/`py_reg_api`/`py_await`. 3.6 done: after writing, `py_progseq_tgt.remove_stale` deletes files under `<out>/<pkg>/` this run did not write (read-only ones too; `__pycache__/` and anything outside the package left alone) and the folders that leaves empty; package layout only (`--no-core-copy` is already refused there). 3.7 done: `sections()` keys are `<pkg>/<relpath>:<section>` over `package_modules` (module layout keeps `<mod>.py:<section>`); a test checks they name every written file. 3.8 done: goldens `py-default`/`py-async` hold the package tree (`wb_dma/`, 17 files; the nine `_rt/*` files recorded as pointers to `share/py/_rt/`); `golden_util._share_origin` matches by path (package folder dropped), not basename |
| 4 | PY3: `reg_layout.group_layout` / `reachable_group_types` | **done**: `GroupChild`, `group_layout` (memoised per dtype by weak reference; wider-than-64 refused naming `<group>.<reg>`), `reachable_group_types` (children first, once each); `collect_accessors` is now a path walk over the same per-type layout (`_layout`, `_comp_groups`), goldens unchanged. Q4: an offset is a function of the group type, instance name and index (`_OffsetEval` sees nothing else), stated on `GroupChild`. Tests `tests/unit/test_group_layout.py` (equivalence over wb_dma, the small model, `py_two_groups`, `offset_fold`, the HAL fixture; the compliance corpus is not in the sweep). One behaviour change: with several unfoldable offsets, the first reported may now be an outer sibling rather than the first in depth-first order |
| 5 | PY4: register object model in `_rt`; generated group classes | done (5.1, 5.2a, 5.2b) |
| 6 | PY5 + PY6 + PY7: lowering to objects, constructors, import demand; `--py-reg-api` | done (6.1-6.6; 6.4: `ImportDemand`, cross-checked against the text scan) |
| 7 | Acceptance: traffic differential, two-package coexistence, perf bench, compliance in both forms | done (7.4: `scripts/bench_py_regs.py`, `py-package-reg-objects-bench.md`, BoundReg kept per group; `test_op_model_py_traffic_equiv.py`; compliance parametrised over layout; files == manifest in test_manifest; v0.4.1 worktree run not done) |
| 8 | Docs, release notes, version bump (no tag or push) | done: 8.1 user docs and docstrings, 8.2 fixture plugin `op-model-acme-py` and the custom-generator-styles subsection quoting it, 8.3 release notes, 8.4 version bump. **Renumbered to 0.6.0 (2026-12-07):** v0.5.0 was tagged and published from `fd16021` (the C-engine release) before this work merged, so the package layout ships in 0.6.0 and the module escape hatch is removed in 0.7 |
| 9 | Reply to the requester (`request-reply.md`, repo root, untracked) | not started |

Each phase ends with these suites green, and their counts recorded here:
`tests/unit`, `tests/progseq` (goldens as stated per phase), and from phase 3 on
`tests/compliance -k op_model_py`.

---

## 1. Findings, per request

Key: **OK** means the claim holds. **Corrected** means the code differs from the
claim, and the note says how. **Gap** means the request misses something the
plan must handle.

| Id | Verdict | Notes |
|----|---------|-------|
| PY1 | OK + gaps | `module_sections()` (`backend.py:148-169`) has 12 sections: banner, runtime_imports, import_api, api_types, value_types, formatting, integers, strings, errors, functions, executors, components. **Gaps:** (a) the Protocol depends on the rendered components text, which is memoised, so `api.py` can only be produced after the components. Keep that ordering in `package_modules`. (b) `manifest.py:346-351` writes `files[].name` as the *basename* and decides the runtime role by basename, so several `__init__.py` files collide. (c) `pssc.testing._file_texts` keys by basename, and `_section_name` strips everything up to the first `:`. Section names like `imports` repeat in every module, so `assert_differs_from_baseline` would conflate them. (d) `pssc.testing.gen_py._load` (~171-188) and `tests/compliance/adapters/pssc_op_model_py.py:96-108`, `trace_harness._run_py` (138-165), `test_numbered_reg_members.py:112`, `test_group_binding.py:280-288` and `test_op_model_py_executors.py:473` all assume exactly one generated `.py` beside `pssc_rt.py`. (e) A component module name can collide with `api`, `types`, `functions`, `executors`, `regs` or `_rt`. The request only addresses PSS *package* names. (f) The module docstring (`backend.py:1-24`) argues for one file and must be rewritten. |
| PY2 | OK + gaps | Helpers: `_RegValue` (`lower_reg_model.py:33`, always emitted), `_Struct` + `_pss_copy_list` (`lower_api_types.py:82`), errors (`backend.py:93-115`), `_pss_fmt` (the `inline:` region of `targets/py/pss_format.py:33-147`, stdlib only), `pss_int`/`pss_str` (`HELPERS`, emitted via `inspect.getsource`). Inclusion is decided by substring scans of the body text (`_bodies_text`, `backend.py:415`). **Gaps:** (a) `pssc_rt_async.py:25,52` imports `pssc_rt` absolutely, so it must become relative. (b) `golden_util._share_origin` matches shipped files by basename, and `_rt/__init__.py` would be ambiguous. (c) `--no-core-copy` (`op_model.py:975`, set by dv-flow's `core_copy` param, `dvflow/build.py:78-120`) means nothing once the runtime is part of the package (R-PY6). |
| PY3 | OK; Q4 answered | `collect_accessors` (`reg_layout.py:194-256`) folds `scalar_offset`/`array_base_stride` (`progseq_model.py:573/549`). **Q4: an offset cannot depend on the path.** `_OffsetEval` (`progseq_model.py:613-764`) evaluates only `return`, `if`-chains, `match` and `pass` over constants, the instance-name parameter and the index. It refuses field reads, calls, locals and loops (`_refuse` :653, `_affine` :514). The `offset_map` fallback is per type. `_NAME_INDEX` caches per node. `_fold_group` (`lower_progseq.py:1054`) already relies on this. A template specialisation is its own dtype, so "type" means the specialisation. |
| PY4 | OK + gaps | **Corrected:** a call to a method a register's direction forbids is *not* refused at generation time today, except for the masked forms (`reg_rmw.py:496`). The method is simply missing, so the call fails at run time with `AttributeError`. The objects form keeps that behaviour (descriptor-level `AttributeError`). Gate-level refusal is a separate improvement, not in scope. **Gap:** `naming.RESERVED` is shared with every other `mangle` use. Adding `read`/`write`/`addr`… to it would rename component fields in the legacy form and break acceptance 4. Use a separate reserved set for group attributes (§3 phase 5). |
| PY5 | OK | `_reg_call` (`lower_progseq.py:1139-1206`) already walks the chain (`_chain` :1116) through sub-components. The index list is flattened, so the objects form puts each subscript on its own segment. Width conversion is `convert_to(a, int(value_bits))`, unchanged. |
| PY6 | OK + correction | `_bind_groups` (`backend.py:1117`) handles scalar groups only. **Corrected:** component-level *arrays* of groups are not supported today. `collect_accessors` asks the component for `get_offset_of_instance_array`, which components do not declare, and raises `OffsetFoldError`. `_group_call` and `reg_fields` ignore arrays. The plan keeps them refused, with a located refusal on the Python target (a test pins it). Supporting them is out of scope (R-PY7). |
| PY7 | OK + correction | `_SEAM_CALL` (`lower_import_api.py:45`) scans the components text. **Correction to the request's rule:** today every reachable register's accessors are in the text, whether or not a body calls them, so the Protocol lists `read<N>`/`write<N>` for every register *the API exposes*. Under objects a user can still call `hal.g.R.write(...)` by hand, so the demand must be "primitives of every exposed register, by direction" plus the imports the bodies call. Bodies alone are not enough. Under that rule, "only reads 16-bit registers" means "all 16-bit registers are READONLY". **Gap:** the executors section has the same text-scan dependency. `_PssDefaultExecutor` defines only primitives found as `._pss_xtr.p(` / `super().p(` (`backend.py:424`), so it needs the demand set too. |
| PY8 | OK | Options are added in `PyProgSeqTarget.add_args` (`py_progseq_tgt.py:187-206`) and passed through `backend_for` (:243). The target has no `abi_settings()` override yet. Add one (layout and reg-api change the API's shape). |
| PY9 | OK | Version lives in `src/pssc/__version__.py` (`BASE`). `docs/release-notes.md` has no unreleased heading yet. |

Other facts the plan relies on:

- The golden store already handles trees (`build_manifest`, `write_golden` `mkdir(parents=True)`).
- `_VERSION_RE` (`golden_util.py:177`) matches `Generated by pssc ` with a capital G. The py banner says `generated by pssc 0.4.1`, so **the version is baked into the py goldens** and the 0.5.0 bump alone would change them.
- No checked-in model has more than ~9 registers. `test_large_offset_match._bank(n)` (:38) generates an n-register bank and is the base for the perf model.
- `PyOpModelBackend` is not a published override surface. The module hook PY1 asks for is the first need for one.
- `custom-generator-styles.md` quotes `py_progseq_tgt.py` verbatim (lines ~766, 896, 1066, including `core_file_names`), and `test_doc_examples.py` holds the quotes to the source.

---

## 2. Rulings needed (phase 0)

Each ruling has a recommendation. The recommendation stands if the user does
not rule otherwise.

| Id | Question | Recommendation |
|----|----------|----------------|
| R-PY1 (Q1) | Clean break, or keep 0.4.1's form? | **Keep it for one release** as `--py-layout module --py-reg-api methods`, byte-identical, and deprecated in the 0.5.0 notes. It costs little: it is today's code path, frozen. It also gives an in-tree baseline for the traffic differential (phase 7). Remove it in 0.6. |
| R-PY2 | Which option combinations? | Support exactly two: `package+objects` (default) and `module+methods` (legacy). **Refuse** `module+objects` and `package+methods` with a clear message. Each extra combination doubles the golden and differential matrix for no named user. The request permits refusing `package+methods`. `module+objects` would need the runtime beside the module under a top-level name, which is the collision PY1 removes. `package+methods` exists only transiently on the branch, between phases 3 and 6. |
| R-PY3 (Q2) | `regs/` module granularity | **One module per PSS package**, as proposed. Nested packages `a::b` become `regs/a__b.py` (`__` cannot come from one `::`-free PSS identifier pair, so it cannot collide with `a_b`). Global scope goes in `regs/_global.py`. |
| R-PY4 (Q3) | `BoundReg.modify(**fields)` in `_rt`? | **No.** It is not PSS semantics, generated bodies would not use it, and it would be published API on every model. Leave it to the downstream `plato.py`. |
| R-PY5 (Q5) | Sub-group object: cached or per reach? | **Cached, with a derived base.** A child `RegGroup` is created on first reach and stored on the parent instance. Its `_pss_base` is a property, `parent._pss_base + offset (+ i*stride)`, so a parent `set_handle` is seen with no invalidation. A child's own `set_handle` is refused: PSS binds a handle on the group a component holds, and the gate's binding table never binds a nested group. Only `BoundReg` is per access. Measure it in phase 7. |
| R-PY6 | `--no-core-copy` under the package layout | **Error** under `--py-layout package`. `_rt` is part of the package, and an import that cannot work should not be produced. dv-flow's `core_copy: false` raises the same error for op-model-py. Legacy layout keeps today's meaning. |
| R-PY7 | Component-level group arrays (PY6 bullet) | **Out of scope; stay refused**, with a located refusal test on op-model-py. Today's code never supported them (§1 PY6). Add to `future-projects.md`. |
| R-PY8 | Publish the module hook on `PyOpModelBackend` | **Yes, provisional.** Mark `package_modules`, `insert_module` and `init_exports` with `@overridable(since="0.5.0", stability="provisional")` and add them to `docs/override-surface.json` (the second, human edit). Docs say publishing is "a manifest edit when an extension actually needs it", and this request is that need. The rest of the class stays unpublished. |

Also to confirm with the user (no recommendation needed): the release number is
**0.5.0** (an output-breaking default change).

---

## 3. Phased plan

### Phase 1: groundwork (no output change)

Goal: every consumer of op-model-py output stops assuming one module, before the
output changes. Goldens stay byte-identical, except for the one normalisation in
1.1.

1.1 **Golden version normalisation.** Make `_VERSION_RE` case-insensitive
   (`[Gg]enerated by pssc `), so the py banner's version becomes `<VERSION>`.
   Rewrite the two py goldens through `scripts/regen_golden.py py-default
   py-async`. The diff must be exactly the banner line in `wb_dma.py`. Review
   that, and nothing else. This is a mechanism fix, so regeneration is
   legitimate (AGENTS.md "Golden snapshots").

1.2 **Manifest file paths.** `targets/manifest.py` `files[]`: `name` becomes
   the path relative to the output directory (posix). Flat targets (C, C++,
   SV) produce identical manifests. The `runtime` role is decided by
   relative-path membership in the target's runtime set, not by basename. Not a
   `VERSION` bump: no existing reader of a flat target sees a difference
   (manifest.py's rule). Document it in `docs/op-model-manifest.md` (phase 8).

1.3 **Public loader.** Add `pssc.testing.load_py_model(out_dir, manifest=None)
   -> module` to `src/pssc/testing/`. It finds the generated top-level module
   or package from the manifest (or, without one, the single non-runtime entry
   in `out_dir`), imports it in isolation (a fresh `sys.modules` key, `out_dir`
   prepended to `sys.path` and restored afterwards) and returns it. Also add
   `load_py_runtime(out_dir)`, which returns `pssc_rt` (legacy) or `<pkg>._rt`.
   Port to it: `testing/gen_py._load`, `trace_harness._run_py`, the compliance
   adapter (:96-108), `test_numbered_reg_members.py:112`,
   `test_group_binding.py:280-288`, `test_manifest.py:238-245`, and every
   `tests/progseq/test_op_model_py*.py` that imports `pssc_rt` or the module by
   name (sweep: `grep -rln "pssc_rt\|import pss_top\|import dma_engine"
   tests/`). Tests that grep text (`test_group_binding.py:254-266`,
   `test_op_model_py_executors.py:473`) read every file under the package
   instead of one named file. This is what lets phases 3–6 change the layout
   without touching ~47 test files again.

1.4 **Section keys.** `pssc.testing._file_texts` keys by relative path.
   `diff_from_baseline`/`assert_differs_from_baseline` compare on the full
   `"<relpath>:<section>"` key. `expect_changed` accepts either a full key or a
   bare section name. A bare name that matches more than one key raises an
   error naming the candidates. C/SV fixtures (flat) behave as before. Unit
   test: an ambiguous bare name raises, and a full key works.

1.5 **Generic small model** `tests/progseq/data/py_two_groups.pss`: two groups
   of one register each, a constructor taking two handles, and two exported
   functions, one of which calls a helper with `v + 1`. It mirrors the
   request's example shape with generic names. It is used by phases 3–6 as the
   readable fixture.

Tests: all suites green. Goldens differ from HEAD only by 1.1's banner line.

#### Phase 1 notes

- Baseline at `1c46eff` in this checkout, before any change: `tests/progseq`
  has 11 failures (body walker, C seam version header, emitter kind registry
  x2, large if chain x2, large offset match, numbered reg members manifest
  [pyvm], op-model order x2, py structs add-region); `tests/unit` has
  `ir/test_ir_types.py::...[typedef bit[8] b_t;...]`. They are not this work's;
  "green" below means "no failure beyond these".
- 1.1: the regen diff was exactly the banner line in both py goldens.
- 1.2: `manifest.build(..., out_dir=)`; `OpModelTarget.emit_manifest` passes
  `model.out_dir`. Without `out_dir` names stay basenames.
- 1.3: `src/pssc/testing/py_model.py`: `load_py_model(out_dir, manifest=None)`,
  `load_py_runtime(out_dir=None, *, model=None, which="sync"|"async")`,
  `py_source_texts(out_dir)` (all exported from `pssc.testing`). The loader
  imports under a fresh `_pssc_gen_<n>_<stem>` name, also loads the runtime
  files present (so `load_py_runtime(model=m)` works even when the module
  does not import it), and restores `sys.modules["pssc_rt*"]` and
  `sys.path`. `testing/gen_py._load` uses it. Unit test:
  `tests/unit/test_py_model_loader.py`.
- 1.3 ports: the compliance adapter, `trace_harness._run_py`, 15 progseq
  `test_op_model_py*`/entry/forward/if-chain/manifest/param-shadow files and
  3 unit files (`test_group_binding`, `test_pssunit_optrace`,
  `test_pssunit_vm`) load through `load_py_model`/`load_py_runtime`; text greps
  use `py_source_texts`. No port needed: the SV tests (`test_sv_*`,
  `test_wb_dma_hooks`; `import ..._pkg::*` is SystemVerilog), `dvflow`
  (names `pss_top` only as a root), `test_numbered_reg_members` (goes through
  `trace_harness`). progseq: the same 11 baseline failures;
  `tests/compliance -k op_model_py`: 89 pass, 1 fails without `z3` installed
  (`proc.repeat.index.001`, environment, also before the port).
- 1.4: `_file_texts` keys whole files by path in the output folder. A bare
  `expect_changed` name keeps its old meaning in flat output: `"impl"` names
  that section in every file. C relies on this (`banner`, `includes`, `impl`
  are in both `.h` and `.c`). Once a matching key is inside a folder (package
  output), a bare name that matches more than one key raises `ValueError`
  naming the full keys. Unit test: `tests/unit/test_section_keys.py`.
- 1.5: `tests/progseq/data/py_two_groups.pss`, run by
  `tests/progseq/test_py_two_groups.py` (today's single-module output).
- 1.6: also baseline in `tests/unit`, not this work's:
  `test_style_discovery.py` x5 fail when run after the first half of the unit
  files and pass alone (order-dependent; same at `1c46eff`).
  `test_doc_references` needed this plan on its allow-list of live notes.

### Phase 2: PY2a, the runtime as a package source (no output change)

2.1 Create `src/pssc/share/py/_rt/`, stdlib only and with no module-level
   mutable state:
   - `__init__.py`: re-exports the public names, with `__all__`.
   - `_bus.py`: `MemoryBus`, `check_import_api` (moved from `pssc_rt.py`).
   - `_chan.py`: `Chan1`, `ChannelEmpty`, `ChannelFull`.
   - `values.py`: `RegValue` (from `_VALUE_BASE`), `Struct`, `copy_list` (from `_STRUCT_BASE`).
   - `errors.py`: `PssError`, `PssFatal`, `pss_error`, `pss_fatal`.
   - `fmt.py`: **the single source** of `_pss_fmt` and its helpers. Move the
     `inline:` region of `targets/py/pss_format.py` here verbatim.
     `pss_format.py` then imports `_pss_parse` etc. from
     `pssc.share.py._rt.fmt` for its generator-side checks, and
     `inline_source()` reads this file's text. That keeps one source, and the
     legacy inline output stays byte-identical.
   - `ints.py` / `strs.py`: likewise the single source of the `pss_int` /
     `pss_str` helper functions. `targets/py/pss_int.py` and `pss_str.py`
     keep `HELPERS` and `inline_source(names)`, now reading these files.
   - `aio.py`: the async runtime (`AsyncMemoryBus` and the async channel),
     importing relatively (`from ._bus import ...`). This fixes the absolute
     `from pssc_rt import` at `pssc_rt_async.py:25,52`.

   Public names have no leading underscore. Underscored names are private to
   the runtime. **Name decision for the runtime-private aliases the generated
   code imports:** generated code imports public names only (`RegValue`,
   `Struct`, `pss_fmt`, `pss_error`…). The leading-underscore spellings belong
   to the legacy inline form only.

2.2 Keep `share/py/pssc_rt.py` and `pssc_rt_async.py` byte-identical for the
   legacy layout. They are what the legacy goldens point to. Add a unit test
   that both are behaviourally equivalent to `_rt` (same `__all__`
   behaviour on a scripted `MemoryBus` run), so the two copies cannot drift
   silently until 0.6 removes the legacy form.

2.3 Make `pssc.share.py._rt` importable from pssc (package data plus
   `__init__.py`). Check `pyproject.toml` package-data globs include
   `share/py/_rt/*.py`.

Tests:
- `tests/unit/test_py_rt.py`: `_rt` imports with only its own directory on the
  path, in a subprocess with `-I` and no pssc. A test asserts that `_rt`
  imports only stdlib modules (`sys.stdlib_module_names`).
- The legacy goldens are unchanged. That proves the single-sourcing kept the
  inline text.
- `test_fmt_d_unsigned.py` and the format checks still pass.

### Phase 3: PY1 + PY2b, package layout

3.1 **Options.** Add `--py-layout {package,module}` (default `package`) and
   `--py-reg-api {objects,methods}` (default `objects`, though it does not
   take effect until phase 6) in `add_args`, and pass them through
   `backend_for`. Combination check per R-PY2. **Transitional:** until phase 6
   lands, `package` renders flat accessor methods. The `package+methods`
   refusal is switched on in phase 6. Add `abi_settings()` returning
   `{"py_layout": ..., "py_reg_api": ..., "py_await": ...}`. `--no-core-copy`
   with `package` is an error (R-PY6).

3.2 **`package_modules(model) -> [(relpath, [(section, emit)])]`** on
   `PyOpModelBackend`, the one list of everything written. `emit_module` /
   `module_sections` become the `module` layout's single entry
   (`[("<mod>.py", module_sections())]`), so the legacy path is literally
   today's code. Rules:
   - A section that renders empty is dropped. A module with all sections empty
     is not written, except `__init__.py`.
   - `__init__.py`: banner (today's `emit_banner`, usage example updated to
     `from <pkg>._rt import MemoryBus`), imports of the root class, the Protocol
     and every type a public signature names, and `__all__`. `init_exports(model)
     -> List[(module_relpath, name)]` is the extensible list (R-PY8).
   - `py.typed` is an empty marker.
   - `api.py`: the Protocol. It keeps PEP 563 string annotations, and component
     classes are named under `if TYPE_CHECKING:`.
   - `types.py`: enums and plain structs (today's `api_types`), based on
     `.._rt.Struct`/`from ._rt import Struct`.
   - `regs/__init__.py`: re-exports every value class (and, from phase 5, group
     class). `regs/<pkg>.py` holds value classes keyed by the PSS package of
     the type's qualified name (R-PY3). `regs/_global.py` holds global scope.
   - `functions.py`: package functions (only if any). `executors.py`:
     `_PssDefaultExecutor` (only if executors).
   - `<component>.py`: one per entry of `model.classes`, named
     `naming.module_name(class)`. A derived class imports its base from the
     base's module. A component imports the sub-component classes it
     instantiates. The tree has no import cycles, because instantiation is a
     tree and inheritance is a DAG. Package functions referenced from component
     bodies come from `.functions`. If a package function needs a component
     type, it imports inside the function. Add a test that would catch a cycle
     (import every module of every model).
   - Imports go one way: `_rt` ← `regs`, `types` ← `api` ← components, all
     relative.
   - **Ordering constraint:** components are rendered first (memoised), then
     the Protocol, as today. `package_modules` returns entries in file order,
     but `emit` callables may be evaluated in dependency order. Document this in
     the method's contract.
   - **Helper imports:** each module imports from `_rt` exactly the names its
     text uses. This is decided by the same `_bodies_text`-style scan, but on
     that module's own text, against the fixed list of `_rt` public names. No
     helper source is inlined in package layout.

3.3 **Naming rules** in `targets/py/naming.py`:
   - `package_name(root, py_module)`: today's `module_name`, then `mangle`, then
     a trailing `_` if the name is in `sys.stdlib_module_names` (Python ≥3.10;
     check the venv version, else a fixed list). The banner and the manifest
     report the final name.
   - `component_module(cls)`: `module_name`. A trailing `_` is added if the name
     is one of `{"api","types","functions","executors","regs","_rt","__init__"}`
     or a keyword. Two classes mapping to one module name is a `CompileError`
     raised before any file is written (the `c_names` pattern). Test both.
   - `regs_module(pss_pkg)`: `__`-joined package path, mangled.

3.4 **Module hook (R-PY8).** `insert_module(modules, after, relpath, sections)`
   in `targets/sections.py`, or reuse `insert_after` directly, since
   `package_modules` has the same `[(name, value)]` shape. It raises on an
   unknown `after`, as `insert_after` does. A derived target adds a file by
   overriding `package_modules` and adds re-exports by overriding
   `init_exports`. It cannot write outside the package, because
   `write_files`/`generate` reject a `relpath` that is absolute or contains
   `..`.

3.5 **`generate()` and the runtime.** It writes `<out>/<pkg>/…` and returns
   every path. `install_core`/`core_file_names` gain package-relative
   destinations: `core_file_names` returns paths relative to `out_dir`
   (`<pkg>/_rt/__init__.py`, …, plus `aio.py` only under async). Generalise
   `OpModelTarget.install_core` (`op_model.py:1362`) to copy `share/<lang>/<src>`
   to `out_dir/<dest>`, with flat targets unchanged (dest == basename). Keep
   `core_file_names` signature-compatible, since `custom-generator-styles.md`
   quotes it. Update the doc quote if the body changes.

3.6 **Stale files.** After writing, delete any regular file under `<out>/<pkg>/`
   (recursively, excluding `__pycache__/`) that this run did not write, then
   remove empty directories. Nothing outside `<out>/<pkg>/` is touched.
   Stale `__pycache__` entries are harmless and are left alone.

3.7 **`sections()`** returns `{"<relpath>:<section>": text}` over
   `package_modules`. The legacy layout keys stay `"<mod>.py:<section>"`.

3.8 **Goldens.** Rename the current `golden/py-default` and `golden/py-async` to
   `golden/py-legacy` and `golden/py-legacy-async` with **no file content
   change**, and add `--py-layout module --py-reg-api methods` to their
   configs in `golden_util.py`. The test passing unchanged *is* acceptance 4.
   Then add new `py-default`/`py-async` configs. Their package trees are
   generated in this phase and regenerated in phase 6, with each diff reviewed.
   `_share_origin` matches runtime files by path under `share/py/`, not
   basename (`_rt/__init__.py`).

Tests (new file `tests/progseq/test_op_model_py_package.py`):
- The tree for `py_two_groups.pss` and wb_dma contains the expected files. The
  manifest lists every file with relative paths, `_rt/*` marked runtime.
- **Fresh-interpreter import:** for every model in `tests/progseq` that
  op-model-py compiles (parametrise over the existing py test models), run
  `python -I -c "import sys; sys.path[:0]=[out]; import <pkg>"` in a
  subprocess.
- **Coexistence:** two roots generated into one `<out>` both import in one
  interpreter, and each has its own `_rt`
  (`pkgA._rt.MemoryBus is not pkgB._rt.MemoryBus`). Two runs into one `<out>`
  from different roots leave both packages.
- **Stale removal:** rename a PSS package between two runs into one `<out>`.
  The old `regs/<old>.py` is gone, and a file outside `<pkg>/` is untouched.
- **Hook:** a derived target in the test (and in `tests/plugins`, see phase 8)
  adds `extra.py` after `api.py` and re-exports a name. The file is written and
  `from <pkg> import Name` works. An unknown `after` raises. A `relpath` with
  `..` is refused.
- Name rules: root `types_c` becomes package `types_`. A component `api_c`
  becomes module `api_.py`. Two classes that collide is a `CompileError`.
- `--no-core-copy` with package layout is an error. With module layout, it
  behaves as before.
- Option combinations: `module+objects` refused (from phase 6, also
  `package+methods`).
- `test_recompile_same_output_dir.py` and `tests/dvflow/test_build_tasks.py`
  (`"pssc_rt.py" in names` becomes `_rt/__init__.py` under the default) are
  updated.

### Phase 4: PY3, register layout per group type

4.1 In `reg_layout.py`, add the request's `GroupChild` dataclass and:
   - `group_layout(group_dtype) -> List[GroupChild]`: one level, in declaration
     order. Reserved fields are skipped by `is_reserved`. Offsets come from
     `scalar_offset` / `array_base_stride` (the same functions
     `collect_accessors` uses). `OffsetFoldError` carries the same `node`.
     Registers wider than 64 bits are refused with the same `CompileError` as
     `_mk`. Memoised per dtype identity.
   - `reachable_group_types(comp_dtype) -> List[dtype]`: every group type under
     the component's group fields, deduplicated by identity, children before
     parents. Sub-components are not descended into, as `collect_accessors`
     does not descend.
   - Factor `collect_accessors` onto `group_layout`, so the fold exists in one
     place: it becomes a path-accumulating walk over `group_layout`. This is
     the strongest form of "offsets are never computed twice". C's goldens are
     the check that it changes nothing.

4.2 Docstring: state Q4's answer (an offset is a function of the group type,
   instance name and index, by construction of `_OffsetEval`) and point to the
   test.

Tests (`tests/unit/test_group_layout.py`):
- **Equivalence:** for every model in `tests/progseq/data` and `examples/`,
  and the compliance corpus models op-model-py compiles, sum `group_layout`
  offsets and strides along each accessor's path and compare with
  `const_off + Σ i·strides` for every index of every array (cap the
  enumeration at e.g. 4096 combinations per register, and log the cap).
- A group type reached through two paths is listed once.
- An unfoldable offset refuses through both entry points with the identical
  diagnostic, and `check_register_offsets` message unchanged.
- All C/C++/SV goldens unchanged (they consume `collect_accessors`).

### Phase 5: PY4, register objects in `_rt` and generated group classes

5.1 `_rt/regs.py` (sync) and the async variants in `_rt/aio.py`:
   - `Reg(name, offset, bits, value_type, access, path=None)`, a descriptor
     with `__slots__`. `bits` is `prim_bits`, the bus width that picks
     `read<N>`/`write<N>`. The runtime `write_val` masks nothing, as 0.4.1's
     accessor masks nothing. The width conversion to `value_bits` is a
     *call-site* conversion in generated bodies (`_reg_call`'s `convert_to`),
     and it stays there in phase 6. Field masking stays in `RegValue.pack`.
     `write_val_masked` is `(cur & ~mask) | (val & mask)`, as now. A
     `value_bits` slot is still worth carrying for tools and `repr`.
   - `RegArray(Reg)` adds `count` and `stride`. `group.R` returns a
     `_RegArrayView` with `__getitem__` (raises `IndexError` outside
     `0..count-1`; negative indices are refused, since PSS has none),
     `__len__` and `__iter__`.
   - `BoundReg(group, spec, addr)` with `__slots__`. It has `addr`, and
     `read_val`/`write_val`/`read`/`write`/`write_val_masked` by direction.
     Calling a method the direction forbids raises
     `AttributeError("<path> is READONLY: no write_val")`. Implement it with
     three `BoundReg` subclasses (`_RO`, `_WO`, `_RW`), chosen once per `Reg`
     when the `Reg` is created, plus a `__getattr__` fallback on the base that
     gives the message. A forbidden method then really is absent, `hasattr` is
     honest, and no per-call check is needed. `repr` shows the path and
     address only.
   - `RegGroup(port, base=0)`: `set_handle(base)`. Private state is
     `_pss_port`/`_pss_base`/`_pss_parent`/`_pss_children`. `__iter_regs__`
     (`_pss_walk()`) yields `(path, Reg|RegArray, group)` for tools. That is
     the downstream checker's need (request item 6), but it is underscored
     and documented as provisional.
   - `Group(cls, offset)` / `GroupArray(cls, offset, count, stride)` are
     descriptors. Per R-PY5 the child is cached per parent instance. Its base
     is a property over the parent's, so a parent rebind is seen. A child's own
     `set_handle` raises.
   - Ports: the sync port is the import object. `ExecutorPort(comp, make_desc)`
     resolves `comp._pss_xtr` **at access time** (it is bound by `_pss_bind`
     after `_pss_init`) and calls `xtr.read<N>(addr, make_desc())`.
     `make_desc` is a generated zero-argument callable that builds today's
     default descriptor expression (`backend._delegated_desc`), evaluated per
     access as today.
   - Async: `AsyncBoundReg*` with coroutine methods and the same traffic.
     Generated async group classes derive from `_rt.aio.RegGroup`, whose
     descriptors produce async bound registers. `addr` stays synchronous, as
     `_addr` is today.

5.2 **Generator.** `lower_reg_model.emit_group_class(group_dtype, layout)` emits
   one class per `reachable_group_types` entry, into `regs/<pkg>.py` beside
   that package's value classes. Attribute names are
   `naming.reg_attr(field_name)`: `mangle` against
   `RESERVED | REG_RESERVED`, where `REG_RESERVED` = every public name of
   `RegGroup`, `BoundReg` and the array view (`set_handle`, `addr`, `read`,
   `write`, `read_val`, `write_val`, `write_val_masked`), and
   `REG_RESERVED` is used **only here**, which keeps the legacy form
   byte-identical. Each attribute gets a trailing comment with its PSS path and
   folded offset/stride in hex. A group class referencing a group class in
   another PSS package imports it relatively (`from .other_pkg import X_c`).
   The import graph between `regs/` modules is acyclic, because group
   containment is a tree over types. Assert this, and refuse with a clear
   message if not.

5.3 Not yet wired into components (phase 6). Phase 5 output adds the group
   classes to `regs/` only, and the new goldens change by those classes.

Tests:
- `tests/unit/test_py_rt_regs.py`, `_rt` alone with hand-written group classes
  on a `MemoryBus`: each method's `(op, width, addr, data)`; `prim_bits` vs
  `value_bits`; `write_val_masked` is one read plus one write; direction errors
  (message and `hasattr`); `IndexError` on `R[count]` and `R[-1]`;
  `len`/iteration over register and group arrays; a parent `set_handle` seen
  through a cached child two levels down; child `set_handle` refused; `repr`
  does no bus access (bus log empty); `ExecutorPort` late binding and
  per-access descriptor; async variants with the same traffic.
- Generator: `py_two_groups.pss` and wb_dma group classes. Collisions: a
  register named `addr` becomes `addr_`, a group field `set_handle` becomes
  `set_handle_`, a register named `class`/`import` gets a trailing `_`. Two
  PSS packages each with `cfg_c` live in two modules and both import.

### Phase 6: PY5 + PY6 + PY7, lowering, constructors, import demand

These land together: a body cannot call the objects before the constructor
builds them, and the Protocol would lose `read32` without PY7.

6.1 **PY6 constructors.** Under `reg_api == "objects"`, `_bind_groups` emits
   `self.<g> = <GroupCls>(<port>, <implicit param | 0>)` for each scalar
   register-group field. `<port>` is `self._imports`, or
   `ExecutorPort(self, <desc factory>)` when the model has executors. In the
   native-inheritance path (`emit_hier_component`), groups are built in the
   `_pss_construct` of the class that declares them (the same filter
   `lower_accessors(groups=...)` uses today). Component-level group arrays
   stay refused (R-PY7). Add a located refusal on op-model-py if the existing
   `OffsetFoldError` path does not already give one.
   `naming.group_base` is used only by the `methods` path.
   `emit_sub_accessors` is unchanged.

6.2 **PY6 `set_handle`.** `_group_call` emits `self.g.set_handle(h)` and
   `self.sub[i].g.set_handle(h)`. Offset queries stay folded
   (`call_offset_fold`).

6.3 **PY5 bodies.** `_reg_call` keeps its checks, argument-count rule, error
   texts and `convert_to(value_bits)`, and emits
   `self.<g>.<sub>[i].<R>[j].<method>(args)`. Each subscript is rendered on its
   own segment from the chain, and names go through `naming.reg_attr`. The
   receiver prefix for sub-components (`self.s[i].`) is unchanged.
   `_awaited` wrapping is unchanged.

6.4 **PY7 demand.** Add `ImportDemand` (a set on the backend, filled during
   rendering):
   - every register an emitted group class exposes adds `read<prim>` if
     readable and `write<prim>` if writable. These are recorded when the group
     classes are emitted. This is the rule that reproduces today's Protocol
     (§1 PY7);
   - every non-register import call the body emitter lowers adds its name, at
     the place `self._imports.<name>(` is rendered today;
   - declared imports are always included, as now; async adds `yield_`/`event`
     as now.
   `lower_import_api` takes the set instead of `imports_used(text)`. The
   executors section uses the same demand (restricted to primitives) to decide
   which methods `_PssDefaultExecutor` defines, plus any `super().p(` the text
   still contains. **Legacy path:** keep `imports_used(text)` for
   `methods`. A cross-check test asserts that the demand set equals the regex
   result on every legacy model, which proves the demand rule before it
   replaces the regex.

6.5 Switch on the `package+methods` refusal. Remove the transitional flat
   accessors from the package path.

6.6 Regenerate `py-default`/`py-async`. Review the diff: call spellings,
   constructors and group classes only. `py-legacy*` are unchanged.

Tests:
- Every `tests/progseq` and `tests/unit` op-model-py test that checks traffic
  passes with **only** call-spelling edits in tests that call accessors
  directly. List each such edit in the phase notes.
- New: two nested arrays (`g.blk[i].R[j]`). Each index lands on its own
  segment (text) and the address is correct (traffic), for several `(i, j)`.
- `test_group_binding.py` on Python: implicit binding; explicit `set_handle`
  in `initialize`; rebinding after construction, seen by nested groups; a
  parent binding a sub-component's group.
- `test_op_model_py_executors.py`: descriptors reach the executor unchanged.
  `_PssDefaultExecutor` defines the same primitives as before.
- PY7: the Protocol of every existing model is unchanged (compare against the
  legacy form's Protocol text). A model whose 16-bit registers are all
  READONLY lists `read16`, not `write16`. `check_import_api(MemoryBus)` passes
  for every model. The demand-equals-regex cross-check holds.
- Matrix (`tests/progseq/matrix`), `test_op_model_inherit_native.py`,
  `test_large_offset_match.py` and `test_conformance.py` are green on `py`.

### Phase 7: acceptance

7.1 **Traffic differential** (`tests/progseq/test_op_model_py_traffic_equiv.py`).
   For every op-model-py-compilable model in `tests/progseq/data`, the
   examples, and the compliance corpus models the py adapter runs, generate both
   `package+objects` and `module+methods`. Then call every exported function
   with fixed arguments (deterministic per-type generator) on a `MemoryBus`,
   and require identical `MemoryBus.log`. Run in sync, async, and with
   executors (the executor test models). The legacy form is byte-identical to
   0.4.1 (acceptance 4), so this is the 0.4.1 comparison, kept permanently
   in-tree.
   One-off check, recorded in the phase notes: run the same driver against an
   actual `v0.4.1` worktree build for wb_dma and the two-group model.

7.2 **Compliance** in both forms: `test_compliance_op_model_py.py` parametrised
   over layout. `expected/op-model-py.toml` must not change. The adapter uses
   `load_py_model` (phase 1).

7.3 **Layout:** covered by phase 3's fresh-interpreter and coexistence tests.
   Add a check that the set of files written equals the manifest and that all
   of them are under `<out>/<pkg>/`.

7.4 **Size and speed.** `scripts/bench_py_regs.py` uses a generic generated
   model (from `test_large_offset_match._bank` extended with a nested group
   array, about 300–500 registers). It measures, for both forms:
   - generated root-module lines, and confirms no per-register methods in it;
   - cold import time in a fresh interpreter (median of N);
   - time per `read_val`/`write_val`/`write_val_masked` on a no-op bus (with
     `timeit`), for a scalar register and a doubly indexed one.
   Results go in `docs/design/py-package-reg-objects-bench.md`. "No worse by
   more than a small constant" is judged there. If `BoundReg` allocation
   dominates, cache `BoundReg` per scalar `Reg` per group instance (`addr`
   then becomes a property reading the group base) and re-measure. Record both
   numbers. A perf-marked test (`pytest -m perf`) runs the bench and asserts
   generous bounds only, never wall-clock-exact ones.

### Phase 8: docs, release notes, version

8.1 Docs (all user-facing; the checked ones marked ✓):
   - `docs/progseq.rst` "Choosing a backend" (424-460): package tree,
     `from <pkg> import Root`, `from <pkg>._rt import MemoryBus`, register
     navigation (`hal.g.sub.R[i].read()`), `addr`, arrays (`len`, iteration),
     direction errors, async (every method awaited, `addr` not), the options.
   - `docs/python-host.rst` (38, 69-70): `module=` takes the package.
   - `docs/platform-doubles.rst` (155-157): `<pkg>._rt.check_import_api`, and
     the Protocol rule from PY7 ("every exposed register's primitives").
   - `docs/cli-reference.rst` (141-145, 283, 1413): `--py-layout`,
     `--py-reg-api`, `--py-module` (now a package name), `--no-core-copy`
     under package layout.
   - `docs/writing-tests.rst` (386-427): gen-py loads the package.
   - `docs/op-model-manifest.md`: `files[].name` is a relative path; a py
     package example.
   - ✓ `docs/custom-generator-styles.md`: a new subsection under Level 2 for
     op-model-py, "Adding a module to the generated package". It quotes the
     fixture plugin's py backend (below) verbatim. Update the existing quotes
     of `py_progseq_tgt.py` (766, 896, 1066) where the source changed: fix
     the doc, not the source.
   - ✓ `docs/extension-stability.md` if R-PY8 publishes the hook (the new
     surface entries).
   - `docs/progseq_design.rst` (131, 206): the one-module statement.
   - `backend.py` module docstring (§1 PY1 f).
   - `docs/design/future-projects.md`: component-level group arrays (R-PY7);
     removal of the legacy form in 0.6; a gate-time refusal for
     direction-forbidden register calls.

8.2 **Fixture plugin.** Add a minimal op-model-py-derived target to
   `tests/plugins/pssc_fixture_plugin/` (`op-model-acme-py`: one inserted module
   plus one re-export, through `package_modules`/`init_exports`). Give it a
   differential test (`assert_differs_from_baseline("op-model-acme-py",
   "op-model-py", expect_changed=[...])`, with full-path keys from phase 1.4).
   This is the guide's quoted source and the extension's checkable claim.

8.3 `docs/release-notes.md`: a `## 0.5.0` heading.
   - `### Output changes`: the before/after table from the request
     (`dut.g_R_read()` → `dut.g.R.read()`, `dut.g_R_addr(i)` →
     `dut.g.R[i].addr`, `from pssc_rt import MemoryBus` →
     `from <pkg>._rt import MemoryBus`), the package tree, the
     `--py-layout module --py-reg-api methods` escape hatch and its removal in
     0.6, and `--no-core-copy` under package.
   - `### Additions`: `_rt` register objects, array `len`/iteration, the module
     hook, `pssc.testing.load_py_model`.
   - Manifest: relative `files[].name`.

8.4 `src/pssc/__version__.py` `BASE="0.5.0"`. Goldens are unaffected after
   phase 1.1. **No tag, no push:** the user handles release mechanics.

### Phase 9: reply

`request-reply.md` (repo root, untracked, like `request.md`) answers, per item:
what was done; the rulings R-PY1..R-PY8 as the answers to Q1–Q5; the two
corrections (PY6 group arrays are unsupported, and the PY7 demand rule); the
benchmark numbers; and the new names (`load_py_model`, the hook methods,
`_pss_walk` for the downstream checker). It also covers the 0.5.0 version, and
says that the release is published only when the user releases it.

---

## 4. Risks and how the plan contains them

| Risk | Containment |
|------|-------------|
| A refactor silently changes legacy output | The legacy goldens are moved, never regenerated (3.8). The single-sourced helpers are checked by unchanged goldens (phase 2). `REG_RESERVED` is separate from `RESERVED` (5.2). |
| An address changes under the objects form | `group_layout` ≡ `collect_accessors` (phase 4), `collect_accessors` rebuilt on `group_layout`, and the permanent traffic differential (7.1). Goldens prove sameness only, so the behavioural tests are required (AGENTS.md). |
| The Protocol loses primitives | The PY7 demand rule is "exposed registers", cross-checked against the regex on legacy output (6.4). |
| Executor primitives vanish from `_PssDefaultExecutor` | The same demand set, with an executor test asserting the same method set (6.4). |
| Import cycles in the package | One-way import rule, the containment-tree argument, and a test that imports every module of every model (3.2, 5.2). |
| Test churn across ~47 files twice | The loader (phase 1.3) absorbs the layout change once. |
| Per-access allocation cost | Measured (7.4): +90 ns scalar, +200 ns indexed after keeping `BoundReg` per group instance (see py-package-reg-objects-bench.md). |

## 5. Handoff notes for the runner

- Environment: `direnv exec . ../python/bin/python -m pytest …`. Logs go to
  files (`> logs/<phase>.log 2>&1`), and only pass/fail plus failures are
  reported (user preference).
- Work the phases in order. Phases 1 and 2 must leave every golden
  byte-identical (except 1.1's banner line). If one does not, stop and
  investigate; do not regenerate.
- Phase 0 rulings: if the user has not ruled when the runner starts, proceed on
  the recommendations, and note in the status table which ones were assumed.
- Update the status table and add a short "Phase N notes" subsection under §3
  as each phase finishes, so a fresh session can resume from this file alone.
- Commit locally per phase (authorised 2026-12-04); never push or tag.
