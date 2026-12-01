# Inference: applications worth modeling

2026-11-30. Brainstorm. Published inference examples are few and repetitive:
a DMA buffer gets its fill action inferred, and a power domain gets its
power-up inferred. This page goes construct by construct and asks what else
inference does for a modeler. The useful idea is always the same: **the
modeler writes down what an action needs once, on the action, and never
writes the setup again in a test.**

Companion to `inference-bench-plan.md`. The cases here feed its suite as
tier T4 ("motivating applications").

## What each construct can express

| construct | rule | idiom it supports |
|---|---|---|
| state input | the pool's current state must satisfy my constraints | *precondition*: "I need the world to look like this" |
| state output + `prev` | I move the state, and the move may depend on where it was | *legality of change*: transition rules written once |
| `initial` | where the state is before anything runs | *reset value* |
| buffer input | an object must have been produced before me (any number of consumers, possibly none) | *data provenance*, *happens-before* |
| buffer with no attributes | (same) | a pure dependency token |
| stream | exactly one partner, which runs in parallel with me | *obligation*: "someone must take what I produce" |
| resource lock / share | can rule a candidate out, never causes inference | choosing an instance; exclusion |
| pool and bind | which actions may satisfy which inputs | scoping inference to a sub-system |
| flow-type inheritance | an input of a base type accepts a producer of a derived type | *any way of getting it*: alternative routes |
| constraints on input attributes | choose the producer, and its values | *goal-directed*: the data must be in region R, in format F |
| component choice | an inferred action runs on some instance of its component type | *which engine does the setup* |

## Applications

Each entry gives: what the modeler writes, what inference supplies, the
construct used, and the benchmark shape it adds. ★ marks the ones I think
are the strongest motivating examples.

### A. Bring-up as declared preconditions ★
* **Writes:** `uart_tx` has state inputs `clk_s.on`, `rst_s.released`,
  `pinmux_s.uart`, `pwr_s.on`. That is one line each, on the action.
* **Gets:** the whole ordered bring-up: power, then clock, then reset, then
  pinmux, inserted only where the test needs it.
* **Construct:** several state pools. Guards across pools, e.g. a clock
  can change only with power on, and reset can be released only with the
  clock running.
* **Why it matters:** bring-up order is the most copied, most often wrong
  code in an SoC test suite. Errata ("enable X before Y") become a guard in
  one place.
* **Bench shape:** a *conjunction* over K pools whose chains depend on each
  other, so the demands are coupled across pools. Nothing in the suite has
  this yet.

### B. Initialize on first use ★
* **Writes:** `dma_xfer` needs `chan_s.ready` for its channel instance. The
  pool's `initial` is `UNINIT`.
* **Gets:** `chan_init` is inferred before the first use of each channel and
  never again. Moving a transfer to a different channel brings its own init
  with it.
* **Construct:** state per resource instance, with a constraint tying the
  locked resource's instance id to the state pool used.
* **Why it matters:** it removes both "forgot to init" and "double init".
  Tests become order-independent and reorderable.
* **Bench shape:** M uses over N instances. Segmentation must keep each
  instance's chain separate (S12-like, but keyed by instance).

### C. Reuse an IP test at SoC level without editing it ★
* **Writes:** nothing new in the IP test. The SoC model *adds* requirements
  to the IP's actions through `extend action`: interconnect firewall open,
  IOMMU mapping present, clock gate enabled.
* **Gets:** SoC-specific setup inferred around unchanged IP scenarios.
* **Why it matters:** this is the portability claim PSS makes; inference is
  the mechanism that makes it true.
* **Bench shape:** an IP test × N SoC wrappers. Measure the cost of the
  extra demands added by an extension.

### D. Data placement and routing ★
* **Writes:** `checksum` consumes `data_buf` with
  `in.region == SRAM3 && in.pattern == P`.
* **Gets:** a route that puts the data there, e.g. CPU write to DDR, then
  DMA0 from DDR to L2, then DMA2 from L2 to SRAM3. Which DMA can reach which
  region is a constraint on each mover.
* **Construct:** a buffer chain where every hop is the same `move` action
  type, choosing among movers by component choice, plus address claims
  carried by buffers (now that claim lifetime through buffers has landed).
* **Why it matters:** "get my data to X" is routine and topology-dependent.
  The topology lives in the model, not in every test.
* **Bench shape:** shortest path through a reachability graph (IPC
  Logistics). Depth is the network diameter and width is the number of
  movers.

### E. Format adaptation (media, crypto, compression)
* **Writes:** `display` consumes `frame_buf` with `fmt == RGB888 && w == 1920`.
* **Gets:** decode, then scale, then colour-convert, chosen by format and
  size constraints. The same applies to crypto (needs ciphertext → infer
  encrypt → infer key load, a state) and compression.
* **Construct:** typed buffers with format attributes, several producer
  types per format, and inheritance for "any image".
* **Bench shape:** pipelines where data constraints decide the producer
  (S5/S7 with realistic selectivity).

### F. Protocol and controller state machines
* **Examples:**
  * PCIe link training (LTSSM) states, and USB enumeration (attached,
    default, address, configured).
  * NVMe: controller enabled, admin queue, I/O CQ before SQ, namespace
    attached (fits `nvme-bench-plan.md`).
  * DDR training done, PHY locked.
* **Writes:** `nvme_read` needs `ioq_s.created` for its qid.
* **Gets:** queue creation in the right order, once per queue.
* **Bench shape:** long chains with prerequisites from other pools mixed in
  (A × depth). Queue ids are resources, so resources also prune.

### G. Reaching an error state to test recovery ★
* **Writes:** `recover_link` needs `link_s.state == ERROR`.
* **Gets:** a fault-injection action is inferred, and only where it is
  needed.
* **Why it matters:** recovery tests are otherwise hand-built negative
  sequences. With this, every recovery action is reachable from any
  scenario.
* **Related:** an interrupt service routine (ISR) that needs a pending
  interrupt infers the trigger. An ISR also needs the interrupt routed to
  its core, which infers the interrupt controller setup.

### H. Cache, MMU and memory attributes
* **Coherency:** a test needs the line in M on core 1 and S on core 2, so
  the accesses that produce that are inferred (the MOESI deck).
* **MMU:** an access needs a virtual address mapped with RW, so the
  mapping is inferred. A non-cacheable region needs MPU/PMP configuration.
* **Bench shape:** a product of states (one per core), which is a hard
  segmentation case: the pools are coupled through the protocol.

### I. Mode changes that must be quiesced
* **Writes:** `set_mode` is legal only when `chan_s.busy == 0`.
* **Gets:** a drain or stop is inferred before a reconfiguration. The
  hardware rule "don't change X while running" is enforced by construction.
* **Construct:** state guards. The point is that legality rules, written
  once, keep random tests legal.

### J. Obligations: a check for every transfer
* **Problem:** a buffer may be consumed by nobody, so inference never adds
  a checker after a producer.
* **Idiom:** make the transfer's result a **stream**. Exactly one partner is
  then required, so a scoreboard or check action is inferred in parallel.
  Constraints choose the right checker for the data type.
* **Also:** loopback and traffic endpoints. A MAC transmit needs a receive
  partner, and a NoC router test needs a traffic source and sink.
* **Gap:** inferring a stream *producer* is untested (corpus survey), and
  be-py refuses it.

### K. End-of-test obligations (teardown and quiescence) ★
* **Problem:** PSS infers only *backwards*, from what an action needs, so
  cleanup has no trigger.
* **Idiom:** a closing action, added by the test harness or the library,
  whose state inputs demand the final world: all channels idle, memory
  released, power back to retention, interrupts masked.
* **Gets:** teardown inferred, just as bring-up is. A test that leaves the
  device dirty cannot be generated.
* **Bench shape:** A's conjunction run in reverse, at the end of a long
  scenario. It checks that the engine handles many open demands at one
  point.

### L. Coverage goals as demands
* **Writes:** a goal action per coverage bin, e.g. one that needs
  `prev.state == A && state == B` to cover the transition A→B.
* **Gets:** a path to each bin. Inference then works as a coverage-closure
  engine: the test list is a list of goals.
* **Bench shape:** the S4 coverage walk; many independent goals (S12).

### M. Happens-before tokens instead of `sequence`
* **Writes:** attribute-free buffers as dependency tokens, as in a
  Makefile: "this needs `fw_loaded`, `calib_done`".
* **Gets:** a correct partial order without the modeler laying out the
  activity, and `schedule` stays free to reorder everything else.
* **Why it matters:** activities stay about intent, and ordering facts live
  on the actions.

### N. Alternatives by inheritance
* **Writes:** a consumer takes `image_s`. `loaded_from_flash_s`,
  `loaded_over_jtag_s` and `loaded_by_dma_s` derive from it, each with its
  own producer chain.
* **Gets:** a random choice of *how* the image arrived, and coverage of
  boot paths, with no `select` written anywhere.

## The modeler-facing tooling inference enables

Inference's static tables (Level 0 in the bench plan) answer questions
about the model with no test written at all. This may be the biggest "make
life easier" item.

1. **Reachability lint.** Located diagnostics such as:
   * "action `recover_link` can never run: no writer reaches
     `link_s.state == ERROR`";
   * "pool `p` has consumers and no producers";
   * "state value `RET` is unreachable from `initial`".

   These find dead model code early.
2. **"How do I get to X?" query.** `pssc infer --to 'pwr_s.d0 == ON' --json`
   prints the plan. This fits the agent CLI direction (see memory: fast,
   stateful `--json` CLI).
3. **Explain an inferred action.** A trace or debugger annotation: "inferred
   `chan_init[2]` because `dma_xfer` needs `chan_s[2].ready`". The debugger
   already names inferred actions (`test_dbg_inferred.py`); add *why*.
4. **Dependency documentation.** Render the precondition graph (pools,
   writers, guards) as a diagram for review. It is the model's bring-up spec,
   and it is always current.

## Gaps the applications expose (engine or LRM)

* **Several pools at once (A, H).** Demands across pools with guards between
  pools. The bench suite has no case; segmentation has to merge these
  correctly.
* **Stream-producer inference (J).** Untested in the corpus, refused by
  be-py.
* **Forward obligations (J, K).** Expressible only through idioms. Worth a
  library convention, a closing action, before any language proposal.
* **Component choice for inferred actions (B, D).** Exercised only by tiny
  cases.
* **Inference across `extend` (C).** No test adds demands through an
  extension.

## Proposed T4 cases for the bench suite

| id | from | shape |
|---|---|---|
| A1 | A, bring-up | K = 4–8 pools, guards across pools, M consumer actions |
| B1 | B, init on first use | M uses over N instances, each instance with its own state |
| C1 | C, SoC wrapper | an unchanged IP test plus `extend` demands |
| D1 | D, data routing | a mover graph of D hops and W movers, with address claims |
| F1 | F, NVMe queues | admin queue → CQ → SQ per qid, with qid resources |
| G1 | G, recovery | an error state inferred inside a long scenario |
| J1 | J, checker obligation | stream checker per transfer in `parallel replicate(n)` |
| K1 | K, teardown | closing action needing the final state of K pools |
| L1 | L, coverage goals | one goal per transition of an S3 graph |

Each one is also a candidate for `examples/`: they are the motivating
examples the published material lacks.
