# Action inference examples

Nine small PSS models, each showing one thing action inference does for a
test writer, and each run by the bc engine in a fraction of a second. The
idea is the same in all of them: **the modeler writes down what an action
needs once, on the action, and never writes the setup again in a test.**
The test says what it wants; the engine supplies everything in front of it.

```
pssc run examples/inference/03_power_ladder.pss --root pss_top::main --seed 1
examples/inference/run_all.sh            # all of them, timed
examples/inference/run_all.sh 7          # another seed: different chains
```

(With no `pssc` on PATH, `python -m pssc` under `direnv exec .` is the same
command.)

## The examples

| file | what the test writes | what the engine infers |
|---|---|---|
| `01_dma_checker.pss` | check a 4 KB buffer with pattern 2 | the producer that can make it (`dma_fill`, not `cpu_fill`, from the size), with its address and size solved to match |
| `02_soc_bringup.pss` | three UART transfers | the full ordered bring-up (power, clock, reset, pinmux) across four coupled state pools, once, in front of the first transfer only |
| `03_power_ladder.pss` | "all four power domains at level 5" | a 20-step chain of single-domain transitions that respects the domain hierarchy at every step |
| `04_data_routing.pss` | "a checksum over data in SRAM3" | the route: CPU write to DDR, DMA0 to L2, DMA2 to SRAM3, choosing engines by what each is wired to; a different target region gets a different route |
| `05_init_on_first_use.pss` | eight DMA transfers over four channels | exactly four channel inits, each before the first use of its channel, never a second one |
| `06_error_recovery.pss` | "recover the link", twice, at two speeds | reset, train, fault injection in front of the first; retrain at the new speed, then a fault, in front of the second |
| `07_wide_pipeline.pss` | a value of 152 from a source at 0 | the shortest chain of transforms there is (19 of the eight types, chosen so the sum lands on 152), found without searching the 8^19 alternatives |
| `08_parallel_resources.pss` | a power target in parallel with an action that holds one of two controllers | the eight transitions, every one on the controller the other branch does not hold |
| `09_powered_route.pss` | two checksums over data in SRAM3, where the last DMA hop needs a power domain that starts off | the route (CPU write, DMA to L2, DMA to SRAM3) for each, and the power-on once, just in front of the first hop that needs it: buffer and state inference in one chain |
| `10_shared_route.pss` | four checksums over one pool: pattern 7 in L2, then 7 in SRAM3, 9 in SRAM3, 7 in SRAM3 again | a chain for the first; for the second only the last hop, reading the L2 object the first chain made; a whole new chain for pattern 9; nothing for the fourth, which reads the SRAM3 object again (a buffer has one producer, any number of consumers) |
| `11_parallel_copies.pss` | two checksums in parallel with an action that holds one of two DMA channels; every copy locks a channel | a CPU write and a copy for each; a copy inferred inside its branch runs on a channel no other branch holds, and one whose branch has none left runs before the parallel (inferred actions may run anywhere before their consumer) |
| `12_control_flow.pss` | checksums under `repeat`, `select` and an `if` on a random bit | a new route for each iteration that wants a new pattern, one route for iterations that want the same object, a route only for the `select` branch taken (a short one for L2), and one for the `if` body only when the bit is 1 |
| `13_with_bind.pss` | a named copy whose `with` sets its output's pattern, bound to a checksum; two consumers bound to each other | a CPU write and a copy in front of the named copy, solved for its pattern two hops back; one route to L2 for the bound pair |
| `14_schedule_replicate.pss` | two tests in a `schedule` that each accept some levels of one power domain; a labeled `replicate` of three checksums in L2 | one power-on, at a level both tests accept; a CPU write and a copy for each replicated checksum |
| `15_pipelined_compound.pss` | a compound that picks one pattern and runs three checksums in L2 at it, plus 0, 1 and 2; repeated three times | a CPU write and a copy in front of each checksum, at the pattern the compound's solve chose; each repetition solves a new pattern |

Each file's header comment says what to look for in its output.

## How fast

Per-stage times from `scripts/bench_bc.py`, median of 5 seeds, one core,
on the Python engine (pyvm). `run` is the time to plan every inferred chain
and execute the whole activity. Everything before it is compile time.

| example | parse | ast2ir | scenario | lower | **run** | actions run | of which inferred |
|---|---|---|---|---|---|---|---|
| 01 dma checker | 0.05 s | 0.02 s | 0.01 s | 0.01 s | **< 0.01 s** | 6 | 3 |
| 02 soc bring-up | 0.05 s | 0.03 s | 0.04 s | 0.06 s | **0.01 s** | 8 | 4 (4 pools deep) |
| 03 power ladder, TGT=5 | 0.06 s | 0.03 s | 0.05 s | 0.05 s | **0.10 s** | 22 | 20 |
| 04 data routing | 0.05 s | 0.03 s | 0.02 s | 0.02 s | **0.01 s** | 9 | 6 |
| 05 init on first use | 0.05 s | 0.03 s | 0.05 s | 0.05 s | **0.01 s** | 13 | 4 |
| 06 error recovery | 0.05 s | 0.03 s | 0.08 s | 0.10 s | **0.02 s** | 10 | 7 |
| 07 wide pipeline, 152 | 0.04 s | 0.02 s | 0.01 s | 0.02 s | **0.13 s** | 21 (the shortest, every seed) | all but 1 |
| 08 parallel + resources | 0.05 s | 0.04 s | 0.07 s | 0.07 s | **0.03 s** | 11 | 8 |

Peak RSS is 70 to 95 MB in every case.

**Depth costs about linear time.** The power ladder, swept over the target
level (each level is four more inferred transitions):

| TGT | chain length | run |
|---|---|---|
| 1 | 4 | 0.01 s |
| 2 | 8 | 0.03 s |
| 3 | 12 | 0.08 s |
| 4 | 16 | 0.09 s |
| 5 | 20 | 0.10 s |

The same model, on the engine's earlier search (which probed chain lengths
one at a time and had to refute every shorter chain), failed at length 4 after
a 10 s budget, and with that fixed took 32 s at length 16 and never finished
length 20 (`docs/design/inference-scaling-report.md`). The planner now lays
the chain out as one solve, so the cost is the chain, not the search for it.

**Width does not multiply, and the chain is the shortest.** The wide
pipeline has eight candidate producers at every hop. A search over the
candidate tree is 8^d nodes and failed at d = 3; the planner lays out one
hidden node per producer type, grows the chain one level at a time, and
keeps, for every depth, the range of values each producer can reach there.
The ranges are read both ways: forward, what each producer can reach at a
depth, and backward, what the target leaves for each level to supply. The
planner finds the first depth that can reach the target without building
anything, lays out only the producers whose forward reach meets the
backward need at each level (one per level, for 400 and 800), and the
solver walks straight down that chain:

| target value | shortest chain | run | the engine before this planner |
|---|---|---|---|
| 40 | 5 | 0.04 s | 0.05 s, chains of 6 to 12 |
| 80 | 10 | 0.06 s | 0.06 s, chains of 11 to 30 |
| 152 | 19 | 0.13 s | 0.14 s, chains of 24 to 102 |
| 400 | 50 | 0.30 s | gave up on some seeds after 6 to 11 s |
| 800 | 100 | 0.69 s | ran into the solver's size and died with an internal error |

The engine's hard size is about 750 inferred candidates in one arrangement.
Pruning keeps the pipeline far under it (101 candidates at 800, where the
full levels would hold 909); a model that needs more is refused with a
message that says so, not an internal error.

Reproduce any row:

```
python scripts/bench_bc.py examples/inference/03_power_ladder.pss \
    --root pss_top --export main --sweep TGT=1,2,3,4,5 --seeds 1-5
python scripts/bench_bc.py examples/inference/07_wide_pipeline.pss \
    --root pss_top --export main --sweep TARGET=40,80,152,400,800 --seeds 1-5
```

## What to notice

* **Lookahead.** In `06_error_recovery.pss`, the first `recover_link` is
  constrained to gen 2 and the later one to gen 5. The engine plans the
  retrain for the second; had the first been unconstrained, it would have
  trained at gen 5 straight away, because a traversal's choices look ahead to
  the constraints later traversals put on the same state.
* **Nothing inferred twice.** `02` and `05` show the state pool carrying
  forward: a precondition already true infers nothing.
* **Resources prune, never cause.** In `08`, the lock in the other branch
  decides which instance every inferred transition runs on. Delete the `busy`
  branch and both controllers get used.
* **A refusal says why.** Make a state target unreachable (set `TGT = 6` in
  `03`, above the ladder's top of 5, or ask `06` for `i.gen == 7`) and the
  engine answers in the same fraction of a second with the traversal, the
  conflicting constraint and its line, and what the inferred writers CAN
  reach (`d0 reaches 0..5`), rather than searching. Buffers answer the same
  way: ask `04` for `i.size == 0` after giving `cpu_write` the constraint
  `o.size > 0`, and the engine says, with no search at all, that
  `the inferred producers reach size 1..65535 (pss_top::cpu_write 1..65535;
  pss_top::dma_move 1..65535), and the input needs 0`.
* **Variety where the model leaves room.** Run `run_all.sh` with a few
  seeds: `03` picks a different legal order of domain moves, `01` and `04`
  different sizes and addresses. `07` does not vary: the shortest chain to
  152 is unique (nineteen `T8`s), and shortest is what the planner finds.

## Related

* `docs/design/inference-applications.md`: the applications these examples
  were chosen from (bring-up as preconditions, init on first use, routing,
  recovery, and more).
* `docs/design/inference-bench-plan.md`, `docs/design/cut-points.md`: how
  the planner segments a scenario and why its cost is the chain, not the
  search.
* `bench/infer_hard/`: harder shapes (coupled pools, `prev`, component
  choice, lookahead) run as a bench, 3 seeds each.
* `tests/compliance/`: the corpus's inference tests, which hold the engine
  to the LRM's answer.
