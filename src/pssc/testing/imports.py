"""The runner's implementations of ``pssunit_pkg``'s import functions.

Every check and every platform-double call in ``pssunit_pkg`` is an ``import
target function``, implemented here rather than in PSS. That is what lets a
test run on generated code as well as on an engine: the runner supplies the
same functions to whichever one runs it.

An implementation takes the run's :class:`RunState` and the call's arguments
as Python values (``int``, ``bool``, ``str``), already converted from the
engine's representation; the engine adapter does that conversion, not this
module. ::

    st = RunState()
    IMPORTS["pssunit_pkg::check_eq"](st, 3, 4, "")
    st.ledger.n_fail            # 1

A new import in ``pssunit_pkg.pss`` without an implementation here is caught
by :func:`missing`, which the unit tier runs against the shipped package: an
import nothing implements would otherwise read as 0 and pass silently.

The platform-double calls forward to ``RunState.double``, which has the
:class:`Double` shape; a run with no double fails such a call by name.
The double is the platform when it is a ``RegisterFake``, or when it has a
``base(name)`` method (a device model, which may have only some of the rest).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol

__all__ = ["IMPORTS", "PACKAGE", "MOCK_PACKAGE", "PACKAGES", "Ledger",
           "RunState", "Double", "RequireFailed", "SkipRequested", "NoDouble",
           "UnboundImport", "implements", "declared", "missing", "lookup",
           "unbound"]

PACKAGE = "pssunit_pkg"
#: the pssunit library's mock package (its back door and access-log checks)
MOCK_PACKAGE = "pssunit_mock_pkg"
#: the packages whose imports the runner must implement: one with no
#: implementation is an error before the test runs (``unbound``), never 0
#: pssc's own capture plumbing, added after a pssunit library that is not
#: the bundled one (``std_libs/pssc_capture_pkg.pss``)
CAPTURE_PACKAGE = "pssc_capture_pkg"
PACKAGES = (PACKAGE, MOCK_PACKAGE, CAPTURE_PACKAGE)

#: qualified import name -> implementation(state, *args)
IMPORTS: Dict[str, Callable[..., Any]] = {}

#: the ``IMPORTS`` entries for the tool-neutral library, whose declarations
#: live in the pssunit repo (``src/pss/``), not in the bundled copy
NEUTRAL: set = set()


class RequireFailed(Exception):
    """A ``require`` or ``fail`` ended the test; the ledger already has it."""


class SkipRequested(Exception):
    """``skip(reason)`` ended the test, which ends as SKIP with the reason
    (unless a check had already failed)."""


class NoDouble(Exception):
    """A platform-double call in a run that has no double."""


class UnboundImport(Exception):
    """A library import nothing implements on the run's platform."""


@dataclass
class Ledger:
    """What a test asserted: the counts, and each failure's text in order."""

    n_pass: int = 0
    n_fail: int = 0
    failures: List[str] = field(default_factory=list)

    def record(self, ok: bool, what: str) -> None:
        if ok:
            self.n_pass += 1
        else:
            self.n_fail += 1
            self.failures.append(what)


class Double(Protocol):
    """What the import calls need of a platform double.

    Register paths are relative to the fixture ("dma.ch[0].regs.csr").
    ``peek_*`` and ``poke_*`` are the back door: no access, no log entry.
    """

    def base(self, name: str) -> int: ...
    def peek_reg(self, reg: str) -> int: ...
    def peek_field(self, reg: str, field: str) -> int: ...
    def poke_reg(self, reg: str, v: int) -> None: ...
    def poke_field(self, reg: str, field: str, v: int) -> None: ...
    def mem_poke(self, addr: int, data: int, width: int) -> None: ...  # bits
    def mem_peek(self, addr: int, width: int) -> int: ...
    def last_written(self, reg: str, field: str) -> Optional[int]: ...
    def accessed(self, reg: str) -> bool: ...
    def complete_after(self, reg: str, field: str, reads: int) -> None: ...
    def status_sequence(self, reg: str, field: str, v: int) -> None: ...
    def fail_on_access(self, reg: str) -> None: ...
    def poke_field_at(self, index: int, reg: str, field: str, v: int) -> None: ...


@dataclass
class RunState:
    """One test run's state, as the import calls see it."""

    ledger: Ledger = field(default_factory=Ledger)
    double: Optional[Double] = None
    #: check id -> site (the model's ``checks``, from ``check_rewrite``)
    checks: Dict[int, Any] = field(default_factory=dict)
    #: each rewritten check recorded, in order: ``(check id, ok, operands)``
    captured: List[Any] = field(default_factory=list)
    #: a mock's state (``state_get``/``state_set``), for this test
    state: Dict[str, int] = field(default_factory=dict)
    #: ``raise_irq(irq)``: the session's (``vm.Ctx.raise_irq``)
    irq: Optional[Callable[[int], None]] = None
    #: ``schedule_after(delay, name, arg)``: the session's
    #: (``vm.Ctx.schedule_after``)
    schedule: Optional[Callable[[int, str, int], None]] = None
    #: ``expect_write``/``expect_read`` not yet checked: ``(op, reg, field, v)``
    expected: List[Any] = field(default_factory=list)
    #: the bus log index ``check_seq`` matches from: after the last one
    seq_mark: int = 0
    #: check id -> why a ``check_seq`` there failed (its failure card shows it)
    reasons: Dict[int, str] = field(default_factory=dict)
    #: the run's covergroups binned so far (``bin_samples``' report), for
    #: ``check_covered``; None: the engine has no covergroup samples
    covergroups: Optional[Callable[[], Dict[str, Any]]] = None


    def need_double(self, call: str) -> Double:
        if self.double is None:
            raise NoDouble("%s::%s needs a platform double, and this run has none"
                           % (PACKAGE, call))
        return self.double


def _double_method(st: RunState, call: str, name: str):
    """``name`` of the run's double; a platform that is a double only in
    part (a device model with ``base``) fails a call it lacks by name."""
    d = st.need_double(call)
    fn = getattr(d, name, None)
    if fn is None:
        raise NoDouble("%s::%s needs %s(), and platform %s has none"
                       % (PACKAGE, call, name, type(d).__name__))
    return fn


def implements(name: str, package: str = PACKAGE,
               neutral: bool = False) -> Callable:
    """Register the decorated function as the implementation of
    ``package::name``; ``neutral``: for the tool-neutral library only."""
    def deco(fn):
        IMPORTS["%s::%s" % (package, name)] = fn
        if neutral:
            NEUTRAL.add("%s::%s" % (package, name))
        return fn
    return deco


def is_library(qname: str) -> bool:
    """Whether import ``qname`` belongs to the pssunit library."""
    return qname.partition("::")[0] in PACKAGES and "::" in qname


def lookup(qname: str) -> Optional[Callable[..., Any]]:
    """The runner's implementation of import ``qname``: qualified (a lowered
    model's ``imports[...]["qname"]``), or the bare name lowering writes,
    taken as ``pssunit_pkg``'s."""
    if "::" in qname:
        return IMPORTS.get(qname)
    return IMPORTS.get("%s::%s" % (PACKAGE, qname))


def declared(ctx) -> Dict[str, Any]:
    """The library's import functions (``PACKAGES``) a translated context
    declares, by qualified name."""
    out = {}
    for fn in getattr(ctx, "import_functions", None) or []:
        qname = (fn.metadata or {}).get("qualified_name", fn.name)
        if is_library(qname):
            out[qname] = fn
    return out


def missing(ctx) -> List[str]:
    """Declared library imports with no implementation here, sorted."""
    return sorted(q for q in declared(ctx) if q not in IMPORTS)


def unbound(model, platform=None, impls=()) -> List[str]:
    """The library imports of lowered ``model`` that nothing implements: not
    the runner (``IMPORTS``), not a method of ``platform``, not a double
    (``impls``, by qualified or bare name). Sorted, qualified."""
    out = []
    for name, sig in (getattr(model, "imports", None) or {}).items():
        q = (sig or {}).get("qname") or name
        if not is_library(q) or q in IMPORTS:
            continue
        base = q.rpartition("::")[2]
        if q in impls or base in impls or callable(
                getattr(type(platform), base, None)):
            continue
        out.append(q)
    return sorted(out)


def check_bound(model, platform=None, impls=()) -> None:
    """Raise ``UnboundImport`` naming every library import ``unbound``
    finds: it would otherwise return 0, and a check that does nothing
    passes."""
    left = unbound(model, platform, impls)
    if left:
        raise UnboundImport(
            "pssunit library import%s with no implementation on platform %s: "
            "%s" % ("s" if len(left) > 1 else "",
                    type(platform).__name__ if platform is not None else "(none)",
                    ", ".join(left)))


def _what(what: str, default: str) -> str:
    return what or default


# ---- checks ------------------------------------------------------------------

@implements("check")
def _check(st: RunState, e: bool, what: str = "") -> None:
    st.ledger.record(bool(e), _what(what, "check"))


@implements("require")
def _require(st: RunState, e: bool, what: str = "") -> None:
    st.ledger.record(bool(e), _what(what, "require"))
    if not e:
        raise RequireFailed(_what(what, "require"))


def _compare(name: str, op: str, test: Callable[[int, int], bool]) -> None:
    def impl(st: RunState, a: int, b: int, what: str = "") -> None:
        st.ledger.record(test(a, b), _what(what, "%s: %d %s %d" % (name, a, op, b)))
    implements(name)(impl)


_compare("check_eq", "==", lambda a, b: a == b)
_compare("check_ne", "!=", lambda a, b: a != b)
_compare("check_lt", "<", lambda a, b: a < b)
_compare("check_le", "<=", lambda a, b: a <= b)
_compare("check_gt", ">", lambda a, b: a > b)
_compare("check_ge", ">=", lambda a, b: a >= b)


# ---- typed checks (the pssunit library: _s / _u, ranges, bits) ---------------
#
# The host does not see widths: a bc value may arrive as a negative int. An
# ``_u`` operand is taken mod 2**64, an ``_s`` one sign-extended from bit 63,
# and a failure shows both forms.

_M64 = (1 << 64) - 1


def as_u64(v: int) -> int:
    return int(v) & _M64


def as_s64(v: int) -> int:
    v = as_u64(v)
    return v - (1 << 64) if v >> 63 else v


def both(v: int) -> str:
    """``v`` as signed decimal and as unsigned hex: ``-1 (0xffffffffffffffff)``."""
    return "%d (%#x)" % (as_s64(v), as_u64(v))


def _typed_compare(name: str, op: str, test: Callable[[int, int], bool],
                   conv: Callable[[int], int]) -> None:
    def impl(st: RunState, a: int, b: int, what: str = "") -> None:
        a, b = conv(a), conv(b)
        st.ledger.record(test(a, b), _what(what, "%s: %s %s %s"
                                           % (name, both(a), op, both(b))))
    implements(name, neutral=True)(impl)


for _sfx, _conv in (("s", as_s64), ("u", as_u64)):
    for _op, _sym, _test in (("eq", "==", lambda a, b: a == b),
                             ("ne", "!=", lambda a, b: a != b),
                             ("lt", "<", lambda a, b: a < b),
                             ("le", "<=", lambda a, b: a <= b),
                             ("gt", ">", lambda a, b: a > b),
                             ("ge", ">=", lambda a, b: a >= b)):
        _typed_compare("check_%s_%s" % (_op, _sfx), _sym, _test, _conv)

    def _in_range(st: RunState, v: int, lo: int, hi: int, what: str = "",
                  _c=_conv, _n="check_in_range_" + _sfx) -> None:
        v, lo, hi = _c(v), _c(lo), _c(hi)
        st.ledger.record(lo <= v <= hi, _what(what, "%s: %s <= %s <= %s"
                                              % (_n, both(lo), both(v), both(hi))))
    implements("check_in_range_" + _sfx, neutral=True)(_in_range)
del _sfx, _conv, _op, _sym, _test


@implements("check_bits", neutral=True)
def _check_bits(st: RunState, v: int, mask: int, expect: int, what: str = "") -> None:
    v, mask, expect = as_u64(v), as_u64(mask), as_u64(expect)
    st.ledger.record((v & mask) == (expect & mask), _what(
        what, "check_bits: %#x & %#x is %#x, expected %#x"
        % (v, mask, v & mask, expect & mask)))


@implements("check_any_set", neutral=True)
def _check_any_set(st: RunState, v: int, mask: int, what: str = "") -> None:
    v, mask = as_u64(v), as_u64(mask)
    st.ledger.record(v & mask != 0, _what(
        what, "check_any_set: no bit of %#x is set in %#x" % (mask, v)))


@implements("check_none_set", neutral=True)
def _check_none_set(st: RunState, v: int, mask: int, what: str = "") -> None:
    v, mask = as_u64(v), as_u64(mask)
    st.ledger.record(v & mask == 0, _what(
        what, "check_none_set: %#x & %#x is %#x" % (v, mask, v & mask)))


@implements("skip", neutral=True)
def _skip(st: RunState, reason: str = "") -> None:
    raise SkipRequested(reason or "skip()")


@implements("check_reg")
def _check_reg(st: RunState, reg: str, v: int, what: str = "") -> None:
    got = st.need_double("check_reg").peek_reg(reg)
    st.ledger.record(got == v, _what(what, "check_reg: %s == %#x (is %#x)"
                                     % (reg, v, got)))


def _cg_bins(report: Dict[str, Any]):
    """Each counted bin of ``report`` (not default, ignore or illegal):
    ``(<covergroup>.<point>.<bin>, hits, at_least)``, as ``pssc cov gaps``
    names them."""
    for name, g in report.items():
        for key in ("coverpoints", "crosses"):
            for pn, p in g.get(key, {}).items():
                at_least = max(1, int((p.get("options") or {}).get("at_least", 1)))
                for b, n in p["bins"].items():
                    if b not in p.get("kinds", {}):
                        yield "%s.%s.%s" % (name, pn, b), n, at_least


@implements("check_covered")
def _check_covered(st: RunState, bin: str, what: str = "") -> None:
    if st.covergroups is None:
        raise NoDouble("%s::check_covered needs covergroup samples, and this "
                       "engine has none (run on the Python VM)" % PACKAGE)
    bins = list(_cg_bins(st.covergroups()))
    hit = [b for b in bins if b[0] == bin] or \
        [b for b in bins if b[0].endswith("::" + bin)]
    if len(hit) != 1:
        why = "no such covergroup bin" if not hit else "ambiguous: %s" % \
            ", ".join(b[0] for b in hit)
        st.ledger.record(False, _what(what, "check_covered: %s (%s)" % (bin, why)))
        return
    name, n, at_least = hit[0]
    st.ledger.record(n >= at_least, _what(
        what, "check_covered: %s hit %d of %d" % (name, n, at_least)))


@implements("check_field")
def _check_field(st: RunState, reg: str, fld: str, v: int, what: str = "") -> None:
    got = st.need_double("check_field").peek_field(reg, fld)
    st.ledger.record(got == v, _what(what, "check_field: %s.%s == %#x (is %#x)"
                                     % (reg, fld, v, got)))


@implements("check_written")
def _check_written(st: RunState, reg: str, fld: str, v: int, what: str = "") -> None:
    got = st.need_double("check_written").last_written(reg, fld)
    shown = "never written" if got is None else "last wrote %#x" % got
    st.ledger.record(got == v, _what(what, "check_written: %s.%s == %#x (%s)"
                                     % (reg, fld, v, shown)))


@implements("check_not_accessed")
def _check_not_accessed(st: RunState, reg: str, what: str = "") -> None:
    hit = st.need_double("check_not_accessed").accessed(reg)
    st.ledger.record(not hit, _what(what, "check_not_accessed: %s" % reg))


# ---- expected sequences (opt-in) ---------------------------------------------

@implements("expect_write")
def _expect_write(st: RunState, reg: str, fld: str, v: int) -> None:
    d = st.need_double("expect_write")
    d._field(reg, fld) if fld else d._rid(reg)        # a bad name fails here
    st.expected.append(("write", reg, fld, v))


@implements("expect_read")
def _expect_read(st: RunState, reg: str) -> None:
    st.need_double("expect_read")._rid(reg)
    st.expected.append(("read", reg, "", None))


def _shown(e) -> str:
    op, reg, fld, v = e
    if isinstance(reg, int):                    # by handle (pssunit_mock_pkg)
        return "read %#x" % reg if op == "read" else \
            "write %#x & %#x == %#x" % (reg, fld, v & fld)
    if op == "read":
        return "read %s" % reg
    return "write %s%s == %#x" % (reg, "." + fld if fld else "", v)


def _matches(d, e, acc) -> bool:
    op, reg, fld, v = e
    if isinstance(reg, int):                    # by handle: (op, addr, mask, v)
        return acc["op"] == op and acc["addr"] == reg and (
            op == "read" or acc["data"] & fld == v & fld)
    if acc["op"] != op or acc["reg"] != reg:
        return False
    if op == "read":
        return True
    if not fld:
        return acc["data"] == v
    f = d._field(reg, fld)
    return (acc["data"] >> f["lsb"]) & ((1 << f["width"]) - 1) == v


def _seq(st: RunState, call: str, strict: bool, what: str) -> None:
    d = st.need_double(call)
    want, st.expected = st.expected, []
    log, st.seq_mark = d.bus[st.seq_mark:], len(d.bus)
    i, k, extra = 0, 0, None
    while i < len(want) and k < len(log):
        if _matches(d, want[i], log[k]):
            i += 1
        elif strict and extra is None:
            extra = k
        k += 1
    if strict and extra is None and k < len(log):
        extra = k
    seen = ", ".join("%s %s" % (a["op"], a["reg"] or "%#x" % a["addr"])
                     for a in log) or "none"
    if i < len(want):
        st.ledger.record(False, _what(what, "%s: expected access %d (%s) did "
                                      "not happen; accesses: %s"
                                      % (call, i + 1, _shown(want[i]), seen)))
    elif extra is not None:
        st.ledger.record(False, _what(what, "%s: unexpected access %d (%s %s); "
                                      "accesses: %s" % (call, extra + 1,
                                      log[extra]["op"], log[extra]["reg"] or "%#x" % log[extra]["addr"], seen)))
    else:
        st.ledger.record(True, _what(what, call))


@implements("check_seq")
def _check_seq(st: RunState, what: str = "") -> None:
    _seq(st, "check_seq", False, what)


@implements("check_seq_strict")
def _check_seq_strict(st: RunState, what: str = "") -> None:
    _seq(st, "check_seq_strict", True, what)


def unchecked(st: RunState) -> None:
    """At the end of a test: expectations no ``check_seq`` checked fail."""
    if st.expected:
        st.ledger.record(False, "%d expected access(es) never checked, from "
                         "%s: call check_seq" % (len(st.expected),
                                                 _shown(st.expected[0])))
        st.expected = []


@implements("fail")
def _fail(st: RunState, msg: str) -> None:
    st.ledger.record(False, msg)
    raise RequireFailed(msg)


# ---- captured checks (check_rewrite) -----------------------------------------

_SITE_CALL = {"check_reg": "check_reg", "check_field": "check_field",
              "check_written": "check_written",
              "check_not_accessed": "check_not_accessed",
              "check_seq": "check_seq", "check_seq_strict": "check_seq_strict",
              "check_covered": "check_covered"}


@implements("check_capture", CAPTURE_PACKAGE, neutral=True)
@implements("check_capture")
def _check_capture(st: RunState, cid: int, ok: bool, n: int = 0,
                   *vals: int) -> None:
    """Record rewritten check ``cid``, whose first ``n`` operands are
    ``vals`` (2 of them in the bundled library's form, 4 in pssc's
    ``pssc_capture_pkg``). A register check, and any check of a library
    other than the bundled one (``site.qname``), is decided here by the
    check's implementation; the others by the model."""
    ops = list(vals[:n])
    site = st.checks.get(cid)
    if site is None:
        st.captured.append((cid, bool(ok), ops))
        st.ledger.record(bool(ok), "check #%d" % cid)
        return
    if getattr(site, "qname", None):
        n_fail = st.ledger.n_fail
        try:
            IMPORTS[site.qname](st, *site.strings, *ops, site.what)
        finally:
            ok = st.ledger.n_fail == n_fail
            st.captured.append((cid, ok, ops))
            if not ok:
                st.reasons[cid] = st.ledger.failures[-1]
        return
    if site.kind in _SITE_CALL:
        n_fail = st.ledger.n_fail
        try:
            IMPORTS["%s::%s" % (PACKAGE, site.kind)](
                st, *site.strings, *ops[:1], site.what)
        finally:
            ok = st.ledger.n_fail == n_fail
            st.captured.append((cid, ok, ops))
            if not ok and site.kind.startswith(("check_seq", "check_covered")):
                st.reasons[cid] = st.ledger.failures[-1]
        return
    st.captured.append((cid, bool(ok) and site.kind != "fail", ops))
    if site.kind == "fail":
        _fail(st, site.what)
    what = site.what or "%s: %s" % (site.kind, " ".join(
        "%s=%d" % (o.text, v) for o, v in zip(site.operands, ops)) or site.text)
    st.ledger.record(bool(ok), what)
    if site.stops and not ok:
        raise RequireFailed(what)


# ---- the pssunit library's mock (pssunit_mock_pkg) ---------------------------
#
# The back door (peekN/pokeN) and the access-log checks, by address handle:
# the handle's value is the register's address. They need the register fake
# (``--platform fake``), whose bus log holds the front-door accesses.

def _fake(st: RunState, call: str):
    d = st.need_double(call)
    for m in ("back_peek", "back_poke", "bus"):
        if not hasattr(d, m):
            raise NoDouble("%s::%s needs the register fake (--platform fake); "
                           "platform %s is not one" % (MOCK_PACKAGE, call,
                                                       type(d).__name__))
    return d


def _back_door(n: int) -> None:
    def peek(st: RunState, h: int) -> int:
        return _fake(st, "peek%d" % n).back_peek(as_u64(h), n)

    def poke(st: RunState, h: int, mask: int, val: int) -> None:
        _fake(st, "poke%d" % n).back_poke(as_u64(h), as_u64(mask),
                                          as_u64(val), n)
    implements("peek%d" % n, MOCK_PACKAGE, neutral=True)(peek)
    implements("poke%d" % n, MOCK_PACKAGE, neutral=True)(poke)


for _n in (8, 16, 32, 64):
    _back_door(_n)
del _n


@implements("check_written", MOCK_PACKAGE, neutral=True)
def _h_check_written(st: RunState, h: int, mask: int, v: int, what: str = "") -> None:
    addr, mask, v = as_u64(h), as_u64(mask), as_u64(v)
    writes = [a["data"] for a in _fake(st, "check_written").bus
              if a["op"] == "write" and a["addr"] == addr]
    shown = ", ".join("%#x" % d for d in writes) or "never written"
    st.ledger.record(any(d & mask == v & mask for d in writes), _what(
        what, "check_written: %#x & %#x == %#x (writes: %s)"
        % (addr, mask, v & mask, shown)))


@implements("check_not_accessed", MOCK_PACKAGE, neutral=True)
def _h_check_not_accessed(st: RunState, h: int, what: str = "") -> None:
    addr = as_u64(h)
    hits = [a["op"] for a in _fake(st, "check_not_accessed").bus
            if a["addr"] == addr]
    st.ledger.record(not hits, _what(what, "check_not_accessed: %#x (%d access(es))"
                                     % (addr, len(hits))))


@implements("expect_write", MOCK_PACKAGE, neutral=True)
def _h_expect_write(st: RunState, h: int, mask: int, v: int) -> None:
    _fake(st, "expect_write")
    st.expected.append(("write", as_u64(h), as_u64(mask), as_u64(v)))


@implements("expect_read", MOCK_PACKAGE, neutral=True)
def _h_expect_read(st: RunState, h: int) -> None:
    _fake(st, "expect_read")
    st.expected.append(("read", as_u64(h), None, None))


@implements("check_seq", MOCK_PACKAGE, neutral=True)
def _h_check_seq(st: RunState, what: str = "") -> None:
    _seq(st, "check_seq", False, what)


@implements("check_seq_strict", MOCK_PACKAGE, neutral=True)
def _h_check_seq_strict(st: RunState, what: str = "") -> None:
    _seq(st, "check_seq_strict", True, what)


# ---- the platform double -----------------------------------------------------

def _forward(name: str) -> None:
    def impl(st: RunState, *args):
        return _double_method(st, name, name)(*args)
    implements(name)(impl)


for _name in ("base", "poke_reg", "poke_field",
              "complete_after", "status_sequence", "fail_on_access",
              "poke_field_at"):
    _forward(_name)
del _name


# PSS gives the back door's size in bytes; the register fake takes bits
@implements("mem_poke")
def _mem_poke(st: RunState, addr: int, data: int, size: int = 4) -> None:
    _double_method(st, "mem_poke", "mem_poke")(addr, data, 8 * size)


@implements("mem_peek")
def _mem_peek(st: RunState, addr: int, size: int = 4) -> int:
    return _double_method(st, "mem_peek", "mem_peek")(addr, 8 * size)


@implements("double_call")
def _double_call(st: RunState, cid: int, v: int = 0, lead: int = 0) -> int:
    """A rewritten platform-double call (check_rewrite ``DOUBLES``): its
    register names are in site ``cid``; ``lead`` is a ``LEADS`` call's
    leading scalar."""
    site = st.checks[cid]
    has_v = site.kind not in ("base", "fail_on_access", "state_get",
                              "expect_read")
    from .check_rewrite import LEADS

    r = IMPORTS["%s::%s" % (PACKAGE, site.kind)](
        st, *([lead] if site.kind in LEADS else []), *site.strings,
        *([v] if has_v else []))
    return int(r or 0)


@implements("state_get")
def _state_get(st: RunState, key: str) -> int:
    return st.state.get(key, 0)


@implements("state_set")
def _state_set(st: RunState, key: str, v: int) -> None:
    st.state[key] = v


@implements("raise_irq")
def _raise_irq(st: RunState, irq: int = 0) -> None:
    if st.irq is None:
        raise NoDouble("%s::raise_irq needs a session to raise it in" % PACKAGE)
    st.irq(irq)


@implements("schedule_after")
def _schedule_after(st: RunState, delay: int, name: str, arg: int) -> None:
    if st.schedule is None:
        raise NoDouble("%s::schedule_after needs a session to run hooks in"
                       % PACKAGE)
    st.schedule(delay, name, arg)


@implements("double_handle")
def _double_handle(st: RunState, cid: int) -> int:
    return _double_call(st, cid)
