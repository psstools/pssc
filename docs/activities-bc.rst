How activities are scheduled
============================

Some activity statements leave a choice open: ``schedule``,
``join_select``/``join_branch``, streams, scheduling constraints and
``select``. This page says how ``pssc test``, ``pssc run`` and a simulation of a
``pssc build`` image make that choice, which actions they add by inference, and
how to see what a run decided.

The compiler works out which orders are legal, and the run picks one from the
seed. The same seed gives the same order on both engines: ``--engine py`` (the
default) and ``--engine c``. Where the C engine differs, this page says so; it
was checked with the engine that pssc 0.8.0 installs (zuspec-rt-eng 0.3.1).

This page does not apply to ``pssc compile --target sv``; see
:doc:`pss_to_sv` for that.

``schedule``
------------

Members of a ``schedule`` that do not interact run as branches of a
``parallel``. Members that do interact are ordered:

- A member that outputs a buffer type another member inputs runs first
  (producer before consumer).
- Two members that use the same state type, or claim the same resource type
  where at least one claim is ``lock``, run one after the other, in either
  order.

When a group of interacting members has more than one legal order, the run
picks one of them from the seed (at most 24 orders are considered per group;
above that a fixed sample of 24 is used). Different seeds exercise different
orders. Running members one after the other is always legal (LRM 11.3.5), so
two lockers of a one-instance pool both run instead of failing.

A cycle (A feeds B and B feeds A) is a compile error at the schedule.

``join_select`` and ``join_branch``
-----------------------------------

.. code-block:: pss

   parallel join_select(2) { do A; do B; do C; }
   parallel join_branch(L1) { L1: do A; do B; }

``join_select(n)`` waits for ``n`` branches drawn from the seed;
``join_branch`` waits for the named branches (labels or traversed handles; an
unknown name is a compile error). Branches that are not joined run on: they are
not cancelled. ``n`` of 0 joins none; ``n`` at or above the branch count joins
all. A ``parallel`` with more than 32 branches cannot use these joins.

**C engine:** these joins are refused ("image not runnable: unsupported
operation"); run them with ``--engine py``.

Streams
-------

A stream object is passed between two actions that run at the same time. A
stream output and input are paired when:

- they are bound with ``bind``, or
- they are unbound, in the same ``parallel`` or ``schedule``, reach the same
  pool and have the same type; outputs and inputs pair in source order, and
  their counts must match.

Each end of a ``bind`` must be a direct branch of the same ``parallel`` or
``schedule``; otherwise it is a compile error. A stream end with no partner in
the activity (for example ``do send;`` alone in a sequence) gets one inferred:
pssc picks an action that can take the other end, starts it together with the
action, and the action ends only when its partner has. If no action can be the
partner, or the partner would need a stream partner of its own, that is a
compile error. Paired actions get equal stream fields. In a ``schedule`` the two
ends always run together; if they also interact through a buffer, state or lock,
that is a compile error.

Scheduling constraints
----------------------

.. code-block:: pss

   activity {
       schedule { a: do A; b: do B; }
       constraint sequence { b, a };
   }

``constraint sequence { ... }`` orders the named members (here B runs before
A); ``constraint parallel { ... }`` makes them start together. Targets are member labels or
traversed handles. A ``parallel`` constraint over members that must be ordered
(they interact, or are in an ordered group) is a compile error, as is a
scheduling constraint that no ``schedule`` uses. They may be written in the
activity or in the action body, before or after the activity; in the body they
need an activity to order. One that names sub-actions of a compound
(``constraint sequence { s1.a, s2.b }``) is not supported yet (a compile error
naming the line).

``select`` branches that can never run
--------------------------------------

The compiler drops a ``select`` branch that can never run, so the run never
draws it:

- a traversal in it has a buffer input that no action type in the model
  outputs, or
- it is in a branch of a ``parallel`` and its locks, together with the other
  branches' locks, need more instances than the pool has.

If no branch can run and the ``select`` is not allowed to choose none, that is
a compile error at the ``select`` naming the reason. A branch whose producer
type exists but is not traversed is kept, and its producer is inferred (see
`Inference`_). When the ``select`` is reached, the run also skips a branch
whose first action can neither use an object already produced nor have a
producer inferred; if every branch is skipped and the ``select`` may not choose
none, the run fails with "select: no branch can run", naming each branch.

Inference
---------

An action may need an object that nothing in the activity provides:

.. code-block:: pss

   action t { activity { do C; } }   // C inputs a buffer; no action in t outputs it

pssc then adds an action the activity does not name, an *inferred* action, as
the LRM requires (section 14.1):

- **Buffers:** an action that outputs the buffer type into C's pool runs before
  C. If that action has buffer inputs of its own, their producers are inferred
  too, giving a chain (source, transform, ..., C).
- **State:** when C needs a state value the pool's current object does not
  have (for example ``i.s == 5``), an action that writes the state runs first.
- **Streams:** a stream end with no partner gets a partner action, started
  together with it (see `Streams`_).

An object the activity has already produced is used first; inference happens
only when none fits. Which action is inferred, when several could be, comes
from the seed, so different seeds exercise different producers. If the
chosen producer's output still does not satisfy C's constraints, the next
candidate is tried; when none is left, the run fails naming the candidates it
tried. The producer's fields are solved together with C's constraints, so an
inferred object fits its consumer.

Limits and errors:

- A chain is at most 8 inferred actions deep, and one input has at most 32
  candidate actions in its whole chain; an action already in the chain is not
  used again. When the producers that exist can only feed each other, or need
  a longer chain, that is a compile error at the traversal: "no inference
  chain can feed input 'i' of 'C': its producers (X, Y) need each other or a
  chain deeper than 8 actions (18.2)".
- Nothing is inferred inside an ``atomic`` block (LRM 11.3.7). pssc runs the
  producers the block's actions need just before the block; one that cannot
  run there fails with "no action is inferred inside an atomic block (11.3.7)".
- A candidate whose ``lock`` on a resource cannot be granted is skipped, so a
  resource held by the activity can prevent inference.

**Seeing why an action ran.** An inferred action carries the id of the action
it was inferred for:

- in the run trace (``+pssvm.trace`` in simulation), its start record has
  ``inferred_for``;
- in the debugger (``pssc dbg``, and VS Code), its thread is named
  ``src (inferred for t#0.#0#0)``;
- in a simulation failure's attribution line, an in-flight inferred action is
  labelled "inferred for" its consumer;
- in ``--plan-out``, it is an ordinary occurrence whose output is in ``flow``
  with the consumer as reader.

**C engine:** buffer and state producers are inferred as above. An inferred
stream partner is refused ("action inference (an inferred stream partner) is not
supported by the C engine yet"); run such a test with ``--engine py``.

Seeing what a run decided: ``--plan-out``
-----------------------------------------

.. code-block:: console

   $ pssc test tests/ --engine py --plan-out plans

writes ``plans/<test-id>.plan.json`` for each test: the realised plan of that
run. It holds:

- ``occurrences``: each action that ran, with its site, type, component
  instance, fields and start/end ticks;
- ``flow``: each buffer, state or stream object, its producer, consumers and
  field values;
- ``resources``: each resource instance and the claims on it (``lock`` or not);
- ``order``: pairs ``[a, b]`` where ``a`` ended before ``b`` started (reduced:
  implied pairs are left out);
- ``control``: the outcome of each ``select`` (branch index), ``if`` (true for
  the then branch) and ``repeat`` (iterations).

The schema is ``checker/schema/plan-1.0.json`` in the PSS test corpus
(``pss-corpus``). The plan is recorded by the run itself, so it is not an
independent prediction of the run; it lets a checker judge the decisions apart
from the trace.

Limits: ``if``/``repeat`` outcomes are recorded only for models with a solve
cone; a ``repeat`` of zero iterations has no record; pairs joined with ``bind``
have no pool. ``--plan-out`` needs ``--engine py``; with ``--engine c`` it is an
error.

C engine summary
----------------

==================================  ==========================
Feature                             ``--engine c``
==================================  ==========================
``schedule``, scheduling            runs
constraints, streams
``select`` with dead branches       runs
``join_select``/``join_branch``     refused
inferred buffer or state producer   runs
inferred stream partner             refused
``--plan-out``                      refused
==================================  ==========================
