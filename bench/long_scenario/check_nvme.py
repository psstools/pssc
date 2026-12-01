#!/usr/bin/env python3
"""Check a run log of nvme_q.pss against what each export's constraints say.

    python check_nvme.py LOG EXPORT [QD]

Prints ``PASS n=<commands>`` or ``FAIL: <first violation>`` (bench_bc
``--check`` takes the last line containing PASS). The checker is written
from the model's text, not from pssc: it is what the run is held to.
"""
import re
import sys

_KV = re.compile(r"(\w+)=(\d+)")
FLUSH, WRITE, READ = 0, 1, 2


def _lines(path):
    with open(path) as f:
        for ln in f:
            ln = ln.strip()
            if not ln or " " not in ln:
                continue
            tag, rest = ln.split(" ", 1)
            yield tag, {k: int(v) for k, v in _KV.findall(rest)}


def _sqe(c):
    if not 1 <= c["ns"] <= 4:
        return "nsid %d" % c["ns"]
    if c["nlb"] >= 64:
        return "nlb %d" % c["nlb"]
    if c["slba"] + c["nlb"] >= 0x100000:
        return "slba+nlb %d" % (c["slba"] + c["nlb"])
    if c["opc"] == FLUSH and (c["slba"] or c["nlb"]):
        return "flush with blocks"
    return None


def check(path, export, qd):
    recs = list(_lines(path))
    cmds = [c for t, c in recs if t == "CMD"]
    n = len(cmds) + sum(1 for t, _ in recs if t in ("RD", "WR"))
    if export == "io_queued":
        sq = None
        for t, c in recs:
            if t == "SQ":
                sq = c
            elif t == "CMD":
                if sq is None or c["q"] != sq["q"] or c["ns"] != sq["ns"]:
                    return "CMD %r outside its queue %r" % (c, sq)
                if c["opc"] != FLUSH and not (sq["lo"] <= c["slba"]
                                              and c["slba"] + c["nlb"] < sq["hi"]):
                    return "CMD %r outside window %r" % (c, sq)
            elif t == "DB" and c["tail"] != qd:
                return "doorbell tail %d" % c["tail"]
    elif export == "io_pair":
        for w, r in zip(cmds[0::2], cmds[1::2]):
            if (w["opc"], r["opc"]) != (WRITE, READ) or r["ns"] != w["ns"] \
                    or r["slba"] != w["slba"] or r["nlb"] > w["nlb"] or r["q"] != w["q"]:
                return "pair %r %r" % (w, r)
    elif export == "io_window":
        for k in range(0, len(cmds), 8):
            win = cmds[k:k + 8]
            for a, b in zip(win, win[1:]):
                if b["q"] != win[0]["q"] or b["slba"] <= a["slba"] + a["nlb"]:
                    return "window at %d: %r then %r" % (k, a, b)
            if any(c["opc"] == FLUSH for c in win):
                return "flush in window at %d" % k
    elif export == "io_sq":
        attrs = {}                   # a pool instance's attributes never change
        for c in cmds:
            if not (16 <= c["dep"] <= 1024 and 1 <= c["q"] <= 64) or c["cid"] >= c["dep"]:
                return "CMD %r against its queue" % c
            if attrs.setdefault(c["sq"], (c["q"], c["dep"])) != (c["q"], c["dep"]):
                return "queue %d changed: %r then %r" % (c["sq"], attrs[c["sq"]], c)
    elif export == "io_readback":
        written = []
        for t, c in recs:
            if t == "WR":
                written.append(c)
            elif t == "RD":
                if not any(w["ns"] == c["ns"] and w["slba"] == c["slba"]
                           and c["nlb"] <= w["nlb"] for w in written):
                    return "RD %r reads nothing written before it" % c
    elif export == "io_ready":
        en = [c for t, c in recs if t == "EN"]
        if len(en) != 1 or recs[0][0] != "EN" or en[0]["mps"] >= 4:
            return "enable %r" % en
        page = 4096 << en[0]["mps"]
        for c in cmds:
            if c["prp"] % page:
                return "prp %d not on a %d-byte page" % (c["prp"], page)
    if export != "io_ready":
        for c in cmds:
            e = _sqe(c)
            if e:
                return "CMD %r: %s" % (c, e)
    if n == 0:
        return "no commands"
    return None


def main():
    path, export = sys.argv[1], sys.argv[2]
    qd = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    err = check(path, export, qd)
    print("FAIL: %s" % err if err else "PASS n=%d" % sum(
        1 for t, _ in _lines(path) if t in ("CMD", "RD", "WR")))
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
