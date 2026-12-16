"""``pssc cuts``: the pieces a model's scenarios are solved in, and why
(``docs/design/cut-points.md`` §5).

Each exported action is lowered as the bc backend lowers it
(:class:`PSSToScenarioPass`, address claims placed first) and its action
tree's cones are reported by ir-core's ``cut_report``: their size, how that
scales (``O(1)``, ``O(count)``, ``hub``, ``model``) and, at each source
location, the construct that tied their actions together.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from . import driver


def scenario_module(ctx, root: str, exports: Optional[List[str]] = None):
    """The scenario module the bc backend would solve, for *root*'s exports
    (or the given ones). Claims are bound and placed first, as
    ``bc_session.lower`` does."""
    from zuspec.ir.core.xf import PSSToScenarioPass
    from .testing import bc_session
    claims = bc_session._bind_claims(ctx, root)
    bc_session._refuse_alloc_modes(ctx, claims)
    if claims:
        bc_session._place_claims(ctx, root, claims)
    return PSSToScenarioPass(root=root, exports=exports or None).lower(ctx)


def reports(ctx, root: str, exports: Optional[List[str]] = None):
    from zuspec.ir.core.xf.pss_lower.cut_report import cut_report
    module = scenario_module(ctx, root, exports)
    return [cut_report(t, name) for name, t in (module.trees or {}).items()]


def add_parser(sub) -> None:
    cu = sub.add_parser(
        "cuts", help="report the pieces each export's scenario is solved in")
    cu.add_argument("sources", nargs="+", help="PSS source file(s)")
    driver.add_allow_option(cu)
    cu.add_argument("--root", required=True,
                    help="the root component (as for the bc backend)")
    cu.add_argument("--export", action="append", default=[], metavar="ACTION",
                    help="report only this exported action (repeatable)")
    cu.add_argument("-v", "--verbose", action="store_true",
                    help="list O(1) pieces too")
    cu.add_argument("--json", action="store_true", help="write the report as JSON")
    cu.add_argument("--strict", action="store_true",
                    help="exit 1 if any piece grows with a count (O(count))")
    cu.set_defaults(func=cmd_cuts)


def cmd_cuts(args: argparse.Namespace) -> int:
    import dataclasses as dc
    from zuspec.ir.core.xf.pss_lower.cut_report import render
    ctx = driver.translate(args.sources, prelude=driver.prelude_units(None, args),
                           allow=args.allow)
    driver.print_warnings(ctx.warnings)
    if ctx.errors:
        raise driver.CompileError(
            f"PSS translation failed with {len(ctx.errors)} error(s)", ctx.errors)
    from .testing.bc_session import lowering_failures
    try:
        reps = reports(ctx, args.root, args.export)
    except lowering_failures() as e:
        # a construct the scenario pass cannot lower is the model's, located
        print("pssc cuts: %s" % e, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps([dc.asdict(r) for r in reps], indent=1))
    else:
        for r in reps:
            print("\n".join(render(r, verbose=args.verbose)))
    if args.strict and any(p.scaling == "O(count)" for r in reps for p in r.pieces):
        return 1
    return 0
