# Simulation as the entry point

Status: **positioning and proposals**, 2026-11-20. Nothing here changes the
implementation plan until the owner rules on §8.

Related: `pss-as-test-language-vision.md` (§7, portability),
`full-pss-on-bc-roadmap.md`, `full-pss-implementation-plan.md` (the phases and
milestones this proposes to adjust), `bench-failure-attribution.md`,
`pss-checking-design.md`, `bc-debugger-plan.md`,
`dynamic-multi-actor-executors.md` (D21, the boundary transcript), be-bc
`docs/spec/trace-schema.md`, `verification-engineer-value.md` (why a
verification engineer would want it: the test-centric view).

---

## 1. The position

**Simulation is where a user meets PSS.** It is the entry point, not the
destination. Portability stays the reason to adopt PSS: one model reaching
from block to SoC to emulation to silicon. We lead with the simulation
experience, then carry that same experience to emulation and, without live
debug, to embedded tests.

Why simulation first (the owner's assessment of the market):

- The established PSS tools focus on SoC tests. Their simulation story exists
  but is weak.
- Their integration into a simulation bench is clunky.
- They offer little real debug in simulation. A failure is debugged in the
  artifacts they generated, not in the PSS model.
- Breker is now part of Siemens, so its Questa integration can be expected to
  improve. The window for being clearly better in simulation is a year or two,
  not open-ended.

A UVM shop already has constrained random. It will not adopt PSS for
simulation alone. It adopts PSS for reuse, and it *stays* if the first
experience is good. So the simulation experience has to be the best place to
write, run and debug PSS, and the result has to be a model that runs
elsewhere unchanged.

---

## 2. The experience

Five things, the same on every engine:

| | What the user gets |
|---|---|
| **Integrate** | One package and one hook into an existing bench. Imports call the sequences, BFMs and VIP the bench already has. |
| **Run** | Exported actions are tests. A seed reproduces a run. |
| **Debug** | Stops, stepping and variables at the PSS source level: actions, activities, solves, imports. |
| **Attribute** | A failure (`uvm_error`, a PSS check, a timeout) names the action in flight, its stimulus id and how it got there (`bench-failure-attribution.md`). |
| **Measure** | Coverage and metrics from what actually ran, in the database and dashboards the team already uses. |

---

## 3. The first hour

Because simulation is the entry point, what we optimize first is the path
from **an existing UVM bench** to **a first PSS test that runs, fails
readably and can be debugged**. If that hour is clunky, nobody sees the rest.

| Step | What it should take | Where it stands |
|---|---|---|
| 1. Compile the PSS | `pssc` builds one image; no generated SV to read | image and `pssc run` exist (M1a, M1b) |
| 2. Add the runtime to the bench | one SV package and one DPI library in the file list | the SV runtime and `pssvm_tb` (M1c, M1e) |
| 3. Hook the bench | imports bound to existing sequences, in a few lines of SV | the WB DMA UVM example (`examples/fw_wb_dma_uvm`, M2c) |
| 4. Run a test | `+PSS_TEST=C::A +PSS_SEED=N`, or the UVM test-name equivalent | action entries in simulation (M2a) |
| 5. Read a failure | the report names the PSS action, its stimulus id and a replay line | attribution A1/A2 (M2b) |
| 6. Debug it | attach VS Code to the running simulation, or replay offline | debugger in sim (M10b); replay exists today |

Two things make the first hour credible:

- **The tutorial is a test.** A "PSS on your UVM bench" guide whose steps run
  in CI against the WB DMA bench, so it cannot rot.
- **A commercial simulator.** UVM shops run Questa, VCS or Xcelium. Verilator
  carries the regression, but the first hour has to be shown on at least one
  commercial simulator (the plan's F12.3, today in M12b).

---

## 4. Why this is structural

The established tools generate tests ahead of time. Our VM runs **inside** the
simulation: the bc image is executed by the Python engine or rt-eng, through
DPI. That gives things a generator cannot add as a feature:

- The solver can react to DUT state as the test runs.
- Debug works on the PSS model as it executes, not on generated code.
- A failure is attributed to the action actually in flight, because the VM
  knows what is in flight.
- The run is deterministic given its seed and what its imports returned, so it
  can be **recorded and replayed** (§5).

---

## 5. One experience, three engines

The idea that makes "the same experience" possible: **one trace format and
deterministic replay.** Live debug is what simulation adds on top.

| | Simulation | Emulation | Embedded |
|---|---|---|---|
| Where the VM runs | in the simulator (DPI) | on the host side of the transaction link | on the target (rt-eng, or op-model C) |
| Live debug | yes | possible, but a stop halts the emulator; occasional use | no |
| Replay debug | yes | yes; the main mode | yes; the only mode |
| Attribution, metrics | live | from the trace | from the trace |
| Engine speed | slow | fast | fastest |

"Record on the fast engine, debug on the slow one": a failure on the emulator
or on silicon is replayed on a laptop, in pyvm, with the same debugger, the
same attribution report and the same coverage view.

### 5.1 What exists

- An event-sourced trace with a versioned schema (be-bc
  `docs/spec/trace-schema.md`, v2), byte-identical for the same seed.
- A compact binary form, `.pstrace` (`zuspec.be.bc.trace.binary`), designed to
  be written from C.
- `ReplayPlatform`, which replays a run from its trace and raises
  `ReplayDivergence` when the run departs from it, and `trace.diff`, the
  first differing step between two traces, independent of timing (F1.12).
- The boundary transcript of `dynamic-multi-actor-executors.md` (D21): a pick
  log plus the responses at the boundary.
- `pssc test --recheck TRANSCRIPT` is planned (F5.10).

### 5.2 Simulation

The plan as written. Nothing extra, beyond §3's first hour.

### 5.3 Emulation

- **Transaction-level boundary.** PSS talks to the DUT through imports bound to
  transactors or BFMs, never cycle by cycle. That is already the natural PSS
  style.
- **Few round trips.** Each host call stalls the emulator. The VM solves ahead
  (lookahead exists) and buffers trace events, rather than calling back per
  event. Speed comes from batching, not from a different engine.
- **Debug by replay.** A stop on the emulator is supported but costly. The
  normal loop is run on the emulator, then replay the failing seed in pyvm.

### 5.4 Embedded

- **The trace lives in target memory**, in a bounded buffer, and is collected
  by backdoor, JTAG or UART. A full buffer records a loss marker, so a replay
  knows its trace is incomplete.
- **Solving on the target** is open: rt-eng with dv-solve on the core, or
  scenarios solved on the host and run pre-solved. Either replays, since the
  trace carries each solve's values.
- **Hardware-supplied values.** Every import result that comes from hardware
  must be in the trace.

### 5.5 The replay contract

Whatever the engine, a trace that is to be replayed must:

1. **Be complete:** the seed, every import result and every external event the
   VM waited on. Anything non-deterministic and unrecorded makes replay
   diverge.
2. **Check itself:** replay compares the recorded action sequence as it goes
   and stops at the first divergence (`ReplayDivergence` does this today).
3. **Name its image:** an image hash and schema version in the header, so a
   trace is never replayed against a different build.
4. **Be engine-independent:** the Python engine, rt-eng and the on-target
   writer produce the same records. Today rt-eng's event traces still differ
   (rt-eng `tests/test_events.py`, debugger plan P9a).

---

## 6. Risks and caveats

| Risk | Answer |
|---|---|
| Simulation-first reads as simulation-only | The pitch is always "write and debug here, run it everywhere"; op-model and the C engine stay first-class. |
| Verilator-only demos do not convince a UVM shop | A commercial-simulator first hour (§3), early. |
| Metrics in our own format go unused | Export to the team's coverage database (UCDB or the vendor's); decision E4. |
| Siemens improves Breker's Questa integration | Ship debug and attribution in simulation soon, before full LRM breadth. |
| Emulator round trips make the VM the bottleneck | Batching and lookahead (§5.3); measure early with a transactor-level model in simulation. |
| The on-target engine does not fit | Pre-solved scenarios still give replay and attribution (§5.4). |
| Replay silently diverges | The replay contract (§5.5): divergence is an error, never a wrong answer. |

---

## 7. What this does not change

- The owner's ruling of 2026-11-20 (`full-pss-implementation-plan.md` §4):
  the bc interpreter in simulation first, and stimulus features before
  checking. Simulation-first agrees with the first half. §8 flags where it
  pulls against the second.
- Layering: none of this puts pssc in a zuspec package. Trace, replay and the
  run API stay in be-bc.
- dv-solve stays the only solver, on the host and on the target.

---

## 8. Proposals for the plan (owner to rule)

| ID | Proposal | Where | Tension |
|---|---|---|---|
| E1 | **First-hour guide as a test**: "PSS on your UVM bench", its steps run in CI on the WB DMA bench | new item after M2c | none |
| E2 | **Replay contract** (§5.5): image hash in the header, completeness of import results and waited events, divergence as an error, a test per engine | new short milestone after M1e (lane S2 already uses `trace.diff`) | none |
| E3 | **Commercial-simulator smoke** (F12.3) moved from M12b to right after M2c | reorder | none |
| E4 | **Coverage export** to the user's database. Which format first (UCDB, or a vendor's)? | new item in F4 (M4b) | needs a format decision |
| E5 | **Debugger in simulation** (F10.4) split from the checking work in M10 and moved after M2c | reorder | pulls against "stimulus before checking"; the debugger is not checking, but it is in M10 |
| E6 | **Emulation and embedded** as design notes only for now (§5.3, §5.4), with the transactor-level round-trip measurement done in simulation | design notes; a later phase | none |

Open decisions:

- **E4:** first coverage export format.
- **E5:** move the debugger in simulation ahead of the stimulus phases, or keep it in M10.
- **Embedded solving:** on the target, pre-solved, or both.
- **Commercial simulator:** which one first.
