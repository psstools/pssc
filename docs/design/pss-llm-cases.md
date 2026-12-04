# PSS and LLMs: where each helps the other

Status: brainstorm, 2026-12-03. Not a plan; a catalogue of cases to pick
from, with the tooling each one needs noted so the picks can be costed.

## The framing

An LLM and a PSS toolchain have almost perfectly complementary failure modes.

| | LLM | PSS toolchain |
|---|---|---|
| Good at | Reading prose, RTL and logs; intent to structure; naming; hypotheses; explanation; pattern transfer across languages | Defining a legal space declaratively; solving constraints; scheduling; coverage; retargeting one intent to UVM/C/SV/Python; reproducible randomization; refusing what is illegal |
| Bad at | Satisfying many numeric constraints at once; exhaustive enumeration; remembering offsets; knowing when it is wrong; reproducibility | Being written (verbose, unfamiliar, small community); being debugged (what did the solver do, and why); the gap from a datasheet to a model; explaining itself |

The one-sentence version: **PSS is a checked intermediate representation of
test intent.** An LLM that emits SystemVerilog sequences or C tests emits
something nothing checks until a simulator runs. An LLM that emits PSS emits
something the parser types, the gate refuses with a location, the solver
either realizes or proves infeasible, and the backends retarget. A
hallucinated register name becomes a compile error at a line, not a silent
write to the wrong address. That turns the LLM's biggest weakness, confident
error, into a cheap, located, repairable event.

The reverse holds too. A PSS model, a solved scenario, an action-level trace,
a coverage report over the action space: these are compact, structured and
semantic. They are a far better thing to hand an LLM than a waveform, a 50k
line log, or the RTL.

Two design properties of pssc already serve this and are worth naming as
LLM-facing API rather than hygiene:

- **A refusal says where** (`diag.at`, located `Refusal`, the corpus
  `LOCATED` rule). A located diagnostic is what makes a write/compile/fix
  loop converge. Unlocated errors are where agent loops die.
- **A fast, stateful `--json` CLI** rather than MCP as the agent interface
  (memory: `ai-interface-cli-not-mcp`). Every case below that says "loop"
  assumes this.

## The cases

Grouped by what the engineer is trying to do. Each has: what the LLM does,
what PSS does, why neither alone works, and what tooling it needs. The
tooling column is the honest part.

### A. Building the model from what exists

**A1. Register model and HAL from a datasheet.**
LLM: reads the register chapter (prose, tables, IP-XACT, SystemRDL) and
writes the `reg_group_c`, field layouts and which fields are configuration,
status or clear-on-write. PSS: the register walk checks offsets, widths and
overlaps; the manifest reports what was produced; the op-model backends
generate C/SV/Python accessors. Why both: RDL-to-PSS is mechanical, but the
*semantics* (this field must be programmed before that one is enabled) are
only in the prose. Needs: nothing new beyond `--emit-manifest`.

**A2. Programming sequences from datasheet prose.**
"To start a transfer, program SRC, DST and LEN, then set EN; poll DONE."
LLM writes the `exec body`; PSS makes it an operation; the C/SV/Python
targets emit the driver. The compile is the check: a register that does not
exist, a read of a write-only field, a masked write that lost its read are
all refused. Needs: nothing new. This is the op-model path as it stands.

**A3. Actions, flow objects and resources from an architecture document.**
LLM proposes the action set, buffers, streams and resources from a block
diagram and interface list. PSS: `FlowChecks`, the ICL tables and inference
say whether the model is solvable at all, and refuse an impossible flow
with a location. Why both: the LLM is good at "what are the moving parts",
bad at "is this set of bindings consistent"; the tool is the opposite.
Needs: the refusals already exist; a `pssc check --json` that reports them
without a target would make the loop cheap.

**A4. Constraints from protocol rules.**
"A burst must not cross a 4 KB boundary." "Only one outstanding read per
ID." LLM translates rules to constraints; the solver proves them
satisfiable together or reports the conflict. Needs: an unsat explanation
(minimal conflicting set) rather than "unsat". See D4.

**A5. Lifting legacy tests to PSS.**
UVM sequences, C bring-up tests and Python bench scripts become actions and
operations. LLM does the lift; the check is *differential*: the op-model
output run against the original on the same platform produces the same bus
trace. This is the same shape as `test_hal_fixture.py`'s differential trace.
Why it matters: it is the adoption path. Nobody writes a PSS model of a block
that already has 400 UVM sequences unless the lift is nearly free.
Needs: a bus-trace differential harness exposed as a command, not just a
test fixture.

### B. Creating tests from intent

**B1. Natural-language request to scenario.**
"Stress all DMA channels back to back while interrupts are firing." LLM
writes an activity over the model's existing actions. PSS: legality, solving,
scheduling, randomization, retargeting. Why both: the model is the
*vocabulary* that keeps the LLM honest. It cannot invent an action the
component does not have, and it does not need to know the register map. The
output is a reusable, re-seedable scenario, not a one-off script.
Needs: nothing new.

**B2. Verification plan to scenario set.**
LLM reads the feature list and writes one scenario per plan item, tagged
with what it covers (the pssc matrix's `covers=` practice, applied to
scenarios). PSS coverage ties scenario to covergroup. The feature list stays
the source of truth and the mapping becomes checkable, as
`matrix/test_coverage.py` checks the LRM inventory.
Needs: an annotation convention for "this scenario covers plan item X"
(LRM 7.13, which the IR carries) and a report over it.

**B3. Directed reproduction from a bug report.**
"Transfer corrupts when LEN=0 and DST is unaligned." LLM writes a scenario
pinning those two values and leaving everything else random. The solver
fills the rest. Once it reproduces, loosening the pins turns it into a
regression test around the bug, not just at it. Needs: nothing new.

**B4. Scenario neighbours.**
Given a scenario that found something, LLM proposes nearby variants: swap a
`sequence` for `parallel`, add a competing resource claim, move a constraint
bound by one. The solver discards the illegal ones. Cheap exploration around
a known soft spot; the kind of thing a human does by hand for an afternoon.
Needs: nothing new. A `pssc` subcommand that applies a variant and reports
feasible/infeasible would make it an agent loop.

**B5. Negative and error-injection scenarios.**
LLM reads the spec for "shall" and "shall not" and proposes what should be
rejected or recovered from; PSS expresses it as a legal scenario with an
expected outcome. Needs: an expected-outcome idiom in scenarios (an action
that checks a status register, or an annotation the bench reads).

### C. Targeting internal design conditions

This is where the pairing is strongest, because no single tool does it.
Formal can find a signal-level trace to a condition but not a system-level
legal scenario that reaches it. A constraint solver works on the model, not
the RTL, so it cannot see the condition. An LLM can read the RTL and the
model and reason about the path between them, but cannot produce legal
concrete stimulus.

**C1. Reach a coverage hole.**
Input: an uncovered bin (`fifo_full && abort && chan==3`) plus the model.
LLM: reasons which actions and values lead there and writes a scenario or
adds a constraint. Solver: concrete values. Coverage tool: did it hit. This
is a loop with a clear reward signal. Needs: a coverage report the LLM can
read alongside the model; a stable mapping from functional coverage names
to model elements (C3).

**C2. From an RTL condition to model-level stimulus.**
LLM reads an assertion, a `cover` property or an FSM state and maps it to
"need two outstanding writes to the same address", which is a model-level
statement. PSS makes that expressible (`parallel`, resources, constraints)
and legal. The LLM works at the right abstraction instead of wiggling
signals. Needs: the model and the RTL both in context; nothing in pssc.

**C3. Annotations as the design-condition index.**
`@reaches("dma.fifo.full")` on an action, or on a scenario. The LLM
maintains the mapping as it writes; tooling checks that annotated
conditions are actually hit (coverage) and builds the reverse index:
condition to the actions that can reach it. Then C1 becomes retrieval
first, reasoning second. Needs: an annotation schema and a report; the IR
side exists (`pssc.annotations.of`).

**C4. Closure prioritization and biasing.**
LLM reads the coverage report and the model, proposes which constraints to
relax, which `dist` to add, which actions are starved. The solver applies
them. The output is a rationale a human can read, which is what a coverage
review meeting produces slowly today. Needs: `dist` lowering (today
recorded as untranslated on bc).

**C5. Interesting interleavings.**
Shared resource, ordering hazard, a completion racing a reconfiguration:
the LLM is good at naming these from the spec and RTL; `parallel`,
`schedule` and resources make them expressible and the scheduler makes them
legal. Hand-written SV concurrency is where directed tests go wrong.
Needs: nothing new; the shape work (cut points) makes feasibility of a
proposed interleaving cheap to ask.

### D. Debug

The board's current wedge is a single UVM team's debug. These cases are the
ones that serve it.

**D1. Semantic trace summarization.**
A PSS run leaves an action-level trace: which actions ran, in what order,
with what solved values, which exec calls and register operations. It is
orders of magnitude smaller than the waveform and already in the language of
the spec. LLM: "channel 2 was enabled with LEN=0 before SRC was programmed."
The matrix's "one hand-written trace per case" is exactly this format.
Needs: a stable trace format from the runtime (pssvm) with action
boundaries and solved values, emitted as JSON.

**D2. Failure triage and minimization.**
Failing scenario + trace + model. LLM proposes the responsible action,
constraint or exec, and writes a minimized scenario. PSS gives
reproducibility (seed + model + scenario) and makes minimization well
defined: drop an action, pin a value, re-run, same failure? Needs: D1's
trace and a cheap re-run command.

**D3. Regression bucketing by scenario shape.**
Cluster failures by the shape of the scenario and its solved values rather
than by log text. The shape tables from the cut-points work are a
structured feature vector for this. The LLM names the clusters. Needs: shapes
exposed per run.

**D4. Explaining a solve, and explaining unsat.**
"Why is `len` 17?" The cone, the constraints in force, which one bound it.
"Why can't this scenario run?" A minimal conflicting constraint set. The
solver has this information; nobody renders it. LLM turns the dump into two
sentences and a suggested edit. Needs: solve explanation and unsat core from
the solver, in JSON. This is the single most valuable missing piece for
every constraint case above.

**D5. Diagnostic repair.**
pssparser markers (`PSS042`), gate refusals, FlowChecks. LLM reads the
located diagnostic and edits the model. Converges because every one has a
line. Needs: nothing new. This is already how pssc is developed.

**D6. Trace and waveform alignment.**
Sim time to action boundaries. The LLM reads an aligned view: "between
action A's start and end, signal X went Y." Needs: the runtime stamping
action boundaries into the sim (a `$display` convention or a trace file the
bench writes).

### E. Keeping the model right

**E1. Model review for over- and under-constraint.**
LLM reads the model and asks: what legal behaviour can this never generate
(over-constraint, dead space)? What does it generate that the spec forbids
(under-constraint)? Which actions are unreachable? Tooling answers the
reachability and feasibility half; the LLM answers the spec half.
Needs: feasibility per action (the shape planner is most of this).

**E2. Documentation from the model.**
PSS to prose: what each action does, the legal sequences, register
programming steps. Doc comments plus the manifest. The reverse of A2, and
the thing teams never write by hand.

**E3. Spec drift.**
New datasheet revision. LLM diffs the prose, proposes model edits; the
compiler, the goldens and the differential traces catch what the edit broke.

**E4. Refactoring with a net.**
Extract common sequences, rename, split packages. Goldens hold output
sameness, differential traces hold behaviour. The LLM does the mechanical
work; the nets are what make it safe to let it.

**E5. House rules.**
LLM writes `pss-rules` YAML (CEL) from a team's style guide; pssparser runs
them in the editor and CI.

### F. Where LLMs help PSS adopt

**F1. Learning curve.** PSS is unfamiliar and verbose. A pair programmer
with the compiler in the loop makes it approachable on day one. Mindshare is
the currency (memory: `currency-is-usage-mindshare`).

**F2. The toolchain as an agent loop.** Parse, compile, solve, run, read the
trace, fix. Every case above that says "loop" is this. The CLI is the
interface; it has to be fast, stateful and JSON.

**F3. Growing the corpus.** LLM proposes a positive and a negative case per
LRM clause; the corpus checker gives the verdict; the LRM arbitrates
disagreements. This is how the pss-corpus is built already. The grid
(`test_m_grid.py`) is the same idea for operators.

**F4. LRM questions answered with a runnable case.** "Does PSS allow a
`with` on an anonymous traversal?" Answer: here is the corpus case, here is
its verdict on three backends.

### G. Where PSS helps LLMs

These are the general principles the cases above instantiate; worth stating
because they argue for PSS over "LLM writes SV" to someone who has not
heard of PSS.

**G1. Grounding.** The model is a compact, checked world-model of the
device's legal behaviour. A better retrieval unit than RTL or a PDF: one
component or action per chunk, already named in spec terms.

**G2. Verifiability before simulation.** Every LLM output is parsed,
type-checked, gated and solved before a simulator runs. The cost of a
hallucination drops from a wasted regression to a compile error.

**G3. Portability.** One output retargets to UVM, C, Python, SV. The LLM
never writes platform code, which is where it is least reliable and where
mistakes are hardest to see.

**G4. Reproducibility.** Seed plus model plus scenario. LLM output becomes a
reproducible artifact that two runs can A/B.

**G5. The solver as a tool call.** LLMs are poor at satisfying many numeric
constraints at once. Let the LLM write the constraints and the solver fill
the values. More generally: the LLM proposes *structure*, the solver and
scheduler fill in *numbers and order*. This is the typed-hole pattern and it
is the core of every C-case.

**G6. Coverage as a reward signal.** Coverage over the action and constraint
space is a measurable objective for an agent loop, far better than "did the
test pass". It is also gameable (see risks).

## Risks and anti-cases

- **Sameness is not correctness.** A model the LLM wrote that compiles and
  solves can still be semantically wrong; the compiler checks consistency
  with itself, not with the device. The same lesson as the goldens. Every
  A-case needs a behavioural check (a differential trace, a run against a
  reference) and not just a green compile.
- **Over-constraining to make things pass.** An LLM asked to fix an unsat
  scenario will happily delete the constraint that was the point. D4's
  explanation has to be read by a person, or the loop needs a "constraints
  may be added, never removed" rule.
- **Coverage gaming.** An agent optimizing coverage will find the bins that
  are cheap to hit, and may propose bin edits. Keep the covergroup edits out
  of the loop's write set.
- **Where neither helps.** Signal-level timing, analog, anything below the
  action abstraction. PSS has nothing to say and the LLM has nothing to
  check against.
- **Prompt-injected models.** A PSS file is text an LLM reads. Comments in a
  vendor model are untrusted input to the loop.

## Which first

Ranked by: serves the debug wedge, needs little new tooling, and produces a
demo someone can watch.

1. **D5 + B3** (diagnostic repair, directed reproduction). Zero new tooling.
   A demo: paste a bug report, get a scenario, it compiles, it runs.
2. **D1 + D2** (trace summarization, minimization). Needs a JSON action
   trace from pssvm. That trace is also what D3, D6 and the UVM wedge want,
   so it is the first tooling investment.
3. **D4** (solve and unsat explanation). The one missing piece that unlocks
   A4, C1, C4 and E1. Solver work, not LLM work.
4. **C1 + C3** (coverage hole, annotations index). The high-value case, and
   the one that needs the most glue: coverage report in, annotation schema,
   reverse index.
5. **A5** (lifting legacy tests, differentially checked). The adoption path.
   Needs the bus-trace differential harness as a command.

## Tooling the cases keep asking for

Collected so they can be costed once.

| Need | Cases | State |
|---|---|---|
| Located diagnostics | all loops | Done |
| Fast stateful `--json` CLI | all loops | Partly (`pssc` has JSON on some commands) |
| JSON action-level trace with solved values | D1, D2, D3, D6 | Not yet; pssvm |
| Solve explanation and unsat core | A4, C1, C4, D4, E1 | Not yet; solver |
| Feasibility per action / scenario without running | A3, B4, C5, E1 | Shape planner, partly |
| Annotation schema and report for plan items and design conditions | B2, C1, C3 | IR carries annotations; no schema |
| Coverage report in a form that maps to model elements | C1, C4, G6 | Not yet |
| Bus-trace differential harness as a command | A5, E3, E4 | Exists as a test fixture only |
| `dist` lowering on bc | C4 | Recorded as untranslated |
