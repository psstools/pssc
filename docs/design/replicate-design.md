# `replicate`: complete support — Design for Review

> **Archived working note.** The design and progress log of the replicate
> work (P0-P7, finished 2026-12-13). The code is the authority where the two
> disagree; the current statement of what replicate does is in `AGENTS.md`
> ("Activities on bc"), be-bc's `docs/spec/activation.md` ("Replicate
> copies"), `docs/pss_to_sv_user_guide.md` and the ACT-REP rows of
> `docs/design/pss-features-work/d-activities.md`.

Status: IMPLEMENTED, 2026-12-13. The owner accepted every recommendation in
§8 (D1-D8 as recommended). §10 records what was built, phase by phase; P5.5
(a count with no bound under parallel) was dropped by the owner and stays
refused.
Scope:
- the pssparser rules for `replicate`;
- pssc ast2ir;
- ir-core `xf/pss_lower`;
- be-bc, which is primary;
- the corpus;
- the SV targets, as far as they currently miscompile `replicate`.

The op-model targets are out of scope because they have no activities.

LRM references are to PSS 3.1 (November 2026), §11.5.1, unless stated otherwise.
The copy used is `/packets/psstools/pssc-debug/Portable_Test_Stimulus_Standard_v3.1.md`.

Contents:
- §0 Summary
- §1 What the LRM requires
- §2 Where we are
- §3 Design
- §4 Diagnostics
- §5 Tests
- §6 Docs
- §7 Phasing
- §8 Decisions for review
- §9 Risks

---

## 0. Summary

1. **Today a `replicate` works only when its count is a constant, or when it
   is unlabeled and in a sequential scope.** Both cases are tested. The
   other cases fail as follows:

   - **Refused:**
     - a non-constant count directly inside `parallel`, `schedule` or
       `select`;
     - a non-constant count with a label array `R[]`, in any context.

     These two refusals block the standard's own Examples 112 and 115
     (`parallel { replicate (count) RL[]: ... }`).
   - **Silently accepted, although the LRM forbids them:**
     - a label inside a replicate that has no label array (rule f);
     - an outer handle traversed in a sequential replicate (rule g). It runs
       twice.
   - **Hangs:** a negative count. `repeat` has the same problem.
   - **Fails only at run time:** `replicate (i:N) c[i]` past the end of `c`.
     The error is a `match` error, not a bounds error.
   - **Lowering errors:**
     - `if (R[1].a.x ...)` once the replicate is under `parallel`;
     - any `R[k]` whose `k` is not constant.
   - **SV (legacy and pure):** `parallel { replicate (n) ... }` runs the
     copies *one after another*, as one fork branch containing a loop. The
     user guide marks this ✅.

2. **One concept: a replicate site is a *node array*.** Its parts are:
   - an element, which is the body's subtree in the action tree;
   - an extent, which is the count when the statement is reached;
   - a capacity, which is the static upper bound of the count, when one is
     needed.

   Every reader reads this one record (§3.2): the action tree, cones, path
   resolution, handle arrays and bc.

3. **Four realizations, chosen per site by one classification** (§3.3).
   Constant-count sites and uncoupled sequential sites keep today's bytecode.

   | Realization | When | How |
   |---|---|---|
   | **Unroll** | constant count | today's path, extended to every context |
   | **Loop** | sequential and uncoupled | today's `ScLoop`, one reused node |
   | **Spawn** | concurrent (`parallel`/`schedule`) and uncoupled, any count | new: a fork of `count` branches, each element a detached activation |
   | **Bounded** | coupled and non-constant | new: `capacity` nodes laid out; element `k` is active iff `k < count`; cone constraints guarded |

   "Coupled" means that some constraint, `bind`, path or flow/resource
   relation ties an element's nodes to something outside that element. The
   definition is in §3.3.

4. **The language rules become located errors in the front end** (§3.1):
   - rule (a), the count type;
   - rule (d), no count that a runtime exec block assigns;
   - rule (f), labels;
   - rule (g), outer handles.

   A negative count is a located run-time error. Whether a count of 0 is
   legal is decision D2.

5. **Label arrays get full path semantics** (§3.4):
   - a constant index `R[k]`;
   - a variable index `R[j]` (a disjunction in a constraint, a dispatch in
     procedural code);
   - `R.size()`;
   - `foreach (R[i])` in constraints;
   - references from the parent's `with`.

   A reference to `R[k]` implies that copy `k` exists (D3).

---

## 1. What the LRM requires

| # | Requirement | Source | Example(s) |
|---|---|---|---|
| L1 | `replicate ( [i :] expr ) [R[] :] stmt`. The index `i` ranges over `0..N-1` and is scoped to the statement. | 11.5.1.1 syntax, b | 113 |
| L2 | `expr` is an integer expression (int or bit). The LRM says "positive"; see D2. | a | — |
| L3 | **In-place expansion:** N copies behave as N occurrences of the statement directly in the enclosing scope. Under `parallel` that is N parallel branches, under `schedule` N scheduled members, under `select` N alternatives, under `sequence` N sequential statements. There is no extra scheduling layer. | intro, c | 112, 113, 332, 339, 341, 343 |
| L4 | The count is known as part of the solve process. It may be a rand attribute solved with the action, or computed in `pre_solve`/`post_solve` (Ex 24: `foo_list2.size()`). It may not read an attribute assigned in `body`/`run_start`/`run_end`. | d | 24, 112, 115 |
| L5 | A label array `R[]` names copy k as `R[k]`. Handles declared in the copy, and labels nested in it, are reachable by indexing `R` and by "other array operators", from the activity, from the parent action's constraints, and from outside the action (a `with` on a traversal of it). | e; 11.8.3 | 115 |
| L6 | A label inside a replicate is an error unless the replicate has a label array. | f; 11.8.2 | 116 (`L: select`) |
| L7 | Traversing a handle declared *outside* the replicate inside it is an error. A handle declared inside it, an anonymous `do`, and `c_arr[i]` (each element a distinct handle) are allowed. | g; 11.3.1.1 c | 116, 339 |
| L8 | Each copy is a distinct action execution. Copies under `parallel` overlap in time, so their resource and address claims must be satisfiable concurrently. Ex 341 is an *error*, an unsat. | c; 21.11.6 | 332, 341, 343 |
| L9 | A constraint written in a copy may use the index (`with { size == i*10; }`). After expansion it is that copy's constant. | b, c | 113, 114, 339 |
| L10 | A rand count is solved with the rest of the scenario, so lookahead applies. For example, `RL[count-1]` in an `if`, and a parent's `RL[0].a.x == 10` must be satisfiable with the chosen count. | d, e; 13.4.9 | 115 |
| L11 | Nesting: a replicate in a replicate, a label array in a label array (`R[i].S[j]`), and a replicate in a labeled scope (`L.R[i]`). | e; 11.8.3 | — |
| L12 | Activity handle semantics apply per copy. A handle is reset on entry to its scope (11.3.1.1 b), and the component context is chosen independently for each copy (11.3.1.1 f). | 11.3.1.1 | 332 |

---

## 2. Where we are

The evidence comes from a survey of every layer on 2026-12-13, with about 40
probe models run through parse → ast2ir → `PSSToScenarioPass` → bc.

| # | Status | Evidence |
|---|---|---|
| L1 | ✅ Parsed and linked. The index is scoped to the statement. | pssparser `ast/activity.yaml:972`, `AstBuilderInt.cpp:3324-3374`; pssc `ast2ir.py:3489-3500`; ir-core `activity.py:318-336` (`count`, `index_var`, `label`, `body`, `stmt_label`) |
| L2 | ❌ No type or sign check anywhere. A negative count **hangs** in a sequential scope (`repeat (-1)` too, `be-bc lower/control.py:111-147`). Under `parallel` it gets the misleading "must be a constant" refusal. | probes |
| L3 | ⚠ Partial. A constant count works in every context (`lower.py:309-381` `_expand_select_replicates`/`_replicate_copies`). A non-constant count works only sequentially and unlabeled (`ScLoop`, `lower.py:1207-1214`). Elsewhere it is refused at `lower.py:363` ("…its count must be a constant"). | `test_replicate_branches.py`, `test_bc_select_replicate.py` |
| L4 | ❌ No rule-d check. `sample_points.py:290` already classifies the count as a *structural* read, but nothing turns that into an error. | — |
| L5 | ⚠ Constant-index paths work: `R[1].p.v` from parent constraints and `with`, and `L.R[i]`. They fail in these cases: an `if (R[1].p.v ...)` once the replicate is under `parallel` (this is general to labeled blocks; `be-bc lower/procedural.py:2348` "reference through ExprAttribute"); a non-constant `R[k]` in a constraint ("unsupported constraint expression ExprAttribute") or in an `if`; and a non-constant count with `R[]` (`action_tree.py:888-898`). `R.size()` and `foreach` over `R` are untested. pssparser fails to link a parent constraint that is written *before* the activity and goes through any label: "'v' was left unbound by pssparser". | `test_replicate_labels.py`; probes |
| L6 | ❌ Silently accepted, sequentially and under `parallel`. pssparser has only a comment (`TaskBuildSymbolTree.cpp:2168`). The only related refusal is the `L: replicate` one at `lower.py:357`. | probes |
| L7 | ❌ Sequentially it runs the outer handle N times. Under `parallel`/`schedule` it is refused with the generic "traversed again" message (`action_tree.py:~875`). `replicate (i:N) c[i]` lowers to a `match` and is not bounds-checked at compile time; `repeat`'s `_pick_elements` (`lower.py:421-507`) is not applied to `replicate`. | probes |
| L8 | ⚠ It holds for unrolled copies, which are distinct nodes. `_claim_disjoint` notes that it does not cover "the iterations of a `replicate` in a parallel (one node)". Ex 332/341/343 are not in any test. | `lower.py:~1095` |
| L9 | ✅ The index works in `with`, `if` and activity constraints. | `test_bc_loop_index_with.py` |
| L10 | ❌ Ex 112 and Ex 115 are refused. A rand count reaches a cone only as an unlabeled sequential loop bound. | `activity_shapes.pss:117` refused (`docs/pss-feature-support.md:35`) |
| L11 | ✅ With constant counts. | probes |
| L12 | ⚠ This holds when unrolled. For a reused loop node, see risk K1 (§9). | — |

The other targets:

- **Legacy SV** (`targets/sv/lower_activities.py:815-861`) emits
  `fork for (...) begin ... end join`. That is one branch containing a
  loop, so the copies run sequentially. `stmt_label` is ignored, and the
  loop index is not `automatic`.
- **Pure SV** (`sv/lower_pure.py:195-201,548-554`) treats `replicate` as
  `repeat`.
- **C sw** refuses it (`sw_lower.py:436`).
- **op-model** refuses any activity.

Some docs are stale; they are corrected in §6:
- `activity-p1-plan.md:351`
- `cut-points.md:120`
- `activity-p0-plan.md:449,531`
- `activity-flow-resource-bc-design.md:267`
- `d-activities.md:148`, which contradicts the code

---

## 3. Design

### 3.1 Front-end rules (L2, L4, L6, L7)

These are *language* errors. Every PSS tool should report them, so they
belong to pssparser's semantic checks (D1). pssc adds the one rule that
needs exec-block data flow (rule d).

| Rule | Check | Where | Located at |
|---|---|---|---|
| R-a | The count's type is an integer (int, bit, or an enum? see D2). | pssparser semantic check | the count expression |
| R-a′ | A *constant* count that is negative. | pssparser | the count expression |
| R-f | A label (`L:` on a statement, or a labeled traversal `L: do T`) whose nearest enclosing `replicate` has no `R[]`, unless a labeled scope or a nested `R[]` intervenes, since that gives a unique path. | pssparser, in `TaskBuildSymbolTree` where the comment already sits | the label |
| R-g | A traversal `h` / `h[e]` inside a replicate, where `h` is declared outside it. Allowed only when the index list contains an expression that depends on the index of every replicate between the declaration and the traversal (`c_arr[i]`). A constant subscript (`c_arr[0]`) is an error when the count may exceed 1, which is decided statically for a constant count and at run time otherwise (§3.5). | pssparser (structural part); pssc/ir-core (count part) | the traversal |
| R-d | The count expression reads an attribute that a `body`/`run_start`/`run_end` exec block writes. The reads that matter are the containing action's own fields and the fields of handles traversed earlier in the activity. | ir-core `sample_points.py`, which already marks the count *structural*: a structural read of a runtime-assigned field becomes a located `LoweringError`. pssc reports it through `CompileError`. | the count expression, plus a note at the assignment |

Two items are related but separate cross-repo fixes, since they are not
specific to replicate:

- pssparser's failure to link a pre-activity constraint through a label;
- `repeat (-1)` hanging.

The run-time counterpart of R-a′ is §3.6.

### 3.2 The node-array record

ir-core, `xf/pss_lower/action_tree.py`, gains `ScNodeArray`. There is one per
replicate site:

```
ScNodeArray
  site            the ActivityReplicate (and its stmt_label/label)
  elem            the element subtree: its own ScActionTree fragment,
                  laid out once (stride = elem slots)
  count           the count expression, as lowered
  count_kind      CONST(n) | SOLVED(var-slot) | KNOWN(expr) | UNBOUNDED
  capacity        n for CONST; static max for Bounded; None otherwise
  realization     UNROLL | LOOP | SPAWN | BOUNDED          (§3.3)
  coupling        the reasons it is coupled (for diagnostics), or ()
  extent_slot     slot holding the count once evaluated (BOUNDED/SPAWN)
```

`count_kind` is one of:
- `CONST(n)`: the count folds to `n`.
- `SOLVED(var-slot)`: the count is a rand leaf of a cone, or an expression
  over such leaves.
- `KNOWN(expr)`: the count is fixed before the site's solve, for example
  from `pre_solve`, a non-rand attribute, or a committed earlier node.
- `UNBOUNDED`: no static maximum can be derived.

Every consumer reads this record:
- the layout and slot numbering;
- `ScopeKind.REPLICATE_ITER`;
- cones (`ConeTable`);
- path resolution (§3.4);
- handle-array picks (§3.5);
- sample points;
- the manifest's `_flow`;
- bc.

The front end's IR (`ir.ActivityReplicate`) is unchanged. Today two places
handle replicate in their own way:
- `_expand_select_replicates`/`_replicate_copies`, which expand before the
  tree is built;
- `_unroll_replicate`, which unrolls during lowering.

Both become the UNROLL case of this one record. That matches the AGENTS.md
rule "count slots in one place".

**Capacity.** For a non-constant count, the capacity is the upper bound of
the count's domain. That bound comes from the count expression's interval
over its operands' declared domains (`rand int in [2..4]`, `bit[3]`), refined
by unary constraints in the count's cone (`count < 8`). ir-core does this
interval walk; `IntSemantics`-style range analysis is the model, but it lives
in ir-core and pssc does not import it. A capacity above
`--replicate-capacity-max` (default 64; D5) is treated as unbounded.

### 3.3 Classification: coupled or not, and the realization

An element is **coupled** if any of the following holds:

1. **Paths:** a path through the label array (`R[k]...`, `R[j]...`,
   `R.size()`, `foreach R`) appears anywhere outside the element. That
   includes the parent's activity, its constraints, an `if`/`match`
   condition, and a `with` on a traversal of the parent.
2. **Cones:** a constraint inside the element, or on a node in it, mentions a
   node outside the element that is not yet committed when the element runs.
   An example is `replicate(3) do B with { x < c.x; }; c;`. Equivalently,
   `ConeTable` puts an element node in a cone that also contains a node
   outside the element.
3. **Flow:** `IclTable` matches an element's flow-object input or output with
   a node outside the element. This covers inference and `bind`, for example
   Ex 14 with `schedule` + `replicate`. A copy whose inputs are all satisfied
   inside itself is not coupled by this rule.
4. **Static resources:** the element locks or shares a pool together with a
   sibling inside a `schedule` whose *order* the planner chooses (D4 of the
   activity design). A plain `parallel` with footprints is not coupled,
   because footprints are run-time (§3.7).

Which realization a site gets:

| count_kind | context | coupled | Realization |
|---|---|---|---|
| CONST | any | any | **UNROLL**: today's path, now also for every coupled case |
| non-CONST | sequence | no | **LOOP**: today's `ScLoop`, one reused element node |
| non-CONST | parallel / schedule | no | **SPAWN** |
| non-CONST | select | no | **BOUNDED** with a capacity: a `select` alternative is chosen by the planner, so the copies must exist as alternatives. If there is no capacity, the site is refused with a located error. |
| SOLVED / KNOWN with capacity | any | yes | **BOUNDED** |
| UNBOUNDED | any | yes | refused with a located error that names the coupling reason and suggests bounding the count's domain (D6) |

LOOP needs a precondition that today's code does not check: no element node
may be in a cone with a later node outside the element (rule 2). Today the
reused node silently loses the earlier iterations' values when a later node's
constraint should see all N of them (risk K1). Under this design such a site
is coupled, so it becomes BOUNDED or UNROLL. The same correction applies to
`repeat`, but only to its analysis: `repeat` iterations remain one node in the
LRM's sense, and the `repeat` case is tracked separately (D7).

### 3.4 Label arrays and paths (L5, L10, L11)

The path resolver `RL[...]...` maps to slots through `ScNodeArray`. Each
kind of reference is handled as follows:

| Reference | Constraint context (cone, parent, `with`) | Procedural context (`if`/`match` condition, exec of the parent) |
|---|---|---|
| `R[k]`, constant k | element k's slots. Under BOUNDED it adds the **existence constraint** `k < count` (D3). | element k's slots. Under BOUNDED it is a located run-time error if `k >= extent`. |
| `R[j]`, variable j | `∨_{k<cap} (j == k ∧ C[R[k]])`, plus `0 <= j < count`. UNROLL uses the count as the capacity. | a dispatch over `k < cap` (one copy of the access per element), as is already done for component arrays. Out of range is a located error. |
| `R.size()` | `count` | the extent slot |
| `foreach (R[i]) C` (constraint) | `∧_{k<cap} (k < count → C[k])` | n/a |
| `R[k].S[m]...` (nested) | composed per level, with an existence constraint per level | composed per level |

Under BOUNDED, the element's own constraints (the element type's constraints,
`with` blocks and activity constraints in the element) become
`k < count → C_k`. An inactive element's leaves are unconstrained and are not
committed. The solver sees the implication only, so no new solver feature is
needed. `cut-points.md`'s note that `R[0].a.x` across iterations is refused
becomes obsolete.

**The `ExprAttribute` gap.** An `if (L.a.x ...)` through any labeled block
under `parallel` fails in bc procedural lowering today. The fix is to resolve
the path through the action tree to a node slot, as the constraint path
already does, rather than lowering `ExprAttribute`. It is fixed once for
labels in general; replicate is one user of it.

An `R` reference from **outside** the action (Ex 115:
`do my_compound with { RL[0].a.x == 10; }`) is a reference to a node of the
traversed action's tree (`TypeExprRefTraversed`). It goes through the same
resolver, so the existence constraint applies there too.

### 3.5 Handle arrays inside a replicate (L7)

`_pick_elements` (`lower.py:421-507`) is generalized from
`ActivityRepeat`-with-index to "a loop or replicate whose index picks
elements of a handle array":

- **CONST count:** unroll and pick, as for `repeat`. An index past the end is
  a compile-time located error.
- **Non-constant count:** each `c[e(i)]` is an existing node of the array, so
  the array size `M` is a natural capacity: BOUNDED with
  `capacity = min(cap(count), M)`. The constraint `count <= M`, or the bound
  `e(i) < M` for every `i < count`, is added as an implied constraint when the
  count is SOLVED. When the count is KNOWN, exceeding the bound is a located
  run-time error. Today it is a `match` error.
- **Rule g at run time:** a node visited twice in one scope instance, where
  `e(i)` is not injective (`c[i/2]`), is a located run-time error. It is
  reported through the existing `act.visits` counter, which today only
  renumbers `uid`.

Ex 339 (`parallel { replicate (i:4) s[i] with {...} }`) is then UNROLL over
the existing nodes.

### 3.6 The count at run time (L2, L4)

The count is evaluated once, when the statement is reached. For BOUNDED and
SPAWN, it is written to `extent_slot`, which is what `R.size()` and the
existence checks read. Under rule d, that value equals the solved value.

- A **negative** count is a located run-time error. It is
  `ERROR` + `src_ref`, shared with `repeat`, and it fixes the hang. When the
  count is SOLVED, the implied constraint `count >= 0` is added (`>= 1` if D2
  says so), so the solver never chooses an illegal value. A user-visible error
  then only arises from a KNOWN value, for example a `pre_solve` computation.
- A count of **0** expands to nothing (D2).

### 3.7 bc execution

**UNROLL and LOOP.** No change in kind. UNROLL now also covers the coupled
cases that today's `_expand_select_replicates` refuses for want of a constant.
Sites that are realized today keep their bytecode, and the gate for that is
the golden and trace tests (§5.4).

**SPAWN (new).** This is a dynamic fork, `PAR_N count, elem_coro`, with these
semantics:

- **Branches:** `count` branches are spawned, with index `0..count-1` in a
  frame-local register.
- **Detached activation:** each branch runs the element as a *detached
  activation* on its own object. This is the path an action traversal outside
  an activation already takes (`_new_obj`). Because the element is uncoupled,
  nothing outside reads its slots.
- **Join:** the join follows the enclosing parallel's join spec. The copies
  are *members* of the enclosing `parallel`/`schedule`, not a nested
  `parallel` (L3). So when the enclosing scope has
  `join_first(n)`/`join_select`, the PAR_N's branches are registered with that
  enclosing join, not their own. The enclosing PAR therefore gets a dynamic
  branch set: static branches plus PAR_N groups.
- **Schedule:** an uncoupled `schedule` member runs as a parallel member,
  exactly as D4 of the activity design runs a non-interacting `schedule`
  today.
- **Seeds:** branch k is keyed `(site, k)` (`seed_mode="keyed"`). A constant
  count therefore draws the same values whether it is unrolled or spawned.
  That property is what the differential test in §5.3 relies on.
- **Resources, address claims and executors:** they work per branch through
  the existing run-time mechanisms. Footprint probing for a `parallel` that
  locks pools probes one traversal of the element, as it already does for a
  static branch. The address ledger is run-wide. Component choice is per copy
  (L12).
- **Spec:** be-bc `docs/spec/activation.md`, plus a new section in
  `docs/spec/control.md` or wherever PAR is specified.
- **C engine:** the native engine refuses `PAR_N` up front, as it refuses
  activations (P1-D6).

**BOUNDED (new, no new opcode).** The capacity's elements are laid out
statically, so `ScInvoke.child_base` stays static. AGENTS.md's rule "no opcode
takes a slot from a register" holds.

- The activity is emitted `capacity` times, element k guarded by `k < count`,
  which is read from the cone's solution or `extent_slot`.
- Under `parallel`/`schedule`, an inactive copy is **not spawned**. The
  enclosing PAR gets a branch mask, so an inactive copy cannot satisfy a
  `join_first` or occupy a `schedule` slot.
- Under `select`, an inactive copy's guard is false.
- **Code size** is `capacity × element`. That is why the capacity has a limit
  (D5).
- **Solving:** a member of a cone solves through `SOLVE_NODE` as today. The
  count is a variable of the same cone, and inactive leaves are not committed.

### 3.8 Other targets

- **Pure SV:** a concurrent replicate lowers to
  `for (int k = 0; k < count; k++) fork automatic int i = k; begin ... end join_none`
  followed by `wait fork` in an isolating `fork begin ... end join`. That is
  N real branches. A label array becomes an array of per-copy handle variables
  of size `capacity`, BOUNDED; a SPAWN site needs no array. A coupled
  non-constant site whose capacity is unknown is refused, as on bc.
- **Legacy SV:** it refuses a non-constant concurrent replicate with a located
  error instead of serializing it (D8), and keeps the constant case by
  emitting N branches.
- **Both SV targets:** the user guide's ✅ is corrected to state what is
  supported.
- **C sw and op-model:** unchanged. They refuse, and they already do so with a
  location.

---

## 4. Diagnostics

Every message is located (`diag.at` / `Refusal` / pssparser marker). The text
is indicative.

| Id | When | Text |
|---|---|---|
| E-a | count not an integer | `replicate count must be an integer expression (int or bit) (LRM 11.5.1.1 a)` |
| E-a′ | constant count < 0 (or < 1, D2) | `replicate count is <n>; it must not be negative (LRM 11.5.1.1 a)` |
| E-d | count reads a runtime-assigned field | `replicate count reads '<f>', which exec <kind> of '<T>' assigns at run time; the count must be known when the scenario is solved (LRM 11.5.1.1 d)` + note at the assignment |
| E-f | label without a label array | `label '<L>' inside a replicate needs an iteration label on the replicate (replicate (N) R[]: ...): each copy would declare '<L>' (LRM 11.5.1.1 f, 11.8.2)` |
| E-g | outer handle traversed | `handle '<h>' is declared outside this replicate and would be traversed once per copy (LRM 11.5.1.1 g); declare it inside the replicate, or index a handle array by the replicate index` |
| E-g′ | same element traversed twice (runtime) | `handle '<c>[<k>]' traversed by copies <i> and <j> of the replicate at <loc> (LRM 11.5.1.1 g, 11.3.1.1 c)` |
| E-cap | coupled with no capacity | `replicate at <loc> needs a bounded count because <reason>; its count '<expr>' has no upper bound below <max> (constrain its domain, e.g. rand int in [0..8])` |
| E-neg | run-time count < 0 | `replicate count evaluated to <n> (LRM 11.5.1.1 a)`, also for `repeat` |
| E-idx | `R[k]`, k ≥ extent (procedural) | `R[<k>] does not exist: the replicate at <loc> made <n> copies` |

The existing `lower.py:357` (`L: replicate` inside parallel without `R[]`)
and `lower.py:363` ("must be a constant") refusals are removed. The first is
subsumed by E-f where it applies; otherwise the site is realized.

---

## 5. Tests

### 5.1 Corpus (`packages/pss-corpus/compliance/`)

The corpus checker's activity model gives `replicate` a constant `count`.
It needs:
- `count` given as an expression over the solved trace, so that a rand count
  can be checked;
- per-copy labels `R[k]` in the expected trace.

These are additions for the corpus owner. Per AGENTS.md, corpus models are
never edited to make pssc pass.

New tests:
- `act.replicate.par_rand`: Ex 112
- `act.replicate.label_rand`: Ex 115, both the parent's `if` and a `with`
  from outside
- `act.replicate.sched_index`: Ex 113/114, held to the same trace as the
  hand-expanded model
- `act.replicate.select`: N alternatives, chosen with weights
- `act.replicate.zero`: decided by D2
- `act.replicate.nested`: `R[i].S[j]`
- `act.replicate.handle_array`: Ex 339 shape
- `resource.replicate_exec`: Ex 332
- `mem.replicate_unsat`: Ex 341, expected outcome is an unsat error
- `mem.replicate_group`: Ex 343
- `act.replicate.size`: `R.size()` and `foreach` in a constraint

Negative tests (`neg/`), each requiring a located error:
- `neg.replicate.label_no_array`: rule f, Ex 116 `L:`
- `neg.replicate.outer_handle`: rule g, Ex 116 `a;`
- `neg.replicate.count_runtime`: rule d
- `neg.replicate.count_negative`
- `neg.replicate.count_type`

### 5.2 pssc focused tests (`tests/unit/integration/`)

- **`test_replicate_realization.py`:** the classifier's choice for each row
  of the §3.3 table, read from `ScNodeArray.realization`, including the
  coupling reason for each of the four coupling kinds.
- **`test_replicate_counts.py`:**
  - rand, pre_solve-computed and earlier-node counts;
  - 0;
  - negative (a compile error for a constant, a run-time error for a KNOWN
    count, and never chosen for a SOLVED count);
  - every case in sequence, parallel, schedule and select.
- **`test_replicate_paths.py`:** each row of the §3.4 table, in constraint
  and in procedural context; the existence constraint; out of range.
- **`test_replicate_handle_arrays.py`:** §3.5, including E-g′.
- **`test_replicate_join.py`:** a SPAWN group and a BOUNDED mask under
  `join_first(1)`, `join_select` and `join_branch`. An inactive or spawned
  copy is a member of the *enclosing* join.
- **Existing tests:** `test_replicate_branches.py` and
  `test_replicate_labels.py` keep passing unchanged. The refusal at
  `test_replicate_branches.py:6` is turned into a positive case.
- **Registry:** `test_activity_ir_registry.py` gains rows for each
  realization.

### 5.3 Calibrated and differential tests

- **Lookahead (L10), calibrated as AGENTS.md requires.** Ex 115 with a
  parent `RL[0].a.x == 10` and an element constraint that makes some counts
  infeasible must fail on some seed with `lookahead=False` (`unsat_seeds`).
- **Coupling (K1), calibrated.** `replicate(3) do B with {x < c.x;}; c;` must
  check `c.x > max(B.x)` over every copy. It must fail with the classifier
  forced to LOOP, a test-only knob.
- **Realization differential.** For constant counts, force SPAWN and BOUNDED
  through the test-only knob and require the *same* trace as UNROLL over 50
  seeds. Keyed seeds make that a check (§3.7).
- **Concurrency (L8).** Ex 341 must be unsat under SPAWN and under UNROLL.
  The same model with `repeat` must pass.

### 5.4 Non-regression

- The goldens are unaffected, because the op-model targets are untouched.
- `test_activity_bc_runs.py`, `test_lookahead.py`, `test_scope_solve.py` and
  `test_bc_select_replicate.py` keep passing.
- Bytecode for UNROLL and LOOP sites is compared before and after, so a
  model with no SPAWN or BOUNDED site keeps its bytecode.
- `tests/compliance` and `expected/bc.toml` keep passing. `act.replicate.001`
  stays PASS.

---

## 6. Docs

**Updated:**
- `docs/pss-feature-support.md`
- `docs/design/pss-features-work/d-activities.md` (ACT-REP rows; line 148
  is wrong today)
- `docs/pss_to_sv_user_guide.md:319`

**Stale lines corrected:**
- `activity-p1-plan.md:351`
- `cut-points.md:120`
- `activity-p0-plan.md:449,531`
- `activity-flow-resource-bc-design.md:267`

**be-bc spec:**
- `docs/spec/activation.md`: node arrays, extent and existence
- the control spec: `PAR_N`, branch masks and join membership

**AGENTS.md:** the "Activities on bc" paragraph "A labeled `replicate` is
unrolled onto its nodes" becomes a short statement of §3.2/§3.3, covering:
- one node-array record;
- coupling decides the realization;
- no new opcode takes a slot from a register.

---

## 7. Phasing

| Phase | Content | Exit |
|---|---|---|
| **P0** | Baseline logs. Probe models from the survey turned into xfail tests, one per gap in §2. Calibrated K1 test written first, to confirm or refute the risk. | §2 gaps are each a named xfail |
| **P1 — Rules** | E-a, E-a′, E-f, E-g in pssparser (D1); E-d via sample points; E-neg run-time, shared with `repeat` (fixes the hang); `_pick_elements` for replicate and E-g′. Cross-repo: pssparser pre-activity label link. | neg corpus tests located; probes for f/g/negative fail correctly |
| **P2 — Node array** | `ScNodeArray`; the classifier; capacity analysis; UNROLL and LOOP re-expressed on it with no bytecode change; K1 coupling moved to UNROLL. | bytecode unchanged for existing tests; K1 calibrated test passes |
| **P3 — Paths** | §3.4 resolver: constant/variable `R[k]`, `size`, `foreach`, existence; the `ExprAttribute` procedural fix for labels in general. | `test_replicate_paths.py` |
| **P4 — BOUNDED** | guarded cone constraints; masked PAR; select alternatives. Ex 115 runs. | Ex 115 corpus test PASS; lookahead calibrated |
| **P5 — SPAWN** | `PAR_N`, detached element activations, join membership; C engine refusal; be-bc spec. Ex 112 runs. | differential test; Ex 332/341/343 |
| **P6 — SV** | pure SV fork-per-copy and per-copy handles; legacy SV refusal (D8). | SV sim tests under Verilator |
| **P7 — Docs** | §6. | doc tests green |

P1 is independent of the rest and is the cheapest set of fixes for the
silent miscompiles. P3's `ExprAttribute` fix is independent too.

---

## 8. Decisions

All eight were accepted as recommended by the owner on 2026-12-13.

| # | Question | Decision (accepted) |
|---|---|---|
| D1 | Where do the language rules f, g, a live: pssparser, or a pssc gate? | **pssparser.** They are LRM errors that every tool should report, and pssparser already owns label scoping (Q4). pssc adds only rule d, which needs exec data flow. If pssparser cannot take them soon, add a temporary pssc gate behind a test that fails once pssparser reports the error, so the gate is removed. |
| D2 | A count of 0, given the LRM's "positive": legal (empty), or an error? Is an enum count legal? | **0 is legal and expands to nothing.** Ex 24's `foo_list2.size()` can be 0, `repeat (0)` is legal, and treating "positive" as "non-negative" is the reading that keeps Ex 24 valid. Negative is an error. Enum counts are an error. Raise "positive" with the LRM committee. |
| D3 | Does a reference to `R[k]` imply that copy k exists (`k < count`), or is the constraint vacuous when copy k does not exist? | **It implies existence.** A constraint on a non-existent action cannot be satisfied, in the same way as an out-of-range array element. For Ex 115, the parent's `RL[0]…` then forces `count >= 1`, which the domain `[2..4]` already gives. |
| D4 | Must the copies of a SPAWN site be members of the *enclosing* join (`join_first`, `join_select`), or may they form a nested `parallel`? | **Members of the enclosing join.** L3 says there is no extra scheduling layer, so a nested `parallel` would change `join_first(1)`'s meaning. |
| D5 | The capacity limit (`--replicate-capacity-max`, default 64). | **64.** The limit bounds BOUNDED code size, which is `capacity × element`. Beyond it, a coupled site is refused with E-cap; an uncoupled site does not need a capacity. |
| D6 | Coupled and unbounded: refuse (E-cap), or implement a re-planned solve that grows the array? | **Refuse for now.** Growing the array needs a dynamic layout, against the rule that slots are static. Revisit if a real model needs it. |
| D7 | K1 (a reused loop node in a cone with a later outer node) affects `repeat` too. Fix it here for `repeat` as well? | **Detect and refuse for `repeat`** with a located error. `repeat` iterations have no per-copy identity, so unrolling a `repeat` by count is a separate change. Fix it for `replicate` by coupling, as designed here. |
| D8 | Legacy SV: refuse non-constant concurrent `replicate`, or bring it up to pure SV's design? | **Refuse**, and fix the constant case. Legacy SV is not where new activity work goes. |

## 9. Risks

- **K1 (CONFIRMED in P0): a reused loop node in a cross-node cone.** A node
  reused across iterations that sits in a cone with a later outer node
  constrains that node against the *last* iteration only. Probe:
  `P c; activity { replicate (3) { do P with { v < c.v; }; } c; }` gives
  e.g. `[11, 5, 6, 8]` (c=8 < copy 0's 11) on 9 of 30 seeds; the same
  traces for `replicate (3)`, `replicate (n)` with `n == 3`, `repeat (3)`
  and `repeat (n)`. So a *constant* sequential unlabeled `replicate` is a
  loop today too, not unrolled, and is affected: L12 is ❌ for it, not only
  for rand counts. This does not change the design: §3.3's coupling rule
  makes such a site UNROLL (P2), and D7 (refuse `repeat` in such a cone,
  located) is now live, not moot. Tests:
  `tests/unit/integration/test_replicate_gaps.py::test_k1_*`.
- **Join membership** (D4) changes the enclosing PAR's branch set from static
  to static-plus-groups. The P5 change to `lower_par` and the interpreter's
  JOIN is the largest single change in this design.
- **Code size of BOUNDED.** `capacity × element`, nested BOUNDED sites
  multiply. The classifier refuses when the product exceeds the limit, not
  only the single capacity.
- **Capacity from constraints.** If the interval refinement is weak, BOUNDED
  will not apply where a user expects it. E-cap says why, and naming the
  domain fixes it.

---

## 10. Progress log

Resume from here. Python: `direnv exec . packages/python/bin/python -m pytest`
(there is no `../python`). Nothing is committed (owner's rule).

### P0 — baseline and gap probes ✅ (2026-12-13)

- [x] K1 calibrated test written first; **K1 confirmed** (§9).
- [x] `tests/unit/integration/test_replicate_gaps.py`: one strict xfail per
  §2 gap (K1 ×3, L2 ×4, L3 ×2, L4, L5 ×6, L6 ×2, L7 ×4, L8, L10) plus a
  passing L8 constant-count test. 24 xfailed, 1 passed (~60 s; the two
  run-time negative-count probes run in a subprocess with a 30 s timeout
  because today they hang). Each was checked with `--runxfail` to fail for
  the stated reason. Not probed: L1, L9, L11 (✅ in §2).
- [x] Baselines (logs were in `/tmp/repl-p0/`, not kept):
  - `tests/unit` (run in chunks; the whole suite in one run exceeds 10 min):
    11 failures, all pre-existing/environmental: `test_doc_references` ×6
    (one is caused by this uncommitted doc: `docs/design/replicate-design.md
    has no archived-note banner` — fix in P7 by moving it or adding it to the
    allow-list), `test_style_discovery` ×5 (an `acme` style plugin installed
    in the venv).
  - `tests/progseq -k golden`: 25 passed.
  - `tests/compliance`: **not a usable baseline**: `z3` is not installed in
    the venv (`pss_corpus/smt.py` imports it), so ~2100 cases fail with
    `ModuleNotFoundError: z3`; `test_handoff_roundtrip.py` runs > 10 min.
    Needs `z3-solver` installed before P1's corpus exit check.
  - be-bc `packages/zuspec-be-bc/tests`: 650 passed, 3 skipped.
- Side finding (L5): `constraint R[k].p.v == 5` with `rand bit[1] k` is a
  *silent miscompile* today (runs, 5 not in the trace), not a refusal.

### P1 — rules
- [x] E-neg at run time, shared with `repeat` (hang fixed). Cause: VM
  registers hold raw two's-complement bits and the counted loop's `i < n` was
  an unsigned compare, so -1 looped ~2^64 times. be-bc `lower/control.py`
  `_lower_counted` now evaluates the count with its type and, when signed and
  not a non-negative constant, calls `_check_count_not_negative` (an
  `error()` with `"<replicate|repeat> count evaluated to %d (LRM 11.5.1.1
  a)"`). foreach callers pass `check_neg=False`. To name the construct, ir-core
  `ScLoop` gained `construct: str = "repeat"`; `pss_lower/lower.py` sets
  `"replicate"` for sequential replicate. xfail removed from
  `test_l2_negative_count_at_run_time_is_an_error`. Checks: gaps+replicate
  files 26 pass/22 xfail; be-bc 650; ir-core 263; goldens 25; integration
  `-k "repeat or replicate or foreach or loop"` 143 pass.
- pssparser *can* be changed and rebuilt here (so D1 is followed, no pssc
  gate): `ninja -C packages/pssparser/build && ninja -C packages/pssparser/build install`
  (~150 s from clean; the Python extensions ctypes-load `build/lib/libpssparser.so`,
  so no `build_ext` is needed for C++ check changes). Verified with an
  unmodified rebuild; replicate tests unchanged.
- [x] E-a′ constant negative, E-a enum count. pssparser
  `TaskResolveRefs::checkReplicateCount` (called from `visitActivityReplicate`
  after the count resolves): a count whose `TaskExprTypeCat::typeOf` kind is
  known and not Int/Other gets `replicate count must be an integer expression
  (int or bit) (LRM 11.5.1.1 a); this one is <type>`; otherwise it folds with
  the lint `lint::lib::ConstEval` (literals and `const` fields only; template
  value params not folded) and a signed negative value gets `replicate count
  is <n>; it must not be negative (LRM 11.5.1.1 a)`. Markers sit on the
  replicate statement (an `IExpr` has no location). Known gap: the folder
  takes signedness from the operands, not the declared type, so `1 - 3` or
  `static const int A = 1; replicate (A - 3)` folds unsigned and is left to
  the run-time check. Tests: pssparser `tests/python/linking/test_replicate_count.py`
  (9); pssc gaps file drops two xfails and adds folded/accepted cases.
  `repeat` gets no compile-time check yet. Checks: pssparser tests/python
  9362 pass; pssc integration 1763 pass; be-bc 650; goldens 25.
- [x] E-f, E-g in pssparser `TaskResolveRefs`. E-f: `visitActivityReplicate`
  calls `checkReplicateLabels(body)` when the replicate has no `RL[]:`; it
  reports every statement label under the body (and a nested replicate's own
  label array), stopping at a nested replicate, whose body is checked when it
  is visited. E-g: `m_replicate_s` stacks the replicates being walked;
  `visitActivityActionHandleTraversal` reports an action field (IField or
  IActionHandleField with an action type) that the innermost replicate's body
  does not declare (`activityDeclares`; AST parent links do not reach the
  replicate) and whose path has no subscript (`c[i]`, `c[0]` are left to
  E-g′). Handles declared in the body (`replicate (2) { A a; a; }`, Ex 115)
  are accepted. Existing pssparser tests that traversed an outer handle in a
  replicate were illegal and now use `do A;` (`parsing/test_activity_gaps.py`,
  the `scripts/refcov_slots.py` fixture). Tests: pssparser
  `tests/python/linking/test_replicate_rules.py` (18); pssc gaps file drops
  the L6 and L7-outer-handle xfails. Checks: pssparser tests/python 9380 pass;
  pssc integration 1768 pass; be-bc 650; ir-core 263; goldens 25.
- [x] E-g′ and the element bound for a replicate over a handle array:
  ir-core `action_tree.py` `_pick_elements` now handles `ActivityReplicate`
  like `repeat` (the index's constant count is passed down), and calls
  `_check_replicate_elements` for a constant count: each copy's body has the
  index fixed (`subst_names`), and every `c[e(i)]` that folds to a constant
  (`_fold_index`; `_copy_traversals` takes only the selected case of a
  `match` already made by an earlier pass) is checked: `c[k]`, k ≥ size →
  "c[k] does not exist: … copy i of the replicate at line L traverses it";
  the same element in two copies → "handle 'c[k]' traversed by copies i and
  j … (LRM 11.5.1.1 g, 11.3.1.1 c)". Not done: a non-constant count (stays a
  run-time `match` error; the §3.5 implied `count <= M` constraint is P3/P4
  work); nested arrays name the row-major flat index (`c[1]` for `c[0][1]`).
  Tests: pssc `tests/unit/integration/test_replicate_handle_arrays.py` (13);
  gaps file drops the L7 out-of-range xfail.
- [x] E-d: ir-core `lower.py` `_check_replicate_counts(icl)`, called from
  `_prune_selects` on the same `IclTable`, runs `SamplePoints` and refuses a
  point whose reader is `replicate` (the count reads an attribute of a handle
  traversed earlier whose run-time exec writes it). `repeat` counts are not
  refused. Not done: the "note at the assignment" (SamplePoint has no
  writer loc). Tests: `test_replicate_count_known.py` (6); gaps file drops
  the L4 xfail. Checks: pssc integration 1789 pass; errors/ir/sv 686; be-bc
  650; ir-core 263; goldens 25.

### P2 — classification and K1

- [x] P2.1 K1 coupling, syntactic form of §3.3 rule 2: ir-core
  `action_tree.py` `_unroll_coupled_loops(stmts)`, called from
  `Layouts.get` after `_pick_elements` and before `_Walker`. A loop (an
  unlabeled `replicate`, or `repeat`) is coupled when a constraint in its body
  (an `ActivityConstraint`, or a traversal's `with`) reads `self.X` (via
  `_self_roots`) where X is a handle or label traversed *after* the loop in
  document order and not inside it. Then: `replicate` with a constant count →
  rewritten in place into a block of N sequence blocks (index substituted,
  outer `stmt_label` kept); `repeat` → refused (D7, "a constraint in this
  repeat body reads c, traversed after the loop…"); `replicate` with a
  non-constant count → refused (BOUNDED is later). The pass restarts after
  each rewrite, so loops nested in the copies are checked too. Not covered:
  rule 2 through a type constraint of an element action (needs `ConeTable`),
  and rules 1, 3, 4. A node traversed in an earlier parallel branch counts as
  before. Tests: `tests/unit/integration/test_replicate_coupling.py` (5);
  gaps file: `test_k1_*[3]` and the repeat refusal pass, `test_k1_*[n]` stays
  xfail (needs BOUNDED). Checks: integration 890 + 906; errors/ir/sv 686;
  be-bc 650; ir-core 263; goldens 25.
- [x] P2.2a The site record: ir-core `action_tree.py` `ScNodeArray` (site,
  count, count_kind, capacity, realization, coupling; `.const`), built by
  `node_array(s)` and cached per layout in `TypeLayout.node_arrays` (keyed by
  `id(stmt)`, via `TypeLayout.node_array(s)`). Today's rule, unchanged:
  `R[]` label → UNROLL (non-constant count refused there, the O4 message);
  else LOOP. count_kind is CONST or UNBOUNDED for now (SOLVED/KNOWN and the
  capacity are P2.3). Readers: `_Walker._stmt` (REPLICATE_ITER unroll),
  `_unroll_one_coupled`, lower.py `_lower_stmt` and `_unroll_replicate`.
  Bytecode unchanged. Test: ir-core `tests/xf/test_node_array.py` (5).
  Not yet: `_expand_select_replicates`/`_replicate_copies` (P2.2b).
- [x] P2.2b Branch expansion reads the record: `node_array(s, branches_of=
  "select"|"parallel"|"schedule")` gives UNROLL with `coupling=(kind,)` and
  raises the "expands into one branch per copy, so its count must be a
  constant" error itself; lower.py `_replicate_copies` loops over its
  `.const` (the stray-label refusal still comes first). Messages and bytecode
  unchanged. Checks: integration 890 + 906; errors/ir/sv 686; be-bc 650;
  ir-core 270; goldens 25.
- [x] P2.3 A non-constant count gets a capacity: ir-core `count_capacity(count,
  leaves, constraints, types)` takes the interval of the count over the
  declared ranges of the attributes it reads (`leaf_domain`), narrowed by the
  action's unconditional unary constraints (`< <= > >= ==`, `in [..]`, `&&`;
  `rand int in [2..4] n` arrives as such a constraint, not as
  `Field.domain`), through `+ - *`. Upper bound above `CAPACITY_MAX` (64,
  D5) or unknown → None. `node_array` then gives SOLVED (reads a rand
  attribute) / KNOWN / UNBOUNDED; `TypeLayout` now holds `types` and passes
  its leaves and `type_constraints`. Nothing reads the capacity yet, so
  behaviour and bytecode are unchanged. Not done: the
  `--replicate-capacity-max` CLI flag (the constant stands for it);
  attributes of handles (`p.v`) and struct-type constraints give no bound.
  Checks: integration 890 + 906; errors/ir/sv 686; be-bc 650; ir-core 277;
  goldens 25.

### P3 — paths

- **P3.1 ✅ (2026-12-13)** The `ExprAttribute` gap (§3.4), fixed for labels in
  general. ir-core `lower.py` now sets `ScCoroutine.paths` (new field,
  `scenario.py`): each handle's path through named sub-activities → its node
  key (`L.p` → `p`, `R[1].p` → `p@1` under `parallel`), taken from the
  action tree's `TypeLayout.fields`. be-bc `procedural.py`
  `_index_handles(st, own, subtree, paths)` indexes the same slots under
  each path, and `_place` resolves `self.L.R[1]` through `_handle_path`.
  PAR/SELECT branch contexts now inherit `subtree` and `paths`
  (`context.py` `branch_inherit`, `src_subtree`/`src_paths`), so a branch
  can read its own handles (`parallel { { p: do P; if (p.v ...) } }`, refused
  before). Tests: `tests/unit/integration/test_replicate_paths.py`; gap
  `test_l5_if_on_a_copy_under_parallel` flipped. Checks: integration
  890 + 914; errors/ir/sv 686; be-bc 650; ir-core 277; goldens 25.
- **P3.2 ✅ (2026-12-13)** A variable index `R[k]` (§3.4 row 2). Before, a
  parent constraint `R[k].p.v == 5` was silently dropped (`ref_path` gives
  no path for a run-time subscript, and the unresolved expression was lost).
  ir-core `constraints.py` `var_index_expand` (called from
  `expr_to_constraints` for plain, `soft` and `->` forms) rewrites a boolean
  constraint over `x[k].f` to `or_i (k == i && C[x[i].f])` for every `i` whose
  path resolves (`VAR_INDEX_MAX` 4096); `k` past the end makes it false (D3).
  It applies to struct arrays too. Procedural: be-bc `procedural.py`
  `_dyn_index` treats a label array (`_label_array_len`: the `R[0]`, `R[1]`..
  handles in `struct_fields`) like a data array, so `if (R[k].p.v ...)`
  dispatches on `k`, out of range a run-time error. A `with` reading
  `R[k].p.v` works. Not yet: `constraint if (R[k].p.v ...)` is refused
  ("unsupported constraint expression"): expanded, the antecedent is a
  disjunction, which the solver lowering refuses (wants a conjunction). Tests: `test_replicate_paths.py` (variable copy cases); gap
  `test_l5_variable_index_in_a_constraint` flipped. Checks: integration
  890 + 922; errors/ir/sv 686; be-bc 650; ir-core 277; goldens 25.
- **P3.3 ✅ (2026-12-13)** `R.size()` on a label array (11.5.1.1 e). pssparser
  `TaskResolveRefs.cpp` (`visitExprRefPathContext`, before the "has no member
  named" error) accepts a no-argument `size()` as the last element after a
  name that reaches an activity block or labeled statement other than by the
  statement's own label -- only a label array does (`addLabelArray`); `L.size()`
  on a labeled block and `R[0].size()` stay errors. Constraint side: ir-core
  `action_tree.py` `_resolver` gains `resolve.copies(root, path)` (how many
  `R[i]` label paths exist); `constraints.py` `resolve_refs` folds `R.size()`
  to that constant. Procedural: be-bc `procedural.py` `_label_array_size`
  (from `_call` and `_call_type`) folds it to `_label_array_len`. A non-constant
  count with a label array is still refused upstream ("needs a constant
  count"), so the fold never sees a capacity; P4 must give `R.size()` the
  run-time count. Tests: pssparser `tests/python/linking/test_replicate_rules.py`
  (`test_e_*`); `test_replicate_paths.py` (size cases); gap
  `test_l5_size_of_a_label_array` flipped. Checks: integration 890 + 929;
  errors/ir/sv 686; be-bc 650; ir-core 277; goldens 25; pssparser 9386.
- **P4.1 (BOUNDED, labeled sequential site).** ir-core `action_tree.py`:
  realization `BOUNDED`; `node_array` gives it to a labeled site whose count
  is SOLVED/KNOWN with a capacity; `ScNodeArray.copies` (count for UNROLL,
  capacity for BOUNDED) is what the walker lays out. `lower.py`
  `_unroll_replicate` wraps copy k in `ScIf(count > k)`. D3: `_existence`
  (called from `_constraints`) adds `count > k` for each hard type
  constraint of the parent that reads copy k's nodes, with that constraint's
  nodes so both land in one cone. Not yet: activity/`with` constraints
  naming `R[k]` (only type constraints imply existence); constraints inside
  an inactive copy are still solved (unguarded). Ex 115 (gap L10) runs as a
  side effect: `RL[count-1]` goes through the P3.2 variable-index path over
  the capacity. `test_action_tree.py` refusal test now uses `rand int k`
  (no capacity). Checks: integration 890 + 940; errors/ir/sv 686; be-bc 650;
  ir-core 277; goldens 25 (pssparser unchanged).

### P5 — rand count under parallel/schedule ✅

- **P5.1 (BOUNDED branches, join all).** lower.py `_expand_select_replicates`
  now expands only constant counts under `parallel`/`schedule`; a
  non-constant one is left for ir-core `action_tree.py`
  `_expand_bounded_branches` (run from the layout, before
  `_unroll_coupled_loops`), which makes `capacity` branches, branch k
  `if (count > k) { body }`, unguarded for k below the count's lower bound
  (`count_floor`, `ScNodeArray.floor`). So copies that always run are seen by
  the static claim check (L8, Ex 341 shape). Refused for now, located: no
  capacity (E-cap, until SPAWN), a join specification (an inactive copy would
  count as a finished branch; needs the masked PAR), and a labeled site.
  Gaps L3 ×2 and L8 flipped; `test_replicate_branches.py` refusal test now
  uses an unbounded count. Checks: integration 890 + 956; errors/ir/sv 686;
  be-bc 650; ir-core 277; goldens 25 (pssparser unchanged).
- **P5.2 (counting joins).** Under `join_first`/`join_select`/`join_branch`
  a guarded empty branch would finish first and be counted, so
  `_expand_bounded_branches` instead hands the block to
  `_join_alternatives`: `if (count == floor) {block with floor copies} else
  if ... else {block with capacity copies}`. Each alternative is a copy of
  the block whose replicate is that many plain branches, so the join count
  and `join_branch` indices see only live copies; no be-bc change (the
  masked PAR is not needed). Several replicates in one block multiply the
  alternatives (bounded by `CAPACITY_MAX` each). `join_none` / join all keep
  the guarded branches. A labeled block with such a join is refused.
  Tests: `test_l3_rand_count_under_a_counting_join` (n = 0 must not release
  the join at once), `test_l3_two_rand_counts_under_join_first`. Checks:
  integration 890 + 960; errors/ir/sv 686; be-bc 650; ir-core 277; goldens 25.
- **P5.3 (label arrays under parallel).** `replicate (n) R[]: S` with a
  bounded rand count directly inside `parallel`/`schedule`: branch k is the
  named sub-activity `R[k]` (`L.R[k]` with a statement label), as
  `_replicate_copies` names a constant count's copies (`_branch_copy`),
  under `if (n > k)` above the floor; under a counting join each alternative
  holds plain `R[k]` blocks. The site's BOUNDED record stays in the layout,
  so `R.size()`, `foreach (R[i])` and `R[k]` with a variable index see the
  live count (P4.2). The guard of a labeled copy is marked `bounded_copy`:
  the walker gives its body a REPLICATE_ITER scope (not IF_THEN, no
  IF_BLOCKED), so, as in a sequence, a constraint naming `R[2]` stays in
  force and D3 (`_existence`, which now also finds a copy's nodes by its
  `R[k].h` names, since branch keys are not prefixed) makes `n > 2`. An
  IF_THEN scope made both lapse (node not live). `L: replicate (n) {...}`
  without `R[]` is refused as for a constant count. Tests:
  `test_l3_rand_count_label_array_under_parallel` (+ schedule), `..._reference_implies_the_copy`,
  `..._size_and_foreach`, `test_l3_rand_count_label_array_under_join_first`.
  Checks: integration 890 + 965; errors/ir/sv 686; be-bc 650; ir-core 277;
  goldens 25.
- **P5.4 (bounded count in a select).** lower.py `_expand_select_replicates`
  now expands only a constant count in a select branch; a non-constant one
  waits for the layout, where `_expand_bounded_branches` calls
  `_select_alternatives`: the branch becomes `capacity` branches, branch k
  the copy `_branch_copy(st, k)` (`R[k]` when labeled) with the branch's
  weight and guard `g && n > k` (no `n > k` below the floor), so only a live
  copy can be chosen (LRM 11.4.4). With n = 0 and no other branch enabled
  the select has no eligible branch, the same error as all guards false.
  No capacity: E-cap. Constraints naming `R[k]` under a select are not given
  the D3 treatment (a select branch scope, as for a constant count; untested).
  Tests: `test_l3_rand_count_under_select_picks_a_live_copy`,
  `test_l3_rand_count_label_array_under_select`; the select refusal case in
  `test_bc_select_replicate.py` now uses an unbounded `rand int` count.
  Checks: integration 890 + 967; errors/ir/sv 686; be-bc 650; ir-core 277;
  goldens 25.
- **P5.6 (the standard's examples).** Runnable shapes of Ex 112, 332, 341 and
  343 in `test_replicate_gaps.py` (`test_p56_*`); in the v3.0 text these are
  Example 86, the `my_ip_c` resource example in 24.x, Example 300 and
  Example 302. Ex 112 (rand `count` of `A; B` sequences under parallel),
  Ex 332 (`schedule { replicate (10 | n) { select { lock op; share op } } }`
  over a pool of 8) and Ex 343 (two replicates side by side under parallel,
  constant and rand counts) run without change. Ex 341 as written needs
  address claim allocation, which pssc does not have yet (separate from
  replicate): strict xfail. Its lock analogue (three concurrent copies, a
  pool of one) is refused as unsat. Open gap (strict xfail): a rand count
  is not limited by concurrent claims. With `n in [1..3]` over a pool of 2,
  the runtime's branch probe (be-bc `interp/activation.py`, the
  "branch %d of a parallel cannot lock" error) reserves a lock for every
  possible copy before `n` is known, so it errors instead of solving n <= 2.
  No code change.
- **P5.5 (dynamic fork for an unbounded count).** Dropped by the owner: a
  count with no upper bound under parallel stays refused with the E-cap
  message.
- **P5.7 (a rand count limited by locks).** The copies of a bounded
  replicate that are branches of a `parallel` lock at once (LRM 11.3.4 a),
  so the count gets `count <= k0 + (size - fixed) // per` per pool (ir-core
  `action_tree.py` `_lock_limits`, beside `_existence`; `k0` the first
  guarded copy, `per` one copy's locks, `fixed` the other branches'). The
  demand is a lower bound: a traversal's own single-pool lock claims, on
  scopes that surely run (sequence, atomic, certain loop body, replicate
  iteration); shares, nested compound actions and locks outside the
  parallel are not counted, so where the limit is too lax the run-time error
  stays. The walker records each guarded copy (`TypeLayout.copy_guards`, set
  from the guard attribute `copy_guard` made in `_expand_bounded_branches`,
  parallel only). In be-bc (`interp/activation.py` `_footprints`), a branch
  of a parallel under an `if` whose probe finds no instance is no longer an
  error at once: the others are probed without it, and the error is raised
  from `enter_scope` only if that branch is taken (`unlockable`). Gap test
  `test_p56_ex341_rand_count_is_limited_by_concurrent_locks` passes (xfail
  removed). Checks: integration 890 + 974; errors/ir/sv 686; be-bc 650;
  ir-core 277; goldens 25.

### P6 — SV (done)

Plan and survey: two targets lower activities, `sv-native`
(`targets/sv/lower_activities.py`) and `sv-pure` (`targets/sv/lower_pure.py`,
falling back to sv-native outside its subset). Both ran the copies of
`parallel { replicate (n) ... }` one after another.

- **P6.1 (sv-pure: one process per copy).** A replicate that is a branch of
  `parallel`/`schedule` lowers through `_concurrent_replicate`:
  `for (int _rk = 0; _rk < n; _rk++) fork automatic int i = _rk; <handles>
  begin ... end join_none` then `wait fork;`. Each copy re-declares the
  handles its body traverses (and their claim ids) in the fork's scope, so
  copies do not share an action object (`_BindMaps.handle_sv` gives the
  class). zuspec-be-sv `SVStmtFork` gained `decls`, emitted between `fork`
  and the branches. Tests: `tests/sim/sv/test_sv_replicate.py` (structure,
  and a Verilator run of 3 copies). Not shown by a run: per-copy index
  values, because sv-pure drops `do X with {...}` (a separate gap). Checks:
  integration 890 + 974; errors/ir/sv 686; goldens 25; be-sv 273.
- **P6.2 (sv-native: constant count as N branches; D8).** In `_lower_parallel`
  a replicate branch lowers through `_replicate_branches`: a constant count
  N gives N `begin..end` branches of the parallel's `fork`, each with
  `automatic int i = k;` and its own handle locals. Any other count raises a
  located `Refusal` ("replicate with a non-constant count under parallel is
  not supported on sv-native"). Two silent paths were closed for it:
  `lower_actions.py` swallowed every exception from activity lowering (the
  action's activity vanished), and `SvTarget.run` now turns a `Refusal` into
  a `CompileError`. `schedule` on sv-native still runs its statements in
  order (a legal schedule), so a replicate there is unchanged.
  `tests/patterns/replicate_indexed.pss` (a rand count under parallel) is
  now refused: KNOWN_LIMITATIONS L7, expected in test_modeling_patterns and
  xfail in the VCS pattern sim. Tests: three in `test_sv_replicate.py`
  (structure, Verilator lint, refusal).
- **P6.3 (labeled replicates on SV: refuse references to a copy; D8).** A
  label alone (`replicate (n) R[]: { l: do L; }`) changes nothing: sv-pure
  forks per copy as in P6.1 (simulated). A reference to a copy (`R[k].l.x`
  in a `with`, a `bind` or an activity constraint) was silently wrong on both
  targets: sv-pure dropped the `with` and replaced the `bind` by inference;
  sv-native wrote `R[1].l.x` into the SV verbatim. Per-copy handle arrays
  were not built, because sv-pure does not lower `with` constraints at all
  yet, so they would have nothing to consume them. Instead
  `replicate_label_ref` (lower_activities.py) finds the first statement that
  names a replicate label; `is_pure_supported` returns False for it, and
  sv-native's activity lowering raises a `Refusal` located at that statement
  ("a reference to a copy of a labeled replicate (R[k]) is not supported on
  SystemVerilog targets"). Tests: `test_sv_replicate.py` labeled run (sim)
  and the refusal for `with`/`bind` x sv-pure/sv-native.
- **P6.4 (sv-pure: a rand count is limited by the pool; P5.7 analogue).**
  Copies under parallel lock at once, but sv-pure let the solver pick any
  count: with `pool[2] R` and `n in [1..3]`, n = 3 made the third copy's
  `claim()` find no instance. `_replicate_lock_limits` (lower_pure.py) now
  adds `constraint { count <= (size - fixed) / per; }` to the action class
  for each non-constant replicate count that is a branch of
  parallel/schedule and names only the action's fields (*per*: the locks a
  copy surely takes, through sequence/parallel/schedule only; *fixed*: the
  other branches'; one per pool, smallest wins). A lower bound of the
  demand, as in P5.7, so a laxer case still fails at claim time. Shares and
  constant counts are not limited (a constant count beyond the pool fails
  as plain `parallel { do L; do L; do L; }` does). sv-native refuses a rand
  count under parallel (P6.2), so has nothing to limit. Tests:
  `test_sv_replicate.py` limit alone / beside a lock, and a Verilator run
  (n in [2..3], pool 2 -> 2 copies). Checks: integration 890 + 974;
  errors/ir/sv 686; goldens 25; sim set 44.

### P7 — Docs (done)

- `docs/design/pss-features-work/d-activities.md`: ACT-REP.3/6/7 state the
  bounded rand count, lock limit and SV behaviour; ACT-REP.8 is tested.
- `docs/pss_to_sv_user_guide.md`: replicate rows per SV target.
- `AGENTS.md` "Activities on bc": the node-array record and realizations.
- be-bc `docs/spec/activation.md`: new section "Replicate copies". No
  control-spec change: no `PAR_N` or new opcode was needed.
- Stale lines in `activity-p0-plan.md`, `activity-p1-plan.md`,
  `cut-points.md`, `activity-flow-resource-bc-design.md`: a dated note added.
- Not done: `docs/pss-feature-support.md` is generated, and regenerating it
  now brings in unrelated changes (and absolute paths in messages); its
  `activity_shapes.pss` row will change once it is regenerated (the
  replicate passes; it stops at a scheduling constraint).
