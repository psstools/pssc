Runtime options (plusargs)
==========================

Everything pssc's simulation side reads from the command line is a plusarg
of one shape::

   +<prefix>.[<scope>.]<key>=<value>

* **The prefix says who reads it.** ``pssvm`` for the PSS VM and the code
  pssc generates, ``pssunit`` for the pssunit test runner, and an
  application bench's own (the WB DMA example's is ``wb_dma``).
* **Every option has a value.** A flag is ``=1`` (``=0``: off), never a bare
  ``+pssvm.dbg_start``. Reads are exact, so one key never matches another
  that starts the same way.
* **A key is one word** (``dbg_on_fail``); dots separate the levels only.

Only the PSS face (``pssvm_pkg``) and generated code read plusargs. The
generic runtime underneath (``zsp_rt_bc_pkg``, either variant) reads none:
its host passes every option to ``zsp_rt_bc::load``.

Engines and their names
-----------------------

Each engine the face loads (``pssvm::load``) has a **name**: the
``name=`` load option, else its root component's type (``wb_dma_c``), or the
name given to ``pssvm::load_as(name)`` -- often an instance path
(``top.env.dma``). The C engine cannot read an image's root before loading
it, so without ``name=`` or ``root=`` it loads unnamed, which works while it
is the only engine. An engine reads its options as

``+pssvm.<name>.<key>=<value>``
   for that engine, always;
``+pssvm.<key>=<value>``
   when it is the only engine loaded.

With two or more engines a global engine option is an error when the
second one loads (``PSSVM-ERROR: pssvm::load ...``), naming the engines:
give it per engine instead. ``+pssvm.tb.*`` is the generic bench's scope,
so ``tb`` cannot name an engine.

A load option given as a plusarg wins over the bench's code
(``pssvm::load(img, "seed=7")`` runs with ``+pssvm.seed=9`` as seed 9), so
a run is re-seeded without a rebuild. The image is the exception: a plusarg
only supplies one the code did not pass.

Engine options
--------------

=================================== =========================================================
``+pssvm[.<name>].img=FILE``        the image to load, when the bench passes none
``+pssvm[.<name>].root=TYPE``       the root candidate to construct (default: the image's)
``+pssvm[.<name>].platform=P``      pyvm's platform (``fake``, the default under SV; empty
                                    for none)
``+pssvm[.<name>].seed=N``          the seed of the tree and the calls (``pssc test --seed``)
``+pssvm[.<name>].seed_mode=M``     how children's seeds fork: ``keyed`` (default) or
                                    ``stream``
``+pssvm[.<name>].traverse_seed=M`` the seed of each ``traverse`` (or typed action call):
                                    ``index`` (default; the first takes ``seed``, each
                                    later one its own, forked from ``seed``) or ``root``
                                    (every one takes ``seed``, as before); pyvm
``+pssvm[.<name>].verbosity=N``     message verbosity
``+pssvm[.<name>].trace=DIR``       write each test's or run's events to ``DIR``:
                                    ``<test>.ndjson``, or ``<action>.<n>.ndjson`` for
                                    the n-th run (``traverse``, a typed action
                                    call); ``pssc trace show``, ``pssc cov
                                    from-trace``
``+pssvm[.<name>].dbg_signal=1``    where the model is, as waveform signals (module
                                    ``pssvm_dbg``)
``+pssvm[.<name>].dbg_start=1``     hold sim time before the first call, for a debugger
``+pssvm[.<name>].dbg_on_fail=1``   hold a failing test for the debugger (``pssc sim
                                    attach``)
``+pssvm[.<name>].serve=NAME``      server mode: register with the workspace daemon
                                    (``=1``: the default name; ``pssc sim``)
``+pssvm[.<name>].run=LIST``        the engine's run list, ``A:f=v,f=v;B:...`` (quote the
                                    ``;`` in a shell): ``pssvm_if::runs`` parses it for a
                                    sequence that traverses actions by name
``+pssvm[.<root>].impl=vm|gen``     ``<root>_root_sel``: the PSS VM, or op-model-sv's
                                    generated model (default ``gen``)
=================================== =========================================================

Generated code (op-model-sv's top, which runs one model) reads the same
``+pssvm.seed=N`` and ``+pssvm.verbosity=N``, so ``+pssvm.impl`` swaps
implementations without changing the seed.

pssunit
-------

``+pssunit.tests=SEL``
   the tests the runner runs: comma-separated globs on ``comp::fn`` or ``fn``
   (default: every test).

The generic bench (``pssvm_tb``)
--------------------------------

``pssvm_tb`` loads one engine through ``pssvm::load`` (so every engine
option above applies) and reads its own under ``+pssvm.tb``:

======================================= ==================================================
``+pssvm.tb.opts=OPTS``                 more load options for the engine (the C engine's
                                        ``trace=FILE``, ``step_limit=N``, ...)
``+pssvm.tb.entry=NAME``                run one entry instead of the image's tests; ``.``
                                        is the image's own entry
``+pssvm.tb.args=V,..``                 its arguments (decimal)
``+pssvm.tb.mem=FILE``                  memory contents (readmemh-style bytes)
``+pssvm.tb.reg=NAME@ADDR[=RESET],..``  registers (hex)
``+pssvm.tb.irq=ID@TIME,..``            interrupts to raise (hex)
``+pssvm.tb.lat=N``                     each access's latency (hex)
``+pssvm.tb.fuzz=SEED:LO:HI``           timing fuzz: delays drawn from ``[LO, HI]``
``+pssvm.tb.str=IMPORT:ARG,..``         string arguments, logged as text
``+pssvm.tb.win=ADDR:SIZE,..``          the image's memory regions; an access outside them
                                        fails the run
``+pssvm.tb.out=FILE``                  the output channel's file
``+pssvm.tb.test=NAME``                 gen-sv harness: the generated test to run
``+pssvm.tb.served=FILE``               gen-sv harness: the served values to replay
======================================= ==================================================

An application bench
--------------------

A bench's own knobs take its own prefix, never ``pssvm``. The WB DMA
example (``examples/fw_wb_dma_uvm``) reads ``+wb_dma.<key>``: ``cmp=0``,
``cmp_by_channel=1``, ``cmp_order=0``, ``par_xfer=claimed|desc|infer``,
``fuzz=SEED:LO:HI``, ``bus_log=1``, ``perf=1`` and so on (``wb_dma_flag``
in its env package). ``+UVM_TESTNAME`` and the simulator library's
``+trace`` keep their own spellings.

Examples
--------

One engine::

   simv +pssvm.img=dma.zbc +pssvm.seed=7 +pssvm.trace=out/

Two engines, named by their root types::

   simv +pssvm.dma_c.img=dma.zbc +pssvm.uart_c.img=uart.zbc \
        +pssvm.dma_c.seed=7 +pssvm.uart_c.seed=9 \
        '+pssvm.dma_c.run=xfer_a:sz=64;par_xfer_a:total=256'
