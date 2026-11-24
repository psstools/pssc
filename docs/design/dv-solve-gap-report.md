# dv-solve gap report (full-PSS plan F0.2)

What dv-solve (`packages/dv-solve`) offers today against the needs listed in
`full-pss-on-bc-roadmap.md` §4.10, and what has to be added before each pssc
phase can use it. Evidence is from dv-solve's sources and tests; paths are in
the dv-solve repo (`src/c/` for headers). Items marked *measured* were run
through the `dv_solve` Python package (a probe script: two conflicting softs, dist
histograms over 20 000 solves, randc cycles, staged order, `all_different`,
`solve_n`); the rest are read from source and tests.

## Summary

dv-solve covers most of the list at the C level. The gaps that block pssc
phases are:

1. **Model enumeration and counting** do not exist (needed for the
   exhaustive oracle and distribution tests, R4).
2. **Unsat cores** exist but are compiled out of the default library
   (`DVS_CONTRADICTION_ANALYSIS` is OFF), and are not reachable from `SolveCtx`.
3. **Constraint groups and nogoods** for the planner (R4/R5): no public
   assumption-based solve, no group enable/disable, nogood learning is a stub.
4. **Collections**: no set or map types; `x in array` needs a hand-built reduce.
5. **Python bindings lag the C API**: arrays, `foreach`, `add_dist_ex`,
   canonical mode and the contradiction API are C-only.
6. **`randc` cycles are the caller's job**: a `VAR_RANDC` variable does not
   cycle by itself; each drawn value must be excluded with `exclude_value`,
   which has no `SolveCtx` method.

pssc itself uses little of dv-solve today: `src/pssc/targets/sw_solve.py`
`build_problem` adds variables, hard constraints and `all_different` only (no
soft, dist, order or randc), and `solve_action` builds a fresh `SolveCtx` per
solve. The bc interpreter caches solves host-side
(`zuspec-be-bc/.../interp/solve_cache.py` `SolveCache`).

## Per need

| Need (roadmap §4.10 / plan F0.2) | Today | Evidence | To add | Owner | pssc phase |
|---|---|---|---|---|---|
| Soft constraints with PSS priority | exists (*measured*) | `dvs_builder_add_soft_constraint(b, root, priority)`; `builder.py:add_soft_constraint`. `x==3` vs `x==7`: priority 0 holds over 1 in either order; on a tie the *later* declared one holds (as PSS asks); `test_soft.py::test_soft_priority_ordering` | nothing in dv-solve; pssc maps PSS precedence (extension, `with`, activity) to smaller numbers, and can lean on declaration order for ties | pssc | F3 |
| `dist`, constant weights and ranges | exists (*measured*) | `dvs_builder_add_dist`; `0:=10, [1..3]:=1` gives 0 in 77.3% / 76.7% of 20 000 solves (expect 76.9%); `0:=1, [1..3]:/3` is uniform within 2%; `test_dist.py`, `test_dist_quality.py` | Python wrapper for `add_dist_ex` (guarded, expression weights) | dv-solve | F3 |
| `dist` reading a rand variable | refused | `dvs_problem_check_dists` → `DVS_COMPILE_DIST_RAND` | settle the LRM reading; then pssc refuses with a location, or pre-solves the inputs as state | pssc | F3 **Ruled 2026-11-20: not top priority; deferred (dv-solve's refusal stands; a located pssc refusal when the feature is reached).** |
| `randc` | partial (*measured*) | `VAR_RANDC` alone does not cycle: 8 solves on one ctx over 0..7 gave 4 distinct values. The caller keeps the cycle with `dvs_solver_exclude_value` after each solve (then 8 solves give a full permutation), and `exclude_value` has no `SolveCtx` method (only `lib.py` binds it); `test_randc.py::test_full_cycle` | pssc (or a `SolveCtx.randc_next`) holds the cycle state per randc variable and restarts it when exhausted; Python method for `exclude_value` | pssc, dv-solve | F3 **Ruled 2026-11-20: PSS has no `randc` in its stimulus language; deferred.** |
| Solve order (`seq_pick`) | exists (*measured*) | `set_var_order` (stages 0–255); `a in 0..1, a==1 -> b==0, b in 0..7`: P(a==1) 0.095 unordered (expect 1/9), 0.492 with `a` staged first (expect 1/2); `test_solve_order.py` | nothing | — | F3 |
| Random-size arrays, `foreach`, `unique` over arrays | C only | `set_array_size_random`, `foreach_begin/_end`, `expr_reduce`, `add_all_different(DVS_ARRAY_MEMBER)`; `tests/c/test_arrays.c`; `dvs_solver_compile` returns `DVS_COMPILE_ARRAYS` (handle/image path only) | Python bindings, or pssc emits the image | dv-solve | F6 |
| Unsat reported by source | partial | `dvs_contradiction.h` `contra_analyze_unsat`, `contra_quick_core`; `ContraOpts.constraint_info[]` carries name/file/line; OFF by default (`CMakeLists.txt`), only in `dv_solve_debug`; `test_contra_core.py` | on in the default library; reachable from `SolveCtx`; an opaque `uint64` source id per constraint | dv-solve | F3 |
| Structural variables for the planner | partial | `pin`, `checkpoint`/`restore`, `add_constraint(aux)` work (`test_incremental.py`, `test_checkpoint.py`); assumptions internal (`dvs_sat_assume`); `modes` reserved; `dvs_nogood.c` no-op | constraint groups (enable/disable or assumptions) in the public API; return nogoods / blocking clauses | dv-solve | F8, F9 |
| `unique` over scalars | exists (*measured*) | `add_all_different`; 4 vars in 0..3: 200 of 200 solves are permutations, all 24 seen | nothing | — | F3 |
| Model enumeration and counting | missing (*measured*) | `solve_n` draws independent samples (8 draws over 4 values repeat values); `exclude_value` blocks one value of one variable | `enumerate(vars, cap)` and `count(cap)` by blocking clauses on projected variables | dv-solve | F3 (CF-dist), F9 |
| Collections in constraints | partial | `expr_in_set`, `expr_in_range(s)`, `expr_array_size`; no set or map types | `inside` over an array; sets/maps, or pssc lowers them to arrays | dv-solve or pssc | F6 |
| Coverage-directed bias | partial | per-variable `dist`; `dvs_solver_set_phase_hints` internal; `ctx.optimize(obj)` | a public per-variable value bias held for one solve | dv-solve | after F4 |
| Solve-call cost on small cones | adequate (*measured*) | 4 vars, 1 hard, 1 soft, 1 dist: build+compile+solve ≈ 30–33 µs; reused ctx with checkpoint/solve/restore ≈ 2.3–2.4 µs. No shape-keyed compile cache in dv-solve; `tests/perf/latency_*.py`, `bench/simbench` | nothing now; re-measure on WB DMA cones in F0.3 | — | F1 |
| Canonical mode | C only | `dvs_solve_opts_t.canonical` / `DVS_CANONICAL=1`; `tests/c/test_canonical.c` | `canonical=` keyword on `SolveCtx.solve` | dv-solve | F3 |

## Order of dv-solve work

Scheduled one phase ahead of the pssc phase that needs it:

1. Before F3: unsat core on by default with source ids; `add_dist_ex` and
   `canonical` and `exclude_value` in Python; enumeration/counting (also
   feeds CF-dist).
2. Before F6: array and `foreach` bindings; `inside` over arrays.
3. Before F8: constraint groups and assumption solves; nogood return.
4. After F4: per-variable bias.

## Not checked

- C-only items (arrays and `foreach`, unsat cores, canonical mode, nogoods,
  phase hints) are read from headers, sources and dv-solve's own tests, not run.
- How a randc cycle restarts once every value is excluded (a 9th solve still
  returned OK) was not looked into.
- dv-solve's own Python test suite was not run.
