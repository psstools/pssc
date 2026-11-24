"""Test traces (P2.10a): a run's events, as NDJSON, with source lines.

A :class:`TraceWriter` is a be-bc trace sink: give it to a Session
(``events=w, watch=w.watch``) and it writes one JSON line per event to a
text stream. The format is be-bc's canonical JSONL, version 2
(``zuspec.be.bc.trace.schema``): a header line (``{"zbc_trace": 2}``, here
with the test's name and seed added), then one event per line, so
``schema.parse`` reads a trace back. Each event that has a source
reference also gets its ``file`` and ``line`` (from the model's source
table), so a trace can be read without the model that wrote it.

With ``--cov`` the session's one events sink is the ``Coverage``; it passes
every event on to the trace (``Coverage.forward``), and the session
watches what both need (:func:`session_sink`).

The writer lives in be-bc (``zuspec.be.bc.trace.writer``, F1.12); pssc keeps
``--trace``'s default directory.
"""

from __future__ import annotations

import os

from zuspec.be.bc.trace.writer import (  # noqa: F401 -- re-exported
    TraceWriter, _dumps, decode_access, session_sink, trace_path)


#: ``--trace``'s directory, unless ``--trace-dir`` says otherwise.
TRACE_DIR = os.path.join(".pssunit", "traces")
