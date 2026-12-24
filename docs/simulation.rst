Simulation integration
======================

A testbench written against op-model-sv's API (``<root>_exp_if``,
``<root>_imp_if``, ``<root>_root #(Timp)::create``) can run the model two
ways:

- **gen**: op-model-sv's generated SystemVerilog classes;
- **vm**: the compiled image (``pssc build -o``) run by an engine in the
  simulation, over ``pssvm_pkg``. The image can be rebuilt without
  recompiling the testbench.

Both make the same bus accesses through the same ``<root>_imp_if``.
Verilator is the simulator checked so far. The model runs on the Python engine,
which needs `pyhdl-if <https://pypi.org/project/pyhdl-if/>`_ (``pip install
pyhdl-if``), or on the `C engine <Running on the C engine_>`_, which needs no
Python in the simulator.

The image
---------

Build an image that holds every function of the root component, so that each
API call has an entry. The commands on this page use the WB DMA model; this
one runs in ``examples/op_model/tests``:

.. code-block:: text

   $ pssc build @model.f . --root wb_dma_c --api -o wb_api.zbc

The ``op-model-sv-vm`` target
-----------------------------

``-t op-model-sv-vm`` writes a package with op-model-sv's API files, text
for text, and a facade in place of the generated classes:

- ``<type>_exp_vm``: a sub-component's API, each method a call into the
  engine by its ``comp::fn`` name on the instance it stands for;
- ``<root>_vm_plat``: the platform that sends the engine's bus accesses to
  your ``<root>_imp_if``;
- ``<root>_root_vm #(Timp)::create(eng, imp, <ctor args>)``: as
  ``<root>_root``'s ``create(imp, <ctor args>)``, over engine ``eng``
  (``zsp_rt_bc::load(img)``; the runtime's package variant you compiled
  decides whether that is pyvm or the C engine).

.. code-block:: text

   $ pssc compile <model .pss files> -t op-model-sv-vm --root wb_dma_c -o gen/

Compile the package with the settings the image was built with. ``pssc build``
takes them from the sources (``target_cfg.pss`` in the WB DMA example), ``pssc
compile`` from ``--target-cfg``, so leave ``target_cfg.pss`` out of the files
you give it. ``create``
compares the functions the facade calls, with their parameters, against the
image and refuses an image that differs, naming each change:

.. code-block:: text

   PSSVM-ERROR: wb_dma_c_root_vm::create: image API differs: wb_dma_c::notify_irq: not in the image

Choosing the implementation at run time: ``+pssvm.impl``
--------------------------------------------------------

``--with-gen`` puts op-model-sv's whole package and the facade in one
package, and adds ``<root>_root_sel #(Timp)::create(eng, imp, <ctor args>)``.
It builds the model the ``+pssvm.impl`` plusarg names:

=====================  ================================================
``+pssvm.impl=gen``      ``<root>_root::create`` (also with no plusarg)
``+pssvm.impl=vm``       ``<root>_root_vm::create``, over ``eng``
anything else          an error message; ``create`` returns null
=====================  ================================================

.. code-block:: text

   $ pssc compile <model .pss files> -t op-model-sv-vm --with-gen --root wb_dma_c \
       --target-cfg HAVE_EVENT_WAIT=false --target-cfg HAVE_RUNTIME_SOLVER=false -o gen/

The testbench loads the engine (for ``vm``; ``gen`` ignores it, and it may
be null) and calls ``_root_sel``:

.. code-block:: systemverilog

   import zsp_rt_bc_pkg::*;
   import pssvm_pkg::*;
   import wb_dma_c_pkg::*;
   ...
   zsp_rt_bc eng;
   if (wb_dma_c_root_sel #(my_imp)::impl() == "vm")
     eng = pssvm::load().runtime();     // the image: +pssvm.img
   m = wb_dma_c_root_sel #(my_imp)::create(eng, imp, 'h1000);

Every runtime option, and how a bench with more than one engine scopes
them, is in :doc:`runtime-options`.

``+pssvm.impl`` chooses between the engine and the generated code only: which
engine runs under ``vm`` is the ``zsp_rt_bc_pkg`` variant the build compiled
(below).

One binary then runs ``+pssvm.impl=gen`` and ``+pssvm.impl=vm +pssvm.img=wb_api.zbc``,
and the two make the same bus accesses at the same times.

Building with Verilator
-----------------------

``pssc sv-pssvm-path`` prints the directory of ``pssvm_pkg.sv``, and
``--rt-bc-incdir`` that of the ``.svh`` files ``zsp_rt_bc_pkg`` includes
(put it on ``+incdir``);
``--rt-bc py`` prints pyvm's ``zsp_rt_bc_pkg.sv``, and ``--py`` the
``PYTHONPATH`` the engine's Python side needs. Compile them before the
generated package, with pyhdl-if's ``pyhdl_if.sv`` and its library:

.. code-block:: text

   $ D=$(pssc sv-pssvm-path); I=$(pssc sv-pssvm-path --rt-bc-incdir)
   $ P=$(pssc sv-pssvm-path --rt-bc py)
   $ verilator --binary --timing -Wno-fatal --top-module tb \
       +incdir+<pyhdl-if share>/dpi +incdir+$I -Igen \
       -LDFLAGS -L<pyhdl-if lib dir> -LDFLAGS -lpyhdl_if \
       -LDFLAGS -Wl,-rpath,<pyhdl-if lib dir> -LDFLAGS -Wl,--export-dynamic \
       -MAKEFLAGS LDFLAGS=-Wl,--no-as-needed,-L<pyhdl-if lib dir>,-lpyhdl_if \
       <pyhdl-if share>/dpi/pyhdl_if.sv $P $D/pssvm_pkg.sv \
       gen/pssc_reg_pkg.sv gen/wb_dma_c_pkg.sv tb.sv
   $ PYTHONPATH=$(pssc sv-pssvm-path --py) obj_dir/Vtb +pssvm.impl=vm +pssvm.img=wb_api.zbc

(``python -c "import hdl_if; print(hdl_if.share(), hdl_if.libs())"`` prints
the pyhdl-if share directory and its library, whose directory is ``<pyhdl-if
lib dir>``.)
``-Wno-fatal`` is needed because Verilator gives warnings for the library
sources, and by default stops on them.
The ``-MAKEFLAGS`` line puts the pyhdl-if library ahead of the model's
archive on the link line; without it, a link can fail with ``undefined
reference to `pyhdl_call_if_invoke_hdl_t'`` (pyhdl-if's DPI exports are in
the archive and nothing else pulls them in).

Running on the C engine
-----------------------

The same package also runs the image on pssc's C engine, with no Python
in the simulator. Build the image with ``--native``, which refuses up
front, with its location, a test that needs a Python double (a mock or a
spy), since nothing could run it in the simulator:

.. code-block:: text

   $ pssc build <model .pss files> --root wb_dma_c --api -o wb_api.zbc --native

``pssc sv-pssvm-path --lib`` prints the C engine's DPI library (built and
cached on first use, with dv-solve linked when it is installed). Compile the
C engine's variant of ``zsp_rt_bc_pkg`` (``--rt-bc c``; it ships with
zuspec-rt-eng) in place of pyvm's and link the library; pyhdl-if is not
needed, and the testbench does not change:

.. code-block:: text

   $ D=$(pssc sv-pssvm-path); I=$(pssc sv-pssvm-path --rt-bc-incdir)
   $ C=$(pssc sv-pssvm-path --rt-bc c); L=$(pssc sv-pssvm-path --lib)
   $ verilator --binary --timing -Wno-fatal --top-module tb \
       +incdir+$I -Igen $C $D/pssvm_pkg.sv \
       gen/pssc_reg_pkg.sv gen/wb_dma_c_pkg.sv tb.sv \
       -LDFLAGS $L -LDFLAGS -Wl,-rpath,$(dirname $L)
   $ obj_dir/Vtb +pssvm.img=wb_api.zbc        # PYTHONPATH not needed

``zsp_rt_bc::load(img)`` loads the image and constructs the root. Imports reach a subclass's ``call_import``
task by name (``req.name``), as on the default engine; an import that
returns a struct has ``req.nret`` fields, which ``call_import`` pushes on
``req.rets`` in declaration order. A string argument arrives as an index into
the image's string table; ``engine.string_at(int'(req.args[i]))`` gives its
text (on both engines). An import that returns a ``string`` (or a struct
with a string field) is answered by setting ``req.ret_s[leaf]`` (0 for a
plain string result), on both engines. The C engine keeps each different text
it is given until the engine is freed, and refuses, when it loads, an image
that calls a string method such as ``size()`` or ``upper()`` on a run-time
string. The generic bench logs the arguments named by
``+pssvm.tb.str=<import>:<arg>,...`` that way. Server mode, the
debugger (``+pssvm.dbg_on_fail=1``, ``+pssvm.dbg_start=1``, ``pssc sim
attach``) and ``pssc sim reload`` work on it as described below; start the
workspace daemon first (``pssc daemon start``), since the C engine cannot.
The library changes when pssc's C engine does: rebuild the simulator after
an upgrade.

The C engine stops a call frame that runs more than 10 million bytecode
steps (about 20 ms) with ``step limit exhausted``, so that a broken loop
ends instead of hanging the simulation. The Python engine has no such limit,
and ``pssc test --engine c`` runs without it. ``load``'s ``opts`` sets it:
``zsp_rt_bc::load(img, "step_limit=0")`` turns it off, and
``step_limit=N`` sets it to ``N`` (pyvm ignores the option and says so).

In a dv-flow flow: ``pssc.Image`` and ``pssc.Test``
---------------------------------------------------

The ``pssc`` dv-flow package has a task for the image and one that runs it:

.. code-block:: yaml

   tasks:
     - { name: pss, uses: std.FileSet, with: { type: pssSource, include: "*.pss" } }
     - { name: img, uses: pssc.Image, needs: [pss], with: { root: wb_dma_c, api: true } }
     - { name: test, uses: pssc.Test, needs: [img], with: { k: "smoke*" } }

``pssc.Image`` runs ``pssc build -o`` and emits ``<package>.img.zbc`` (the
task's full name, or its ``image:`` parameter) as a ``pssVmImage`` fileset. Its other
parameters are ``pssc build``'s: ``root``, ``api``, ``sources_in_image``
(``false`` is ``--no-sources``) and ``args``. ``pssc.Test`` runs
``pssc test --image`` on it in pyvm (``k``, ``platform``, ``seed``, ``args``),
writes ``pssc_test.log`` and ``pssunit-ctrf.json`` to its run directory, and
fails when a test fails.

A simulation flow builds the simulator from SystemVerilog only (the
``op-model-sv-vm`` facade and the testbench) and gives the run step the image
(``+pssvm.img=<path to the image>``). The image is never an input of the build, so a
PSS edit rebuilds the image and reruns the simulation without recompiling it.
``pssc.Image`` reports its output unchanged when the new image has the same
bytes as the last one (generation 0, the default, makes a build
reproducible), so an edit that changes nothing in the image reruns nothing.
With the sources kept in the image (the default), any edit to them changes
it.

Several tests in one simulation
-------------------------------

``pssvm_runner`` runs the image's tests (those ``+pssunit.tests=GLOBS`` selects)
one after the other in one simulation, and each starts as it would under
``pssc test``: before every test but the first, the runner builds the
component tree again (``zsp_rt_bc::fresh``) and calls the platform's
``reset()`` task, which should put the design back in its reset state. The
default ``reset()`` does nothing.

A platform whose design cannot be reset says so:

.. code-block:: systemverilog

   class my_plat extends zsp_rt_bc_platform_if;
     virtual function bit can_reset();
       return 0;
     endfunction
   endclass

The runner then runs only the first selected test; each other prints a
line and counts as neither passed nor failed:

.. code-block:: text

   PSSVM-TEST: PASS c_f::t_b @0..40
   PSSVM-TEST: SKIP c_f::t_c (platform cannot reset: one test per sim)
   PSSVM-SUMMARY: 1 passed, 0 failed, 1 skipped

Run one simulation per test (``+pssunit.tests=NAME``) to run them all.

A model with executors (``set_executor``, executor groups and claims)
tags each memory access with the executor it runs on. A platform with one
agent per core overrides ``access`` and routes on the executor's instance
path; accesses of one executor arrive one at a time, in issue order, while
those of different executors overlap:

.. code-block:: systemverilog

   class my_plat extends zsp_rt_bc_platform_if;
     zsp_rt_bc eng;
     my_agent     agents[string];   // keyed by executor path, e.g. "d0.core"
     virtual task access(zsp_rt_bc_req req, output longint unsigned rdata);
       agents[eng.exec_path(req.executor)].access(req, rdata);
     endtask
   endclass

A bench can feed a PSS ``channel_c``: every channel instance in the model
has an id, ``engine.event_id(path)`` (-1 when there is none), and
``ctxt.notify(2, id, value)`` puts a value on it, waking a ``get()`` that
waits there. ``pssvm_tb_obs.put(id, value)`` does the same and logs it.
Putting on a full channel is an error in the call that waits on it.

.. code-block:: systemverilog

   chan = ctxt.engine.event_id("rx_chan");
   fork
     ctxt.call("pss_top::T", "", none, ret, ok);
     begin
       @(posedge rx_valid);
       obs.put(chan, rx_data);
     end
   join

To read the values an action was solved with, override ``done`` in a
``zsp_rt_bc_ctxt`` subclass; it runs after each call, and
``engine.obj_field(h, name)`` gives a field's value (0, with
``engine.error(h)`` set, for an unknown name):

.. code-block:: systemverilog

   class my_ctxt extends zsp_rt_bc_ctxt;
     function new(zsp_rt_bc eng, zsp_rt_bc_platform_if platform);
       super.new(eng, platform);
     endfunction
     virtual function void done(int h, string entry);
       $display("%s: size=%0d", entry, engine.obj_field(h, "size"));
     endfunction
   endclass

An image says how long one engine tick is: ``engine.time_exp()`` (one tick
is ``10**time_exp`` s; -12 by default). ``zsp_rt_bc_ctxt`` copies it into the
platform before each call, and the platform's ``wait_time(ticks)`` waits that
real time whatever ``timescale`` the package and the bench are compiled
under. A platform that overrides ``wait_time`` should do the same.

A suite with ``@pssunit_pkg::session`` functions (:doc:`writing-tests`)
works the other way: the runner calls them once, before the first test's
set-up, and the tests then share the model and the design: no new tree,
no ``reset()``, whatever ``can_reset()`` says. A session function that
fails makes every test fail.

In server mode the simulation keeps count across ``run`` requests: the
first test of a later ``run`` also gets a new tree and a reset, and on a
platform that cannot reset it is skipped.

Server mode
-----------

A testbench that runs ``pssvm_runner`` can, instead of running the image's
tests, stay up and take work from the workspace daemon. Give it
``+pssvm.serve=1`` (or ``+pssvm.serve=NAME`` to name the session):

.. code-block:: text

   $ PYTHONPATH=$(pssc sv-pssvm-path --py) obj_dir/Vtb +pssvm.img=wb.zbc +pssvm.serve=tb1
   PSSVM-SERVE: sim1
   ...
   PSSVM-SERVE: end

The runner registers with the daemon's simulator socket (the daemon of the
workspace the simulator runs in, or the socket named by the environment
variable ``PSSC_SIM_SOCKET``; the simulator does not start a daemon), then
answers the daemon's requests, moving simulation time on by one unit
between them, until the daemon ends the session; ``run`` then returns 0.
If it cannot register it prints ``PSSVM-SERVE: failed`` and the reason, and
``run`` returns 1. The daemon stays up while a simulator is connected.

A session answers ``ping``, ``info`` (its name, process id, directory,
top module and image), ``end`` and ``run``. ``run`` takes ``sel``, a list
of test globs as for ``+pssunit`` (none: every test), and runs those tests
in the same simulation, the model and the design keeping their state from
one run to the next. The runner prints the usual ``PSSVM-TEST:`` (with the sim time the test
started and ended at, ``@start..end``) and
``PSSVM-SUMMARY:`` lines, sends a ``test`` event (``name``, ``status``
``pass`` or ``fail``) as each test finishes, and answers the request with
the counts (``passed``, ``failed``) when the last one has.

``pssc sim`` sends these requests through the daemon:

.. code-block:: text

   $ pssc sim list
   sim1  tb1  pid 4242  top -  image wb.zbc
   $ pssc sim run '*prio*'
   PASS  wb_dma_fx_c::t_csr_prio_bits
   sim1: 1 passed, 0 failed
   $ pssc sim run 't_csr_*'
   ...
   $ pssc sim log
   [1] test  PASS  wb_dma_fx_c::t_csr_prio_bits
   ...
   $ pssc sim end
   sim1: ended

``--session ID`` picks a session by id or name (it may be left out while
only one is connected). ``run`` waits for the tests (``--timeout SECONDS``
to stop waiting) and exits 1 if one failed; ``log`` shows the session's
last 1000 events, numbered (``--since N``: those after N); ``end`` ends the
session and the simulation finishes. With ``--json`` each prints one JSON
object (not versioned): ``ok`` and ``error``, and ``sessions`` (``list``),
``session`` with ``passed``, ``failed`` and ``tests`` (``run``), ``events``
(``log``), ``old``, ``new`` and ``image`` (``reload``), ``dbg`` and
``image`` (``attach``), ``why`` and ``rerun`` (``resume``, below).

Every event a simulation sends carries the sim time it was sent at as
``t``, in femtoseconds whatever the timescale (``zsp_rt_bc_now_fs()``): the
``test`` events of ``run``, ``held`` and ``resumed``, and the debugger's
``stopped`` and ``output``. The SV side tells the engine the time
(``zsp_rt_bc::set_time``) before each step of a call, so an event from
inside a call has the time of the bus access or wait that led to it.

Hot reload
~~~~~~~~~~

``pssc sim reload`` makes an image rebuilt from edited sources the
simulation's next generation (see :doc:`hot-reload`), without restarting
the simulation: the next ``run`` is on the new code, against the same
design state.

.. code-block:: text

   $ pssc sim run t_v
   FAIL  tests_c::t_v
   sim1: 0 passed, 1 failed
   $ # fix the source, then rebuild the image in place
   $ pssc build dut.pss t.pss --root tests_c -o /work/rl.zbc
   $ pssc sim reload
   sim1: generation 1 -> 2 (/work/rl.zbc)
     structure: {'added': [], 'changed': [], 'removed': []}
   $ pssc sim run t_v
   PASS  tests_c::t_v
   sim1: 1 passed, 0 failed

``IMAGE`` names another image (default: the one the simulation loaded).
The testbench answers between runs, so the reload applies at once, at a
test boundary; the tests and setup/teardown hooks are the new image's.
The same checks as ``pssc dbg reload`` apply: a changed function
signature, or a constructor that touches the bus, refuses the reload, as
does a change to the component tree under ``--strict``. A refusal exits 1
(``--json``: ``refused`` holds the reason and the changes) and leaves the
simulation on its current generation.

On the C engine the reload is the same, in the simulator itself: a part
of the component tree that is unchanged (same path, type and fields)
keeps its state, a new or changed one starts fresh (``--strict`` refuses
instead). A reload clears the debugger's breakpoints; an attached client
sets them again. The bench in `examples/fw_wb_dma_uvm
<https://github.com/psstools/pssc/tree/main/examples/fw_wb_dma_uvm>`_ shows it:
``reload_native.sh`` holds a native cell at start, reloads a rebuilt
image (``generation 1 -> 2``), and stops at a breakpoint set afterwards.

Debugging a simulation
~~~~~~~~~~~~~~~~~~~~~~

``pssc sim attach`` puts a debug stub on the simulation's engine and makes
it a ``pssc dbg`` session (see :doc:`debugging`) on the image the
simulation loaded. The session is not stopped: the calls SV makes run on
until one reaches a breakpoint. The engine runs inside the SV call, so a
stop holds that call, and with it the whole simulation: sim time does not
move until the run goes on.

.. code-block:: text

   $ pssc sim attach
   sim1: dbg session 1 (image /work/rl.zbc)
   $ pssc dbg break add dut.pss:2
   $ pssc sim run t_v &          # the call stops at the breakpoint
   $ pssc dbg continue           # waits for the stop
   session 1: stopped (breakpoint) at dut.pss:2 breakpoint 1
   $ pssc dbg bt
   $ pssc dbg continue           # the call returns; the run ends
   $ pssc dbg end                # the stub comes off; the simulation goes on

Start the ``pssc sim run`` first and give it a second. A ``pssc dbg continue``
that arrives before it holds the run back until its own ``--timeout`` is over.

The ``pssc dbg`` commands work as on a ``pssc dbg start`` session (break,
watch, bt, locals, regs, eval, step, pause), and so does a DAP client on
it. ``pssc dbg end`` takes the stub off without ending the simulation;
``pssc sim end`` ends the debug sessions on the simulation first.
Register bases are not learned from the run's accesses (the engine is in
another process), and ``pssc dbg reload`` is refused: use ``pssc sim
reload``.

Holding a failing test
~~~~~~~~~~~~~~~~~~~~~~

With ``+pssvm.dbg_on_fail=1``, a test that fails holds the simulation instead
of going on. The runner prints ``PSSVM-DBG: held NAME @TIME`` and calls
``pssvm_dbg_wait()``: the engine registers with the workspace daemon (if
the simulation is not serving already), sends a ``held`` event, and answers
the daemon's requests inside that call, so sim time does not move. Attach a
debugger, reload a fix, then go on; ``--rerun`` runs the test again first,
and only the last run of a test counts in the summary:

.. code-block:: text

   $ ./simv +pssvm.img=rl.zbc +pssunit.tests=t_v +pssvm.dbg_on_fail=1 &
   PSSVM-TEST: FAIL tests_c::t_v @0..10
   PSSVM-DBG: held tests_c::t_v @10
   $ pssc sim reload               # after the fix
   $ pssc sim resume --rerun
   sim1: resumed tests_c::t_v (run again)
   PSSVM-TEST: PASS tests_c::t_v @10..20
   PSSVM-SUMMARY: 1 passed, 0 failed

While held, ``pssc sim run`` is refused. A testbench can hold the
simulation itself with ``pssvm_dbg_wait("why")`` (package ``pssvm_pkg``,
on the first engine loaded; 1 = run again, 0 = go on, -1 = no daemon). Long
holds can trip a simulator's watchdog or licence heartbeat.

Holding at start
~~~~~~~~~~~~~~~~

A testbench that makes its own calls (a UVM bench, with no runner) never
waits for a debugger. With ``+pssvm.dbg_start=1`` the engine holds as soon as
it is created: it prints ``PSSVM-DBG: held start @0`` and waits in
``pssvm_dbg_wait("start")`` until ``pssc sim resume``, so breakpoints can
be set before the first call. It works on both engines: pyvm and the C
engine (its ``zsp_rt_bc_pkg`` variant, no Python in the simulator).

The C engine cannot start the workspace daemon, so start it first; without
one, the hold returns at once:

.. code-block:: text

   $ pssc daemon start
   pssd: running (/work)
   $ ./simv +UVM_TESTNAME=copy_test +pssvm.img=wb_dma.zbc +pssvm.dbg_start=1 &
   PSSVM-DBG: held start @0
   $ pssc sim attach
   $ pssc dbg break add configure_channel.pss:28
   $ pssc sim resume
   $ pssc dbg continue --timeout 30
   session 1: stopped (breakpoint) at configure_channel.pss:28 breakpoint 1
   $ pssc dbg end                  # the test runs on to the end

On the C engine ``+pssvm.dbg_on_fail=1``, ``pssc sim attach`` and ``pssc sim
reload`` work as above.

From ``pssc test``
~~~~~~~~~~~~~~~~~~

``pssc test --platform sim:SESSION`` does the build, the reload and the run
in one command, from the sources; with ``--watch`` it does so on every save:

.. code-block:: text

   $ pssc test dut.pss t.pss --watch --platform sim:tbW
   sim1: reloaded tests_c, generation 1 -> 2
   FAIL  tests_c::t_v
   0 passed, 1 failed (sim session sim1)
   --watch: waiting for a change (Ctrl-C ends)
   sim1: reloaded tests_c, generation 2 -> 3
   1 passed, 0 failed (sim session sim1)

The image goes to ``.pssunit/sim/SESSION.zbc``; one that has not changed
since the last round is not reloaded. See ``--platform sim:`` in
:doc:`test-command`.

Traces and waveforms
--------------------

With ``+pssvm.trace=DIR`` the runner traces each test run, setup and
teardown included: its events go to ``DIR/<test-id>.ndjson`` (``::``
spelled ``.``), the same file ``pssc test --trace`` writes, and the runner
prints its name. The C engine writes ``DIR/<test-id>.pstrace`` instead, a
binary form the ``pssc trace`` commands also read; give them ``--image
rl.zbc`` too, for the source lines:

.. code-block:: text

   $ ./obj/simv +pssvm.img=rl.zbc +pssvm.trace=tr
   PSSVM-TRACE: tr/tests_c.t_v.ndjson
   PSSVM-TEST: PASS tests_c::t_v @0..0
   PSSVM-SUMMARY: 1 passed, 0 failed

Each event also has ``t``, the sim time it happened at, in fs (whatever the
timescale). ``pssc trace show`` prints it on each row, and ``--at`` takes a
time with a unit (``fs``, ``ps``, ``ns``, ``us``, ``ms``, ``s``) as well as
an index: the last event at or before that time, with its source line. So
a time read off a waveform maps to the PSS line that was running:

.. code-block:: text

   $ pssc trace show tr/tests_c.t_v.ndjson --at 1.234us

A test run again after ``pssc sim resume --rerun`` rewrites its file. The
engine traces through ``zsp_rt_bc::trace(dir, name)`` ("" ``name`` ends
the trace); an engine of your own may leave it out (no trace).

The traces are also the simulation's coverage: ``pssc cov from-trace tr
--image rl.zbc -o sim.cdb`` counts their statements, branch arms and
register accesses (it needs covsight: ``pip install covsight-core``), and
``pssc cov merge`` sums them with a standalone ``pssc test --cov`` run's
(see :doc:`coverage`).

With ``+pssvm.dbg_signal=1`` the model's place is also a set of signals, for the
waveform beside the bus. Instantiate module ``pssvm_dbg`` (in
``pssvm_pkg.sv``) anywhere in the testbench and add its signals:

.. code-block:: systemverilog

   pssvm_dbg u_pssvm_dbg();

``cur_op`` (string) is the function the call runs (``tests_c::t_v``),
``cur_file`` (string) and ``cur_line`` (int) the statement it last stopped
at to wait for SV: a bus access or a target import. A statement the engine
runs without SV (a check, arithmetic) takes no sim time, so it never shows.
``seq`` counts the updates. ``zsp_rt_bc_ctxt::call`` sets them after each
``run`` step, from ``zsp_rt_bc::cur_op/cur_file/cur_line(h)`` (""/0 in
an engine of your own that leaves them out); without the plusarg they stay
still. The string signals show in a waveform where the dump format and
viewer carry strings; otherwise ``$display`` them on ``seq``.

The generic bench
-----------------

pssc ships a bench with no DUT (``pssvm_tb_pkg.sv`` and ``pssvm_tb.sv`` in
``$(pssc sv-pssvm-path)/tb``, top ``pssvm_tb``: memory, register file, IRQ source, output channel) that runs any image on the
C engine over DPI-C, or on the Python engine over pyhdl-if. ``+pssvm.img=x.zbc``
runs the image's tests; with ``+pssvm.tb.entry`` (or ``+pssvm.tb.entry=<name>``) it
runs one entry instead, by default the image's own root action, and prints
``PSSVM-ENTRY: PASS|FAIL``. ``<name>`` is a function or an action, by short
(``T``) or qualified (``pss_top::T``) name; an action runs on its own object,
its random fields solved, so the C engine needs the solver that
``pssc sv-pssvm-path --lib`` links when dv-solve is installed.
``+pssvm.tb.args=<v>,<v>,...`` passes the entry's arguments (decimal): a
function's, or an exported action's parameters. An action exported with
parameters (``export A(bit[8] mode);``) takes one argument per parameter,
which fixes that field; the other fields are solved around it, and with no
arguments the parameters are randomized like any random field. Both the
Python and the C engine take action arguments. A testbench of its own can
call an action with typed arguments instead: ``pssc sv-api x.zbc -o
x_rt_pkg.sv`` writes a package with a task per exported action, e.g.
``top.X(8'd5)`` for ``export X(bit[8] mode);`` in ``pss_top``
(``top = pss_top_rt::create(pssvm::load("x.zbc"), imp)``; pyvm only).
Each action the bench calls is a scenario of its own. It runs on a private
copy of the component tree, as the tree's creation left it, so what one action
writes to a component field is not seen by the next, nor by one running beside
it. Actions the bench starts together (in a ``fork``) overlap in simulated
time. The ``exec run_start`` blocks run once per action, before it, and the
``exec run_end`` blocks once per action, after it; the bench calls nothing for
them. Setup that must happen once per simulation belongs in the component's
``exec init_down``/``init_up`` blocks or in the bench.
The bench's memory is sparse and, by default, open: any address reads and
writes (unwritten bytes read 0; ``+pssvm.tb.mem=<file>`` preloads it,
``+pssvm.tb.reg=<name>@<addr>[=<reset>],...`` adds 32-bit registers). An image
whose PSS declares address spaces and regions limits it:
``+pssvm.tb.win=<addr>:<size>,...`` (hex) names the windows memory accesses
must fall in, and an access outside all of them, and not a register's, prints
``PSSVM-ERROR: memory read|write of <n> bytes at '<addr> outside the image's
regions``, is not done (a read returns 0) and fails the test running, on
either engine. ``zuspec.be.bc.bench.plusargs(model)`` builds the argument
from the image's memory map.
A test preloads and reads back bench memory through pssunit's back door,
``mem_poke(addr, data, size)`` and ``mem_peek(addr, size)`` (``size`` in
bytes): the bench serves them in zero time, with no bus access, on either
engine; outside the windows they fail the test like an access would
(``memory back-door write|read``).
Each bus access takes ``+pssvm.tb.lat=<n>`` time units (hex, default ``a``).
``+pssvm.tb.fuzz=<seed>:<lo>:<hi>`` (hex) fuzzes the timing instead: each access
takes, and each import (not the back door) waits before it returns, a delay
drawn from ``[lo, hi]`` by a generator seeded with ``<seed>``. The same seed
gives the same times on any simulator; a test's records should not change
with the fuzz seed, only their times.
``+pssvm.tb.opts=seed=<n>,verbosity=<n>`` sets the seed and the ``message()``
verbosity; each ``message()`` text prints as a ``PSSVM-OUT: msg`` line.
PSS ``file_open`` / ``file_write`` / ``file_close`` / ``file_exists`` work on
both engines in simulation: the engine opens the file itself, relative to the
simulator's working directory. ``file_read``, ``file_read_lines`` and
``file_write_lines`` work on the Python engine only: they make run-time
strings and lists, which the C engine does not have yet. Add
``trace=<file>`` to write the engine's debug events to ``<file>`` as a binary
trace (``.pstrace``; ``trace_mask=<n>`` narrows them), the same records a
standalone run on the C engine writes. ``+pssvm.seed=<n>`` seeds either engine
(it wins over ``seed=`` in ``+pssvm.tb.opts``; on the Python engine it also
seeds the component tree, as ``pssc test --seed`` does), and the seed is
recorded in the trace header (key ``seed``): the C engine's ``trace=`` file,
or the Python engine's ``+pssvm.trace=DIR`` file, which the bench writes for
an entry too. The same seed picks the same values in and out of simulation,
so a bench run can be reproduced standalone from its trace. Seeds are keyed by
default: adding an unrelated action to a scenario leaves the other actions'
values unchanged. On the C engine, ``+pssvm.seed_mode=stream`` selects the older
positional seeds (``run.RunOpts(seed_mode="stream")`` standalone). The
bench depends only on its SV sources and the engine library, never on an
image, so one build serves every test. To build it for the C engine and run an
image's action ``T``:

.. code-block:: text

   $ D=$(pssc sv-pssvm-path); I=$(pssc sv-pssvm-path --rt-bc-incdir)
   $ C=$(pssc sv-pssvm-path --rt-bc c); L=$(pssc sv-pssvm-path --lib)
   $ verilator --binary --timing -Wno-fatal --top-module pssvm_tb \
       +incdir+$I +incdir+$D/tb $C $D/pssvm_pkg.sv \
       $D/tb/pssvm_tb_pkg.sv $D/tb/pssvm_tb.sv \
       -LDFLAGS $L -LDFLAGS -Wl,-rpath,$(dirname $L)
   $ obj_dir/Vpssvm_tb +pssvm.img=m.zbc +pssvm.tb.entry=T
   PSSVM-OUT: msg mode=2
   PSSVM-ENTRY: PASS T
   PSSVM-TB: done failed=0 accesses=0

Not yet
-------

- Exported actions are not run by the engine (the facade's task reports
  ``PSSVM-ERROR``); functions are.
- A string result, and a callee's writes to a struct argument, are not
  carried.
- The root's constructor runs inside ``create`` and must not access the bus.
