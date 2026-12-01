"""Cone census: how PSS models split into solve units (ScScopeProblem cones).

Run from the repo root:
  PYTHONPATH=packages/zuspec-ir-core/src:src packages/python/bin/python \
      <this> --out OUTDIR [--jobs N]

Writes OUTDIR/census.jsonl (one record per model/export) and OUTDIR/summary.txt.
Read-only with respect to the repo.
"""
import argparse, collections, json, multiprocessing as mp, os, re, sys, tempfile, traceback

REPO = "/packets/psstools/pssc-debug"
TESTS = os.path.join(REPO, "tests")

# --------------------------------------------------------------------------
# Instrumentation: tag where each cross-node cone constraint comes from.
# --------------------------------------------------------------------------
_TAGS = {}  # id(constraint object) -> origin tag (per tree build; cleared)


class _TagList(list):
    def __init__(self, items, kind):
        super().__init__(items)
        self._kind = kind

    def append(self, item):
        fn = sys._getframe(1).f_code.co_name
        tag = "%s:%s" % (self._kind, fn)
        if self._kind == "flow":
            cs = item[0]
        elif self._kind == "perm":
            cs = item[1]
        else:  # comp_ties: (nid, constraint)
            cs = [item[1]]
        for c in cs:
            _TAGS[id(c)] = tag
        super().append(item)


_INSTALLED = []


def _install():
    if _INSTALLED:
        return
    _INSTALLED.append(1)
    from zuspec.ir.core.xf.pss_lower import action_tree as AT
    TB = AT.TreeBuilder
    orig_flow, orig_cd, orig_cones = TB._flow, TB._claim_disjoint, TB._cones

    def _flow(self):
        self._flow_cons = _TagList(self._flow_cons, "flow")
        self._comp_ties = _TagList(self._comp_ties, "comp_tie")
        return orig_flow(self)

    def _claim_disjoint(self):
        if hasattr(self, "_perm_cons") and not isinstance(self._perm_cons, _TagList):
            self._perm_cons = _TagList(self._perm_cons, "perm")
        return orig_cd(self)

    def _cones(self):
        orig_c = self._constraints

        def wrapped():
            out = orig_c()
            for c in out:
                c._census_tag = _TAGS.get(id(c.constraint))
            return out
        self._constraints = wrapped
        try:
            return orig_cones(self)
        finally:
            del self._constraints
    TB._flow, TB._claim_disjoint, TB._cones = _flow, _claim_disjoint, _cones

    # _perm_cons is created in _claim_disjoint itself (line ~790); tag after the fact
    # by wrapping list.append is not possible, so wrap _claim_disjoint's result:
    orig_cd2 = TB._claim_disjoint

    def _claim_disjoint2(self):
        r = orig_cd2(self)
        for item in getattr(self, "_perm_cons", []):
            for c in item[1]:
                _TAGS.setdefault(id(c), "perm:_claim_disjoint")
        for item in getattr(self, "_flow_cons", []):
            for c in item[0]:
                _TAGS.setdefault(id(c), "flow:?")
        return r
    TB._claim_disjoint = _claim_disjoint2


def _cause(c, tree):
    """Coupling construct of one cone constraint."""
    tag = getattr(c, "_census_tag", None)
    k = c.kind.name
    if tag:
        fn = tag.split(":", 1)[1]
        return {
            "_binds": "bind", "_stream_cons": "stream", "_state": "state-flow",
            "_pick": "buffer-pick", "_claim": "resource-claim",
            "_claim_attrs": "resource-attr", "_pool": "pool",
            "_claim_disjoint": "addr-claim-disjoint", "_exec_claims": "exec-claim",
            "_infer_nodes": "inference", "_flow": "flow(infer/bind)",
            "_comp_attr": "comp-attr-read",
        }.get(fn, tag)
    if k == "TYPE":
        return "type-constraint(parent-over-sub)" if len(c.nodes) > 1 else "type-constraint"
    return {"ACTIVITY": "activity-constraint", "WITH": "with", "COMP": "comp-choice",
            "INFER": "inference"}.get(k, k)


_REP = re.compile(r"\[\d+\]")


def _tree_record(tree):
    nodes = tree.nodes
    in_cone = set()
    cones = []
    for cone in tree.cones:
        in_cone.update(cone.nodes)
        cross = collections.Counter()
        alln = collections.Counter()
        for c in cone.constraints:
            cz = _cause(c, tree)
            alln[cz] += 1
            if len(set(c.nodes)) > 1:
                cross[cz] += 1
        vflags = collections.Counter()
        for v in cone.vars:
            if v.loop_local is not None: vflags["loop_index"] += 1
            if v.live_from is not None: vflags["state_live"] += 1
            if v.busy_pool is not None: vflags["busy_mask"] += 1
            if v.attr_pool is not None: vflags["res_attr"] += 1
            if v.pick is not None: vflags["pick"] += 1
            if v.comp_read is not None: vflags["comp_read"] += 1
        paths = [nodes[i].path for i in cone.nodes]
        types = collections.Counter(nodes[i].type_qname for i in cone.nodes)
        cones.append({
            "nodes": len(cone.nodes), "vars": len(cone.vars),
            "rand": sum(1 for v in cone.vars if v.rand),
            "constraints": len(cone.constraints),
            "cross_constraints": sum(cross.values()),
            "cross_cause": dict(cross), "all_cause": dict(alln),
            "var_flags": dict(vflags),
            "replicated_nodes": sum(1 for p in paths if _REP.search(p)),
            "inferred_nodes": sum(1 for p in paths if "$infer" in p or "infer" in p.lower()),
            "sample_paths": paths[:8],
            "types": dict(types.most_common(5)),
        })
    alone = [n.id for n in nodes if n.id not in in_cone]
    return {"tree_nodes": len(nodes), "slots": tree.size, "pools": len(tree.pools),
            "n_cones": len(cones), "alone": len(alone), "cones": cones,
            "max_cone_nodes": max((c["nodes"] for c in cones), default=0),
            "max_cone_vars": max((c["vars"] for c in cones), default=0)}


def _lower_trees(sources, comp, action, cwd=None):
    import pssc
    from pssc.ast2ir import AstToIrTranslator
    from zuspec.ir.core.xf import PSSToScenarioPass
    from pssc.testing import bc_session
    old = os.getcwd()
    if cwd:
        os.chdir(cwd)
    try:
        parser = pssc.Parser()
        parser.parse(list(sources))
        linked = parser.link()
        ctx = AstToIrTranslator().translate(linked, files=parser.file_map)
        if ctx.errors:
            return None, "ast2ir: %s" % str(ctx.errors[0])[:200]
        claims = bc_session._bind_claims(ctx, comp) if comp else []
        bc_session._refuse_alloc_modes(ctx, claims)
        if claims:
            bc_session._place_claims(ctx, comp, claims)
        exports = [action] if action else None
        module = PSSToScenarioPass(root=comp or None, exports=exports).lower(ctx)
        return module, None
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, str(e)[:200])
    finally:
        os.chdir(old)


def _job(job):
    _TAGS.clear()
    try:
        _install()
    except Exception:
        pass
    rec = {"id": job["id"], "kind": job["kind"], "export": job.get("action"),
           "consts": job.get("consts") or ({"N": job["n"]} if "n" in job else None)}
    srcs = list(job["sources"])
    tmp = None
    if job.get("consts"):
        fd, tmp = tempfile.mkstemp(suffix=".pss")
        os.write(fd, "".join("const int %s = %s;\n" % kv for kv in job["consts"].items()).encode())
        os.close(fd)
        srcs.insert(0, tmp)
    try:
        module, err = _lower_trees(srcs, job["comp"], job["action"], job.get("cwd"))
    finally:
        if tmp:
            os.unlink(tmp)
    if err:
        rec["error"] = err
        return rec
    trees = getattr(module, "trees", {}) or {}
    rec["trees"] = {}
    for name, tree in trees.items():
        try:
            rec["trees"][name] = _tree_record(tree)
        except Exception as e:
            rec["trees"][name] = {"error": traceback.format_exc()[-300:]}
    if not trees:
        rec["error"] = "no trees"
    return rec


def _jobs():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_cc", os.path.join(TESTS, "compliance", "conftest.py"))
    cft = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cft)
    from pss_corpus import discover
    CORPUS = cft.CORPUS
    out = []
    for t in discover(os.path.join(CORPUS, "compliance")):
        comp, _, action = t.root.rpartition("::")
        out.append({"id": "corpus/" + t.id, "kind": "corpus", "comp": comp,
                    "action": action, "cwd": CORPUS,
                    "sources": [os.path.relpath(s, CORPUS) for s in t.sources]})
    B = os.path.join(REPO, "bench")
    ih = {"comp": "TGT", "prev": "TGT", "two_pools": "TGT", "wide_counter": "TGT",
          "variety": "REPS"}
    for f in sorted(os.listdir(os.path.join(B, "infer_hard"))):
        if not f.endswith(".pss"):
            continue
        n = f[:-4]
        sweeps = [None]
        if n in ih:
            sweeps = [{ih[n]: v} for v in (2, 4, 8, 16)]
        for c in sweeps:
            out.append({"id": "bench/infer_hard/" + n, "kind": "bench", "comp": "pss_top",
                        "action": "T", "consts": c,
                        "sources": [os.path.join(B, "infer_hard", f)]})
    for n, k, exp in (("counter", "DEPTH", "t"), ("power_generic", "TGT", "t"),
                      ("power_per_domain", "TGT", "t")):
        vals = (2, 4, 8, 16) if k == "DEPTH" else (1, 2, 3)
        for v in vals:
            out.append({"id": "bench/infer_power/" + n, "kind": "bench", "comp": "pss_top",
                        "action": exp, "consts": {k: v},
                        "sources": [os.path.join(B, "infer_power", n + ".pss")]})
    for exp in ("jobs_seq", "jobs_par", "jobs_rw", "jobs_xfer"):
        for v in (8, 32, 200):
            out.append({"id": "perf/jobs", "kind": "perf", "comp": "pss_top", "action": exp,
                        "consts": {"JOBS_N": v},
                        "sources": [os.path.join(TESTS, "perf", "model", "jobs.pss")]})
    P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probes")
    for f in sorted(os.listdir(P)) if os.path.isdir(P) else []:
        if f.endswith(".pss"):
            for v in (2, 4, 8, 16):
                out.append({"id": "probe/" + f[:-4], "kind": "probe", "comp": "pss_top",
                            "action": "T", "consts": {"N": v},
                            "sources": [os.path.join(P, f)]})
    G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probes_gen")
    for f in sorted(os.listdir(G)) if os.path.isdir(G) else []:
        if f.endswith(".pss"):
            stem, _, n = f[:-4].rpartition("_")
            out.append({"id": "probe/" + stem, "kind": "probe", "comp": "pss_top",
                        "action": "T", "consts": None, "n": int(n),
                        "sources": [os.path.join(G, f)]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--filter")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    jobs = _jobs()
    if a.filter:
        jobs = [j for j in jobs if a.filter in j["id"]]
    print("jobs:", len(jobs), file=sys.stderr)
    ctx = mp.get_context("fork")
    with ctx.Pool(a.jobs, maxtasksperchild=20) as pool, \
            open(os.path.join(a.out, "census.jsonl"), "w") as fp:
        res = [pool.apply_async(_job, (j,)) for j in jobs]
        for j, r in zip(jobs, res):
            try:
                rec = r.get(timeout=600)
            except Exception as e:
                rec = {"id": j["id"], "export": j["action"], "consts": j.get("consts"),
                       "error": "worker: %s" % e}
            fp.write(json.dumps(rec) + "\n")
            fp.flush()


if __name__ == "__main__":
    main()
