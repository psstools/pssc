pssc
====

``pssc`` is a compiler for the Accellera Portable Test and Stimulus Standard
(PSS). It runs a PSS model directly, or turns it into SystemVerilog, C, C++ or
Python. It is for:

* **Verification engineers** who want the scenarios in a PSS model to run in a
  SystemVerilog or UVM bench.
* **Firmware and driver developers** who want a programming API (C, C++, Python
  or SystemVerilog) generated from a PSS description of a device's registers
  and operations.
* **PSS authors** who want to run and unit-test a model with no simulator and no
  C compiler.

.. code-block:: console

   $ pip install pssc

pssc needs Python 3.12 or later. This model writes three random, non-zero bytes:

.. literalinclude:: examples/uart.pss
   :language: pss
   :caption: uart.pss

Run it. The seed selects the random values, so the same seed gives the same run:

.. code-block:: console

   $ pssc run uart.pss --root pss_top::three_writes_a --seed 1
   write 40
   write 254
   write 11
   PASS pss_top::three_writes_a seed=1

Generate SystemVerilog classes from the same file:

.. code-block:: console

   $ pssc compile uart.pss --target sv -o out/
   out/zsp_rt_pkg.sv
   out/zsp_gen_pkg.sv
   out/zsp_filelist.f

Where to go next
----------------

* :doc:`quickstart`: run, test and compile this model, from the command line and
  from Python.
* :doc:`tutorial`: write tests for the operations of a DMA engine.
* :doc:`first-scenario-in-simulation`: take one scenario from a standalone test
  to a UVM bench around RTL.
* :doc:`progseq`: generate a programming API from a register model.
* :doc:`cli`: the commands, with examples and exit codes.
* :doc:`pss-features`: which PSS 3.1 features are supported.

.. toctree::
   :maxdepth: 1
   :caption: Getting started

   quickstart
   tutorial
   first-scenario-in-simulation

.. toctree::
   :maxdepth: 1
   :caption: Testing PSS

   test-command
   writing-tests
   annotations
   action-functions
   platform-doubles
   coverage
   debugging
   hot-reload
   python-host
   ctrf-report

.. toctree::
   :maxdepth: 1
   :caption: Scenarios in simulation

   simulation
   runtime-options
   activities-bc
   randomization
   pss_to_sv
   pss_to_sv_user_guide
   sv_runtime_library

.. toctree::
   :maxdepth: 1
   :caption: Programming APIs

   progseq
   op-model-c-embedded
   op-model-manifest

.. toctree::
   :maxdepth: 1
   :caption: Reference

   cli
   cli-reference
   pss-features
   pss-feature-support
   release-notes

.. toctree::
   :maxdepth: 1
   :caption: Extending pssc

   custom-generator-styles
   extension-stability
   api
   progseq_design
   test-internals

Related tools
-------------

* `pssparser <https://psstools.github.io/pssparser/>`__: the parser pssc uses;
  its command checks PSS source for errors.
* `VS Code PSS support <https://psstools.github.io/vscode-pss-support/>`__:
  editing, diagnostics and navigation for PSS.
* `peakrdl-pss <https://psstools.github.io/peakrdl-pss/>`__: generates a PSS
  register model from SystemRDL.
* `psslift <https://psstools.github.io/psslift/>`__: writes PSS models from
  existing C drivers.
* `sphinx-pss <https://psstools.github.io/sphinx-pss/>`__: documents PSS models
  in Sphinx.
* `All psstools projects <https://psstools.github.io/>`__
