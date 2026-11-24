# Mocking device behaviour in PSS: the mock executor and the trickbox

Status: design draft, 2026-11-20. Not implemented. Intended to move to the
pssunit project (the tool-independent half of PSS unit testing) once it
exists; pssc is its first implementation.

## 1. The problem

A pssunit test of a driver model runs the driver against a register fake, and
the test has to say how the device behaves: DONE arrives after a few polls,
the copy fails with ERR, a write of 1 clears a status bit. Today it says so
with pssc-specific import functions that name registers by string:

```pss
// completion_a.pss, t_copy_error
// The arming read-modify-write, then a poll that sees ERR.
status_sequence("dma.ch[2].regs.csr", "err", 0);
status_sequence("dma.ch[2].regs.csr", "err", 1);
check(dma.ch[2].transfer_single(cfg) == WB_DMA_ERROR, "a failed copy is an error");
```

Three things are wrong with this.

1. **It counts the driver's reads.** `status_sequence` queues one value per
   read, so the test encodes how many times the driver reads `csr`. The first
   value above exists only to be consumed by the arming read-modify-write;
   `hw_handshake_a` queues five values for the same reason. A driver change
   that adds or drops a read breaks the test, or worse, leaves it passing
   while testing something else. An unconsumed queue is not an error.
2. **It names registers by string.** `"dma.ch[2].regs.csr"` is resolved by
   pssc against the fixture. No other PSS tool can resolve it, a typo is
   caught only by pssc's gate, and the string cannot follow a register
   through a refactor.
3. **It is pssc's.** The doubles are `import target function`s that only
   pssc's runner implements. A model's unit tests cannot run on another
   vendor's tool.

`mock_c` reaction hooks (`on_read`/`on_write`/`on_event`) fix the first point
for some cases but not the other two, and a hook is a loose function: it
cannot be randomized, covered, composed or scheduled by an activity.

## 2. The idea

**Device behaviour is armed, not scheduled.** A test does not run a device
thread next to the driver. It arms *rules* -- "after a write that sets CH_EN,
reads of `csr` see DONE clear for `busy` reads, then set" -- and the rules
fire later, timed by the driver's own register accesses. Arming is ordinary
sequential code; nothing in PSS blocks or interleaves.

**A rule's effect is on data.** A rule substitutes the value a read returns,
or writes a value into the device's storage, or raises an interrupt. It never
runs PSS code when it fires. (Behaviour that needs code at fire time -- a
value computed from the data written -- stays a `mock_c` hook.)

**Registers are named by handle, not by string.** PSS 3.1 gives every
register `get_handle()` (`reg_base_c`, 21.14.1), the register's absolute
address as an `addr_handle_t`. Every mock primitive takes a handle and a
mask; a field is a mask.

**The primitives are methods of a mock executor.** `mock_executor_c` is an
executor component whose target functions are the mock API. An action that
mocks device behaviour claims it (`executor_claim_s<mock_trait_s>`) and
reaches it by a dynamic cast of `executor()`:

```pss
ref mock_executor_c mx = (ref mock_executor_c) executor();
mx.on_write(...);
```

A function test, which has no executor of its own, reaches the same executor
through a component reference the fixture holds (§5.3).

**The methodology: mock actions contributed to the component under test.**
Next to a driver model's actions, its author (or the test author) adds
actions that arm device behaviour, in the component's own scope, so they
reach its registers as `comp.regs.csr`:

```pss
extend component wb_dma_ch_c {
    action done_after_reads_a { ... }   // device behaviour, on the mock executor
}
```

A test is then an activity of driver actions and mock actions.

**The trickbox makes it run anywhere.** Because a rule is data and a
register is an address, arming a rule is a handful of memory writes. A
*trickbox* is a memory-mapped block that accepts those writes and applies the
rules to the device's address range. A PSS tool that can execute `write32`
and `read32` -- any tool -- can drive it. The mock executor's methods are the
contract; the trickbox is the realisation that needs nothing from the tool.

## 3. Decisions

| # | Decision |
|---|---|
| D1 | Device behaviour is a set of armed rules, timed by register accesses. No concurrency in PSS. |
| D2 | A rule's effect is data: substitute a read, write storage, or raise an IRQ. Code at fire time stays a `mock_c` hook. |
| D3 | Both effect kinds: *read-as* (the read returns the value; storage unchanged) and *write* (storage changes, as hardware does). |
| D4 | A register is an `addr_handle_t` from `get_handle()`; a field is a mask. No register strings in the API. |
| D5 | The primitives are methods of `mock_executor_c`. A mock action claims it and reaches it by `(ref mock_executor_c) executor()`. |
| D6 | Time is counted in register accesses, never in wall-clock or simulator time, so a run is deterministic on every platform. |
| D7 | A rule that never fired is a failure at the end of the test, unless armed as optional. |
| D8 | The mock executor's methods are the contract. A memory-mapped trickbox is the portable realisation; a tool may implement them natively (pyvm does, for speed). |
| D9 | The mock executor's own accesses (arming, peeking) are invisible to rules, to the access log and to sanitizers. |
| D10 | A test that claims the mock executor on a platform without one is SKIP, not FAIL. |
| D11 | A function test reaches the mock executor through a component reference the fixture holds (`fixture_c::mock`). |
| D12 | The portable API takes masks and values as `bit[64]`. PSS has no struct-to-integer cast; typed masks are a separate, opt-in language extension (§4.2). |

## 4. The API

In `pssunit_pkg` (names provisional). `R` below is the handle of the
register a rule watches, `T` the handle of the register it changes (often the
same). Every mask and value is `bit[64]`, applied to the register's width.

### 4.1 The mock executor

```pss
struct mock_trait_s : executor_trait_s {};

component mock_executor_c : executor_c<mock_trait_s> {

    // ---- back door: no bus access, never logged, never matched --------
    target function bit[64] peek(addr_handle_t r);
    target function void    poke(addr_handle_t r, bit[64] mask, bit[64] val);

    // ---- rules: each returns a rule id ---------------------------------
    // The next `count` reads of R return (stored & ~mask) | (val & mask).
    target function int read_as(addr_handle_t r, bit[64] mask, bit[64] val,
                                int count = 1, int after = -1);

    // After `reads` more reads of R, write `val` under `mask` into T.
    target function int after_reads(addr_handle_t r, int reads,
                                    addr_handle_t t, bit[64] mask, bit[64] val,
                                    int after = -1);

    // When a write to R has (data & wmask) == wmatch, write val under mask
    // into T. `repeat` keeps the rule armed (a standing rule, e.g. W1C).
    target function int on_write(addr_handle_t r, bit[64] wmask, bit[64] wmatch,
                                 addr_handle_t t, bit[64] mask, bit[64] val,
                                 bool repeat = false, int after = -1);

    // After `accesses` more accesses to any register of the device, raise `irq`.
    target function int irq_after(int accesses, int irq, int after = -1);

    // A rule armed with `after = id` is dormant until rule `id` fires: chains.
    // An optional rule does not fail the test if it never fires.
    target function void optional(int id);

    // ---- queries ---------------------------------------------------------
    target function int     fired(int id);               // times rule `id` fired
    target function bool    accessed(addr_handle_t r);
    target function bit[64] last_written(addr_handle_t r, bit[64] mask);
}
```

A mock action reaches it by a dynamic cast of the executor it claimed:

```pss
executor_claim_s<mock_trait_s> mx_claim;
exec body {
    ref mock_executor_c mx = (ref mock_executor_c) executor();
    ...
}
```

The cast is the check that the claim was honoured: on a platform whose
executor for the claim is not a `mock_executor_c`, the cast fails and the
test is SKIP (D10), never a null dereference.

`after` is what removes read counting. "DONE after `busy` polls" is anchored
on the write that starts the operation, so reads before it -- the arming
read-modify-write -- are not counted:

```pss
int go = mx.on_write(csr, CSR_CH_EN, CSR_CH_EN, csr, 0, 0);   // marker: fires on enable
mx.read_as(csr, CSR_DONE, 0, busy, go);                        // busy polls see DONE clear
mx.after_reads(csr, busy, csr, CSR_DONE, CSR_DONE, go);        // then DONE is set
```

Field behaviour (`RC`, `W1C`, `VOLATILE`, the `field_access` annotation)
becomes standing rules armed at setup, so the register model mock and the
test's mock are one mechanism:

```pss
// W1C on ERR (bit 12): a write of 1 clears it.
mx.on_write(csr, CSR_ERR, CSR_ERR, csr, CSR_ERR, 0, true);
```

### 4.2 Masks, and a typed-mask extension

PSS 3.1 has no cast from a struct to an integer, so the portable API takes
masks and values as `bit[64]` and a test spells a field as a constant
(`CSR_DONE`). That repeats the datasheet in the test, which is what a
register model exists to avoid -- but it is the only portable spelling.

The fix belongs in the language, as an opt-in extension that pssc reports
the way it reports PSS120 (a warning naming the extension), and that the
pssunit spec lists as optional:

- **Packed-struct to bits.** A cast between a `packed_s` struct and
  `bit[N]`, N its packed size, in both directions. `packed_s` already defines
  the bit layout (21.13.2) for memory access; the cast only exposes it.
  Register value types are packed, so `R m; m.done = 1; (bit[32]) m` is the
  DONE mask and `(R) mx.peek(h)` reads a register back as its struct.

With it, a test writes masks from the register's own type:

```pss
wb_dma_csr_s m, v;
m.done = 1;  v.done = 1;
mx.after_reads(csr, busy, csr, (bit[64])(bit[32]) m, (bit[64])(bit[32]) v, go);
```

The extension is general-purpose -- nothing in it is about mocking -- and is
worth proposing to the PSS working group with this as its use case. pssunit's
library must not depend on it: everything in §4.1 works without it.

## 5. Methodology, on the WB DMA tests

The mock actions, contributed to the channel. `CSR_*` are the field masks
(CH_EN bit 0, DONE bit 11, ERR bit 12).

```pss
extend component wb_dma_ch_c {

    // The channel completes `busy` polls after it is enabled.
    action done_after_reads_a {
        executor_claim_s<pssunit_pkg::mock_trait_s> mx_claim;
        rand int[0..8] busy;
        exec body {
            ref mock_executor_c mx = (ref mock_executor_c) executor();
            addr_handle_t csr = comp.regs.csr.get_handle();
            int go = mx.on_write(csr, CSR_CH_EN, CSR_CH_EN, csr, 0, 0);
            mx.read_as(csr, CSR_DONE, 0, busy, go);
            mx.after_reads(csr, busy, csr, CSR_DONE, CSR_DONE, go);
        }
    }

    // The channel fails the copy it is next enabled for.
    action copy_fails_a {
        executor_claim_s<pssunit_pkg::mock_trait_s> mx_claim;
        exec body {
            ref mock_executor_c mx = (ref mock_executor_c) executor();
            addr_handle_t csr = comp.regs.csr.get_handle();
            mx.on_write(csr, CSR_CH_EN, CSR_CH_EN, csr, CSR_ERR, CSR_ERR);
        }
    }
}
```

### 5.1 The tests

The tests, as activities (`start_a`, `check_completion_a`, `copy_a` are
thin actions over the driver's functions):

```pss
action t_poll_pending : test_a {
    activity {
        do wb_dma_ch_c::done_after_reads_a with { busy == 1; };
        do wb_dma_ch_c::start_a;
        do wb_dma_ch_c::check_completion_a with { expect == WB_DMA_PENDING; };
        do wb_dma_ch_c::check_completion_a with { expect == WB_DMA_DONE; };
    }
}

action t_copy_error : test_a {
    activity {
        do wb_dma_ch_c::copy_fails_a;
        do wb_dma_ch_c::copy_a with { expect == WB_DMA_ERROR; };
    }
}

@pssunit_pkg::property(runs = 50)
action t_copy_completes : test_a {
    activity {
        do wb_dma_ch_c::done_after_reads_a;     // busy is random: 0..8 polls
        do wb_dma_ch_c::copy_a with { expect == WB_DMA_DONE; };
    }
}
```

What this buys over the import calls:

- **The test states device behaviour, not the driver's read count.** Adding
  a read to the driver does not change any test.
- **Device timing is random and covered.** `busy` is a `rand` attribute, so
  "the driver handles 0..8 busy polls" is a property test over seeds, and
  coverage of `busy` (crossed with the driver's result) measures how much of
  the device's behaviour the driver was exercised against.
- **Device behaviour is a library.** The mock actions live with the
  component, and every test of that component reuses them.
- **The platform requirement is structural.** The executor claim says the
  test needs a mock executor; where there is none (silicon), the test is
  SKIP (D10).

### 5.2 Component binding

Component binding is ordinary PSS: the mock action runs in the instance the
activity's traversal selects, so `comp.regs.csr` is that channel's register.
Pinning a test to `ch[2]` is a `with { comp == ... }` as for any action.

### 5.3 Function tests

A `@test function` has no executor claim and cannot `do` an action, but most
of the existing suite is function tests and that style is worth keeping. A
function test reaches the mock executor through a component reference on the
fixture, bound by the platform when it provides one (D11):

```pss
// pssunit_pkg
component fixture_c {
    ref mock_executor_c mock;     // null where the platform has no mock executor
}
```

```pss
extend component wb_dma_fx_c {
    @pssunit_pkg::test
    function void t_copy_error() {
        addr_handle_t csr = dma.ch[2].regs.csr.get_handle();
        mock.on_write(csr, CSR_CH_EN, CSR_CH_EN, csr, CSR_ERR, CSR_ERR);
        check(dma.ch[2].transfer_single(cfg) == WB_DMA_ERROR, "a failed copy is an error");
    }
}
```

A function test that uses `mock` on a platform that binds none is SKIP, as
for an action (D10); the runner decides this before the test runs, from the
test's references to `mock`, not by dereferencing null. Mock actions remain
the way to make device behaviour reusable and random; `mock` in a function
test is for the one-off case.

Open: how the platform binds a component `ref` in a fixture is not something
PSS specifies (a `ref` field is set in a `solve` context, e.g. `pre_solve` or
an `init` block). The runner sets it before `init_down`; another tool needs
the same convention, so the spec states it.

## 6. The trickbox

A memory-mapped block, placed by the platform at an address the fixture
learns the way it learns any base (`set_handle` on the trickbox's own
register group). The mock executor's methods, implemented in PSS over
`write32`/`read32` to it, are pssunit's portable implementation; a tool
needs nothing beyond executing PSS memory access.

Sketch of the register map (layout to be fixed in the spec):

| Register | Purpose |
|---|---|
| `ID`, `VERSION` | Discovery. Absent or wrong: tests claiming the mock executor are SKIP. |
| `CAPS` | Rule slots, address width, supported effect kinds. |
| `RULE_SEL` | Selects the slot being written. |
| `TRIG_KIND`, `TRIG_ADDR`, `TRIG_MASK`, `TRIG_MATCH`, `TRIG_COUNT` | The trigger: read count, write match, or access count. |
| `EFF_KIND`, `EFF_ADDR`, `EFF_MASK`, `EFF_VAL`, `EFF_COUNT` | The effect: read-as, write, or IRQ. |
| `AFTER`, `FLAGS` | Chain predecessor; repeat, optional. |
| `COMMIT` | Arms the selected slot atomically; returns the rule id (or overflow). |
| `FIRED`, `STATE` | Per-rule fired count and state, for queries and the end-of-test check (D7). |
| `PEEK_ADDR`, `PEEK_DATA`, `POKE_MASK` | The back door (D9). |
| `RESULT`, `END` | Check mailbox and end of test (§7). |

The device's own address range is RAM inside the trickbox (for driver unit
tests the trickbox *is* the device), or, in a simulation with real RTL, a
set of back-door ports into the device's register storage.

Reference implementations, each held to the same conformance tests:

- **Python**, the pyvm register fake (native methods, D8, plus the
  memory-mapped form for testing the PSS implementation).
- **SystemVerilog**, a bus-attached module: driver unit tests on a CPU
  simulation with the device replaced by trickbox RAM.
- **C**, behind a generated model's memory seam (`pssc_r32`/`pssc_w32`), so
  host-compiled generated code runs its unit tests natively.

## 7. Reporting results

A unit-test framework is tool-independent only if reporting is. Checks report
through the trickbox's `RESULT` mailbox as (check id, outcome) pairs, and
`END` ends the test. Check text and operands stay out of the device: the
tool that builds the test emits a table of check sites by id (pssc's
`check_rewrite` already builds one), and the runner joins the mailbox's ids
to it. Strings never cross the bus.

## 8. What happens to the current pieces

- `status_sequence`, `complete_after`, `poke_reg`, `poke_field`,
  `fail_on_access`: replaced by the handle-based primitives. Kept, deprecated,
  until `examples/op_model/tests/` is ported; then removed.
- `check_reg`, `check_field`, `check_written`, `check_not_accessed`: become
  checks over `mock_executor_c::peek`/`last_written`/`accessed` with handles.
- `field_access` annotation: lowered to standing rules at setup.
- `mock_c` hooks: stay, for behaviour that needs code at fire time (D2).
- pssc keeps what is pssc's: the gate, check rewriting, the runner, pyvm's
  native mock executor. pssunit takes `pssunit_pkg`, the mock executor API,
  the trickbox spec, the reference implementations and the conformance tests.

## 9. Open questions

Settled (2026-11-20): an action reaches the mock executor by a dynamic cast
of `executor()` (D5); a function test through the fixture's component
reference (D11); masks are `bit[64]` and typed masks are an extension
(D12, §4.2).

1. **What a failed cast is.** The LRM's behaviour for a `ref` cast that does
   not match (null, or an error) decides whether D10's SKIP is the runner
   reading the claim up front or the action testing the cast. Check 3.1 and
   pssc's support for `ref` casts on `executor()`.
2. **Binding the fixture's `mock` reference** (§5.3): the convention another
   tool must follow, stated in the spec.
3. **The packed-struct cast extension** (§4.2): its exact rules (sizes
   under 64 bits, endianness from `packed_s<E>`, nested packed structs), and
   whether to take it to the PSS working group.
4. **Registers wider than 64 bits** and multi-word registers: out of scope
   for the first spec; the map reserves room.
5. **Interaction with real RTL.** With RTL as the device, read-as rules need
   a back-door into the read path. Whether the SV trickbox supports that, or
   only write effects on RTL, is decided with the SV implementation.

## 10. Steps

1. Spec the API (§4.1) as `pssunit_pkg` declarations (`mock_executor_c`,
   `fixture_c::mock`); settle open questions 1 and 2. Check that pssc
   parses, gates and runs `(ref mock_executor_c) executor()`.
2. Native mock executor in pyvm's register fake; port
   `examples/op_model/tests/` (completion, abort, handshake, regmap) and
   `docs/tutorial.rst`. The old imports become deprecated wrappers.
3. Trickbox register map spec and the PSS implementation of the mock
   executor over it; conformance tests run against the pyvm fake in its
   memory-mapped form.
4. SV and C trickbox implementations against the same conformance tests.
5. Move the tool-independent parts to the pssunit project.
