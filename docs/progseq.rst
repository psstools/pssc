Generate a programming API (SystemVerilog, C, C++, Python)
==========================================================

The ``op-model-*`` targets turn a PSS **component tree** (a register model plus
the driver operations layered on it) into a reusable **programming API**. With
``op-model-sv``, a SystemVerilog or UVM testbench can then write::

   dma.mem_to_mem_copy(status, .channel(5), .src(s), .dst(d), .nbytes(4096));

and have it run the exact register sequence the PSS describes, on a bus the
testbench supplies: a front-door BFM, a backdoor poke or a C model.

This page starts with SystemVerilog, then covers what differs for
:ref:`C <progseq-c>`, :ref:`C++ <progseq-cpp>` and
:ref:`Python <progseq-py>`.

The first examples use a small WISHBONE DMA model that is installed with pssc
(``dma_regs.pss`` and ``dma_engine.pss``), so the commands work as printed. The
later ones use the larger model in
`examples/op_model <https://github.com/psstools/pssc/tree/main/examples/op_model>`_.

Quick start
-----------

Generate the package and put the bundled core package on your compile order:

.. code-block:: console

   $ MODEL=$(python -c "import pssc.testing as t; print(t.model_dir())")

   $ pssc compile -t op-model-sv --root dma_engine_c \
         $MODEL/dma_regs.pss $MODEL/dma_engine.pss \
         -o out/

   $ pssc sv-core-path --file     # path to pssc_reg_pkg.sv (the core runtime)

This writes the package ``out/dma_engine_c_pkg.sv``, the ``.svh`` files it
includes (one per class or group of types), and a copy of the core runtime,
``out/pssc_reg_pkg.sv``. Compile the two ``.sv`` files in this order, with
``out`` as an include directory::

   +incdir+out  out/pssc_reg_pkg.sv  out/dma_engine_c_pkg.sv  <your testbench>.sv

Options (``pssc compile -t op-model-sv ...``):

================================  ============================================
Option                            Description
================================  ============================================
``--root COMP``                   root component type (required); bare or
                                  qualified name (``pkg::comp``)
``--package NAME``                generated package name (default ``<root>_pkg``)
``--no-core-copy``                do not copy ``pssc_reg_pkg.sv`` into the output
``--no-comments``                 do not carry the PSS source's comments across
``--export-action PATTERN``       also make a method of an action that has no
                                  ``rand`` fields (SystemVerilog and Python)
``--sv-enum-items``               ``prefixed`` (default: ``op_e { RD }`` is
                                  ``OP_RD``) or ``verbatim``
================================  ============================================

Comments
--------

The output is a close transcription of the PSS, so it carries the PSS source's
prose to the matching place — a doc comment onto the generated declaration, a
statement comment onto the generated statement. That prose is the part of the
model a reader cannot recover from the code, and this is on by default for
every op-model target.

The SystemVerilog output uses ``/** */`` above declarations and ``//`` on
statements; the C and C++ outputs are uniformly ``/* */``, matching everything
else they emit; Python gets docstrings and ``#`` comments. A SystemVerilog
doc comment appears on **both** the interface prototype and
the implementation — the interface is the API a caller reads, the
implementation is what someone debugging reads — and that is the only place a
comment is deliberately repeated.

**What does not propagate.** A comment separated from its construct by a blank
line documents nothing, and is not emitted::

   // Emitted: documents the operation below.
   target function void arm() { }

   // Not emitted: the blank line detaches it.

   target function void stop() { }

That is not a limitation to work around; it is the mechanism. It is how a file
note above the ``import`` statements stays out of the generated code, and it is
how an author suppresses one comment without deleting it. See the pssparser
documentation's *Comments* page for the full rule.

``--no-comments`` leaves the code identical to the pre-comment output -- the
only differences are blank lines, from the declaration spacing described below,
which applies with or without comments. That is what makes "this change moved
only comments" checkable.

Every function declaration is preceded by a blank line, documented or not: a
prototype butted against the one above it, or against the previous one's doc
block, has nothing for the eye to break on. Tightly-coupled generated groups
are separated from their surroundings but not internally -- a sub-component's
``ch()``/``ch_size()`` pair, the ``_init``/``_create``/``_destroy`` lifecycle,
the per-register accessor one-liners -- since spacing each apart would bury the
operations among them. Statement comments stay against the statement they
document, which is where the PSS source puts them.

**Register value structs** get their comments the same way, from the PSS the
register package was generated as. A field's prose goes above it and its layout
facts beside it::

   typedef struct packed {
     // The channel stopped because of an error. The datasheet marks this bit
     // ROC, but the implemented model clears only the INT_* source bits.
     bit err;   // [12] sw=r hw=w

For a package generated by ``peakrdl-pss`` the prose is the SystemRDL ``desc``
property and the trailing facts are the bit range, access mode and reset value.
Both are carried rather than recomputed, so the register model states them once.
Without a trailing comment the emitters fall back to synthesizing the bit range,
which is what keeps ``--no-comments`` byte-identical.

The generated API
-----------------

For a root component ``C`` the package contains:

``<value>`` (packed structs)
   register bit-field layouts, one per register value type, under their PSS
   names.
``<group>`` (classes)
   the register model, one per register group component.
``C_exp_if`` (interface class)
   the **export API**: one ``task`` per operation. This is what you call.
``C_imp_if`` (interface class)
   the **import API**: ``pss_mem_if`` plus any functions the model imports.
   This is what you supply.
``C`` (class)
   the component itself, with the operations' bodies.
``C_root`` (class)
   holds the model, and has the static ``create()`` that builds it.

A sub-component has its own ``<type>_exp_if``, reached through its parent.

Supplying the bus
-----------------

The generated model never touches a pin. It reaches the DUT through the core
memory-access interface ``pss_mem_if`` (in ``pssc_reg_pkg``):

.. code-block:: systemverilog

   interface class pss_mem_if;
     pure virtual task write8 (addr_handle_t addr, bit [7:0]  data);
     pure virtual task read8  (addr_handle_t addr, output bit [7:0]  data);
     pure virtual task write16(addr_handle_t addr, bit [15:0] data);
     pure virtual task read16 (addr_handle_t addr, output bit [15:0] data);
     pure virtual task write32(addr_handle_t addr, bit [31:0] data);
     pure virtual task read32 (addr_handle_t addr, output bit [31:0] data);
     pure virtual task write64(addr_handle_t addr, bit [63:0] data);
     pure virtual task read64 (addr_handle_t addr, output bit [63:0] data);
   endclass

Notes:

- The primitives are **tasks** (a front-door access can consume time); reads
  return through an ``output`` argument.
- ``addr_handle_t`` is ``bit [63:0]`` (PSS ``addr_handle_t``).
- The register handle picks the primitive whose width is the value width rounded
  up to the nearest legal size (8/16/32/64).

You can supply the bus two ways:

1. **Implement ``C_imp_if``** in a class of yours.
2. **Match the signatures only** (duck typing). Your class need not formally
   ``implement`` the interface: pass it as the ``Timp`` parameter and
   ``C_root`` forwards each primitive to it. It needs all eight methods. This lets you reuse an existing
   BFM/adapter unchanged.

Constructing and calling
------------------------

``C_root`` has a static ``create()``. Its parameters are the bus object followed
by the root component's ``ctor`` parameters; it returns the API, ``C_exp_if``:

.. code-block:: systemverilog

   import pssc_reg_pkg::*;
   import dma_engine_c_pkg::*;     // or your --package name

   my_bus_c            bus = new(/* DUT handle, clock, ... */);   // signature-compatible
   dma_engine_c_exp_if dma;
   int                 status;

   dma = dma_engine_c_root#(my_bus_c)::create(bus, 64'h4000_0000);

   dma.configure_channel(5, 7, 0, 0, 0);
   dma.mem_to_mem_copy(status, 5, 32'h1000_0000, 32'h2000_0000, 4096);
   if (status != 0) $error("DMA copy failed");

Conventions visible above:

- A blocking operation that returns a PSS ``int`` carries its result on a leading
  ``output int status`` argument (a blocking routine must be a ``task``).
- PSS arguments that collide with SV keywords are renamed (e.g. ``priority`` →
  ``priority_``).
- ``Timp`` defaults to ``C_imp_if``; override it (as above) for an object that
  only matches the signatures.

``C_root`` implements both interfaces. A call to an operation goes to the
component, whose register accesses come back to ``C_root``, which passes them to
your bus object. There is no adapter to write.

Complete testbenches
--------------------

pssc's own tests have a self-checking testbench per language that drives this
API through a mock bus and checks the data that was moved:

- `SystemVerilog <https://github.com/psstools/pssc/blob/main/tests/progseq/data/wb_dma_tb.sv>`_,
  run with Verilator (it expects ``--package wb_dma_pkg``)
- `C <https://github.com/psstools/pssc/tree/main/tests/progseq/data/c>`_, one
  source for all three link styles
- `C++ <https://github.com/psstools/pssc/blob/main/tests/progseq/data/cpp/wb_dma_tb.cpp>`_

.. _progseq-c:

C backend (``op-model-c``)
--------------------------

The ``op-model-c`` target emits the same programming API in C: register value
**unions** (anonymous-union bitfields, so ``csr.FIELD`` works), register
access through a **layout struct** (or, under ``vtable``, baked inline
accessors), and free functions over a handle struct named as
the PSS component type is (``dma_engine_c``); structs and enums keep their PSS
names too.
Bodies keep native value-returning reads, native ``return``, and native
``do...while`` — closer to the PSS source than the SV output.

.. code-block:: console

   $ pssc compile -t op-model-c --root dma_engine_c --prefix wb_dma \
         --link-style vtable \
         $MODEL/dma_regs.pss $MODEL/dma_engine.pss -o out/

   $ pssc c-core-path --file pssc_mem_vtable.h   # locate a core seam header

The link style chooses the **memory-access seam**. Under ``mmio`` and
``direct`` (and every ``--mem-access``) a register is a member of a generated
layout struct, touched with the generic ``pssc_read<N>``/``pssc_write<N>``/
``pssc_write_masked<N>`` primitives. The layout only computes the address:
``pssc_mem_reg.h`` hands it to the seam, which makes it a ``volatile``
load/store (``mmio``) or a call to your ``pssc_mem_read32``/
``pssc_mem_write32`` (``direct``). ``vtable`` needs a bus handle that a
register pointer cannot carry, so it generates a family of ``static inline``
accessors per register instead. Because the layout forms addresses as
pointers, every seam but ``vtable`` needs ``pssc_addr_t`` to fit in a pointer
(``--addr-bits 32`` on a 32-bit core); the generated code asserts it.

================  ==========================================================
``--link-style``  Seam / when to use
================  ==========================================================
``mmio``          inlined ``*(volatile T*)addr`` load/store (default;
                  firmware against real registers; no import to implement)
``vtable``        a ``pssc_mem_if`` struct of function pointers + ``ctx``
                  (multi-instance, host-friendly — the C analogue of SV's
                  ``pss_mem_if``)
``direct``        user-supplied ``extern`` functions linked by name
                  (bare-metal, single DUT — zero per-instance storage)
================  ==========================================================

``--mem-access``: naming the mechanism
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``mmio`` names a *use* and ``direct`` names a *deployment*; neither says what
actually differs between them, which is how an address becomes an access.
``--mem-access`` names that property directly, and supersedes the
``direct``/``mmio`` spelling:

==================  =========================================================
``--mem-access``    Mechanism
==================  =========================================================
``pointer``         forms a pointer from the address and dereferences it
                    (``pssc_mem_ptr.h``). Requires the address to *fit* a
                    pointer -- statically asserted.
``functions``       calls ``extern`` symbols (``pssc_mem_fn.h``) with the
                    address by value. Register addresses still come from the
                    layout struct, so they too must fit a pointer.
``selectable``      emits neither choice; the C compile line decides, via
                    ``-DPSSC_MEM_ACCESS_FUNCTIONS``. One generated driver,
                    two mechanisms.
==================  =========================================================

It does not apply to ``vtable`` (which is a third mechanism, not a variant of
these two) and combining them is an error. ``pssc_mem_mmio.h`` and
``pssc_mem_direct.h`` remain as thin shims over the two mechanism headers, so
regenerating an existing ``--link-style mmio`` build produces no diff.

Embedded knobs
~~~~~~~~~~~~~~

==========================  =============================================
Option                      Effect
==========================  =============================================
``--lifecycle static``      emit only ``<prefix>_init()``, not
                            ``_create()``/``_destroy()``. Links **no
                            allocator** -- for a target with no heap.
                            (``malloc``, the default, emits all three.)
``--addr-bits 32``          narrow ``pssc_addr_t`` from 64. Saves RAM per
                            address held; the generator cannot check that
                            the device map fits, so this is the caller's
                            assertion.
``--emit-stubs``            also write ``<prefix>_stubs.c`` with a **weak**,
                            empty ``pssc_message()``, so a link succeeds
                            before the platform side exists. Nothing else is
                            ever stubbed -- see the file's own banner.
``--message-style none``    drop ``pssc_message()`` calls **and** their
                            format strings (``.rodata`` is a real budget on
                            this class of part).
``--yield {none,import}``   how ``yield`` lowers. ``none`` (default) emits
                            nothing, making the surrounding loop a tight
                            poll; ``import`` calls ``yield_()`` for a
                            platform that wants to charge for a spin (WFI,
                            watchdog kick).
``--match-default``         what an unmatched ``match`` does when the model
                            states no default: ``message`` (default),
                            ``unreachable``, or ``none``. PSS makes it an
                            error (3.1 §22.7.9) and a C ``switch``
                            with no ``default`` silently does nothing, so
                            ``none`` exists but is not the default.
``--include H``             extra ``#include`` in the generated header,
                            placed **before** the seam includes -- which is
                            what lets it define ``PSSC_MEM_BARRIER``,
                            ``PSSC_CHAN_ENTER``/``PSSC_CHAN_EXIT`` or
                            ``PSSC_UNREACHABLE``. Those are ``#ifndef``
                            guards *inside* the seam headers, so a
                            definition arriving after them is silently
                            ignored.
``--include-impl H``        extra ``#include`` in the generated ``.c`` only.
``--omit-stdint``           do not emit ``<stdint.h>``/``<stdbool.h>``, for
                            a platform supplying the fixed-width types
                            itself.
``--prefix-map T=P``        override one component type's symbol prefix; the
                            escape hatch for two types that collide after
                            ``_c``-stripping, which is otherwise an error.
==========================  =============================================

Other options: ``--prefix NAME`` (symbol/file prefix; default root name sans
``_c``), ``--reg-style {bitfields,accessors}`` (``accessors`` emits a portable,
layout-independent ``<type>_<FIELD>_get/_set`` fallback), ``--header-only`` (a
single self-contained ``.h``). Output is ``<prefix>.h``, ``<prefix>_regs.h`` and
``<prefix>.c`` (only ``<prefix>.h`` when header-only) plus the copied core
headers.

Construct and call (vtable)::

   pssc_mem_if bus = { ..., .ctx = &my_state };
   dma_engine_c *dma = wb_dma_create(&bus, 0x40000000u);
   int st = wb_dma_mem_to_mem_copy(dma, 5, src, dst, 4096);
   wb_dma_destroy(dma);

Under ``--lifecycle static`` there is no ``_create()`` to call: the caller owns
the storage and ``wb_dma_init(&dma, ...)`` fills it.

The firmware-side guide for this target -- what the platform must implement, the
two access mechanisms, the include mechanism, concurrency, footprint and ABI --
is :doc:`op-model-c-embedded`.

Not projected
~~~~~~~~~~~~~

**Actions and constraints are left out, without a message.** They are
scenario-generation constructs and there is no solver in a generated C image, so
there is nothing for them to mean. (``op-model-sv`` and ``op-model-py`` can make
a method of an action with ``--export-action``; C and C++ refuse the option.) This includes ``constraint default``: the
generated API carries no default initialiser, and a caller initialises the
config struct itself. ``op-model-sv`` excludes constraints on the same grounds,
so the two projections agree.


.. _progseq-cpp:

C++ backend (``op-model-cpp``)
------------------------------

The ``op-model-cpp`` target is the closest to SystemVerilog: pure-virtual export
interfaces per component, a real ``pssc::reg<T,ACC>`` **template** (1:1 with
SV's ``reg_c #(T,ACC)``), and register-group classes. Because the register model
is objects, a PSS register access lowers to *the same path spelled the same
way* — ``this->regs.channels[ch].CSR.write(v)`` — and needs no per-register
generation at all. That is the whole difference from the C backend, which has no
member functions and so bakes an accessor per register.

.. code-block:: console

   $ pssc compile -t op-model-cpp --root wb_dma_c --namespace wb_dma \
         <sources> -o out/

   $ pssc cpp-core-path --file    # path to pssc_reg.hpp (the core runtime)

This writes a single header ``out/<namespace>.hpp`` and copies the core headers
the model actually needs alongside it: ``pssc_reg.hpp`` always,
``pssc_chan.hpp`` if the model has a channel, ``pssc_env.hpp`` if anything can
call ``message(...)``. Use it::

   // override read8..read64 and write8..write64: all eight are pure virtual
   struct my_bus : wb_dma::wb_dma_import_if { ... };
   my_bus bus;
   auto dma = wb_dma::wb_dma_c::create(bus, 0x40000000u);  // unique_ptr<wb_dma_c_exp_if>
   wb_dma::wb_dma_ch_cfg_s cfg{};
   dma->pause_engine(true);
   dma->ch(2).transfer_single(cfg);                      // the component tree

If the model reports messages, also define ``void pssc::message(const char *fmt,
...)``, or generate with ``--message-style none``; otherwise the program does not
link.

``<namespace>_import_if`` is **the** platform seam: it extends ``pssc::mem_if``
with whatever the model declares as ``import target/solve function``, so the
platform implements one class. A model that declares no imports gets an alias
of ``pssc::mem_if``, which is the honest statement of what it needs — and means
an existing ``mem_if`` implementation, including the shipped ``pssc::mmio_mem``,
can be passed unchanged.

**Construction is two-phase.** ``C(seam&)`` builds the object and
``initialize(...)`` runs the PSS constructor; ``create()`` does both and hands
back the interface. It has to work this way: a parent computes its children's
base addresses in its own constructor body, which runs after the children — as
members — already exist.

Classes keep their PSS type names. Options: ``--namespace NAME`` (the
namespace and the ``<ns>_import_if`` seam; default root sans ``_c``),
``--dispatch {virtual,template}`` (only ``virtual``, the default, is
implemented), and the shared ``--yield``,
``--match-default``, ``--message-style`` and ``--prefix-map``, which mean here
what they mean for ``op-model-c``. A stock ``pssc::mmio_mem`` seam ships for
bare-metal MMIO (the C++ analogue of C ``--link-style mmio``).

Choosing a backend
-------------------

================  ================================================================
Backend           Typical use
================  ================================================================
``op-model-sv``    SystemVerilog/UVM testbenches; front-door BFM or backdoor poke
``op-model-c``     firmware/drivers (``mmio``/``direct``) or host C models (``vtable``)
``op-model-cpp``   host C++ models and reference drivers; template-rich, type-safe
``op-model-py``    cocotb bring-up (``--py-await async``), debuggers, scripts
================  ================================================================

.. _progseq-py:

Python backend (``op-model-py``)
--------------------------------

``op-model-py`` generates a Python **package** with its runtime inside. For a
root ``pss_top``, ``-o out`` writes::

   out/pss_top/
       __init__.py      re-exports the root class, the Protocol and the value types
       pss_top.py       one module per component, importing only what it uses
       api.py           the import Protocol, <Root>ImportApi
       types.py         register value classes, structs, enums
       regs/            the register group classes, one module per PSS package
       _rt/             the runtime: MemoryBus, register objects, errors
       py.typed

Put ``out`` on ``sys.path`` and use it::

   from pss_top import PssTop
   from pss_top._rt import MemoryBus

   hal = PssTop(MemoryBus(), 0x4000_0000)
   hal.dma.regs.CSR.write(1)
   v = hal.dma.regs.CH[2].SZ.read()     # a register in a group array
   a = hal.dma.regs.CH[2].SZ.addr       # an int; never awaited
   n = len(hal.dma.regs.CH)             # arrays have len() and iterate

Each register group field of a component is an object of the group's
generated class; a register under it has ``read()``/``write(v)`` and an
``addr`` property, a register array is indexed (an index out of range raises
``IndexError``), and a sub-group is an attribute. A read-only register has no
``write`` and a write-only one no ``read``: calling it raises
``AttributeError`` naming the access. A PSS ``set_handle`` moves the group
object's base; a group the constructor does not bind is bound implicitly at
the constructor's address, decided per component type as for the other
targets.

The platform seam is a ``typing.Protocol`` the package GENERATES for itself --
``<Root>ImportApi``, listing exactly the primitives the generated code calls
plus every import the model declares -- so nothing has to inherit anything and
a type checker can still see the requirement. ``_rt.MemoryBus`` is one
implementation; ``_rt.check_import_api(obj, PssTopImportApi)`` lists what an
object is missing. Outside the standard library the package imports nothing
but itself, so a generated driver runs wherever the folder is copied.

``--py-await async`` generates ``async def`` throughout: every operation, every
register ``read``/``write`` (``addr`` is not awaited), and a matching async
import API. It is the
form for a cocotb bring-up, and it is **not** a restyling of the sync one --
only an async model can suspend until another party posts an event, so the
target publishes ``HAVE_EVENT_WAIT: true`` and a model that branches on that
compiles a different body. In that form a PSS ``yield`` becomes
``await imports.yield_()`` and a blocking ``channel_c.get()`` becomes a real
suspension on the runtime's async ``Chan1``; in the sync form ``yield`` is a comment
and ``get()`` is refused with a diagnostic naming this option.

Awaited calls are **hoisted to statements of their own** rather than placed
inside expressions -- ``val = await regs.CSR.read()`` and then ``val & mask``,
never ``await regs.CSR.read() & mask``. That second form is legal Python and
means ``await (read() & mask)``: a wrong VALUE, not a syntax error.

Options: ``--py-module NAME``, the package name (default: the root name
without a trailing ``_c``; a name that shadows the standard library or a
keyword is changed), ``--py-await {sync,async}`` (default ``sync``), and
``--py-layout {package,module}`` with ``--py-reg-api {objects,methods}``.
``--py-layout module`` writes the 0.5.0 single module beside ``pssc_rt.py``,
with one flat accessor per register (``dut.g_R_read()``); it is kept for one
release and will be removed in 0.9. ``package`` goes with ``objects`` and
``module`` with ``methods``: the other pairings are refused, as is
``--no-core-copy`` under the package layout (the runtime is part of it).
In pssc's own benchmark the package form is under half the code and imports
faster, but a register access costs 2 to 3 times as much (about 0.15 us against
0.06 us for a plain register read, bus time not counted).

Limitations
-----------

- **C/C++ value layouts assume little-endian** bitfield allocation (gcc/clang,
  x86/ARM, LP64/LLP64), documented in each generated header's banner. Use C
  ``--reg-style accessors`` for a layout-independent fallback.
- **The float library needs libm.** A body that calls a PSS float function
  (``sqrt``, ``pow``, ``round``, ... -- LRM 21.5.2) or raises a float to a power
  (``**``) becomes a call to ``<math.h>``/``<cmath>``, so the generated C
  ``#include``\ s ``<math.h>`` and a C or C++ build must link ``-lm``. Python
  and SV need nothing: the Python target uses ``math``, SV its own ``$sqrt``,
  ``$pow`` and so on (IEEE 1800 20.8). Every target gives C's results,
  including ``round`` halving away from zero.
- **Registers are internal**, except in Python. A component's register groups
  back its operations; the SystemVerilog, C and C++ APIs do not offer them.
- **Front-door timing.** The SV backend emits only the ``task`` form (no zero-time
  backdoor flavor).

See also
--------

- :doc:`progseq_design`: how the generators are built, for contributors.
- ``pssc sv-core-path`` / ``c-core-path`` / ``cpp-core-path`` — locate the
  bundled core runtime/seam header(s) for your build.
- :doc:`custom-generator-styles`: restyling one of these backends, or
  adding a target of your own, without forking pssc.
- :doc:`op-model-manifest`: ``--emit-manifest`` describes the API as JSON, so a
  tool never has to parse the generated code.
