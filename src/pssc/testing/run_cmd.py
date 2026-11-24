"""``pssc run``: run one root action of a model once, outside a test suite.

The image is the one ``pssc test`` builds for the root's component
(``runner._build_image``) and the run is ``pssc test``'s too (``vm.Session``
over be-bc's run API), on the same platforms: the default one, ``fake`` (the
register fake), ``py:<module>[:<Class>]`` or ``replay:<trace>``. What the
action prints goes to stdout, then one verdict line.
"""

import random
import sys

from .. import driver
from .cmd import EXIT_COMPILE_ERROR, EXIT_INTERNAL, EXIT_OK, EXIT_TESTS_FAILED


def add_parser(sub) -> None:
    r = sub.add_parser("run", help="run one root action once, with a seed")
    r.add_argument("sources", nargs="+", help="PSS source file(s)")
    r.add_argument("--root", required=True, metavar="COMP::ACTION",
                   help="the root component and the action to run")
    r.add_argument("--seed", type=int, default=None, metavar="N",
                   help="solver seed; default random, and always reported")
    r.add_argument("--platform", metavar="SPEC",
                   help="fake, py:<module>[:<Class>] or replay:<trace> "
                   "(as pssc test); default [tool.pssunit].platform, else "
                   "pssc test's default platform")
    r.add_argument("--no-debug", dest="debug", action="store_false",
                   help="run the release image (default: the debug image)")
    r.set_defaults(func=cmd_run)


def cmd_run(args) -> int:
    from . import runner, vm
    comp, sep, action = args.root.rpartition("::")
    if not sep or not comp or not action:
        print(f"pssc: error: --root {args.root!r}: expected COMP::ACTION",
              file=sys.stderr)
        return EXIT_COMPILE_ERROR
    seed = args.seed if args.seed is not None else random.randrange(1 << 31)

    ctx = driver.translate(args.sources)
    if ctx.errors:
        raise driver.CompileError(
            f"PSS translation failed with {len(ctx.errors)} error(s)",
            ctx.errors)
    image = runner._build_image(ctx, comp, debug=args.debug)
    if image.error is not None:
        where = runner.loc_text(image.error)
        print(f"pssc: error: {where + ': ' if where else ''}{comp} did not "
              f"lower: {image.error}",
              file=sys.stderr)
        return EXIT_COMPILE_ERROR
    entry = image.entries.get(args.root, image.entries.get(action))
    if entry is None:
        print(f"pssc: error: no action {action!r} in {comp} (have: "
              f"{', '.join(sorted(image.entries)) or 'none'})",
              file=sys.stderr)
        return EXIT_COMPILE_ERROR

    hosted = None
    spec = vm.declared_platform(getattr(args, "platform", None))
    if spec:
        try:
            hosted = vm.load_platform(spec)
        except vm.PlatformLoadError as e:
            print(f"pssc: error: {e}", file=sys.stderr)
            return EXIT_INTERNAL

    session = runner._session_for(image, seed, hosted, test=args.root)
    session.out = print
    try:
        _, failed, _ = session.run_entry(
            entry, args.root, seed=seed,
            field_names=runner._action_fields(ctx, args.root),
            setup=image.setup, teardown=image.teardown)
    except Exception as e:
        print(f"FAIL {args.root} seed={seed}: {e}")
        return EXIT_TESTS_FAILED
    if failed:
        print(f"FAIL {args.root} seed={seed}: {failed} check(s) failed")
        return EXIT_TESTS_FAILED
    print(f"PASS {args.root} seed={seed}")
    return EXIT_OK
