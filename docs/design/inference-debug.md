# Why inference fails: debugging with the solve structure

Status (2026-12-01): steps 1-5 done (uncommitted); 6-8 not started.
2026-12-02: G4d (dv-solve `docs/design/scenario-shapes-design.md` §5.2d)
retired the hidden buffer tree, and `_why_producers` with it. A buffer
input is now fed by an arrangement of shapes, whose failure names the
candidates and whether none can serve at any depth, but no conflict yet;
`buf_contra` and `buf_chain` are strict xfails until the arrangement says
why. State chains (`StateChains.why`) are unchanged.
Tests: `tests/unit/integration/test_infer_debug.py`, the probe models
inline; all six failed before the change. Code: be-bc
`interp/activation.py` (`_conflict`, `_why_producers`, `describe`),
`interp/state_chain.py` (`StateChains.why`), `interp/unsat_core.py`
(`explain`); spec: be-bc `docs/spec/activation.md`.

## The question

When inference cannot complete a scenario (no producer fits a buffer
input, no chain of writers reaches the state a reader needs, the solver
gives up), can the user tell *why* from the message, and what to change?

## What the messages said (probe models, before this work)

| model | what is wrong | message | verdict |
|---|---|---|---|
| `buf_contra` | `prod` makes `n < 64`, `cons` needs `n > 100` | "no inferred producer made one that does (tried prod)" | names the producer, not the conflict; the probe was a compile-time unsat, so no core |
| `buf_chain` | `src` makes `n < 10`, `xf1` adds 1, `xf2` needs `i.n > 50` | blames `xf1`'s input, two levels down, for `src` not feeding it | **wrong locus**: the conflict spans three actions |
| `state_unreach` | `up` stops at `a.lvl < 5`, `need` wants `lvl == 9` | "`a.lvl == 9; ConstraintImplies; with lvl=0` ... line 5" | says nothing of `up` or why it stops; prints a class name |
| `state_guard` | `enable` needs `lvl > 3`, `up` needs `en` | same shape | the circular dependency is invisible |
| `bchain9` | chain deeper than 8 | located lowering error naming the depth limit | good |

Static failures (no producer type, chain too deep, a cycle of producers)
are lowering errors with a location, and are fine. Run-time failures lose
their cause, for two structural reasons:

* **Buffers** (`Activation._infer_next`) try one candidate producer at a
  time and ask a probe for yes or no. The answer for the candidate that
  came closest is thrown away, and a chain that fails two levels down is
  reported there.
* **State** (`state_chain.StateChains`) explores every state the writers
  reach, then on failure returns None, and the message is the reader's
  own local unsat against the *current* object.

## What the structure has to offer

1. **The cone holds every candidate chain.** An inference cone contains
   the consumer and each candidate's subtree, each subtree's constraints
   in force only when its node is on (`infer_on`). Turning one candidate
   chain on and asking `unsat_core` for the minimal conflict gives the
   constraints across actions that rule it out, with their lines.
2. **The state planner's graph is the explanation.** The reachable product
   states are known; for each writer, the reachable states it has no step
   from, and the writer's own constraints that block it there (a core of
   its local problem with its inputs pinned).
3. **Model or history.** A core minimal in constraints *and* pins says
   whether the conflict needs a value already chosen (a committed node,
   the current state object) or is in the model whatever was chosen.
4. **Failure class.** Each class has its own fix: *static* (no producer,
   depth, cycle: lowering), *logical* (the chain's constraints conflict:
   a core), *availability* (objects exist but are consumed or locked; an
   atomic block), *budget* (the solver or the planner gave up: say which
   limit, which piece, and what would cap it).

## Plan

1. **Constraint text.** `activation.describe` prints implications,
   if/else, `unique` and `foreach` as PSS, not as a class name. Each core
   entry is listed with its owning traversal and its text:
   `conflicting constraints: #0 (pss_top::need) a.lvl == 9 (f.pss:5)`.
2. **Pins in the core.** `unsat_core` also minimizes the pins it is given;
   the message lists the values the conflict needs ("given #0.a.lvl=0"),
   so a conflict with history reads differently from one in the model.
3. **Buffer chains.** When no candidate producer is accepted, each tried
   candidate's chain (the candidate, the inferred nodes already on above
   it) gets a core, reported per candidate, with the inferred chain as a
   path (`cons <- xf2 <- xf1 <- src`).
4. **State reachability.** When the planner finds no plan with the graph
   complete, the message says which values each state field reaches, and
   per writer the reachable states it cannot step from and the
   constraints that block it there. When it stops past its limits, it
   says so and which limit.
5. **Calibrated tests.** Each probe model is a test whose message must
   name the right actions, constraints and lines.

Later, not in this round:

6. **Static projection.** Each producer's output range carried down its
   chain (src [0,9], xf1 [1,10], xf2 needs >= 51) finds `buf_chain` at
   lowering, as a located "can never" warning in `pssc cuts`; this is the
   interface-summary machinery K4 needs (cut-points.md step 6).
7. **Learning-solver explanation.** The deletion core costs a solve per
   constraint: milliseconds for these pieces, too slow for a 700-constraint
   cone; dv-solve's conflict analysis could give the core directly.
8. **Availability.** For a consumed or locked object, name who holds it
   (the pool records it).

## What the messages say now

`buf_chain` (paths shortened):

    ... and no inferred producer made one that does (tried ...src);
    pss_top::cons <- pss_top::xf2 <- pss_top::xf1 <- pss_top::src:
    conflicting constraints: (pss_top::xf2): i.n > 50 (f.pss:10),
    (pss_top::xf1): o.n == i.n + 1 (f.pss:9), (pss_top::src): o.n < 10 (f.pss:8)

`state_guard`:

    ... conflicting constraints: #0 (pss_top::need): a.lvl == 6 (f.pss:6);
    given #0.a.lvl=0; the inferred writers (pss_top::enable, pss_top::up) reach:
    lvl reaches 0; en reaches 0;
    pss_top::enable: no step from lvl=0, en=0: a.lvl > 3 (f.pss:4);
    pss_top::up: no step from lvl=0, en=0: a.en (f.pss:5), and it needs a.lvl == 6

The explanation is built only when the run fails: the extra solves (one
per constraint in force, one per pin, per producer tried up to
`Activation.WHY_PRODUCERS`) cost nothing on a run that succeeds.

## Limits

* A core is minimal, not unique: "these suffice to conflict".
* Pool contents depend on the run: an availability failure is explained
  for this run, not for every run.
* Above `unsat_core.MAX_CANDIDATES` located constraints no core is given.
