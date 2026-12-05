Hosting an image from Python
============================

``pssc.pssvm`` runs a ``pssc build --image`` image from Python with no
simulator and no generated code. It is the Python face of the VM, as
``pssvm_pkg`` is SystemVerilog's (:doc:`simulation`).

.. code-block:: python

   from pssc import pssvm

   class Platform:
       """Any object: a method per import, named as the import."""
       def wait_done(self, ch): ...
       def read32(self, addr): return 0
       def write32(self, addr, data): ...

   vm = pssvm.load("dma.zbc", seed=1)
   dma = vm.create(Platform(), 0x1000)     # constructor arguments follow
   dma.irq(2)                              # an exported function
   dma.xfer_a(sz=64)                       # an exported action
   dma.traverse("xfer_a", sz=8, src=0x40)  # with a field override

Names, not types
----------------

Everything is found by name at run time, from the image:

* **The root's methods are its exports**: each exported global function
  (``export target function f;``) and each exported action, by its short
  name (qualified, ``pkg__name``, when two would clash). An action takes its
  export's parameters, by position or name; any other keyword is a field
  override, fixed to that value in the traversal (value text is parsed by the
  field's type), and ``comp="ch[1]"`` runs it under that instance.
  ``call(name, ...)`` and ``traverse(name, ...)`` take the PSS name.
* **The platform is duck-typed.** An import is served by the method of the
  platform object named as the import; memory by ``read8``..``read64`` and
  ``write8``..``write64``. That is the shape of op-model-py's
  ``<Root>ImportApi``, so one platform class serves the VM and the generated
  Python model alike.
* **A missing method is refused at** ``create``, naming every import and
  memory width the root can reach that the platform lacks -- not at the first
  call that needs it.

``vm.roots``, ``vm.actions()`` and ``vm.functions()`` list what the image
offers; ``vm.create(..., root="uart_c")`` picks another root candidate.
One root at a time: ``release()`` it before creating the next.

Async
-----

``pssvm.load(image, await_style="async")`` makes every export a coroutine
function. A target import or memory method of the platform may then be
``async def``; a solve import stays a plain function, since it runs inside a
solve. Requests overlap as they do in simulation: an executor's memory
accesses reach the platform in issue order, and imports run concurrently.
``create(..., wait_time=f)`` gives a PSS wait the host's clock (``f(ticks)``,
awaited if it is a coroutine); without one, a wait passes at once.

Engines
-------

``load(image, engine=...)`` picks the engine; the ``Vm`` and its root are the
same for each, so one test can run on all three and compare:

``py`` (default)
   The Python VM: every feature on this page.
``gen-py``
   The op-model-py package generated from the same model, passed as
   ``module=``: the imported package, or the path of its folder or of a file
   inside it (a ``--py-layout module`` file works too). It has no solver, so
   overrides and ``comp=`` are refused.
``c``
   The C engine. It lags the Python VM: the image's own root, built with no
   constructor arguments, and no overrides, ``comp=`` or async.

Types for a type checker: ``pssc py-api``
-----------------------------------------

The dynamic API needs no generated code. For a type checker,
``pssc py-api IMAGE -o dma_api.py`` writes a module of types only: each enum
the API names (an ``IntEnum``, so an ``int`` at run time), a ``Protocol`` for
the platform (``DmaImportApi``) and one for the root (``Dma``), and a typed
factory that only casts ``vm.create``:

.. code-block:: python

   from dma_api import create_dma_c
   dma = create_dma_c(pssvm.load("dma.zbc"), Platform(), 0x1000)
   n: int = dma.chan_mask(3)

The factory passes the import API the platform serves (``IMPORT_HASH_DMA``,
and ``IMPORTS_DMA``: each import's signature hash by qualified name) and the
signature hash of each action and constructor it types. An image that
declares an import the platform does not serve, or serves with another
signature, or that renames or changes a typed action, is refused at
``create`` with a message naming each, rather than misbehaving. An image
that adds actions, or declares fewer imports, still loads; run its actions
by name (``root.traverse``). ``DmaImportApi`` lists every import the image
declares, reachable or not.

``--py-await async`` types the async form.
