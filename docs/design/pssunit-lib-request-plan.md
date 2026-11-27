# Running the pssunit library from the pssunit repo: plan and status

Request: `/packets/psstools/pssunit-setup/requests/pssc-pssunit-lib-request.md`
(L1-L6), 2026-11-26. Earlier requests: `pssunit-fix-requests-plan.md`.

## Status

| # | Item | Status |
|---|---|---|
| L1 | Library selection: `--pssunit-lib`, `[tool.pssunit] library`, or `pssunit_pkg` **recognized among the sources** (owner, 2026-11-27); exempt from gate and coverage; one copy only | done |
| L2 | An unbound library import is an error before the test runs (`imports.check_bound`) | done |
| L3 | Host checks `_s`/`_u`, ranges, bits, any/none set | done |
| L4 | Generic capture (`check*` ending `string what`), 4 operands via `pssc_capture_pkg` | done |
| L5 | `skip(reason)` -> SKIP (a failure before it still FAILs) | done |
| L6 | Fake: `back_peek`/`back_poke` (be-bc `RegisterFake`), handle-keyed log checks | done |
| T | `tests/unit/integration/test_pssunit_library.py` | done (10 pass) |
| A | Smoke suite both modes; bundled 21 passed; `t.pss` eq_a/eq_f FAIL | run; see Findings |
| B | Bundled `pssunit_pkg` taken from the pssunit library at build time | open: needs the old names retired or ported first |
| S | Suites: be-bc 645 passed; pssc unit 5064 passed, 2 failed (pre-existing `test_doc_references`, `test_release_zbc`) after fixing `test_pssunit_imports` (`imports.NEUTRAL`); progseq not rerun | done |
| R | Report back | todo (reply to pssunit-setup not written) |

## Decisions

- **Which library loads** (`sources.all_sources`): the `--pssunit-lib` /
  `[tool.pssunit] library` list; else the sources that declare the
  library's packages, when one declares `pssunit_pkg` (moved first: cfg,
  `pssunit_pkg`, `pssunit_mock_pkg`); else the bundled file. A second
  `pssunit_pkg` beside an explicit list is refused, naming both.
  `sources.is_library_file` (declares a library package, or ships in
  `std_libs/`) is what the gate and coverage exempt.
- **Capture plumbing is pssc's.** A non-bundled library is followed by
  `std_libs/pssc_capture_pkg.pss` (`check_capture` with 4 operands). The
  bundled library keeps its own 2-operand form and its fixed tables.
- **Which calls are checks (L4):** with the bundled library, the old fixed
  tables; otherwise `check`/`require`/`fail` as before, and any library
  import named `check*` whose last parameter is `string what`, with leading
  literal strings and then scalar integer operands (the request's preferred
  rule; no annotation needed). Each temporary takes its parameter's type;
  the HOST decides the check by calling its implementation
  (`CheckSite.qname`), so signedness is the host's.
- **Imports are keyed by package** (`imports.IMPORTS`,
  `pssunit_mock_pkg::check_written` beside the bundled
  `pssunit_pkg::check_written`); the VM looks them up by the qualified name
  the lowered signature keeps.
- **A reference that can refer to no instance** (`ref reg_sized_c<8>` in a
  fixture with no 8-bit register) is null: its use is a run-time error,
  typed through an instance of its type of any width. It used to refuse
  the whole fixture (be-bc `_null_proxy`).
- **A back-door poke before the register's group is placed** is kept at its
  address and becomes the register's value when the fake places it.

## Findings for pssunit (their side)

1. `rt_c.record`/`record_skip`: `message(LOW, "FAIL: ", test, ": ", what)`
   is refused ("format has 0 specifier(s) but 3 argument(s)"): `message`
   takes a format string (LRM). It refuses every fixture that declares
   `rt_c`. Tested on a scratch copy using `"FAIL: %s: %s"`.
2. `verbs_a` cannot pass on a plain fake: `go_a` writes `csr` with
   `done = 0`, clearing the stimulated `done`, then polls it
   (poll-budget). Also no `set_handle` binds `dma.regs` (`unbound`
   sanitizer).
3. `checks_a`: `check_covered("bin")` fails, as it should: there is no
   covergroup bin `bin`. The other 19 checks pass.
4. `fails_a`: `@expect_error` passes only on an ERROR (`error()`/`fatal()`),
   never on a failed check, and `fail` records a failure. The library's own
   doc says ERROR differs from FAIL, and that `fail` "goes on"; pssc's
   `fail` ends the test, as the bundled one did. One of the two needs a ruling.
5. `check_written`: the request says "some logged write", the library's
   doc says "the last". Implemented as "some".
6. `in_situ{.run = false}` is not read by pssc; `inject_a` skips in situ
   through `skip()` in `inject32`.

## Log

- 2026-11-27: plan written. L1-L6 and tests done; library recognized when
  given as source (owner's direction mid-task).
