# pssunit fix requests: plan and status

Source: `/packets/psstools/pssunit-setup/requests/pssc-debug-fix-request.md`
(from pssunit-setup, 2026-11-26, against `621e35a`).

Two defects. **D2 comes first**: it makes failing checks pass (silent wrong
results). D1 blocks a design, but pssunit has a workaround (`this.`).

Implemented 2026-11-26 on top of another session's UNCOMMITTED edits to some
of the same files (be-bc `lower/procedural.py`, ir-core `scenario.py` and
`xf/pss_lower/lower.py`). When committing, stage this work's hunks apart from
that session's. Nothing is committed yet.

Files changed by this work:
- ir-core `scenario.py` (`ScImport.kind`), `xf/pss_lower/lower.py`
  (`_lower_exec_stmts`/`_as_blocking_import` pass the kind)
- be-bc `lower/procedural.py` (`exec_scope`, `lower_exec_block` uses it, the
  `ExprRefLocal` load fallback raises on a never-written name),
  `lower/orchestration.py` (`_lower_import`)
- pssparser `src/include/pssp/impl/TaskResolveSymbolPathRef.h`
  (`followBinding`, used by the `ElemKind_Super` step),
  `src/TaskResolveSuperTypeRef.h` (`follow` delegates to it),
  `tests/python/linking/test_template_usage.py` (9 tests)
- pssc `tests/unit/integration/test_bc_exec_import_locals.py` (new),
  `tests/unit/test_doc_references.py` (allow-list this plan)

## Status

| Step | What | State |
|---|---|---|
| D2.1 | Exec kind on `ScImport` (ir-core) | done |
| D2.2 | Evaluate import args in the exec scope (be-bc) | done (`procedural.exec_scope`, shared with `lower_exec_block`) |
| D2.3 | Unresolved local raises instead of reading 0 | done (narrowed: see below) |
| D2.4 | Audit the other `ScImport` consumer (be-sw) | done: not silent, recorded |
| D2.5 | Regression tests | done (`tests/unit/integration/test_bc_exec_import_locals.py`, 5) |
| D2.6 | Acceptance: pssunit WB DMA suite gives 21 passed | done: 21 passed; t.pss eq_a/eq_f both FAIL |
| D1.1 | Find and fix the linker lookup | done (`followBinding`), built |
| D1.2 | pssparser regression tests (the repro's 5 cases) | done (9 tests; 4 fail on the old lib) |
| D1.3 | Rebuild pssparser, run its suite and pssc unit suite | pssparser 9341 passed; repro 5/5 OK; pssc unit + compliance on the new parser: running |
| D1.4 | Note pssc's `fixture_c<component BaseT> : BaseT` gap | done: still refused; follow-up (below) |
| D3.1 | pssparser: PSS141 exempts a `ref` field | done (`TaskCheckOperands.cpp`; 4 cases in `test_misc_lrm_checks.py`) |
| D3.2 | ast2ir: `ref C` field inside a template component translates | done (see below: five ast2ir changes) |
| D3.3 | ir-core: an action's compref slot starts null | done (`lower._init_block`) |
| D3.4 | bc: an action field is a reference variable (`_ref_var`) | done; static frame required (`_action_ref_static`) |
| D3.5 | bc: register candidates for `ref reg_sized_c<N>` (`_ref_targets`) | done: `CompLayouts.is_a` register rule + width (`DataTypeEntityRef.size_bits`, `T.reg_size`) |
| D3.6 | bc: register methods through a reference (`_reg_addr`) | done (`_reg_of_instance`) |
| D3.7 | Tests; regmem_fn experiment runs | tests done (`test_bc_action_ref_fields.py`, 10); experiment lowers and runs (see below) |
| D4.1 | bc: member of a call's struct result (`f().x`, `r.read().done`) | done (`procedural._call_member`) |
| D4.2 | bc: `this.x` is the attribute past a shadowing local | done (`procedural._this_lookup`); `this.x` past a function PARAMETER still open (see D4) |
| D4.3 | Tests | done (`test_bc_call_member_and_this.py`, 10, calibrated) |
| D4.4 | Suites after D3+D4 | done: see D4 "Suites" |
| R | Report the commits back to pssunit-setup | todo |

---

## D2. bc: exec-body locals read as 0 in blocking-import arguments

### What's going on (checked against the tree)

- `zuspec-ir-core/.../xf/pss_lower/lower.py` `_lower_exec_stmts` splits an exec
  body at each statement-level blocking import. The statements around it become
  `ScExecBlock(kind=...)` and the call becomes an `ScImport` with raw
  `args`. Only `kind="body"` is split. `pre_body` is concatenated into `body`
  ahead of the split, so it shares the scope and the fix. Other kinds
  (`run_start`, `pre_solve`, ...) aren't split, so they can't hit this.
- be-bc `lower/procedural.py` `lower_exec_block` pushes
  `exec_scopes[kind]` only while lowering its own block. The
  `exec_scopes` field comment already says a split body is one scope, but
  the `ScImport` between the blocks doesn't use it.
- be-bc `lower/orchestration.py` `_lower_import` calls `eval_expr` on the
  args with no exec scope open.
- `procedural.py` `ExprRefLocal`: when `_lookup` misses and there's no
  function frame, it falls back to `LD_LOCAL` of a fresh untyped slot by
  bare name (`# legacy untyped local`). Scoped locals are stored under
  uniquified names (`x$1`), so the load reads a slot nothing writes, which is 0.

### Steps

**D2.1 Carry the exec kind on `ScImport`.** Add `kind: Optional[str] = None`
to `ScImport` in `scenario.py`, and set it in `_lower_exec_stmts`
(`imp.kind = kind`, or pass it through `_as_blocking_import`). Use a real
dataclass field rather than an ad-hoc attribute, so `copy_loc`, pretty-printing
and the visitor carry it. Check `pretty.py`/`visitor.py`/`coro_fsm.py` for
field-list assumptions.

**D2.2 Open the scope around argument evaluation** in `_lower_import`:

```python
st = proc_state(ctx)
kind = s.kind
if kind is not None:
    st.scopes.append(st.exec_scopes.setdefault(kind, {}))
try:
    arg_regs = [eval_expr(ctx, a) for a in s.args]
finally:
    if kind is not None:
        st.scopes.pop()
```

Also set `st.exec_kind` for the duration, as `lower_exec_block` does, if
anything in `eval_expr` reads it. `ScImport`s that don't come from an exec
split (kind `None`) keep today's behaviour. Find those producers with grep
before relying on this. Also check `s.ret_var`'s `ST_LOCAL` by bare name: it
has the same bare-name vs scoped-name mismatch. Today only solve imports set
`ret_var`, and those aren't split out, but confirm that and then either
resolve `ret_var` through the scope or assert it's `None` for a split import.

**D2.3 Fail loudly.** Replace the legacy fallback in `ExprRefLocal` with
`LoweringError(f"unresolved local {e.name!r}")`. First find out who relies on
it. Run the bc suites with the fallback raising, and list every hit. Each hit
is either a real bug of this class (fix it) or a legitimate unscoped-local
producer (resolve it properly). Don't keep a silent fallback. If a genuine
legacy path remains, it must be narrowly named, not a catch-all. Check the
matching store path (`ST_LOCAL` to an unresolved name) for the same pattern.

**D2.4 be-sw.** `zuspec-be-sw/.../scenario/timebase_emit.py` renders
`ScImport.args` with `_gen_dm_expr`, also outside the exec block that declared
the locals. Check whether a local passed to a blocking import there renders
the right C name. Fix it or record it as a known defect. It's out of the
request's scope but the same bug.

**D2.5 Tests** (be-bc, beside `tests/unit/integration/`; plus a pssc-level
one):
- `int x = 5; imp(x);` in an exec body delivers 5 (assert on the host's
  received args).
- Multiple splits: local declared before the first import, used after the
  second (`int x = 5; imp(1); imp(2); imp(x);`), and a local declared between
  imports.
- `pre_body` local used by an import in `body` (shared scope).
- Shadowing: a local with the same name as a component field or an outer local,
  so the uniquified name is exercised.
- Negative: an unresolved local is a `LoweringError` with a location (D2.3).
- pssunit-shaped: `check_eq(5, 6)` in an action fails, `check_eq(5, 5)`
  passes. pssc tests can't depend on pssunit, so write a minimal stand-in: a
  target import `check_eq(int a, int b)` whose host records the args.
- `release_zbc_sha256.json` / golden images: a scope fix changes bytecode only
  for models that hit the bug. If a hash changes, check it's one of those
  before updating.

**D2.6 Acceptance** (from the request), run from a scratch dir, log to a file:

```sh
PY=/packets/psstools/pssc-debug/packages/python/bin/python
D=/packets/psstools/pssunit-setup/examples/wb_dma
PSSC_NO_DAEMON=1 PYTHONPATH=/packets/psstools/pssc-debug/src \
  $PY -m pssc test @$D/tests/model.f $D/tests --platform fake --targets none --no-ctrf
```

The suite should give 21 passed (today 15 passed, 6 failed). With
`experiments/pssc_action_locals/t.pss` added to the file set, both `eq_a` and
`eq_f` should FAIL. Don't edit pssunit-setup files in place; copy into a
scratch dir.

Also run: `pytest tests/unit` (pssc), be-bc's suite, `tests/compliance`
(bc expected list is strict: a newly passing entry must be removed).

---

## D1. pssparser: unqualified reference through a template-parameter base

Repro: `/packets/psstools/pssunit-setup/experiments/wrap/repro/repro.py`.
Reproduced 2026-11-26: both unqualified cases fail. `this.f()`, the in-W
case and the plain chain pass. Paths below are under `packages/pssparser/`.

### What's going on (traced)

- **Lookup works.** `NameLookup::searchBases` (`src/NameLookup.cpp:~921`)
  walks bases through `baseOf()` (`:~76`), which uses `TaskResolveSuperTypeRef`
  and so follows `T` to `base_c`. On a hit, `NameLookup::hit()` records a
  symbol path: the scope path, one `ElemKind_Super` per base crossed, then
  `ChildIdx`.
- **Replaying the path doesn't.** `TaskResolveSymbolPathRef::resolve`,
  `ElemKind_Super` case (`src/include/pssp/impl/TaskResolveSymbolPathRef.h:153-182`),
  takes `getSuper_t()->getTarget()` directly. For `D`, that gives
  `D`, then `W<base_c>`, then the `TemplateGenericTypeParamDecl T`, and
  `ChildIdx f` on `T` returns null. A comment there admits the gap
  ("such a name resolves to nothing"). `OccurrenceCollector`
  (`src/OccurrenceCollector.cpp:~299`) marks the reference Unresolved, and
  `TaskCheckRefsResolved::checkRef` (`:340`) reports "left unbound".
- **Why `this.f()` works:** a hierarchical reference stores the declaration on
  each element (`src/TaskResolveRefs.cpp:3106-3109`, via
  `lookupMember`/`baseOf`). It never replays a `Super` path.
- **Why the in-W case is "OK":** it is probably skipped as `Dependent`
  (`TaskCheckRefsResolved.cpp:~283`), not resolved. Don't count it as
  evidence that resolution works there.
- `TaskGetSpecializedTemplateType::mk` (`src/TaskGetSpecializedTemplateType.cpp:~99`)
  copies the generic with the bound plist (`dflt` = argument). The copied
  super ref still names `T`. A `super_t` built at `:170-172` looks unused.

### Steps

**D1.1 Fix.** In the `ElemKind_Super` case, when the super target is a
`TemplateGenericTypeParamDecl`, follow its binding (`getDflt()` in the
specialization), as `TaskResolveSuperTypeRef::follow()` does. Loop it, because
a parameter may be bound to another parameter. That class can't be called
directly, because its header includes this one. Either inline the loop or move
the hop into a small shared helper, which is preferable so the two can't drift.
Rejected: re-pointing the specialization's super ref in `mk()`. That reaches
every reader of the copy, so its blast radius is wider. Revisit only if the path
fix leaves other symptoms. While there, check whether the unused `super_t` at
`:170-172` was a half-done attempt at that alternative, and remove it if so.

**D1.2 Tests** in `tests/python/linking/test_template_usage.py`, in the
"type parameter used as a super type" block (`:262-324`, `assert_clean`):
the repro's five cases, plus:
- the exec-block case (`exec init_down { n = 1; }`)
- a two-level parameter chain (`W2<component U> : W<U>`)
- a parameter bound to a type that inherits the member from its own base
  (`D : W<derived_of_base_c>`)
- a check that `f` in `D` resolves to `base_c::f`'s declaration, not just
  that there's no marker

Also check that the pssc side sees a linked reference: ast2ir reads the
linker's path, so add a pssc unit test that translates the model, if ast2ir
reaches far enough (see D1.4).

**D1.3 Build and run.** This is a C++-only change, with no `ast/*.yaml` edit,
so the full wipe isn't needed:
`cmake --build build && cmake --install build` (about 20 s), then
`PYTHONPATH=python python -m pytest tests/python -q` in pssparser (log to a
file). Then run pssc `tests/unit` and `tests/compliance` against the rebuilt
parser, and the corpus negative tests, because a newly resolving reference
may change a diagnostic.

```pss
component base_c { int n; function void f() { } }
component W<component T> : T { }
component D : W<base_c> {
    function void g() { f(); }        // 'f' left unbound
    exec init_down { n = 1; }         // 'n' left unbound
}
```

**D1.4** pssc's discovery refuses `component fixture_c<component BaseT> :
BaseT` (`cannot resolve type 'BaseT'`). That needs specialization support in
ast2ir's model translation. It's separate work: record it as a follow-up
(wpk todo), and mention it in the report. Do it now only if the D1 fix makes it
trivial.

---

## R. Report back

Write the commit ids, test names and the acceptance run's result into
`/packets/psstools/pssunit-setup/requests/` (a reply file beside the request).
Commits only when the user says so.

## D3. `ref` component fields in actions (retest, 2026-11-26)

pssunit P8: `action stimulate32_a { ref reg_sized_c<32> reg; ... exec body {
stimulate32(reg.get_handle(), ...); } }`, set by an inline traversal
initializer `do stimulate32_a {.reg = comp.regs.csr, ...}`
(`pssunit-setup/experiments/regmem_fn`). Today ast2ir refuses
`field 'reg' is a reference`. bc-only: the C engine and the op-model targets
refuse `DataTypeEntityRef` and keep doing so.

What exists: `ref C` already translates to `ir.DataTypeEntityRef` (ast2ir
`_ref_decl`) for a non-template component, and bc already has component
references (`compref`: an instance number, `NULL_REF`, `_ref_var`,
`_ref_targets`, `_dispatch` one copy per candidate) for locals, parameters
and component fields. Gaps (scoping, 2026-11-26):

1. pssparser PSS141 (`TaskCheckOperands.cpp` ~1196) takes `ref
   reg_sized_c<32> r` for a register declared outside a register group.
   Exempt reference fields.
2. ast2ir `_ref_decl` doesn't follow `ElemKind_TypeSpec` steps
   (`_symbol_scope_at(..., specs=False)`), so a ref field inside a template
   component, or to `reg_sized_c<32>`, is refused.
3. The action object is zeroed, and 0 is a valid instance. A compref leaf
   must start `NULL_REF` (`lower.py` `_init_block`, as `comp_ref_slots` does
   for component fields).
4. bc `_ref_var` knows locals and component fields, not action fields.
5. bc `_ref_targets` matches by `comps.is_a`. A register type has no super in
   the IR, so `reg_sized_c<32>` matches no register instance. Match
   registers by kind and size.
6. bc register calls (`_reg_call`/`_reg_addr`) need the literal
   `grp.reg.f()` shape. Through a reference, get group and name from the
   component tree.

Risk: an action-field reference is set in the PARENT's frame and read in the
child's. Instance numbers are frame-relative when a component has several
instances. Refuse a field reference where either frame is not static, unless
it's numbered from the root. A constraint or `with` over a compref field
stays refused.

### D3 as implemented

Getting `pssunit-setup/experiments/regmem_fn` to lower needed more than the
`ref` field. The fixture is generic (`mock_fixture_c<component BaseT> : BaseT`),
and pssc's handling of a template-parameter base stopped at four further
points. Each is fixed:

- ast2ir `_ref_decl` follows specialization steps (`specs=True`), and
  `_ref_reg_sized` records `SZ` of `ref reg_sized_c<SZ>` on
  `DataTypeEntityRef.size_bits` (the IR names the target by its template).
  In a generic's dependent body, where the linker leaves `T` unlinked, a ref
  is translated by name (`_ref_unlinked`). Only specializations run.
- ast2ir: a specialization's base that is its own parameter is the bound
  argument (`_bound_super_name`: `mock_fixture_c_dma_c`'s super is `dma_c`,
  not `BaseT`).
- ast2ir `_symbol_scope_at`: a `Super` step follows a specialized base
  (`D : W<base_c>` is the specialization), and `_scope_qname` names a
  specialization's scope as the IR files it (`ctx.spec_scope_names`: `W<base_c>`
  is `W_base_c`). Without this, `do stimulate32_a` in `D` resolved to no type.
- Discovery: `ctx.generic_types` marks generic components, and
  `catalog.base_chain`/`discover.derives_from` stop at one (a generic is never
  a root, and its base may be `BaseT`). This fixes D1.4.
- ir-core lowering: a specialization runs its own copies of its template's
  actions, never the template's (`runs`, `CompLayouts.is_a(templates=False)`).

**Experiment result:** both tests lower and run, and both FAIL, correctly. With
`MOCK = true`, `peek32`/`poke32` are target imports bound to the generated mock
back door (P10). `pssc test --targets none` supplies none, so `poke32` does
nothing, `go_a` polls until the poll-budget sanitizer stops it, and `peek32`
reads 0. The experiment's `dma.pss` also reads `comp.regs.csr.read().done`. bc
refuses that (a member of a call's result, a separate pre-existing limitation),
so the run used a scratch copy reading into a local first.

## Findings while implementing

- **D2.3 narrowed.** Making every bare-name fallback raise broke 69 be-bc
  tests: all STORES to undeclared names in hand-built scenario IR (the
  documented legacy input), and `control.py` keeps a repeat's `index_var` by
  bare name. A declared local's slot is always `name$N`, so the bug class is a
  LOAD of a bare name nothing wrote. The load fallback now raises unless a
  legacy store made that slot (`e.name not in ctx.local_slots`); stores keep
  the legacy path.
- **`pre_body` does not share `body`'s source scope.** The linker rejects a
  `pre_body` local read in `body` (separate exec blocks are separate scopes).
  The merge in `lower.py` is bc's, and it doesn't make such a model legal. The test
  was dropped.
- **be-sw (D2.4).** `timebase_emit` braces each FSM state (`case i: {`). A
  local declared before the first import is in scope at it. One read across a
  second suspension is undeclared C (a compile error) and would not keep
  its value across the suspension anyway. That's loud, not a silent 0. Known
  limitation, not fixed here.
- **`this.x` past a shadowing local** (found here; fixed as D4.2):
  `int x = 3; exec body { int x = 4; int y = this.x; }` gave `y == 4`.

- **D1.4 follow-up.** With the linker fixed, `pssc test` on
  `pssunit-setup/experiments/wrap` still stops: `testing/discover.py`
  `resolve_type_name` walks `type_map` supers by name, and the generic
  `fixture_c`'s super is the raw `BaseT`. That needs ast2ir to specialize
  components (today only structs: `_specialized_struct`) so
  `fixture_c<dma_c>` is a type whose super is `dma_c`. Separate work.

## D4. Retest 2 leftovers (2026-11-26)

Retest 2 confirmed D1-D3 and listed two pssc-side items, neither blocking:

- **`f().field` on bc.** `_resolve_name` had no place for a call, so
  `comp.regs.csr.read().done` was "reference through ExprCall". Now
  `_of_call` spots a member chain rooted at a call; `_call_member` makes
  the call into its result temporary (`_struct_value`) and loads the leaf;
  `type_of` types it from `_call_type` without emitting code. Nested
  members (`mk(5).i.b`) work.
- **`this.x` past a local.** A local is always `ExprRefLocal`; `self.x` is
  an attribute or (in a function) a parameter. bc looked `self.x` up in
  every open scope first. `_this_lookup` now gives: in action code, the
  action's attribute if it has one; in a function, only the frame's
  parameter scope, else the attribute. Every `self.x` lookup site uses it.
- **`this.x` past a PARAMETER `x`: open.** In a function it is `self.x`
  both ways in the IR, and every consumer resolves a parameter first, so
  `this.base = base` assigns the parameter to itself. A refusal in ast2ir
  was tried and withdrawn: that idiom is common (the DMA model in
  `test_build_exports` uses it; 17 unit tests failed). The fix is an IR
  change -- spell `this.x` distinctly from a parameter and teach every
  consumer -- and needs a ruling.
- **Suites (working tree, D1-D4).** be-bc 644 passed. pssc unit: only the
  two pre-existing failures (`test_doc_references`, other session's doc;
  `test_release_zbc`). progseq: the HEAD baseline set only (the `this.x`
  fix turned two pyvm/native xfails into XPASS; their `pyvm_xfail` marks
  were removed: `test_m_control` "a local hiding a field", `test_m_names`
  "names the generated code also uses"). Compliance: unchanged (212
  op-model failures, pre-existing).
- **Progseq triage (subagent, HEAD worktrees).** One regression was ours:
  `test_m_refusals` "a list of references and a register reference
  parameter". `ref reg_sized_c<32>` now translates, so the op-model gate
  refuses it (`pss_top::clr: parameter 'r': a reference`) rather than
  ast2ir. Still refused and located; the pattern was updated to the gate's
  wording, as its neighbour case already uses. `test_m_library`
  `executor() with no executor` [pyvm, native] is the other session's
  default-executor change. All other progseq failures fail the same way at
  HEAD (the golden/c_seam ones are "(unknown version)": pssc has no
  installed dist metadata in the venv).

## Log

- 2026-11-26: plan written. Implementation held for the other session.
- 2026-11-26: D2 and D1 implemented and tested (see Status). Not committed.
- 2026-11-26: D1-D4 committed (pssparser 00ff12b, ir-core 531f5d5, be-bc
  c8506e9, pssc a768ec4), this work's hunks only. Follow-up in the working
  tree: the `this.x`-past-a-parameter refusal withdrawn, two stale xfails
  removed.
