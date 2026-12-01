"""Generate a power-state model: D domains, levels 0..L, d1 <= d0 and every
other domain <= d1; the target every domain at T (D*T steps from all-0).

  python gen_power.py D L T {generic|per_domain} > model.pss
"""
import sys

D, L, T, style = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
w = max(1, L.bit_length())
fields = " ".join("rand bit[%d] d%d;" % (w, k) for k in range(D))
inv = ["d%d <= %d" % (k, L) for k in range(D)]
inv += ["d1 <= d0"] if D > 1 else []
inv += ["d%d <= d1" % k for k in range(2, D)]
init = " && ".join("d%d == 0" % k for k in range(D))
tgt = " && ".join("i.d%d == %d" % (k, T) for k in range(D))
fmt = ", ".join("o.d%d" % k for k in range(D))
pct = " ".join(["%d"] * D)


def move(k, up):
    same = "; ".join("o.d%d == i.d%d" % (j, j) for j in range(D) if j != k)
    ch = ("o.d%d == i.d%d + 1" if up else "o.d%d + 1 == i.d%d") % (k, k)
    return (same + "; " if same else "") + ch


if style == "generic":
    db = max(1, (D - 1).bit_length())
    writers = ["""  action transition {
    input  pwr_s i;
    output pwr_s o;
    rand bit[%d] dom;
    rand bit up;
    constraint dom < %d;
%s
    exec body { message(NONE, "step %s", %s); }
  }""" % (db, D, "\n".join("    constraint (dom == %d && up == %d) -> { %s; }" % (k, u, move(k, u))
                             for k in range(D) for u in (1, 0)), pct, fmt)]
else:
    writers = ["""  action d%d_%s {
    input  pwr_s i;
    output pwr_s o;
    constraint { %s; }
    exec body { message(NONE, "step %s", %s); }
  }""" % (k, "up" if u else "down", move(k, u), pct, fmt) for k in range(D) for u in (1, 0)]

print("""import std_pkg::*;
component pss_top {
  state pwr_s {
    %s
    constraint %s;
    constraint initial -> (%s);
  }
  pool pwr_s pp;
  bind pp *;
%s
  action reach {
    input pwr_s i;
    constraint %s;
    exec body { message(NONE, "reached %s", %s); }
  }
  action T { activity { do reach; } }
}""" % (fields, " && ".join(inv), init, "\n".join(writers), tgt, pct,
        ", ".join("i.d%d" % k for k in range(D))))
