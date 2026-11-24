# What PSS gives a verification engineer

Status: **value proposition and proposals**, 2026-11-20. Nothing here changes
the implementation plan until the owner rules on §12.

Related: `simulation-entry-point.md` (the positioning this builds on; E1–E6),
`pss-test-debug-env-design.md` (§10 simulation integration, §12 debugging, §14
the CLI as the AI interface), `bc-debugger-plan.md`,
`bench-failure-attribution.md` (stimulus ids, attribution),
`full-pss-implementation-plan.md` (M2c, M10b, M12b), trlog
(`github.com/fvutils/trlog`).

---

## 1. The claim

`simulation-entry-point.md` says why we lead with simulation. This document
says why a verification engineer (VE) would **want** to write tests in PSS.

Portability is why an organization adopts PSS. A VE switches for a tool that
makes the work they do every day faster. Our answer is a **test-centric
view** of the simulation:

- Waveform viewers are organized around the design hierarchy.
- UVM debug tools are organized around classes and components.
- Ours is organized around **the test**: its actions, what each one caused,
  and what the DUT did in response. Every other view (source, registers,
  memory, transactions, signals) is a lens on a moment or a span of the test.

It is built **only on standard interfaces**: DPI, VPI, the IEEE 1800.2
recording API, DAP, an open trace format (trlog) and UCIS (§10). It works
with any compliant simulator and any bench, and asks no vendor for
cooperation.

---

## 2. Where a VE's time goes, and what PSS changes

| Where the time goes today | What changes | Section |
|---|---|---|
| Writing virtual sequences for multi-IP scenarios: ordering, resource conflicts and legal combinations, by hand | Declare actions, resources and flow objects once; the solver builds legal scenarios | existing (activities, pools, lookahead on bc) |
| Bring-up: prints and waveforms to see whether a block works; a recompile per new print, a rerun per wider dump | A live view of registers, memory and signals, decoded in the model's terms, changed without recompiling | §5, §6 |
| The edit/compile/run loop: re-elaborating and re-booting the bench | Boot once; hot-reload a new PSS image into the paused simulation | §7.2; env design §10.5–10.6 |
| Triage: "which sequence, which seed, how did we get here?", then a rerun with more debug | The failure names the action in flight; replay offline at the PSS source level; reverse navigation from any effect to its action | §3, §4 |
| Coverage closure: the last 10% written one directed test at a time | Gaps, reachability and an agent that writes the scenario, kept only if it fills the gap | §8 |
| Rewriting the same intent at block, subsystem, SoC and post-silicon | One model; the same view on every engine | `simulation-entry-point.md` §5 |

---

## 3. The test-centric view

```
Scenario tree / action timeline              <- the organizing axis
  +- select an action (or a span of time)
       +- its source, locals, solve values          (debugger)
       +- bus operations it issued                  (VM trace)
       +- bench transactions it caused or overlapped (VIP recording; §4.3)
       +- registers: expected vs actual             (backdoor + shadow; §5.2)
       +- typed memory it touched                   (backdoor; §5.4)
       +- probed signals in its window              (VPI; §5.5)
       +- checks, messages, attribution
```

**Navigation goes both ways.**

- **Forward:** from an action, everything it caused.
- **Reverse:** from any transaction, signal edge or wrong register value,
  "why is this here?" leads to the action and source line responsible. This is
  what a VE does all day with waves and prints, by hand.

**Findings come out of the correlation itself:**

- DUT traffic that no action explains (a spurious write, a runaway DMA).
- An action's effect that was never observed (a write no monitor saw).
- A register that differs from what the test believes it holds (§5.2).

**One model, many clients.** The editor (DAP), the wave viewer (§6), the CLI
and agents (`--json`) all query the same session in the daemon
(`pss-test-debug-env-design.md` §14).

---

## 4. Capture: trlog

### 4.1 Why trlog

trlog is an open, compact, block-based trace format with a C writer. It
already has what the view needs:

| Need | trlog |
|---|---|
| Action and bench transactions in one file | typed transaction streams with schemas; whole (`TR_FULL`) or begin/attr/end for actions still running |
| Action → sub-action → bus operation | `parent` on each transaction; `LT_PARENT_CHILD` links |
| Explicit, matched and time-only links (§4.4) | `TR_LINK` with `LT_CAUSE_EFFECT` and a label carrying the strength |
| Stimulus id, seed, image hash | `TR_META` key/value per transaction |
| Probed signals | value-change blocks, with compact encodings for 1-bit and multi-bit signals |
| The design tree and the PSS component tree side by side | several hierarchy blocks, each with its own `hier_id` |
| PSS-specific records | pluggable codecs; `ext/callreturn` is a call-stack codec built on the public interface alone |
| Written from inside the simulator | C writer (`trl_writer_open`, `trl_txn_full`, `trl_vc_change_*`) |

### 4.2 One file per process

In simulation everything runs in the simulator process: the VM (in the DPI
library), the VPI probe callbacks and the bench's transaction recording
(§4.3). They share **one C writer** and **one file**.

When several processes write (an emulator's host side and a separate bench
recorder, say), each writes its own trlog file carrying the same run id and
image hash in metadata, and the viewer merges them on time.

### 4.3 What gets recorded

| Source | How it reaches trlog |
|---|---|
| The VM's actions, solves, imports, checks, messages | the VM's event stream, written by be-bc / rt-eng |
| Bench transactions from **our VIP library** | the VIP library is gaining transaction recording, so our examples record bus traffic out of the box |
| Bench transactions from any UVM component | a `pss_tr_database`: IEEE 1800.2 makes recording pluggable (`uvm_tr_database`, `uvm_tr_stream`, `uvm_recorder`); with ours installed, every monitor and driver that records lands in the same file, with no other bench change |
| Probed signals | VPI value-change callbacks (§5.5) |
| Register and memory samples | backdoor reads at PSS events and on value change (§5) |

### 4.4 Linking bench transactions to actions

Time alone is ambiguous once traffic overlaps; two channels' DMAs interleave
on one bus. Three strengths of link, strongest first:

| Link | How | When |
|---|---|---|
| **Explicit** | the import that starts a sequence or item stamps it with the action's `stim_id` (`bench-failure-attribution.md` §3.1); the recorder writes it as `TR_META` and a cause-effect link | driver-side transactions the test caused |
| **Matched** | a monitor transaction paired with a PSS bus operation by address and data, inside a time window after it | monitor-side transactions, which never see the `stim_id` |
| **Time only** | shown within the action's span, labelled "concurrent", never "caused by" | everything else |

Our VIP library can carry `stim_id` on its items natively. Other VIP carries
it through the optional UVM sequence-item extension the runtime package
provides (`bench-failure-attribution.md` §9 Q5, ruled 2026-11-20).

### 4.5 trlog and the replay trace

The be-bc trace (JSONL v2, `.pstrace`) is the **replay contract**:
byte-identical per seed, every import result recorded
(`simulation-entry-point.md` §5.5). trlog is the format for **viewing and
correlating**. They have different jobs:

- **First:** keep the replay trace as the source of truth and write trlog
  beside it, linked by run id and image hash.
- **Later:** carry the replay records in trlog as a codec stream, so one file
  serves both. `ext/callreturn` shows a codec needs no core change.

### 4.6 To check before committing

1. **Adding signals mid-run.** A probe added during debug needs a new variable
   after the hierarchy was flushed. Multiple hierarchy blocks and stable
   variable ids suggest it works; confirm.
2. **The C writer's coverage.** `trl.h` has `trl_txn_full` and `trl_txn_meta`;
   begin/end and link records for actions still running may need adding.
3. **Reading a file still being written.** If the index is written only at
   close, a live reader scans blocks as they are flushed. A flush policy is
   needed (per sim-time window, or about 10 Hz wall clock).
4. **Layering.** The writer belongs in be-bc and rt-eng, never in pssc.

---

## 5. Bring-up: a live view of the DUT

Prints and waveforms show raw bits. The PSS model already knows what they
mean: the register map with offsets, fields, enums and access policies
(`reg_layout`, the manifest, `testing/reg_semantics.py`), the packed struct
layouts, and which action is running. With backdoor access, that is a live
view of the DUT in the test's own terms.

| | Prints | Waveforms | Live PSS view |
|---|---|---|---|
| Decide what to look at | before compiling | before the run (dump scope) | while the simulation runs |
| Cost of changing it | recompile and rerun | rerun with a wider dump | none |
| What you see | what you formatted | bits on hierarchical paths | `ch[3].csr: ch_en=1 err=0 state=BUSY` |
| Context | none | time | time, the action in flight, the PSS line |

### 5.1 The register view

Each displayed register is read by backdoor at the current sim time and
decoded into fields and enum names. A backdoor read takes no sim time and puts
nothing on the bus, so watching does not disturb the DUT. At a stop, sim time
is frozen (`pssvm_dbg_wait`), so every value is consistent.

### 5.2 Expected versus actual

The model knows what the test wrote and each field's access policy, so it can
keep a **shadow** of what each register should hold. The view shows the
shadow next to the backdoor value and highlights where they differ. At
bring-up a difference is almost always the bug: a wrong address decode, a
missing write enable, a wrong reset value, a field the DUT never updates.

Fields the DUT changes on its own (status, `done`, counters) are marked
volatile and shown as observed, never flagged.

### 5.3 Watches on hardware-side changes

The planned data watches fire when the **model** accesses a register. Bring-up
also needs "stop when the DUT sets `done`": a VPI value-change callback on the
register's backdoor path. The stop record names the register, the field and
the action in flight.

### 5.4 Typed memory

"Show 0x8000 as `wb_dma_desc_s`", or "follow the descriptor chain from this
pointer". Memory is read by backdoor and decoded with the struct's bit layout.
For a DMA, a hex dump becomes a readable linked list.

### 5.5 Probing signals

- **Browse** the design hierarchy over VPI (scopes and nets), in the debugger
  like a variable tree.
- **Probe** a signal: a value-change callback writes it to trlog from that
  moment on, and it appears as a track (§6).
- **A few, not a dump.** Probes are added while debugging. The full wave dump
  stays the simulator's job.
- **Later:** deposit or force a value. Useful at bring-up, easy to misuse;
  opt-in.

### 5.6 Logpoints instead of prints

`log "csr={dma.ch[3].regs.csr}"` on a PSS line, fields decoded, added while
the simulation is paused. Logpoints are in the debugger plan; register
expressions in them come with the snippet evaluator (`bc-debugger-plan.md`
D1, ruled 2026-11-20).

### 5.7 Where backdoor paths come from

- **The bench's `uvm_reg` model**, through its `hdl_path`, where one exists.
- **A PSS annotation**, e.g. `@hdl_path("u_ch[3].csr_q")` on a register or
  group. Annotations already reach the IR (`Base.annotations`), so this is
  small.

At start-up every declared path is resolved over VPI, and one that does not
resolve is an error naming the register. An RTL rename must never turn into a
silently empty view.

### 5.8 Cost and visibility rules

- **Visibility costs speed.** Verilator needs the signals marked public;
  commercial simulators need access flags. Paths are opt-in per block, and
  only displayed or watched registers are read.
- **Not every register has a flop.** A computed status register has no
  backdoor path; it can only be read frontdoor, at a stop.
- **Never a side effect for display.** A frontdoor read of a read-to-clear or
  other side-effecting field just to show it is refused. `reg_semantics`
  knows which fields those are.

---

## 6. Live waves

A wave view whose time axis grows as the simulation runs, with PSS tracks
beside the signals the VE chose.

| Track | Source |
|---|---|
| Actions in flight, one lane per executor or channel, as spans | VM transactions in trlog |
| Bus operations the model issued, decoded | VM transactions |
| Bench transactions, with their links to actions | VIP and `pss_tr_database` recording |
| Registers, expected beside actual, differences highlighted | backdoor samples and the shadow |
| Typed memory (e.g. descriptor-chain state) | backdoor reads at PSS events |
| Probed signals (`irq`, `busy`) | VPI value changes |
| Checks, messages, solves | VM events |

What the correlation shows live:

- **Cause and effect:** a `configure` span, its CSR write, `busy` rising, the
  descriptor fetches, `irq`, then `done`.
- **Stalls:** a span that keeps growing with no bus activity. Pause there, and
  the debugger is already in the right context.
- **Measurements:** write-to-`irq` latency and action durations, as derived
  tracks. They feed the Measure pillar, and an agent can ask for them.
- **Click-through:** a span opens its PSS line; a difference jumps to the
  access that wrote that register.

Design points:

- **Subscribe, don't dump.** The viewer receives only the tracks it shows,
  as value changes batched by wall-clock tick.
- **Filling in history.** A track added late gets its PSS-side history from
  the trace. RTL history exists only from the probe onward, or from the
  simulator's own dump where there is one, and the view says so instead of
  drawing a flat line.
- **Pause and rewind.** A stop freezes every track consistently. Scrolling
  back past it uses the trace (the debugger's time travel, P8).
- **Every engine.** Live in simulation; in bursts on emulation; after the run
  on embedded. The same picture each time.

**Viewer: reuse, don't build.** Surfer is open source, extensible, runs in VS
Code and shows transaction streams. Its Waveform Control Protocol (JSON over
TCP) lets the daemon drive it (add tracks, move the cursor). **Unconfirmed:**
whether it takes data streamed incrementally rather than reloading a file, and
whether its translators can do our field and enum decoding. That is a short
spike (V6). The fallback is a webview in our own VS Code extension.

---

## 7. A REPL on the same session

One set of commands, typed by a human or run by an agent with `--json`. It
extends `pssc dbg`, `pssc sim` and `pssc model` (`pss-test-debug-env-design.md`
§14.3); it is not a new tool. Commands marked * are new.

### 7.1 The model level (no simulator)

```
pss> solve dma_xfer with { size > 1024; } -n 10     # * sample solutions
pss> why-unsat dma_xfer with { size > 4096; }       # * unsat core, located
pss> dist dma_xfer.size -n 1000                     # * is my constraint biased?
pss> expand soc_traffic                             # * the scenario tree the solver can build
pss> reach soc_traffic covers { ch == 3; mode == LL; }  # * can this ever happen?
```

It needs only the bc image and dv-solve, so it can ship well before the
simulation milestones and is the first demonstration of the agent flows.

### 7.2 The bench level (attached to a paused simulation)

```
pss> run dma_xfer with { ch == 3; size == 64; }     # * against the live DUT
pss> regs dma.ch[3]                                 #   decoded; expected vs actual (§5.2)
pss> mem 0x8000 as wb_dma_desc_s                    # * typed memory (§5.4)
pss> watch dma.ch[3].regs.csr.done --hw             # * stop when the DUT changes it (§5.3)
pss> probe tb.dut.u_ch[3].irq                       # * add a VPI signal track (§5.5)
pss> reload                                         #   new image, same simulation
```

The simulation boots once (server mode, env design §10.5). Hot reload (§10.6)
makes the loop edit, reload, run: no recompile, no re-boot.

---

## 8. Agent flows

LLMs are weak at UVM: it is verbose, its meaning hides in factory overrides
and phasing, and each try costs a compile and a simulation. PSS turns that
around:

- **The LLM writes intent; the solver keeps it legal.** A hallucinated
  scenario either satisfies the model's constraints or is refused at once.
  Illegal stimulus cannot be produced, which answers a VE's main objection to
  AI-written tests.
- **Feedback in milliseconds**, against the daemon, not the simulator.
- **Agent-grade diagnostics already:** every refusal is located; every
  failure prints a repro command.
- **What the human reviews is small and declarative.**

Four flows, each a short shell transcript a human can read and repeat:

- **Spec to test.** Read the register description (SystemRDL, IP-XACT) and the
  spec; draft actions; validate with `solve` and `why-unsat`; run them with the
  bench REPL; present the diff for review.
- **Coverage closing.** `pssc cov gaps --json` → `reach` → write a scenario →
  run → keep it only if it fills the gap. An unreachable gap is reported as a
  finding (an over-constraint, or a hole in the plan).
- **Triage.** Failure card → offline replay → `pssc trace why` and `trace
  diff` against the last passing run → a verdict, "DUT bug" or "test bug", with
  evidence, without a second simulation.
- **Bring-up partner.** The VE and the agent share a paused simulation: "run
  this action and list the registers that did not end where the test
  expected", "list monitor transactions linked to no action during
  `soc_traffic`".

There is little PSS in LLM training data. The mitigations are a pssc agent
skill, the LRM probes (`scripts/lrm_probes/`) and the located-error loop:
compiler feedback makes up for weak priors.

---

## 9. What exists and what is new

| Piece | State |
|---|---|
| VM inside the simulation (`pssvm_tb`, DPI) | in progress (M1c, M1e) |
| Event trace, replay, `trace.diff` | exists (be-bc) |
| Stimulus ids, attribution | designed (`bench-failure-attribution.md`; M2b) |
| Debugger stub with `backdoor_read`; DAP; logpoints; snippet evaluation | designed (`bc-debugger-plan.md`); in sim is M10b |
| Register layout, field decoding, access policies | exists (`reg_layout`, manifest, `reg_semantics`) |
| Server mode, hot reload | designed (env design §10.5–10.6) |
| Waveform time link, `pssvm_dbg` signals | designed (env design §10.7; F10.5) |
| CLI with `--json`, daemon, debug sessions as CLI objects | designed (env design §14) |
| trlog writing from the VM and VIP | **new** (§4) |
| `pss_tr_database` (IEEE 1800.2) | **new** (§4.3) |
| Explicit / matched / time-only links | **new** (§4.4) |
| Backdoor paths, start-up resolution | **new** (§5.7) |
| Expected-vs-actual shadow | **new** (§5.2) |
| Hardware-side watches, signal probes over VPI | **new** (§5.3, §5.5) |
| Typed memory view | **new** (§5.4) |
| Live wave view | **new** (§6) |
| REPL commands marked * | **new** (§7) |

---

## 10. Standard interfaces only

| Interface | Used for |
|---|---|
| DPI (IEEE 1800) | the VM in the simulator; imports; the trlog writer |
| VPI (IEEE 1800) | backdoor reads, hierarchy browsing, value-change callbacks, signal probes |
| IEEE 1800.2 recording (`uvm_tr_database`) | bench transactions from any UVM component |
| DAP | the debugger in VS Code or any DAP client |
| trlog (open format) | transactions and signals in one file |
| Waveform Control Protocol | driving the wave viewer |
| UCIS | coverage export (`covsight`) |
| A CLI with `--json` | agents, CI, scripts |

Why it matters:

- **No vendor lock-in.** Any compliant simulator, any bench. The established
  tools' integrations are proprietary; ours is a file list and a few lines of
  SV.
- **Low integration cost.** A bench that already records transactions gets
  correlation by installing a database class.
- **Credibility.** A VE can see how each piece works, and it composes with
  their own scripts.

Where "standard" stops (be honest about these):

- **Access visibility** is vendor-specific (Verilator's public marking,
  commercial simulators' access flags).
- **Checkpoint and restore** of a simulation is vendor-specific. A
  `checkpoint` REPL command would sit behind a per-simulator adapter, or not
  exist.
- **Reading the simulator's own dump** for history (§6) is per format (FST,
  vendor databases).

---

## 11. Risks

| Risk | Answer |
|---|---|
| VPI visibility slows the simulation too much | opt-in per block; read only what is shown or watched (§5.8) |
| Backdoor paths drift from the RTL | resolved at start-up; an unresolved path is an error (§5.7) |
| Matched links are wrong under heavy overlap | the strength is shown on the link; only explicit links say "caused by" (§4.4) |
| Two trace formats confuse users | trlog is what users see; the replay trace is internal, linked by run id, later a codec stream (§4.5) |
| trlog lacks a writer feature we need | the gaps are listed (§4.6); trlog is ours to extend |
| Surfer cannot stream | the spike decides early; a webview is the fallback (§6) |
| LLMs write poor PSS | skill, LRM probes, the located-error loop (§8) |
| The view is too heavy for the first hour | §3 of `simulation-entry-point.md` comes first; this layers on top |

---

## 12. Proposals for the plan (owner to rule)

| ID | Proposal | Where | Tension |
|---|---|---|---|
| V1 | **trlog as the capture format** for the view, written from the VM in simulation; the replay trace stays the source of truth (§4.5) | new item after M1e, beside E2 (replay contract) | needs the §4.6 checks first |
| V2 | **VIP and UVM recording into trlog**: our VIP library records with `stim_id`; a `pss_tr_database` for any UVM bench; the three link strengths | after M2c (needs the WB DMA bench) | none; builds on the Q5 ruling (sequence-item extension) |
| V3 | **Backdoor paths** from `@hdl_path` annotations and `uvm_reg` `hdl_path`, resolved at start-up | with M2c | which source first |
| V4 | **Bring-up view**: expected-vs-actual shadow, hardware-side watches, typed memory, VPI probes | with the debugger in simulation (M10b) | strengthens E5 (move the debugger earlier); its VPI parts meet the Q4 precedent (VPI assertion capture waits for a commercial simulator) |
| V5 | **Model REPL** (`solve -n`, `why-unsat`, `dist`, `expand`, `reach`) | early: after M1b; no simulator needed | `reach` and `expand` may hit lookahead scale limits on SoC models |
| V6 | **Live wave view**: a Surfer streaming spike first, then the tracks of §6 | spike now; the view after V1 and V4 | none |
| V7 | **Bench REPL** (`run`, `regs`, `mem`, `watch --hw`, `probe`, `reload`) | after server mode and hot reload | needs E5's ordering |
| V8 | **Agent flows as tests**: each §8 flow's transcript runs in CI against the WB DMA example | after V5 (model flows) and V7 (bench flows) | none |

Open decisions:

- **V1:** separate trlog and replay trace first, or one file from the start.
- **V3:** annotation, `uvm_reg`, or both first.
- **V4 / E5:** does bring-up justify moving the debugger in simulation ahead
  of the stimulus phases?
- **VPI:** which simulator first (Verilator carries the regression; the first
  hour needs a commercial one, E3). Does the Q4 ruling (no VPI assertion
  capture until a commercial simulator) also hold back backdoor reads,
  hardware-side watches and probes, or do they start on Verilator?
- **Viewer:** Surfer, or a custom webview, after the V6 spike.
