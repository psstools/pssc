# Address spaces, regions and claims on bc — Design for Review

Status: REVIEWED 2026-11-23 (plan item F7.1, milestone M7a of
`full-pss-implementation-plan.md`). Nothing here is implemented yet. Scope: pssc
front end, zuspec-ir-core elaboration, the be-bc image and oracle VM, dv-solve,
and what a simulation bench learns from the image. LRM references are PSS 3.0
§24.8 (allocation, Table 29 lifetimes, §24.8.6 matching).

## 1. What a user writes, and what happens today

```pss
component pss_top {
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x1000; r.addr = 0xa0000000;
    (void)sys_mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 64;
    exec body { /* use c.addr */ }
  }
  action claim_t : test_a { activity { parallel { do A; do A; } } }
}
```

The user expects each `A` to get 64 bytes inside `0xa0000000..0xa0000fff`, and
the two parallel `A`s to get disjoint bytes.

Today (checked 2026-11-23, `pssc test`): the test errors while lowering, with
`type 'TRAIT' is not known to the layout` from ir-core `pss_lower/layout.py`
`resolve`. The claim templates are specialized as ordinary structs and their
`TRAIT` parameter is not substituted. So claims are not *silently* wrong; they
fail with an internal-looking message. Until F7.3 lands, F7.2 replaces that with
a clear UNSUPPORTED refusal ("address claims are not allocated by bc yet").

What works today (be-bc `docs/spec/memory.md`): transparent spaces, `add_region`
returning the region's `addr`, handles as 64-bit addresses,
`make_handle_from_handle`, `read8..64`/`write8..64` routed to the executor or
the built-in memory imports. Non-transparent `add_region` is refused at lowering.

## 2. Decisions in one place

| # | Decision | Section |
|---|---|---|
| D1 | Spaces and regions are static: known at compile time and written to a `MEMMAP` image section | §3 |
| D2 | Each claim is bound to one space at elaboration, by the LRM §24.8.6 nearest-match rule | §4 |
| D3 | Transparent claim addresses are solved by dv-solve in the same solve as the action's other fields; contiguous (opaque) claims are placed by a simple run-time allocator after the solve | §5, §7 |
| D4 | Transparent claims that may be live together are kept apart by disjunctive constraints (owner: a dedicated memory-allocation propagator may come later): inside a solve, pairwise; across solves, against a run-time ledger of live claims | §5, §6 |
| D5 | Lifetimes follow Table 29; `permanent` never releases; handle escape is later (owner), M7a treats it as `permanent` | §6 |
| D6 | Contiguous (non-transparent) spaces are in M7a and are the preferred kind (owner): no address in the solve, a first-fit allocator over the same ledger | §7 |
| D7 | Only `EXCLUSIVE` claims in M7a; `SHARED`/`OVERLAP` modes are refused (owner: yes) | §8 |
| D8 | The bench learns spaces/regions from `MEMMAP`, and each allocation/release from an optional trace record | §9 |

Owner answers (2026-11-23): disjointness by constraints for now, a specific
memory-allocation propagator perhaps later (§5.3); opaque (contiguous) regions
are generally preferred because a simple allocator replaces constraints (§7);
handle escape is handled later (§6.2); shared modes refused (§8).

## 3. Spaces and regions (F7.2)

**Spaces.** A component field whose type is a specialization of
`contiguous_addr_space_c<T>` or `transparent_addr_space_c<T>` (stdlib
`addr_reg_pkg`, built into pssparser) is an address space. ir-core elaboration
gives each space instance an id, its hierarchical name, its trait type `T` and
its kind (contiguous | transparent). Arrays of components give one space per
instance.

**Regions.** Regions are added procedurally (`add_region`,
`add_nonallocatable_region`) in `exec init_down`/`init_up`. Component init is
deterministic (no rand), so pssc evaluates the region arguments at compile time
(constant folding over the init exec, the same values the VM would compute).
A region whose `addr`, `size` or trait value is not a compile-time constant is
refused in M7a with a message naming the call. The run-time `add_region` then
just returns the precomputed handle (region `addr`; an opaque region base for
contiguous spaces).

**`MEMMAP` section** (be-bc `ZBC_SEC_MEMMAP` = 34; C readers skip
unknown sections). As built (F7.2c), it is one `zbc_memmap` record whose
`doc` is a string-table JSON document, like `REGMAP`:

```
{"spaces":  [{id, path, kind: transparent|contiguous, type}],
 "regions": [{id, space, tag, addr (null if contiguous), size,
              allocatable, trait: {field: value}, file, line}]}
```

It is written in the codegen and debug profiles when the model has a space,
and skipped in the runtime profile, as `REGMAP` is. Open for F7.3: if the
solve needs region bounds in a runtime image, they go in as constraint
constants, not as this section.

Check (F7.2): be-bc `tests/unit/format/test_memmap_section.py` round-trips
the section; pssc `tests/unit/test_bc_addr_claim.py` round-trips the map
of an example built from PSS.

## 4. Binding a claim to a space (D2)

At elaboration, for every claim field (action field, or a field of a flow object,
resource object or struct owned by one) the nearest enclosing component that has
an address space whose trait type equals the claim's `TRAIT` is found, walking
up from the action's context component (§24.8.6). No match: compile error. Two
matches at the same level: compile error. A transparent claim bound to a
non-transparent space: compile error (§24.8.3). The result is a static
`space_id` per claim site, so the solver sees only the regions of that space.

## 5. Allocation in the solve (F7.3)

### 5.1 Variables

Per claim: `addr` (u64; for contiguous spaces a hidden field, §7), `size`,
`alignment`, `permanent`, trait fields. They are ordinary rand fields of the
action's solve cone; user constraints on them apply as usual.

### 5.2 Constraints the compiler adds

- **In a region.** One allocatable region of the space whose trait satisfies the
  claim's trait constraints: `OR over r: (claim.trait == r.trait) && r.addr <=
  addr && size <= r.size && addr - r.addr <= r.size - size`. Written without
  `addr + size` so 64-bit sums cannot wrap. `size > 0` is required (a zero-size
  claim allocates nothing and is exempt from non-overlap).
- **Aligned.** `addr % alignment == 0` (alignment is a power of two; the solver
  gets it as a mask: `(addr & (alignment - 1)) == 0`).
- **Disjoint inside the solve.** For each pair of claims in the same space whose
  owners may overlap in time (§6.1): `a.addr - b.addr >= b.size ||
  b.addr - a.addr >= a.size` (in the `addr <` order, again without sums).
- **Disjoint from live claims.** For each claim in the ledger of that space that
  is live and may overlap with this cone (§6): the same constraint with the live
  claim's `addr`/`size` as constants.

Making two claims disjoint when they could legally overlap is always a legal
answer (the LRM requires disjointness only when concurrent), so being
conservative costs address reuse and can make a full region unsat; it never
gives a wrong result. M7a starts conservative where §6.1 cannot decide.

### 5.3 Mechanism (decided: constraints)

dv-solve has no 1-D, 64-bit, variable-size no-overlap propagator; its
`prop_add_no_overlap_2d` (`dvs_placement.h`) takes fixed int32 sizes. Options:

- **Disjunctive constraints (recommended first).** Works today (dv-solve
  disjunction clauses). n claims give n(n-1)/2 disjunctions plus one per live
  claim; fine for the tens of claims a test has. Propagation is weak, so many
  claims in a nearly full region may search slowly.
- **New dv-solve propagator** `no_overlap_1d(addr[], size[])`, u64, variable
  sizes. Strong propagation, one constraint instead of n²; costs a dv-solve
  addition (C, tests, and the zuspec-solver binding) before F7.3 can close.

Decided (owner, 2026-11-23): disjunctive constraints in F7.3. A specific
propagator for memory allocation may be added later, when a measured case is
slow, behind the same compiler hook, so nothing above dv-solve changes. This
applies to transparent claims only; contiguous claims never reach the solver
(§7).

## 6. Lifetimes and the live-claim ledger

### 6.1 Which claims may overlap in time

The model is the resource-lock check that already exists in be-bc
`interp/activation.py` (`ActivationTable._busy`, `_concurrent_since`): a pool
keeps `holds` and `released`, and a new lock conflicts with a hold on a
different branch of a `parallel`/`schedule` entered no later than the lock. An
address space gets the same structure:

```
ledger[space] = [ (addr, size, owner node, site, at, releases_when) ]
```

- **Within one solve**, two claims may overlap unless the activity orders them
  (sequential `do`s in the same branch, both lifetimes plain). Same rule as two
  resource locks in one cone.
- **Across solves**, a ledger entry conflicts with a new claim when
  `_concurrent_since` says the two sites may overlap, or the entry is still
  held past its owner's end (flow object, `permanent`).

### 6.2 When an entry is released (Table 29)

| Claim owned by | Released at |
|---|---|
| atomic action | its exec body exit |
| compound action | end of its last sub-action |
| flow object (buffer/stream/state) | end of the last consumer (or of the producer if none consumes). Buffers (bug 29): the ledger keeps the claim while a buffer object carries it; a consumer that picks it holds it while it runs; after one has completed and none runs, the object is retired (no later pick) and the claim released. An object nobody has picked yet keeps it to the end of the test. Stream and state objects: still released with the producer |
| resource object | end of the last locker |
| struct | with its owner |
| `permanent == true` | never (end of test) |
| handle stored into a buffer output (escape) | as a claim in that buffer (bug 29): `bc_session._flow_stores` traces handles from claims and from buffer inputs; the output carries the allocation (`_claim_carry`), and a relay's output carries its input's on (`_flow_carry`). A handle stored into any other flow or resource object: never released (end of test), as `permanent`, with a `ClaimEscapeWarning` (F7.4d) |

be-bc already knows flow-object consumers and resource lockers at run time
(the activation machinery), so release is an event hook there, not new
analysis.

### 6.3 Determinism

The ledger depends only on the schedule, which is seeded, so replay gives the
same addresses. The ledger is part of the debugger's state view (a "claims"
scope listing live intervals per space).

## 7. Contiguous (non-transparent) spaces (decided: in M7a, preferred)

Owner (2026-11-23): opaque regions are generally preferred, since a simple
allocator can be used instead of constraints. A contiguous claim's address is
not visible to PSS constraints (only `size`, `alignment` and trait fields are),
so it does not need the solver:

- The solve picks `size`, `alignment`, trait fields as usual.
- After the solve, before the owner's exec runs, the run-time allocator places
  each claim of the cone: first-fit over the allocatable regions of the bound
  space whose trait matches, aligned, skipping every live ledger entry (§6).
  Claims of one cone are placed in field order, so the result is deterministic.
- No fit: the run fails with an allocation error naming the claim, the space
  and the live entries (like an unsat report). No backtracking into the solve.
- Release is the same ledger event as for transparent claims (§6.2).

Handles are the address in both kinds; the difference at the surface is
`addr_value()` and `get_tag()` on handles (F7.4). Transparent claims stay on
the constraint path of §5, because users constrain their `addr`.

## 8. Allocation modes

`addr_claim_s` in our stdlib carries `alloc_mode` (`EXCLUSIVE|SHARED`,
`RANDOM|OVERLAP|SAME_ADDRESS`, skip mode). These are not in PSS 3.0 §24.8 (they
come from a later draft). M7a allocates `EXCLUSIVE`/`RANDOM` only and refuses (owner,
2026-11-23) a claim that asks for shared allocation: `alloc_mode.access ==
SHARED` or placement `OVERLAP`/`SAME_ADDRESS`. Since the stdlib's default
constraints give `EXCLUSIVE`/`RANDOM`, the build refuses (pssc bc_session.py
`_refuse_alloc_modes`) any constraint or inline `with` that names a claim's
`alloc_mode`, and any claim with its own `ALLOC_MODE` type, at that site.
Sharing is a later item.

## 9. What the bench learns

- **Memory map**: `MEMMAP` regions give each memory model its base and size
  (F7.6 sizes the WB DMA bench's `wb_dma_mem`/`wb_ram_slv` windows from it and
  checks the RTL windows cover every allocatable region).
- **Allocations**: a trace record `claim alloc|release space addr size owner`
  (be-bc trace stream; host-ABI event when a bench subscribes). F7.7's ownership
  ledger reads it to attribute a memory corruption to the owning action.
- **Lanes**: fake/mock/model/RTL all run the same image and solve, so addresses
  match across lanes for a seed. The C engine (rt-eng) refuses images with
  claims up front (like heap ops) until the ledger is ported (M14 or with F7.6 if
  the native lane is needed; a guess, decide at F7.6).

## 10. Tests

- F7.2: be-bc table tests (`-k memmap`); refusal of non-constant regions;
  refusal of claims with a clear message.
- F7.3: pss-corpus cases `mem/claim_*`: single claim in region; alignment;
  trait-selected region; parallel claims disjoint; sequential claims may reuse
  (a seed sweep shows reuse happens); claim in a buffer lives to its consumer;
  `permanent`; region too small = unsat report naming the claims; no space
  matches / two match = compile errors. Calibration: with the disjointness
  constraints switched off, the parallel case fails.
- WB DMA S3 target (M7 gate): `par_xfer_a` drops its fixed windows
  (`0x0000/0x1000`, `0x4000/0x5000`) for claims.

## 11. Risks

- Constant folding of init execs may meet code pssc cannot evaluate; the
  refusal keeps it honest, and a run-time region table is the fallback design.
- Disjunctions over many claims in a tight region may search slowly (§5.3).
- u64 arithmetic in dv-solve: the subtraction forms above assume unsigned
  64-bit domains; check dv-solve's 64-bit support with a corpus case at the top
  of the address range.
