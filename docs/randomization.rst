Random values and constraints
=============================

How ``pssc test``, ``pssc run`` and a simulation of a ``pssc build`` image pick
random values: which constraint forms are supported, how ``soft`` constraints
rank, how seeds work, and how to see what a solve did. Both engines
(``--engine py`` and ``--engine c``) follow this page; where they differ it says
so. :doc:`pss-features` lists every constraint form in the standard.

Supported constraints
---------------------

======================================  ==========================================
Form                                    Where
======================================  ==========================================
expression, ``if``/``else``,            type constraints, ``do A with { }``,
``implies``                             activity constraints
``soft e``                              same; also under ``if`` and ``implies``
``dist`` (``:=``, ``:/``, ranges)       same; top level only (``dist`` under
                                        ``if`` is an error naming its line)
``unique { a, b }``                     same; ``a`` may be an array or a slice
``forall (it: A [in h])``               activity constraints
======================================  ==========================================

A form that is not supported is a compile error naming its line; nothing is
dropped silently.

**Soft constraints.** A hard constraint always wins. Between two soft
constraints that conflict, the one kept is:

- the later one over the earlier one;
- one in a derived action or an ``extend`` over one in the base;
- at one traversal, ``with { }`` over an activity constraint over a type
  constraint.

A soft constraint is dropped only when it conflicts.

**Inherited fields.** A derived action that declares a field with the same
name as one in its base gets a second field: the base's constraints and exec
blocks keep using the base's field, and ``super.v`` in the derived action
reads it:

.. code-block:: pss

    action A { rand bit[4] v; constraint v < 8; }
    action B : A {
        rand bit[4] v;             // B's own v; A's v still exists
        constraint v > super.v;    // A's v, which is < 8
    }

Procedural randomize
--------------------

``randomize x with { ... };`` works inside ``exec`` blocks and functions:

.. code-block:: pss

   exec body {
       bit[4] x;
       randomize x with { soft x == 9; x < 4; };
   }

When constraints cannot be met
------------------------------

An unsatisfiable solve fails the test with an error that names the
conflicting constraints by file and line::

    ERROR unsat_f::t_unsat
      b.pss:4:5: no values for traversal '#0' (unsat_f::A) satisfy the constraints
      in force: #0.val > 9; #0.val < 5; with (none); conflicting constraints:
      b.pss:6, b.pss:9

Seeds
-----

``--seed N`` is the run's root seed. Each traversal's seed comes from its
parent's seed and the action's name and position in the activity, so adding
an unrelated action to a scenario leaves the other actions' values unchanged.
Both engines give the same values for the same seed, in and out of
simulation. In simulation, ``+pssvm.seed_mode=stream`` selects the older
positional seeds (see :doc:`simulation`).

Seeing a solve: the ``solve`` trace event
-----------------------------------------

A run recorded with ``--trace all`` (see :doc:`debugging`) holds one ``solve``
event per solve. ``pssc trace show --kind solve`` lists them:

.. code-block:: pss

   action A {
       rand bit[4] val;
       constraint soft val == 7;
   }
   action t_soft : test_a { activity { do A with { val < 5; }; } }

::

    $ pssc test a.pss --trace all
    $ pssc trace show .pssunit/traces/soft_f.t_soft.ndjson --kind solve
         3 #1   solve      -  dropped=[{'file': 'a.pss', 'line': 6, 'text': 'soft #0.val == 7'}]
                              node=1 seed=9507488102788681959 site=#0 softs=1 type=soft_f::A
                              values={'#0.val': 3}

The fields:

``site``, ``node``, ``type``
    the solve: the traversal and the action type solved
``seed``
    the seed the solve used
``values``
    the values chosen
``softs``
    how many soft constraints were in force
``dropped``
    the soft constraints the values break, each with ``file``, ``line`` and
    ``text``

Add ``--json`` for the events as JSON.

Known gaps on the C engine
--------------------------

- ``solve`` events raised in simulation (DPI) reach the bench's trace sink
  without source: they carry the raw keys ``act``, ``cone``, ``enabled`` and
  ``witness`` instead of ``softs`` and ``dropped``.
