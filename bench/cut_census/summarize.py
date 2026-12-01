"""Summarize census.jsonl -> text tables. Usage: summarize.py census.jsonl"""
import collections, json, statistics, sys

recs = [json.loads(l) for l in open(sys.argv[1])]
rows = []
errs = collections.Counter()
for r in recs:
    if "error" in r:
        errs[r.get("kind", "?")] += 1
        continue
    for exp, t in r["trees"].items():
        if "error" in t:
            errs["tree"] += 1
            continue
        rows.append((r, exp, t))

# dedupe const sweeps: keep largest const per (id, export) for distribution
key = {}
for r, exp, t in rows:
    k = (r["id"], exp)
    key[k] = (r, exp, t)
uniq = list(key.values())
print("records:", len(recs), "lowered trees:", len(rows), "unique model/exports:", len(uniq),
      "errors by kind:", dict(errs))

def bucket(n):
    return "0 (no cone)" if n == 0 else "1" if n == 1 else "2-5" if n <= 5 else "6-20" if n <= 20 else ">20"

for kind in ("corpus", "bench", "perf", None):
    sel = [u for u in uniq if kind is None or u[0]["kind"] == kind]
    if not sel:
        continue
    b = collections.Counter(bucket(t["max_cone_nodes"]) for _, _, t in sel)
    tn = [t["tree_nodes"] for _, _, t in sel]
    print("\n== %s: %d model/exports" % (kind or "ALL", len(sel)))
    print("  max-cone-nodes buckets:", {k: b[k] for k in ("0 (no cone)", "1", "2-5", "6-20", ">20")})
    print("  tree nodes: mean %.1f max %d; cones/tree mean %.2f; nodes alone total %d of %d"
          % (statistics.mean(tn), max(tn), statistics.mean(t["n_cones"] for _, _, t in sel),
             sum(t["alone"] for _, _, t in sel), sum(tn)))
    allc = [c for _, _, t in sel for c in t["cones"]]
    if allc:
        print("  cones: %d; nodes/cone mean %.2f max %d; vars/cone mean %.1f max %d; constraints/cone mean %.1f max %d"
              % (len(allc), statistics.mean(c["nodes"] for c in allc), max(c["nodes"] for c in allc),
                 statistics.mean(c["vars"] for c in allc), max(c["vars"] for c in allc),
                 statistics.mean(c["constraints"] for c in allc), max(c["constraints"] for c in allc)))
    # coupling causes: count multi-node cones in which each cause appears (cross-node)
    cc = collections.Counter()
    ccn = collections.Counter()
    multi = [c for c in allc if c["nodes"] > 1]
    for c in multi:
        for k, v in c["cross_cause"].items():
            cc[k] += 1
            ccn[k] += v
    print("  multi-node cones: %d; cross-node cause (cones containing it / constraints):" % len(multi))
    for k, v in cc.most_common():
        print("     %-36s %4d cones %6d cons" % (k, v, ccn[k]))
    # single-node cones: why a cone at all
    sc = collections.Counter()
    for c in allc:
        if c["nodes"] == 1:
            ks = sorted(k for k in c["all_cause"] if not k.startswith("type-constraint"))
            sc[",".join(ks) or "needs_cone(default/disable)"] += 1
    print("  single-node cones, non-TYPE content:", dict(sc.most_common(8)))

print("\n== per model/export (unique), sorted by max cone nodes")
print("%-55s %-14s %5s %5s %5s %5s %5s %6s" % ("model", "export", "nodes", "cones", "alone", "maxN", "meanN", "maxV"))
for r, exp, t in sorted(uniq, key=lambda u: -u[2]["max_cone_nodes"]):
    cs = t["cones"]
    mean = statistics.mean(c["nodes"] for c in cs) if cs else 0
    print("%-55s %-14s %5d %5d %5d %5d %5.1f %6d" % (r["id"][:55], exp[:14], t["tree_nodes"], t["n_cones"],
                                                   t["alone"], t["max_cone_nodes"], mean, t["max_cone_vars"]))

print("\n== top cones by nodes (unique model/exports)")
top = sorted(((c, r, exp) for r, exp, t in uniq for c in t["cones"]), key=lambda x: (-x[0]["nodes"], -x[0]["vars"]))
for c, r, exp in top[:25]:
    print("%-48s %-10s N=%-3d V=%-4d C=%-4d X=%-4d rep=%d cause=%s flags=%s paths=%s" % (
        r["id"][:48], exp[:10], c["nodes"], c["vars"], c["constraints"], c["cross_constraints"],
        c["replicated_nodes"], c["cross_cause"], c["var_flags"], c["sample_paths"][:4]))

print("\n== cones with replicate-instance nodes")
for c, r, exp in top:
    if c["replicated_nodes"]:
        print("%-48s %-10s N=%d rep=%d cause=%s paths=%s" % (r["id"][:48], exp[:10], c["nodes"],
              c["replicated_nodes"], c["cross_cause"], c["sample_paths"][:6]))

print("\n== const sweeps (bench/perf): max cone nodes / vars per value")
sweep = collections.defaultdict(list)
for r, exp, t in rows:
    if r.get("consts"):
        sweep[(r["id"], exp)].append((r["consts"], t["tree_nodes"], t["max_cone_nodes"], t["max_cone_vars"]))
for k, v in sorted(sweep.items()):
    print(" ", k, v)
