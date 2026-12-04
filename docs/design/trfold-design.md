# trfold: a regression-scale fold of test intent and observation

Status: design for implementation, 2026-12-01. Author: M. Ballance with Claude.
Home: a new library beside trlog (fvutils). This file lives in pssc until the
trfold repository exists, then moves there as `docs/design.md`.

Background research: `docs/research/reports/PSS debug excitement kit.md` (the
market case) and the design conversation summarized in §1.

## 1. What trfold is

A regression produces thousands of runs. Each run has a record of what the
test *intended* (a tree of spans: scenarios, actions, sequences), what it
*decided* (randomized values at choice points), what it *did* (register
accesses, transactions) and what the *world did meanwhile* (assertions,
coverage, errors, performance counters, power states). trlog holds that
record for one run, organized by time.

trfold folds many runs into one structure organized by **identity**, so these
questions are cheap:

- Has this been done before? How many times? When first?
- What is unique about this run (or this failing run) relative to the rest?
- Which runs exercised this register / this source line / this action?
- In which part of the test does this assertion fire? Does this coverage bin
  only get hit under one scenario shape?
- What do all failing runs share that no passing run has?
- Between two regressions (two commits), what shapes appeared, vanished, or
  changed their behaviour?

"Fold" is meant in the functional sense: many traces reduce to one value, and
identical substructure collapses to one entry.

trfold is **generic**: its vocabulary is span, site, choice, effect,
observation, run. PSS is the first and richest producer and drives every
design decision in v1, but nothing in the schema names a PSS concept. The
second producer (UVM sequences via trlog's SV API) is the proof that the
abstraction is real, and is scheduled right after the first.

### 1.1 Goals, in priority order

1. **Speed.** Ingestion is streaming and single-pass per run; identity
   lookups are O(1); every listed query over 100k runs answers in well under
   a second when an index applies. Targets in §10.
2. **Storage efficiency.** Structure is deduplicated by content hash; values
   are columnar, dictionary- and bit-packed; indexes are compressed
   bitmaps. Target: well under 10 bytes per span amortized across a
   regression, excluding the per-run trlog files, which trfold does not copy.
3. **Generic data model, PSS-first fidelity.** §3, §7.
4. **Agent-first interface.** Same posture as trlog's query CLI: compact,
   self-describing `--json`, every row carries a reference usable by the next
   command.
5. **Incremental and concurrent.** Runs are added as they finish, in
   parallel, by independent workers; late data (coverage, mined waveforms)
   attaches to a run after it closed.

### 1.2 Non-goals

- Replacing trlog. trfold never stores a run's full event stream; it stores
  identities, values, attributions and pointers back to the `.trl`.
- A GUI, a server, or an MCP mode (v1). The CLI and Python API are the
  interface; viewers come through the OTLP projection (§8) or later work.
- Being an OpenTelemetry backend. OTLP is an import/export shape, §8.
- Waveform storage or signal-level analysis.

## 2. Vocabulary

| Term | Meaning |
|---|---|
| **run** | One execution of a test: a seed, an image/model version, a design version, a verdict, and one or more source records (`.trl` files and side files). |
| **span** | A unit of intent with a start and end time and a parent: a PSS action instance, an activity block, a UVM sequence, a function call in a C test. Spans form a tree per run. |
| **site** | The *static* identity of where a span comes from: for PSS an action type plus its traversal site path; for UVM a sequence class plus the start site. Stable across seeds and across unrelated model edits. §4.1. |
| **choice** | A decision made inside a span: a solve of a set of fields at a site. Carries the fields, their values, and each field's **domain** (what was legal). |
| **effect** | Something the test did, attributed to its span: a register or memory access, a transaction, a message, a check. |
| **observation** | Something test-external that happened during the run: an assertion, a coverage bin hit, a scoreboard error, a counter sample, a power event, a signal event. Attributed to spans by time. §6. |
| **shape** | The content hash of a span subtree, at a defined **level** (§4.2). Two spans with the same shape did the same thing at that level. |
| **producer** | Code that writes a run's record (trlog + metadata) in a form trfold understands. PSS (pssc), UVM (trlog SV API), OTLP, coverage, assertions. §7. |
| **fold** | One trfold store: a directory. A regression, a project, a quarter. |

## 3. Logical data model

### 3.1 Per-run record (owned by trlog, read by trfold)

trfold reads a run from one or more trlog files plus a small run manifest.
Per run it needs:

- **Run metadata** (trlog `BLK_META`): `run.id`, `run.seed`, `run.verdict`,
  `run.model.hash` (image or testbench version), `run.design.rev`,
  `run.started` (wall clock), producer name and version, canonicalization
  version (§4.3), and the time base `time.exp` (ticks = 10^exp s).
- **Span stream(s)**: trlog transactions whose schema has the `SPAN` flag;
  the composition kind (sequence, parallel, select, repeat, leaf) is the
  schema's `kind` (trlog 2.2). Fields: `site` (string id); `parent` is the
  trlog parent; start/end time; status from `TR_STATUS`. Attributes in
  `meta`: `trlog.src.file/line`, executor, component path.
- **Choices**: `TR_EVENT` records on the span (event schema flagged
  `EVENT`, e.g. `pss.solve`), one field per decided variable, with a
  `domain` per field (§4.2) as typed metadata or a companion event. Dropped soft constraints, constraints in force and the seed
  are attributes when the producer has them.
- **Effects**: `TR_EVENT` records on the span (accesses, messages, checks)
  or ordinary trlog transactions (bus transactions) parent- or cause-linked
  to a span. For a
  producer that cannot link (a UVM monitor), attribution falls back to the
  time join of §6.
- **Observation streams**: any other transaction or value-change stream in
  the same `.trl`, or in side files (coverage database, assertion log, a
  second `.trl` mined from a waveform) listed in the run manifest with their
  own time base.

The PSS producer's mapping from trace v2 events to these streams is in §7.1.

### 3.2 The fold

```
fold/
  manifest.json          format version, canon version, segment list, stats
  runs/                  run table (columnar)                       §5.2
  shapes/                content-addressed span-node dictionary      §5.1
  sites/                 site dictionary: id -> name, kind, src, producer
  values/<site>/         choice columns per site                     §5.3
  effects/               effect signature dictionary + per-instance   §5.4
  spans/                 per-run span instance table                 §5.5
  obs/                   attributed observations                     §5.6
  idx/                   compressed-bitmap inverted indexes          §5.7
  segments/<n>/          immutable ingestion segments before compaction §5.8
```

Everything but `manifest.json` is append-only; compaction rewrites segments
into merged files and swaps the manifest atomically.

## 4. Identity: canonicalization and shape hashing

This is the part that makes trfold more than a database, and the part most
likely to be wrong. It gets its own test suite (§11).

### 4.1 Site identity

A site is a string the producer builds from **names the model author wrote**,
never from program counters, object ids or line numbers (lines move; they
are recorded as attributes, not identity).

PSS: `<pkg>::<component path type>/<action type>@<traversal path>`, where the
traversal path is the labels and field names from the exported action down
to the traversal (`do_dma.body.par[1].xfer`, array index included, loop
index excluded). Inferred traversals get the site of the inference point
plus `~inferred`. UVM: `<sequence class>@<starting sequence class>.<field or
label>` where available, else `<sequence class>@<sequencer path>`. OTLP:
`<service>/<span name>`.

Sites are interned to 32-bit ids in `sites/`; the string is kept once.

### 4.2 Shape levels and node hash

Each span node gets up to three 128-bit hashes (xxh3-128 or BLAKE3
truncated; fixed in `manifest.json`):

| Level | Name | Hash over |
|---|---|---|
| L0 | structure | `canon_ver, site, kind, children(L0)` |
| L1 | shape | `canon_ver, site, kind, bucketed choice tuple, children(L1)` |
| L2 | effect | `L1, effect signature of this span (§5.4), children(L2)` |

Exact values are not hashed into any level; they live in columns (§5.3) and
"same exact values" is a column query. L1 is **the** shape used by default
in every query; L0 and L2 are available by `--level`.

Children ordering rule, by `kind`:

- `sequence`, `repeat`, leaf-with-ordered-children: children hashed in
  order.
- `parallel`, `schedule` (any unordered composition): children hashes
  **sorted** before hashing, so two runs that interleaved differently fold
  together. Interleaving order is still recoverable from the span table.
- `select`: hash the one chosen child; the alternatives are a site property,
  not a run property.
- `repeat` with a variable count: the count is a choice (bucketed); the
  children are hashed as a sequence.

Bucketing a choice value is a pure function of `(value, domain)`:

- Domain is an enumeration or a set of 32 or fewer values: exact value.
- Domain is a range: boundary buckets. Bucket edges are `min`, `max`,
  every literal that appears in a constraint over the field (the producer
  supplies them), and powers of two in between. The bucket index is hashed.
- No domain known (a producer that cannot supply one): log2 bucket of the
  value, flagged `domain=unknown` so queries can report reduced fidelity.
- Strings: exact when the field's observed cardinality in the site is 32 or
  fewer, else hash-bucketed into 64.

Bucketing is a producer plugin interface (§7); the above is the default.

### 4.3 Canonicalization version

`canon_ver` is a small integer hashed into every node. Changing a site rule
or a bucket rule bumps it, and a fold refuses to mix versions unless
re-ingested. Shapes are therefore comparable across time **within** a
version, which is the property the "what changed since last week" queries
rely on. Model edits that rename a label or add a constraint literal change
affected shapes; that is intended and is reported as "sites changed" in
`trfold compare`.

### 4.4 Required invariants (tested)

- **Determinism**: ingesting the same `.trl` twice yields identical hashes
  and an unchanged fold.
- **Seed independence**: two seeds of the same test that take the same
  branches and fall in the same buckets have the same L1 root.
- **Interleaving independence**: a `parallel` whose branches complete in a
  different order has the same L0/L1/L2.
- **Edit locality**: renaming an unrelated action type changes no shape in
  the exported action under test; renaming a traversal label changes
  exactly the subtree shapes that include it.
- **Sensitivity (calibration)**: changing a constraint so a bucket boundary
  moves, or a branch arm changes, changes the L1 root. A fold in which
  novelty cannot be made to fire is not testing novelty.

## 5. Physical layout

Principles: memory-mapped, append-only, fixed-width where the record is
fixed, varint plus zstd where it is not, 128-bit hashes as keys, 32-bit
dense ids everywhere else, no per-record allocation on the ingest hot path.
Columnar analytics use Apache Parquet so that DuckDB/Arrow answer the
aggregate queries without trfold owning a SQL engine. Identity and index
structures are purpose-built because no off-the-shelf store gives O(1)
content addressing with append-only semantics and sub-microsecond lookups.

### 5.1 Shape dictionary `shapes/`

Content-addressed, append-only.

```
shapes/nodes.bin     node records, appended; offset = node id (u32 dense)
shapes/l1.idx        open-addressing hash table: L1 hash -> node id (mmap)
shapes/l0.idx        same for L0
shapes/l2.idx        same for L2
```

Node record (varint fields): `site_id, kind, nchildren, child node ids…,
bucket_tuple_id, first_run_id, count` where `count` is updated in place
(u32 at a fixed offset in the record) and `bucket_tuple_id` points into a
per-site bucket-tuple dictionary (so repeated tuples cost 4 bytes). A node
is stored once per distinct L1; L0 and L2 indexes map to the same node ids
with the extra hashes in side arrays.

Lookup: hash → index probe → node id. Insert: append record, write index.
Index files are rebuilt from `nodes.bin` if missing or corrupt, so a crash
mid-write loses at most the index, never the dictionary. Tables grow by
doubling and remapping; load factor 0.7.

Expected effect: a regression of 10k seeds over one exported action with a
few hundred distinct L1 shapes stores a few hundred records, a few KB.

### 5.2 Run table `runs/`

Parquet, one row per run, appended per segment. Columns: `run_id (u32)`,
`run.id (string, producer's)`, `seed (u64)`, `verdict (dict)`, `model_hash`,
`design_rev`, `started (ts)`, `root_l0, root_l1, root_l2 (fixed 16 bytes)`,
`n_spans`, `n_choices`, `n_effects`, `n_obs`, `trl_paths (list<string>)`,
`producer`, `producer_ver`, `time_exp (i8)`, plus **run-level scalar
observations** as a map column (final coverage %, wall time, RSS, custom
counters). Scalars-without-time attach here (§6).

### 5.3 Choice columns `values/<site_id>/`

One Parquet dataset per site that has choices. Columns: `run_id`,
`span_idx (u32, pre-order index of the span in its run)`, `choice_idx`, one
typed column per field (`u8/u16/u32/u64`, `i*`, `bool`, `dict<string>`,
`binary` for wider than 64 bits), one `bucket_<field> (u8/u16)` column, plus
`dropped_softs (list<u32 src_ref>)` and `seed` when supplied. Dictionary and
bit-pack encodings, zstd, row groups of one ingestion segment. Field schema
is per site and may widen when a new producer version adds a field (nulls
for old rows).

"Distribution of `len` at site S across the regression", "runs where
`burst==16 && eol`" and failing-vs-passing feature comparison are column
scans over one directory. This is pssc's `--variety` histogram made
persistent and queryable.

### 5.4 Effect signatures `effects/`

Per leaf span, the producer's effect stream (accesses with register path,
direction, bucketed data) is reduced to a sequence of `(effect_kind,
target_id, dir, bucket)` 4-tuples, hashed to a 128-bit **effect signature**.
`effects/sigs.*` is a dictionary like §5.1 (signature → id, sequence stored
once, count). The L2 hash uses the signature id. Per-instance effect lists
are **not** stored; they remain in the `.trl` (pointer: run + span_idx →
trlog transaction ref range, kept in §5.5).

### 5.5 Span instance table `spans/`

Parquet, one row per span instance, the largest table and the one that sets
the storage budget. Columns: `run_id (u32)`, `span_idx (u32)`,
`parent_idx (u32)`, `node_id (u32, L1 dictionary)`, `site_id (u32)`,
`t_start, t_end (u64, fs)`, `executor (u16)`, `trl_ref (u64)`, `sig_id
(u32)`. ~40 bytes raw; with delta and dictionary encoding typically 6-10
bytes. Sorted by `(run_id, t_start)` so the attribution sweep of §6 reads it
sequentially.

A fold may be configured `spans=summary` to omit this table and keep only
per-run root hashes plus per-site counts; novelty and shape queries still
work, "when did X happen in run R" falls back to the `.trl`.

### 5.6 Observations `obs/`

Observation sources are interned (`source_id`: producer, kind, key such as
assertion name or coverage bin path). Storage is two-tier:

- **Aggregate** (always): `obs/agg.parquet` with `source_id, site_id,
  node_id, n_runs, n_hits` — how often each observation occurred under each
  site and each shape. This answers "where does assertion X fire" and "is
  bin B only hit under shape H" without touching instances.
- **Instances** (default on, can be `obs=aggregate`): `obs/inst.parquet`
  with `run_id, source_id, t, span_idx (the most specific active span),
  value`. Many-to-many attribution is reconstructed by walking `parent_idx`
  upward; only the deepest active span per tree is stored. Under
  `parallel`, several deepest spans are active: one row per active branch.

### 5.7 Inverted indexes `idx/`

Roaring bitmaps (CRoaring, 32-bit run ids), one per key, stored in an
append-friendly key→bitmap file per dimension with an in-memory hash
directory:

| Dimension | Key | Answers |
|---|---|---|
| site | site_id | runs that traversed this site |
| shape | node_id (L1) | runs containing this subtree |
| target | register/memory/transaction target id | runs that touched it |
| src | interned `file:line` | runs that executed a statement there (producer-supplied) |
| obs | source_id | runs in which the observation occurred |
| verdict | verdict | pass/fail/… |
| model, design | hash | runs on this image/design |

Set algebra over bitmaps gives "failing runs that touched register R under
site S but never hit bin B" in microseconds for 100k runs. Bitmaps are
unioned on segment merge; no per-record write on ingest beyond an OR into a
per-segment bitmap.

### 5.8 Segments and concurrency

Each ingesting worker writes its own `segments/<uuid>/` containing a private
shape dictionary delta, Parquet row groups, bitmaps and a segment manifest,
then publishes it by appending to `manifest.json` (write-temp, fsync,
rename). Readers see a consistent set of segments. Shape dictionary deltas
are merged into `shapes/` by `trfold compact` (or opportunistically when a
reader opens the fold and finds more than N segments): union by hash is
trivial, node ids are remapped once, bitmaps are ORed, Parquet files are
concatenated into larger row groups. Workers never block one another and
never lock the main dictionary; the cost is that a brand-new shape seen by
two workers in the same window is deduplicated at compaction rather than at
ingest, which is fine.

Late data (§6) is a segment too: it carries attributed observations for
runs that already exist, referencing them by `run.id`.

## 6. Attribution of external observations

An observation is `(source, key, t, value?)` or `(source, key, value)`
without time.

- **Time base.** Every source declares `time.exp`. trfold converts all times
  to femtoseconds (`u64`; 9.2e18 fs = 9223 s of simulated time, with a
  per-run overflow error rather than wraparound). A source whose clock is
  not the simulator's (firmware log timestamps) must provide an offset and
  scale in the run manifest or be attached as run-level scalars.
- **Join.** Spans sorted by start; observations sorted by t; one sweep with
  an active-interval set yields, for each observation, the set of active
  spans; the deepest per tree branch is stored (§5.6). Complexity
  O(spans + obs) per run.
- **Many-to-many is preserved**, not resolved: queries pick the most
  specific span, filter by executor or component, or aggregate at a chosen
  depth. trfold never guesses a single owner.
- **Late arrival.** A source added after the run's segment is published is
  ingested as a new segment against the existing span table of that run;
  `obs/agg` is additive, so no rewrite of earlier data is needed.
- **No time.** Attaches to the run row (§5.2).
- **Provenance.** `source_id` carries producer name and version, so queries
  can restrict to trusted sources and a re-mined waveform does not
  double-count the first mining (same `source`, same run: replace, not add).

## 7. Producers

A producer writes the run record (§3.1) and supplies a **canonicalization
plugin**: `site_of(span) -> str`, `kind_of(span) -> Kind`,
`bucket(field, value, domain) -> int` (may defer to the default),
`effect_tuple(effect) -> (kind, target, dir, bucket)`. Plugins are Python
entry points in group `trfold.producers`; the fold records which plugin and
version produced each run.

### 7.1 PSS via pssc (first; drives v1)

Prerequisites: (a) trlog format 2.2 span records (`trlog/span_records_design.md`:
`TR_EVENT`, schema `kind`, `TR_STATUS`, `TR_TMETA`); (b) in pssc, a trlog
writer for trace v2 events (today the trace is NDJSON; trlog's typed,
time-indexed, parent/cause-linked record is the right primary form and is
what gives UVM/PSS a single time base). Mapping:

| trace v2 event | trlog record | trfold role |
|---|---|---|
| `action` start/end (with `inferred_for`) | transaction, schema `pss.action` (`kind=span.leaf`), parent = invoking span; `TR_STATUS` on end | span |
| orchestration `SPAWN INVOKE PAR JOIN SELECT` | transactions with schemas `pss.seq`/`pss.par`/`pss.select`/`pss.repeat` (`kind=span.*`) | span tree structure and kind |
| `solve` (site, type, seed, values, softs in force, dropped softs) | `TR_EVENT` type `pss.solve` on the action span; one `pss.soft_dropped` event per dropped soft; domains as `TR_TMETA` on the span (or a `pss.domain` event per field) | choice; domains from constraint ranges and literals (pssc supplies them from `cuts`/cone data) |
| `access` (rw, width, addr, data, reg path, fields) | `TR_EVENT` type `pss.access` on the span | effect |
| `import`, `call`, `message`, `check`, `chan`, `notify` | `TR_EVENT` types `pss.*` on the span | effect |
| `bench` (UVM error attributed to action in flight) | `TR_EVENT` type `pss.bench` on the span plus `TR_STATUS error`; cause link when the UVM error is itself a recorded transaction | observation with producer-supplied attribution |
| `stmt`, `branch` | `TR_EVENT` types `pss.stmt`/`pss.branch`; off at regression scale | `src` index when present |
| `cov` | `TR_EVENT` type `pss.cov` | observation |

Site strings come from the static action tree (type and traversal path),
which pssc already has (`ScActionTree`); `pssc test` writes `run.*`
metadata including image hash and seed. Events keep accesses out of the
transaction id space and halve the trace size relative to child
transactions (trlog note §5 measures it).

### 7.2 UVM sequences via trlog SV API (second; the generality proof)

Spans: `uvm_sequence_base` start/finish recorded through trlog's
begin/end recording layer with the parent sequence as parent; `site` from
the sequence class name and the starting sequence's class plus handle/label
when the recorder can see it. Choices: `post_randomize` hooks recording
decided fields; domains from declared ranges and constraint literals where
the recorder can extract them, else `domain=unknown`. Effects: monitor
transactions linked by time (no cause link from a monitor). Observations:
`uvm_error` with time, assertions via the simulator's assertion log,
coverage via UCIS import. Expected fidelity: full L0, partial L1 (unknown
domains reduce bucket quality), full attribution of observations.

### 7.3 OTLP import and export

§8. Any producer that already emits OpenTelemetry spans with the `dv.*`
conventions is ingestible with no adapter.

### 7.4 Coverage, assertions, waveform-mined events

Side files declared in the run manifest: UCIS or covsight database (bins
with hit times when available, else run-level scalars), assertion logs
(`name, t, pass/fail`), and `.trl` files produced by mining a waveform
(signal events as transactions). These are observation-only producers.

## 8. OTLP projection and `dv.*` conventions

trfold and trlog own their schema; OTLP (OpenTelemetry Protocol) is a
lossless projection and an accepted input, never the storage layout and
never the schema definition. Mapping:

| trfold | OTLP |
|---|---|
| run | Resource (`dv.run.id`, `dv.run.seed`, `dv.run.verdict`, `dv.model.hash`, `dv.design.rev`, `dv.time.exp`) |
| span | Span: `name`=site name, `parent_span_id`, start/end = ticks exported as ns from epoch 0 (documented hack; `dv.time.exp` says the truth) |
| site, kind, shapes | span attributes `dv.site`, `dv.kind`, `dv.shape.l0/l1/l2` |
| choice | span event `dv.choice` with `dv.choice.<field>`, `dv.choice.<field>.domain`, `dv.choice.<field>.bucket`, `dv.choice.dropped_softs` |
| effect | span event `dv.effect.<kind>` with target, dir, data |
| flow object / resource edge | span Link with `dv.link.kind` |
| observation | Log record with `trace_id`, `span_id` (deepest active), `dv.obs.source`, `dv.obs.key`; one record per active branch under `parallel` |
| run-level scalars | Resource attributes or Metrics data points |

`trfold export otlp --run R` writes OTLP/JSON for one run, so Jaeger,
Grafana Tempo or Honeycomb show the span tree with no trfold viewer.
`trfold export otlp --shape H --sample N` exports representative runs of a
shape. The conventions are published as `docs/dv-semantic-conventions.md`.

## 9. Interface

### 9.1 CLI (agent-first, `--json` on every verb)

| Verb | Question |
|---|---|
| `trfold init DIR [--spans=full\|summary] [--obs=instances\|aggregate]` | create a fold |
| `trfold add DIR RUN.trl [SIDE…] [--manifest run.json]` | ingest one run (worker-safe) |
| `trfold add DIR --from LIST` | ingest many in parallel (`-j`) |
| `trfold attach DIR --run ID SIDE…` | late observation sources |
| `trfold compact DIR` | merge segments |
| `trfold info DIR` | runs, shapes per level, sites, sources, storage, segments |
| `trfold runs DIR [FILTER] [--sort] [--limit]` | run table queries; FILTER is the trlog expression language over run columns and index dimensions (`verdict==fail && site:"dma/xfer" && !obs:"cov.b12"`) |
| `trfold shapes DIR [--level L1] [--site S] [--sort count\|first]` | distinct shapes with counts, first run, example run |
| `trfold novel DIR RUN.trl [--level] [--depth]` | before or after ingest: subtrees of this run never seen; or, with `--since`, new relative to a date or model hash |
| `trfold unique DIR --run R [--vs FILTER]` | features (sites, shapes, buckets, dropped softs, observations) present in R and rare in the comparison set, ranked by lift |
| `trfold explain DIR --fail FILTER [--pass FILTER]` | features over-represented in failing vs passing runs, with support and confidence (Hypothesis-style "always on failing, never on passing" listed first) |
| `trfold where DIR --obs KEY` | sites and shapes under which an observation occurs, with counts; `--only` lists observations that occur under exactly one site |
| `trfold when DIR --run R --obs KEY` | the spans active at each occurrence in one run, with `.trl` refs |
| `trfold covers DIR --target REG\|--src FILE:LINE\|--site S` | runs (and shapes) that touched it |
| `trfold compare DIR --a FILTER --b FILTER` | shapes gained, lost, count shifts, sites whose L2 changed while L1 did not (same intent, different behaviour) |
| `trfold corr DIR --site S --field F --obs KEY` | association of a choice bucket with an observation |
| `trfold values DIR --site S [--field F] [--hist]` | distributions over the regression |
| `trfold export DIR {parquet\|sqlite\|otlp} …` | hand off to DuckDB, scripts, viewers |
| `trfold check DIR` | verify indexes against dictionaries; rebuild indexes |

Output rules follow trlog's query CLI: every listing gives a summary of the
whole matched set, every row carries a reference (`run:123`, `shape:…`,
`site:…`, `obs:…`) accepted by every other verb, JSON is sorted-key and
byte-stable for a given fold.

### 9.2 Python API

`trfold.Fold(path)` with `add(run)`, `runs(filter)`, `shapes(level, site)`,
`novel(run)`, `unique(run, vs)`, `explain(fail, pass_)`, `where(obs)`,
`compare(a, b)`, `arrow()` views of each table for pandas/DuckDB, and the
producer plugin ABC. The CLI is a thin layer over it; tests drive the API.

## 10. Performance targets and budget

Measured in CI on a fixed synthetic corpus (`tests/corpus/gen.py`:
configurable runs × spans × choices × observations, deterministic) and
reported with each release.

| Metric | Target |
|---|---|
| Ingest throughput | ≥ 2 M span+choice+effect rows / s / core from `.trl` (trlog C reader, no Python per record) |
| Shape lookup/insert | < 1 µs amortized per node |
| 100k runs × 10k spans (1e9 spans) | indexed in < 15 min on 8 cores, `spans=full` |
| Storage, `spans=full` | ≤ 10 B/span amortized; `spans=summary` ≤ 0.5 B/span |
| Shape dictionary | ≤ 64 B per distinct node |
| `runs`, `covers`, `where` (indexed) on 100k runs | < 100 ms |
| `explain`, `unique` on 100k runs | < 2 s |
| `values --hist` over 1e8 choice rows | < 5 s (DuckDB/Arrow scan) |
| Compaction | ≥ ingest throughput |

Implementation note: hashing, canonical child ordering, the sweep join and
bitmap ops are the hot paths and go in a C extension (shared build
machinery with trlog's C library, which already reads `.trl`); Parquet via
pyarrow; roaring via `pyroaring` or CRoaring directly in the extension.
Python orchestrates. If the Python layer appears in any profile of ingest,
the design has been violated.

## 11. Testing

- **Canonicalization property tests** (§4.4): generated span trees with
  renames, re-orderings, bucket-boundary moves; each invariant is a test,
  and the sensitivity test is a *calibration*: it must fail if hashing
  ignores values or branches.
- **Determinism**: ingest twice, compare fold bytes (segments excluded,
  compacted form compared).
- **Concurrency**: N workers ingest disjoint runs in parallel; compacted
  result equals serial ingest.
- **Crash safety**: kill during ingest; `check` rebuilds; no committed run
  lost, no partial run visible.
- **Attribution**: hand-built runs with `parallel`, late sources, mixed
  time bases, nanosecond vs femtosecond, overflow.
- **Producer conformance**: a PSS run from `pssc test` on the wb_dma example
  and a UVM run from trlog's SV recorder on the same bench produce folds
  whose `where`/`covers` answers agree on the shared effects, and whose
  fidelity flags differ as §7.2 predicts.
- **Performance**: the §10 corpus, run in CI at reduced size with thresholds,
  at full size nightly.
- **Golden JSON** for every CLI verb on a fixed small fold.

## 12. Implementation phases

Each phase ends green, documented and benchmarked; later phases do not
reopen earlier formats without a `manifest.json` version bump and a
migration.

1. **Core and PSS.** Fold layout, shape dictionary, run table, span table,
   canonicalization plugin ABC, PSS producer reading pssc's trlog output
   (pssc side: trace-v2-to-trlog writer, site strings from the action tree,
   domains from constraint ranges and literals). Verbs: `init add info runs
   shapes novel`. Property tests of §4.4. This phase alone delivers "your
   500 seeds did 23 distinct things, 3 never seen before".
2. **Values and indexes.** Choice columns, effect signatures and L2,
   bitmaps. Verbs: `unique explain covers values compare`.
3. **Observations.** Attribution sweep, `obs/` tiers, late `attach`,
   coverage and assertion side-file readers. Verbs: `where when corr`.
4. **Second producer and OTLP.** UVM via trlog SV API; OTLP import and
   export; `dv.*` conventions document; the §11 producer conformance test.
5. **Scale.** Segments and parallel ingest, compaction, `spans=summary`,
   crash safety, the §10 corpus in CI, C extension for all hot paths.

## 13. Open questions (decide during phase 1 unless noted)

- Hash function: xxh3-128 (speed) vs BLAKE3 (collision story). Default
  xxh3-128; 128 bits make accidental collision irrelevant at this scale and
  adversarial inputs are not a threat model.
- Whether `select` should hash the chosen child only (proposed) or also the
  set of alternatives' sites, so a model edit that adds an alternative is
  visible as a shape change. Proposed: no, it is visible as a site change
  in `compare`.
- Bucket edges from constraint literals: pssc can supply them; should the
  fold also learn edges from observed value clusters? Not in v1.
- Whether the span table stores `t_end` or a delta; and whether `trl_ref`
  is worth 8 bytes per span or should be a per-run offset table. Decide
  from the §10 measurements.
- Phase 3: do run-level coverage scalars need per-bin columns (wide) or a
  map column (sparse)? Likely map, with the aggregate table for bins that
  have hit times.
- Whether trfold should own a minimal "fold of folds" (merging a nightly
  fold into a quarterly one) in v1, or whether `compact` across directories
  is enough. Proposed: `trfold merge A B -o C` as a thin wrapper over
  compaction, phase 5.
- Governance of the `dv.*` conventions: project-owned for speed now, with
  a path to Accellera alongside the trace schema later.
