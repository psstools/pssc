# The long-scenario bench: throughput and piece signatures

Step 2 of `cut-points.md` §8, 2026-12-01. It measures how fast bc runs a
scenario well above transactions, at N from 10^3 to 10^6 traversals, and how
often its pieces repeat (§7 question 4). It also gives the throughput
baseline for the target in §7 question 6: **at least 20k actions per real
second per host core.**

## 1. The bench

- **Model:** `bench/long_scenario/nvme_q.pss`, an NVMe queue workload. The
  host fills a submission queue with QD commands and rings the doorbell, NQ
  times, so N = NQ × QD commands (plus NQ doorbells). Each export shapes
  the same command stream so that one scaling class of `cut-points.md` §5
  dominates:

  | export | shape | `pssc cuts` says |
  |---|---|---|
  | `io_flat` | every command alone | no pieces |
  | `io_queued` | commands tied to their queue's setup by a `with` | O(1), 2 nodes |
  | `io_pair` | a write and a read-back of the same blocks | O(1), 2 nodes |
  | `io_window` | 8 commands of a queue in one action, blocks ordered and disjoint | O(count), 8 nodes |
  | `io_sq` | commands lock a queue resource and read its attributes | hub |
  | `io_readback` | each read infers the write that produced its blocks | model |
  | `io_ready` | each command needs the controller ready (a state input) | model, 8 deep |

- **Checker:** `bench/long_scenario/check_nvme.py LOG EXPORT QD`. It is
  written from the model's text, not from pssc, and checks every constraint
  each export states. It is calibrated: it fails the wrong `io_window` runs
  described in §4.
- **Profile:** `bench/long_scenario/profile_run.py EXPORT [NQ]` runs one
  seed under cProfile (or, with `--no-profile`, just times it and keeps the
  log with `--log`, for a byte comparison).
- **Driver:** `scripts/bench_bc.py`, with two additions:
  - **`actions` and `act/s` columns.** These count the traversals solved
    (be-bc `on_solve` calls) and divide by the run's wall time.
  - **`--pieces`.** This prints the piece-signature histogram: each solve
    session keyed by its problem (the compiled blob) and the set of
    variables it pinned, with the number of solves and the mean solve time.

```
PYTHONPATH=packages/zuspec-ir-core/src:src packages/python/bin/python \
  scripts/bench_bc.py bench/long_scenario/nvme_q.pss --export io_queued \
  --const QD=8 --sweep NQ=125,1250,12500 --seeds 1-3 --pieces \
  --check "packages/python/bin/python bench/long_scenario/check_nvme.py {log} {export} {QD}"
```

Results are in `bench/long_scenario/results/`:

- `sweep-2026-12-01.*`: every export, N ≈ 10^3 to 10^5, 3 seeds.
- `sweep-1e6-2026-12-01.*`: N ≈ 10^6, taken before the §4 fixes.
- `sweep-1e6-fixed-2026-12-01.*`: N ≈ 10^6, after them.
- `sweep-sigcache-2026-12-01.*`: N ≈ 10^5, after step 3's caching (§5).

All the numbers come from pyvm (be-bc in Python) on one core, with the
other benchmarks running alongside.

## 2. Results

Actions per second at N ≈ 10^5. Every seed of every configuration passed
the checker.

| export | act/s | µs / action | solves / action | µs / solve | solver share |
|---|---|---|---|---|---|
| `io_flat` | 23,500 | 43 | 1.0 | 3.1 | 7% |
| `io_queued` | 15,100 | 66 | 0.9 | 3.9 | 5% |
| `io_pair` | 15,200 | 66 | 0.56 | 4.4 | 4% |
| `io_window` | 9,000 | 111 | 0.22 | 26.7 | 5% |
| `io_sq` | 13,000 | 77 | 1.0 | 3.4 | 4% |
| `io_readback` | 14,900 * | 67 | 1.0 | 3.7 | 6% |
| `io_ready` | 10,500 | 95 | 1.0 | 8.8 | 9% |

\* after the fix in §4.2; it was 3,300 and falling.

- **Linear in N.** Throughput is flat from 10^3 to 10^6 for every export,
  and RSS stays at 74 MB through 1.1 × 10^6 actions (`io_flat`, 47 s).
  Nothing in a run grows with its length once §4.2 and §4.3 are fixed.
- **The solver is not the cost.** dv-solve takes 3–27 µs per solve, which
  is 4–9% of an action's time. The other 90%+ is the Python VM:
  - In `io_queued`, under cProfile, `Activation.solve`'s bookkeeping is
    about half the run. Of that half:
    - `blob()` scans the enabled constraints for soft or dist on every
      solve: about a quarter of the run.
    - `_in_force` is evaluated per constraint per solve.
  - Message formatting is about 18%.
  - Frame dispatch is most of the rest.
  - About 10% of the run is `isinstance` against the ir-core IR classes,
    which are `runtime_checkable` Protocol checks.
- **Against the 20k target.** Only `io_flat` meets it. Compile is already
  off the steady-state path (2–4 problems compiled per run), and the
  solver's 3–9 µs leaves the budget intact. What has to shrink is the
  roughly 40–100 µs of interpretation per action: by caching per piece
  signature (§3), and in the end by a native run loop (rt-eng refuses
  activations today; `cut-points.md` §6).
- **Cone witness reuse (K8)** already answers many solves: 44% in
  `io_pair`, 78% in `io_window` and 10% in `io_queued`.

## 3. Piece signatures (question 4)

Every export has **2–4 signatures in a whole run**, whatever N is. The top
signature holds 80–90% of solves. For example, at 10^6:

```
io_queued QD=8 NQ=125000: 1125000 solve sessions, 2 problems, 3 signatures
  problem 0   23 vars  4 pinned  875000 solves  4.7 us/solve
  problem 0   23 vars  0 pinned  125000 solves  6.8 us/solve
  problem 1    1 vars  0 pinned  125000 solves  2.3 us/solve
```

The answer to question 4 is that pieces repeat almost perfectly. Two
consequences:

- **Learning at the template level has the ideal setting, but there is
  little left for it to win.** A nogood keyed by (signature, pins) would
  carry across every solve. But these solves are already 3–9 µs and
  rarely conflict. It is worth building for the hard pieces
  (`io_window`'s 95 variables, inference), not for the common ones.
- **The larger lever is the Python-side work, which is per signature
  too.** Five things are the same for every solve of one signature:
  - the enabled set,
  - the blob tuple,
  - the soft/dist check,
  - the pin plan,
  - the variables written back.

  Computing them once per signature instead of once per solve removes
  most of the `Activation.solve` half of the profile. This belongs with
  K3 (one context per cone).

## 4. Defects the bench found

1. **`foreach` over an action-handle array ran on the wrong nodes: a
   silently wrong scenario.** Fixed in ir-core.
   - **Trigger:** `foreach (c[i]) { c[i]; }`, `repeat (i : 8) { c[i]; }`
     or `foreach (h : c) { h; }`.
   - **Effect:** every constraint between elements went unenforced.
   - **Cause:** the tree turned the body into a `match` over the index
     inside one loop body. A loop body's nodes are reset on each
     iteration (13.4.8), so no element was committed when the next one
     was solved, and every cross-element constraint was treated as
     vacuously true.
   - **Fix:** `action_tree._pick_elements` now unrolls a loop whose index
     picks handle-array elements, one block per iteration, as a labeled
     `replicate` is. A non-constant count is refused with its location.
   - **Tests:** `tests/unit/test_bc_activity_loops.py`: chains in all
     three forms over 8 seeds, and the refusal. All of them fail without
     the fix. The existing tests only used per-element constants, which
     is why this went unseen.
2. **Picking a buffer object was O(N²) over a run.** Fixed in be-bc.
   - `Activation._picked` moved an object from pick-count bucket k to k+1
     and left the empty bucket behind. `_candidates` then sorted every
     count ever reached on every pick.
   - Empty buckets are now dropped.
   - Output is byte-identical: an empty bucket drew no random numbers.
     Checked on 12 runs of three exports.
3. **The bench held each run's log in memory.** That was the RSS growth
   seen at 10^6 (80 bytes per line). The log now streams to its file.

Still open, worked around in the model:

4. **An action handle declared in a `repeat` body** (`repeat (2) { A a;
   a; }`) is legal (11.2.1), but the scenario pass refuses it ("does not
   name a lowered action").
   - The linker's path steps from the `repeat` straight to the handle.
     ast2ir `_symbol_scope_at` does not descend into `getBody()`, so
     `type_qname` stays None.
   - `pssc cuts` now reports this as a located error instead of a crash.
5. **`constraint foreach (c[i])` over an action-handle array** fails at
   run time with "foreach iterates slot 0, which is not a declared rand
   array".
   - The action tree's resolver gives no element count for a handle
     array, so the foreach is never unrolled into `c[k].x` constraints.
   - The cut report sees only `c[0]` in such a cone.

Not found by this bench, and present on `main` before it:

6. **`tests/perf` (the jobs model) fails with `KeyError: -1`** at ir-core
   `pools.py:83`. Inferring `pss_top::link_up_a` for a consumer inside
   `ports[k]` gives the inferred node a negative relative component offset.
   `_instances` adds that offset to every parent instance, so the result
   does not land on the root for every port.

## 5. Step 3: per-signature caching, and what K3 is worth

Step 3 of `cut-points.md` §8, 2026-12-01. All in be-bc
(`interp/activation.py`, `interp/fmt.py`); every run's output is
byte-identical before and after (all seven exports, NQ = 1250, seed 1).

**What is now computed once instead of on every solve:**

- **The blob tuple, per piece signature** (`ActivationTable.blob`, keyed
  by cone and constraints in force). This also drops the soft/dist scan
  and its `runtime_checkable` `isinstance` checks.
- **What decides whether a constraint is in force** (`ActivationTable.gates`):
  whether it is an INFER constraint, which inferred subtrees it reads, and
  whether it is a constraint of one node's type. `Activation._enabled`
  asks each node's liveness once per solve, and settles a node's own type
  constraints from that alone. `io_ready`'s cone holds 91 constraints, most
  over inferred nodes that never run, so this was 60% of its solve.
- **Which variables a solve can pin and writes back**, per cone and node
  (`pinnable`, `writes`, `attrs`).
- **Message formats** are parsed once per format, and a plain `%d`/`%u`/`%x`
  is Python's `format`. A differential test against the old formatter
  (64,800 cases, every flag) agrees.

**Result**, at N ≈ 10^5, 3 seeds, all checked
(`results/sweep-sigcache-2026-12-01.*`; the last column is one seed at
NQ = 1250 with every change in, `profile_run.py --no-profile`):

| export | act/s before | act/s at 10^5 | act/s, all changes |
|---|---|---|---|
| `io_flat` | 23,500 | 27,600 | 31,100 |
| `io_queued` | 15,100 | 20,100 | 22,600 |
| `io_pair` | 15,200 | 20,800 | 24,100 |
| `io_window` | 9,000 | 16,300 | 20,400 |
| `io_sq` | 13,000 | 17,200 | 19,200 |
| `io_readback` | 14,900 | 19,000 | 21,400 |
| `io_ready` | 10,500 | 16,900 | 18,900 |

(The 10^5 sweep ran before the last two changes, the type-constraint fast
path and the formatter.)

**K3 itself (one gated context per cone) is deferred: it has nothing to win
on pyvm yet.** Its gain is bounded by the time spent compiling, and that is
small everywhere measured:

- This bench compiles 2–4 problems per run, whatever N is (§3).
- The inference benches compile more often relative to their solves, but
  each compile is 0.07–0.16 ms. Across `bench/infer_hard` (7 models) and
  `bench/infer_power/power_per_domain.pss`, 3 seeds each, compiling is
  1–7% of the run (2–3 ms of 43–378 ms).

It becomes worth building when a model churns through more liveness
patterns than the cache holds (64), or when the C engine runs activations
and the interpretation cost is gone. Building it now would also move every
seed's values (guards change the compiled problem), so it should come with
a measured reason.

**Where the time goes now** (`profile_run.py io_queued`): the solve path is
about a third of the run, dv-solve about 5%, message formatting about 15%,
and the rest is the VM's frame and opcode dispatch. Further gains on pyvm
are in the VM loop, not in the pieces.

## 6. Next

- Gaps 4 and 5, so the model can say what it means.
- Step 4 (K1 + K2), commit slicing, is done (`cut-points.md` §8 step 4):
  `io_window` +12%, `io_ready` +25%, the other exports within 3%; hubs and
  chains of results are O(1) per traversal. It is on by default in pyvm
  since step 6b (`--no-slicing` turns it off, which matches an image or
  the C engine on a seed).
- Re-run this bench after each step. A step that does not move `act/s` or
  the signature counts needs a reason.
