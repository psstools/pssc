Generate SystemVerilog classes
==============================

``pssc compile --target sv`` turns a PSS model into SystemVerilog classes. Actions
become classes with ``rand`` fields and constraints, which the simulator's own
solver randomizes. A testbench calls an action as a task. The simulation needs no
Python and no C library.

``sv`` is short for ``sv-native``.

.. admonition:: Not every model works with this target

   It handles a part of PSS, and some models it cannot handle compile without a
   warning and then fail in simulation. Read `What works`_ first. To run scenarios
   that use more of PSS, build an image and run it in the simulation instead: see
   :doc:`first-scenario-in-simulation` and :doc:`activities-bc`.

An example
----------

The model sends a packet through one of four channels:

.. literalinclude:: examples/sv_classes/dma.pss
   :language: pss
   :caption: dma.pss

Generate the classes. ``--export-action`` names the action that the testbench will
call:

.. code-block:: console

   $ pssc compile dma.pss --target sv --export-action test_a -o out
   out/zsp_rt_pkg.sv
   out/zsp_gen_pkg.sv
   out/zsp_filelist.f

The testbench supplies ``start_transfer``, creates the model and calls the action:

.. literalinclude:: examples/sv_classes/tb.sv
   :language: systemverilog
   :caption: tb.sv

- ``import_api_base`` has a task or function for each ``import`` in the model. One
  that you do not override stops the simulation when it is called.
- ``export_api_if`` has a task for each exported action.
- ``dma_c::type_id().create(api)`` builds the component tree. ``dma_c`` is the model's
  root component.

Compile and run it, here with Verilator:

.. code-block:: console

   $ verilator --binary --timing -Wno-fatal -Wno-lint --top-module tb \
       -F out/zsp_filelist.f tb.sv
   $ ./obj_dir/Vtb
   0: [ZSP] Action make_a on top
   0: [ZSP] Action send_a on top
   [0] 244 bytes from 0x082fd89c
   10: [ZSP] Action make_a on top
   10: [ZSP] Action send_a on top
   [10] 1325 bytes from 0xe3d12fe8
   20: [ZSP] Action make_a on top
   20: [ZSP] Action send_a on top
   [20] 1120 bytes from 0x3c005990

The values depend on the simulator and its seed. Use ``-F``, not ``-f``: the paths in
the file list are relative to the file list.

Generated files
---------------

=====================  =========================================================
File                   Contents
=====================  =========================================================
``zsp_rt_pkg.sv``      base classes, resource pools and trace macros
                       (:doc:`sv_runtime_library`)
``pssc_reg_pkg.sv``    register classes; only when the model has registers
``zsp_gen_pkg.sv``     the classes generated from the model
``zsp_filelist.f``     the files above, in compile order
=====================  =========================================================

Seed and messages
-----------------

Set the seed with the simulator's own option, such as ``+verilator+seed+9`` for
Verilator. The generated classes do not read ``+pssvm.seed``.

The ``[ZSP]`` lines show each action as it starts. Turn them off, or show resource
locks too, from the testbench:

.. code-block:: systemverilog

   zsp_rt_pkg::zsp_rt_verbosity = 0;   // 0: off, 1: actions (default), 2: and locks

What works
----------

These were run with pssc 0.8.0 and Verilator 5.055.

=============================================  ===================================
In the model                                   Result
=============================================  ===================================
``rand`` fields, constraints, ``do A with``    works
``repeat``, ``if``, ``select`` in an activity  works
``parallel``                                   works; see flow objects below
``replicate`` inside ``parallel``              works with a constant count
``lock`` in ``do A``, also in ``parallel``     works; each branch gets its own
``covergroup`` in an action                    compiles; the coverage results were
                                               not checked
register reads and writes                      works; see `Registers`_
flow object, ``bind`` between labelled         works in a plain sequence and in
``do`` actions (``a: do A; b: do B;``)         ``schedule``
flow object bound inside ``repeat``, or into   **null pointer in simulation**
a ``parallel``
flow object with no ``bind``                   **null pointer in simulation**
``state`` input with no earlier output         **null pointer in simulation**
``lock`` or flow object in an action handle    **null pointer in simulation**
(``A a; activity { a; }``)
``match`` in an activity                       **SystemVerilog does not compile**
``constraint initial`` in a ``state``          **SystemVerilog does not compile**
address spaces (``transparent_addr_space_c``)  **SystemVerilog does not compile**
``import function`` inside a component         refused; put it in a package and
                                               import the package
=============================================  ===================================

pssc prints no warning for the rows in bold.

Registers
---------

Set the address of a register group in the root component, and use the registers in
actions through ``comp``:

.. code-block:: pss

   component dma_c {
       regs_c regs;
       exec init_down { regs.set_handle(0x1000); }

       action reg_a {
           exec body {
               bit[32] x;
               comp.regs.CTRL.write_val(5);
               x = comp.regs.STAT.read_val();
           }
       }
   }

The testbench's API class then also needs the two tasks that reach the bus. ``size`` is
in bytes:

.. code-block:: systemverilog

   virtual task reg_write(input bit [63:0] addr, input bit [63:0] data, input int size);
   virtual task reg_read(input bit [63:0] addr, output bit [63:0] data, input int size);

Limits:

- A register read must be the whole right-hand side of an assignment.
- Put register groups in the root component. One in a sub-component is not connected
  to your API class.
- ``set_handle`` is the only statement that ``exec init_down`` keeps; others are
  dropped.

Simulators
----------

The simulator must support class randomization, ``fork``/``join`` and semaphores.
Verilator 5.055 runs the example on this page. The tests in pssc's repository use
Verilator too. The code is plain SystemVerilog 2017 and is meant for VCS, Questa and
Xcelium as well, but this page was not checked with them. Icarus Verilog cannot
compile it.

From Python
-----------

.. code-block:: python

   import pssc

   files = pssc.generate_sv_files(["dma.pss"], output_dir="out")

``pssc.generate_sv`` does the same for PSS source in a string. Both return the paths of
the files they wrote.
