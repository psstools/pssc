Code coverage
=============

``pssc test --cov PATH`` measures which of the model's statements, branch
arms and registers the tests reached, and writes the counts to ``PATH`` as
JSON. It needs the debug image (the default; ``--cov`` with ``--no-debug``
is refused), and counts the same with ``-j N`` as without: each test is
counted apart and the counts are summed.

.. code-block:: console

   $ pssc test tests/ --cov cov.json
   $ pssc test tests/ --cov cov.json --cov-scope dut_c

The options are in :doc:`test-command`; how to write the tests, in
:doc:`writing-tests`.

A ``PATH`` ending ``.cdb`` is written as a UCIS coverage database for
covsight instead (`Coverage databases`_).

What is measured
----------------

Statements
   Each statement of a function, of an action's ``exec`` block and of a
   component's ``exec init_*`` block, with the number of times it ran.

Branch arms
   Each arm of an ``if`` (``then``, ``else``) and of a ``match``, with the
   number of times it was taken. An ``if`` with no ``else`` still has an
   ``else`` arm (``"implicit": true``): a test suite that never skips the
   ``if`` leaves it unreached.

Registers and fields
   With the register fake (``--platform fake``, :doc:`platform-doubles`),
   each register instance: reads, writes and, per field, value bins --
   each bit seen 0 and 1 (``bit<i>=0``, ``bit<i>=1``), then each enum item
   or ``zero`` and ``max``, and ``cleared`` for an RC or W1C field whose
   side effect was seen. Every register of the model is reported, accessed
   or not.

A point the run never reached is reported with 0 hits: the points are read
from the model, not from the run.

Stable IDs
----------

Each statement and arm has an ID, ``<scope>/<path>``. The scope is the
function (``<component type>::<function>``), the action (its exec blocks:
``a_t/body/0``) or the component type (its init blocks:
``pss_top/init_down/0``). The path is the statement's place in its block
structure: statement ``2`` of the body, its first nested statement ``2/0``,
the ``then`` arm of that ``2/0/then``. Moving code to other lines keeps
every ID; the line is reported for information only.

For this component:

.. code-block:: pss

   component cov_c {
       function int sum(int n) {
           int acc;
           acc = 0;
           repeat (i : n) {
               if (i % 2 == 0) {
                   acc += i;
               }
           }
           return acc;
       }
       function int never(int n) {
           return n;
       }
   }

a call ``sum(5)`` counts, by ID:

.. code-block:: python

   assert {k: v for k, v in st.items() if k.startswith("cov_c::sum/")} == {
       "cov_c::sum/0": 1, "cov_c::sum/1": 1, "cov_c::sum/2": 1,
       "cov_c::sum/2/0": 5, "cov_c::sum/2/0/then/0": 3, "cov_c::sum/3": 1}
   assert _hits(cov.arms) == {"cov_c::sum/2/0/then": 3, "cov_c::sum/2/0/else": 2}

and ``cov_c::never/0`` is reported with 0 hits.

The boundary
------------

Only the code under test counts. By default that is everything but the
standard libraries, ``pssunit_pkg``, the tests' root components (fixtures)
and their bases, ``mock_c`` components, test actions, and what is marked
``@pssunit_pkg::nocover`` (a component, an action or a function):

.. code-block:: pss

   @pssunit_pkg::nocover
   function int debug_dump(int n) { return n; }

To narrow it to one component, name its type with ``--cov-scope`` (it may
be given more than once), or annotate the fixture with
``@pssunit_pkg::under_test {.comp = "other_c"}``. The component counts with
its bases, its derived types, its sub-components (recursively) and their
actions:

.. code-block:: python

   assert main(["test", ".", "--no-ctrf", "--cov", "b.json",
                "--cov-scope", "other_c"]) == 0
   assert _scopes(json.loads((tmp_path / "b.json").read_text())) == {"other_c::dec"}

``--cov-scope`` needs ``--cov``. The boundary does not apply to registers:
they are the device's.

The report
----------

The file is one JSON object, ``pssunit.coverage/1`` in ``pssc help
--json``:

``version``
   ``1``.
``statements``, ``arms``
   ID -> ``scope``, ``path``, ``hits``, ``file``, ``line``; an arm also has
   ``branch`` (its branch's ID), ``arm`` (``then``, ``else``, ...) and
   ``implicit``.
``registers``
   register instance path (``dma.ch[0].regs.adr0``) -> ``comp`` (the
   instance path of the component that holds it), ``type`` (the register
   type), ``comp_type`` (that component's type), ``reads``, ``writes``,
   ``fields``: name -> ``kind``, ``width``, ``bins`` (bin ->
   count).
``envelope``
   operation (``dut_c::f``) -> ``calls``, ``params``: name -> ``type``,
   ``bins`` (bin -> count), ``result`` (the same, or ``null`` for a
   ``void`` operation) and ``crosses`` (see `Operation envelope`_).
``summary``
   ``statements``, ``arms``, ``registers``, ``bins`` and ``envelope``, each
   ``{"total": N, "hit": M}``.

A register's counts, after a write and two reads of its status register:

.. code-block:: python

   st = regs["regs.st"]
   assert (st["reads"], st["writes"]) == (2, 1)
   done, err, irq = (st["fields"][n]["bins"] for n in ("done", "err", "irq"))
   assert done == {"bit0=0": 1, "bit0=1": 2, "zero": 1, "max": 2, "cleared": 1}

Operation envelope
------------------

Each operation under test (a function inside the boundary) gets an
envelope: how often the tests called it, and which values its arguments
and its result took. The bins come from each parameter's type:

* an enum: one bin per item;
* ``bool``: ``false``, ``true``;
* an integer of up to 3 bits: one bin per value;
* a wider integer: ``zero``, ``other``, ``max``, and, if signed, ``min``
  and ``neg``.

A string, a struct or an array parameter has no bins. For

.. code-block:: pss

   component dut_c {
       function bit[8] f(mode_e m, bit[8] v, bool b, int s) {
           return g(v);
       }
       function bit[8] g(bit[8] v) { return v; }

a test's ``dut.f(mode_e::B, 255, true, -3)`` hits ``m=B``, ``v=max``,
``b=true``, ``s=neg`` and ``result=max``. Only the outermost call of an
operation counts: ``f``'s own call of ``g`` is not a call of ``g`` by the
test:

.. code-block:: python

   assert f["calls"] == 1
   assert {p: _bins(v) for p, v in f["params"].items()} == {
       "m": {"B"}, "v": {"max"}, "b": {"true"}, "s": {"neg"}}
   assert _bins(f["result"]) == {"max"}
   # f's own call of g is not counted: only the test's two
   assert g["calls"] == 2

To cross parameters (or a parameter and ``result``), annotate the
operation with ``@pssunit_pkg::cover_cross {.params = "m,result"}``, once
per cross. A cross has a bin per combination of its points' bins
(``"B,max"``) and is reported under ``crosses`` by its names (``"m,result"``);
a name the operation does not have drops the cross.

The envelope is the same on the Python and the C engine. In a ``.cdb``,
each operation is a covergroup named after it under its component's type,
with attributes ``pssunit.kind`` (``envelope``), ``pssunit.op`` and
``pssunit.calls``, a coverpoint per parameter and ``result`` (attribute
``pssunit.type``) and a cross per ``cover_cross``.

Functional coverage
-------------------

A covergroup written inline in an action is sampled once per traversal of
the action, when the action completes, after its body and activity (LRM
15.6): after ``exec body`` for an atomic action, after the activity for a
compound one. A field that ``post_solve`` or ``exec body`` sets is sampled
with its new value, and so is a child's field read through its handle. A
``return`` in ``exec body`` samples before it leaves; an action that ends in
an error is not sampled:

.. code-block:: none

   action transfer_single_a {
       rand wb_dma_ch_cfg_s cfg;
       covergroup {
           cp_mode   : coverpoint cfg.mode;          // enum: a bin per value
           cp_tot_sz : coverpoint cfg.tot_sz {
               bins one   = [1];
               bins small = [2..15];
               bins mid   = [16..255];
               bins large = [256..4095];
           }
           cp_src : coverpoint cfg.src_if;
           cp_dst : coverpoint cfg.dst_if;
           x_if   : cross cp_src, cp_dst;
       } cfg_cg;
   }

Supported on bc: value, range and open-range bins (``[12..]`` runs to
the top of the coverpoint's type, ``[..2]`` from its bottom), ``b[]`` and ``b[N]``
array bins, ``with`` filters, ``default``, ``ignore_bins`` and
``illegal_bins``, coverpoint and cross ``iff``, crosses with their
automatic bins and select bins, and a cross naming a variable rather than a
coverpoint (``aXb : cross a, b;``), which crosses an implicit coverpoint of
that name with automatic bins. A coverpoint without ``bins`` gets
automatic bins: one per enumerator for an enum, else one per value up to 64
values, else 64 equal ranges. An illegal bin's hits are counted, and a run
that hits one, a coverpoint's or a cross's, fails at the bin's declaration
(LRM 19.3.4), in ``pssc test`` with or without ``--cov``, and in simulation.

A bin value the coverpoint's type cannot hold gives a warning, one per
value or range (LRM 18.3.7): a single value is left out, and a range is cut
to the values the type holds (``bins b = [1, 2..5, 6..10]`` on a
``bit[3]`` is ``[1, 2..5, 6..7]``, with ``t.pss:7: coverpoint 'p1': bins
'b' value 6..10 is outside the coverpoint's type (bit[3], 0..7); cut to
6..7``). A bin left with no values, because its values are outside the
type or are all ``ignore_bins`` or ``illegal_bins`` values, is empty and is
left out of coverage (LRM 18.3.5, 18.3.6): it is not in the report, does
not count in the score, and makes no cross bins. A coverpoint whose
declared bins are all empty gets no automatic bins.

``pssc test`` and ``pssc run`` print these warnings, and those of
``detect_overlap`` (below), on stderr as ``file:line: warning: ...``, on
every run, also when the daemon reuses an image it lowered before.

A covergroup type, declared in a package or a component, is sampled the
same way at each of its instances in an action; an argument binds a
parameter to one of the action's fields, by position or by name:

.. code-block:: none

   covergroup cg_t(bit[4] v, bit f) {
       cp_v : coverpoint v { bins lo = [0..7]; bins hi = [8..15]; }
       cp_f : coverpoint f;
   }
   action A {
       rand bit[4] x;  rand bit[4] y;  rand bit f;
       cg_t cx(x, f);
       cg_t cy(.v(y), .f(f));
   }

Each instance has its own counts (``pss_top::A::cx``, ``pss_top::A::cy``)
and names its type (``"type": "cg_t"`` in the report).

A covergroup in a struct (inline, or an instance of a type) is sampled with
the context that holds the struct (LRM 18.6 Table 23): at the sample point of
each action with a field of that struct type, ``rand`` or not, nested structs
included, so a value set in ``exec body`` is seen. A struct inside a flow
object is sampled with the object (by its producer), one inside a resource
object by each action that claims it. Each field is its own instance, named
by its path (``pss_top::A::s.cg``, ``pss_top::W::o.s.cg``); an inline struct
covergroup reports the type ``S::cg``. PSS has no explicit ``sample()``: a call such
as ``cg.sample()`` is an "unknown identifier" error at its line.

A covergroup in a buffer, stream or state object is sampled by the action
that outputs the object (an inferred producer too), at that action's sample
point, and is named by the output (``pss_top::W::o.cs``, ``o[1].cs`` for an
element of an output array). One in a resource object is sampled when each
action that locks or shares the resource starts, after the solve that picks
the instance and before ``exec body`` (``pss_top::A::r.cs``). The LRM samples
a resource once, before the first action that claims it; pssc samples it at
every claim, so an instance claimed twice counts its hits twice (the bins
covered are the same).

A coverpoint on a variable may be left unlabeled and takes its name
(``coverpoint y;`` is ``y``); a coverpoint on any other expression must be
labeled, else it is an error at the expression (``t.pss:6:24: error:
coverpoint on expression 'a+1' requires a label``).

Options (LRM 19.6) change how coverage is graded, never what is counted.
They may be set in a covergroup or covergroup type, in an instance's
``with { ... }``, in a coverpoint and in a cross:

.. code-block:: none

   covergroup cg_t(bit[2] v) {
       option.at_least = 2;                  // every bin needs 2 hits
       cp_v : coverpoint v { option.weight = 2; bins lo = [0..1]; bins hi = [2..3]; }
   }
   cg_t ct(a) with { option.goal = 50; };    // ct passes at 50%

- ``at_least``: hits a bin needs to count as covered (a coverpoint or
  cross takes the covergroup's unless it sets its own);
- ``weight``: a coverpoint's or cross's share of its covergroup's score;
- ``goal``: the score a covergroup should reach; ``pssc cov report`` lists
  each covergroup's score and goal and marks one ``below goal``;
- ``auto_bin_max``: how many automatic bins a coverpoint gets (64);
- ``name``: names the instance in the report; ``pssc cov report`` prints
  it before the instance's path (``a_values (pss_top::A::ct)``), and the
  JSON report gives it as ``label``;
- ``comment``: kept in the JSON report's ``options``;
- ``detect_overlap``: on a coverpoint, or on its covergroup for all its
  coverpoints; two ``bins`` whose values overlap give a warning at the
  later one, naming both (``t.pss:7: coverpoint 'cp_a': bins 'mid' overlaps
  bins 'lo' (value 3..5)``). ``ignore_bins`` and ``illegal_bins`` are not
  compared, and a bin's ``with`` filter is not applied first.
- ``per_instance = true``: a covergroup reached from the root action through
  named handles only is collected per instance, named by its path
  (``entry.a1.cg``, its ``type`` the per-type collection); one reached
  through a ``do`` traversal is collected per type (LRM 18.7.2). In a
  ``.cdb`` an instance is a covergroup of its type's component. Only the
  Python VM separates instances. A buffer, stream, state or resource
  object's covergroup is collected per pool, named
  ``<pool path>.<covergroup>`` (``pss_top.b1_p.cs``), and rolled up under
  its type in ``types``.

Any other name, a value that is not a constant, or an option set twice in
one place, is an error at its line (an instance's ``with`` may still set
an option its type sets: the instance's wins).

``pssc test --cov`` counts the bins; the JSON report has them under
``covergroups`` (per covergroup: ``samples``, ``coverpoints`` and
``crosses``, every bin listed with its hits, and ``options`` where set)
and a total under ``summary.covergroups`` (bins covered, at ``at_least``).
``pssc cov report --json`` adds ``covergroups``: each one's score
(``pct``), ``goal``, ``met`` and per-coverpoint scores, and ``types``:
each covergroup type that has instances (a per-instance path
``entry.a1.cg``, or ``A::cx`` of a covergroup type ``cg_t``), graded over
its own collection's samples and all of its instances' (``samples``,
``instances``, then the same fields); the instances keep their own
collections, and ``summary`` does not count the type twice. In a ``.cdb``, each covergroup sits under its
component's type, named ``<action>::<instance>``, with the code and register
coverage of the same run.

The engine writes each sample to the run's trace as a ``cov`` record, so a
simulation's coverage is the same as a standalone run's with the same
seed. To get it, record the traces in the simulator (``+pssvm.trace=DIR``
on the Python engine, a trace per test and per action run by ``traverse``
or a typed action call; ``+pssvm.tb.opts=trace=<file>`` on the C engine), bin
them with ``pssc cov from-trace --image``, and merge with the standalone
runs:

.. code-block:: console

   $ pssc test tests/ --platform fake --seeds 3 --cov fake.cdb
   $ pssc cov from-trace sim_traces/ --image dma.zbc -o sim.cdb
   $ pssc cov merge fake.cdb sim.cdb -o all.cdb

``examples/fw_wb_dma_uvm/cov_merge.py`` does this for the WB DMA channel
configuration across the fake platform, the PSS mock, the Python model and
the UVM bench.

The SystemVerilog target (``pssc compile -t sv``) emits the same
covergroups as SystemVerilog covergroups, one per instance, embedded in the
action or struct class: bins, ``ignore_bins``, ``illegal_bins``, ``iff``,
crosses and options carry over, and a covergroup type is expanded at each
instance. An action samples its covergroups at the end of ``post_solve``, a
struct in ``post_randomize``. These are counted by the simulator's own
coverage, not by ``pssc cov``; Verilator ignores covergroups.

Coverage databases
------------------

``--cov x.cdb`` writes the same counts as a UCIS database (covsight's NCDB
format), which ``covsight`` reads, merges and reports on:

.. code-block:: console

   $ pssc test tests/ --cov all.cdb
   $ pssc test tests/ -k prio --cov prio.cdb
   $ covsight merge all.cdb prio.cdb -o merged.cdb
   $ covsight show summary merged.cdb
   $ covsight show tests merged.cdb

The database holds:

* a design unit and an instance per component type (``language=PSS``);
  the counts are per type, as in the JSON report;
* under it, a block per scope (function, action, init) with a statement bin
  per statement, named by its path (``2/then/0``), and a branch per branch
  statement with a bin per arm; an arm the source does not write is
  flagged as an implicit ``else``;
* a covergroup per register type, under the type of the component that
  holds it, with a cover instance per register; coverpoints ``access``
  (``read``, ``write``) and one per field, with the field's bins;
* a test history node per test: its ID, status (``pass``, ``skip`` and ``xfail``
  are UCIS ``OK``; ``fail`` and ``xpass`` ``ERROR``; ``error``
  ``FATAL``), seed, and attributes ``pssunit.status``,
  ``pssunit.engine``, ``pssunit.platform``; and which bins each test hit,
  and how often, so ``covsight`` can say which tests reached a point.

With ``--cov``, every test function of a component is built into its image
whether it was selected or not, so a ``-k`` run has the same points as the
whole suite, and ``covsight merge`` sums their counts and keeps both runs'
tests (and adds a merge history node). Databases from different models
still merge, but more slowly.
``pssc cov merge`` does the same (`Reading a report`_).

Reading one from Python:

.. code-block:: python

   db = NcdbReader().read(str(project / "cov.cdb"))
   hs = list(db.historyNodes(HistoryNodeKind.TEST))

Reading a report
----------------

``pssc cov`` reads either report, the JSON or the ``.cdb``; the full
options are in :doc:`cli-reference`. Source paths in a report are as the
filelist spelled them, so they resolve relative to ``--source-root``, then
the current directory, then the report's directory.

``pssc cov gaps``
   Every statement, branch arm, register and field bin no test reached,
   and every covergroup bin with fewer hits than its ``at_least``
   (``--kind cgbin``; ID ``<covergroup>.<coverpoint>.<bin>``), with
   ``--context N`` source lines around it (``--kind`` selects):

   .. code-block:: console

      $ pssc cov gaps cov.json --kind arm --source-root tests
      ../pss/wb_dma_ch_c/functions/configure_channel.pss:51: implicit else arm never run (wb_dma_ch_c::configure_channel/17/else)
            49 |         // Capability-gated. Hardware silently ignores these on a channel built
            50 |         // without the capability, so decline rather than pretend they took.
        >   51 |         if (caps.ars) {

   .. code-block:: console

      $ pssc cov gaps all.cdb --kind cgbin
      covergroup pss_top::A::ct.cp_v: bins not covered: hi(1/2)
      covergroup pss_top::A::cs.cp_a: bins not covered: hi(1/2)
      0 statements, 0 arms, 0 registers, 0 bins, 2 cgbins not covered

   A bin never hit is listed by name alone; one hit too few times shows
   its hits and ``at_least``. On a merged ``.cdb`` this is what no seed
   and no platform covered.

   To make one test require a bin, call ``check_covered`` with the same ID
   (or its unique suffix after a ``::``) after the actions that sample it;
   the check fails with the hits so far (:doc:`writing-tests`)::

      action t_hi : test_a {
          activity { do A with { a == 3; }; do check_hi; }   // check_hi: check_covered("cs.cp_a.hi")
      }

``pssc cov report``
   Hit and total statements, arms, registers and bins, overall and per
   scope:

   .. code-block:: console

      $ pssc cov report cov.cdb
      scope                                     statements             arms
      wb_dma_ch_c::check_completion             7/9     77%      3/4     75%

``pssc cov lcov`` and ``pssc cov cobertura``
   Statement and branch counts as an LCOV tracefile or a Cobertura XML
   file, for an editor's gutter or a CI coverage page:

   .. code-block:: console

      $ pssc cov lcov cov.json -o cov.info --source-root tests
      $ pssc cov cobertura cov.json -o coverage.xml --source-root tests

``pssc cov merge``
   Sums the counts of several reports. When every input and the output
   are ``.cdb``, the merge is covsight's and keeps each run's tests;
   otherwise the output is a JSON report, or a ``.cdb`` without tests:

   .. code-block:: console

      $ pssc cov merge all.cdb prio.cdb -o merged.cdb
      $ pssc cov merge a.json b.cdb -o merged.json

``pssc cov from-trace``
   The statement, branch-arm and register coverage of recorded runs: the
   traces a simulation writes (``+pssvm.trace=DIR`` on the Python engine,
   ``+pssvm.tb.opts=trace=<file>`` on the C engine), or ``pssc test --trace``
   files. A directory stands for every file in it. ``--image`` adds the
   points the runs never reached, with their source lines. A ``.cdb`` output
   has a test per trace, and merges with a standalone run's. With
   ``--image``, each traced access to one of its registers (a debug image)
   counts as that register's read or write, with its field bins; the
   ``cleared`` bin of an RC or W1C field stays 0, as a trace does not record
   the device's side effects. The traces' ``cov`` records are binned into
   the image's covergroups (`Functional coverage`_):

   .. code-block:: console

      $ pssc cov from-trace tr --image dma.zbc -o sim.cdb
      $ pssc cov merge sim.cdb cov.cdb -o merged.cdb

``pssc cov diff``
   The gaps on lines changed since a git revision, to check that new code
   is tested:

   .. code-block:: console

      $ pssc cov diff --base main cov.json --source-root tests

Each takes ``--json`` where it prints (``gaps``, ``report``, ``diff``); the
schemas are ``pssc.cov-gaps/1``, ``pssc.cov-report/1`` and
``pssc.cov-diff/1``, listed by ``pssc help --json``.

From Python
-----------

:class:`pssc.testing.coverage.Coverage` is the collector ``pssc test``
uses. Give it to a session as its events sink:

.. code-block:: python

   def _call(model, fn, *args):
       cov = Coverage(model)
       s = bc_session.Session(model, events=cov, watch=Coverage.WATCH)
       ret = s.call(s.construct(), fn, *args)
       return ret, cov

``cov.report()`` is the report above; ``Coverage.merge(report)`` adds
another's counts. With a ``RegisterFake`` platform the session hands the
fake the collector, and register accesses are counted too.
