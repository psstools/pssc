Quickstart
==========

Install
-------

pssc needs Python 3.12 or later:

.. code-block:: console

   $ pip install pssc
   $ pssc --version

Running and testing a model needs nothing else: no simulator and no C compiler.
To work on pssc itself, clone the repository and run ``ivpm update``.

Run an action
-------------

Save this model as ``uart.pss``:

.. literalinclude:: examples/uart.pss
   :language: pss

``pssc run`` solves and executes one action. ``--root`` names it, with its
component:

.. code-block:: console

   $ pssc run uart.pss --root pss_top::three_writes_a --seed 1
   write 40
   write 254
   write 11
   PASS pss_top::three_writes_a seed=1

Another seed gives other values. Without ``--seed`` the seed is random, and the
last line reports it, so any run can be repeated.

Test it
-------

A test is an action derived from ``test_a``, in a component derived from
``fixture_c``. Save this as ``uart_test.pss``:

.. literalinclude:: examples/uart_test.pss
   :language: pss

``pssc test`` finds the tests and runs them:

.. code-block:: console

   $ pssc test uart.pss uart_test.pss --platform fake --targets none
   uart_fx_c
     write_nonzero_a ............................. PASS    0.00s

   1 passed    seed 1604702717    0.00s

``--platform fake`` answers register accesses from a register model held in
memory. ``--targets none`` leaves out the check that the model also compiles for
the code-generation targets. :doc:`tutorial` goes further, with a real device
model and a test that fails.

Compile it
----------

``pssc compile`` writes code for a *target*, and ``pssc targets`` lists them:

.. code-block:: console

   $ pssc compile uart.pss --target sv -o out/
   out/zsp_rt_pkg.sv
   out/zsp_gen_pkg.sv
   out/zsp_filelist.f

====================================== ==========================================
To get                                 Use
====================================== ==========================================
SystemVerilog classes that the         ``--target sv`` (:doc:`pss_to_sv`)
simulator's solver randomizes
A C program for the host               ``--target c-host``
C for an embedded target, with the     ``--target c-embedded``
random values already solved
A programming API for a device, in     ``--target op-model-sv``, ``op-model-c``,
SystemVerilog, C, C++ or Python        ``op-model-cpp`` or ``op-model-py``, with
                                       ``--root <component>`` (:doc:`progseq`)
An image that a UVM bench loads and    ``pssc build`` (:doc:`simulation`)
runs
====================================== ==========================================

Use it from Python
------------------

``pssc.compile`` does what the command does:

.. code-block:: python

   import pssc

   pssc.compile("uart.pss", target="sv", output_dir="out")

With ``target="python"`` nothing is written; the result holds Python classes
generated from the model:

.. code-block:: python

   result = pssc.compile("uart.pss", target="python")
   Top = result.value["pss_top"]

``pssc.load_pss`` does the same for PSS text:

.. code-block:: python

   ns = pssc.load_pss("""
   struct packet_s {
       rand bit[8] addr;
   }
   """)
   pkt = ns.packet_s()

:doc:`api` describes the lower-level steps: parsing, linking and translation.
