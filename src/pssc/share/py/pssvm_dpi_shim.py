"""pssvm_dpi_shim -- pssc's engine behind ``zsp_rt_bc`` (zsp_rt_bc_pkg's pyvm variant).

The engine itself (``Engine``, the host ABI by int handles, and
``make_api``, its pyhdl-if ``ZspRtBcPy``) is zuspec-be-bc's
``zuspec.be.bc.share.py.pssvm_dpi_shim``. This module adds what pssc's
tests need: images ``pssc build -o`` writes (tests, hooks), pssc's
``Session`` (doubles, register fake, hot reload), pssunit_pkg's imports and
checks served in Python, and the workspace daemon (``serve``).

Put this directory (``pssc sv-pssvm-path --py``) on PYTHONPATH; it imports
pssc and zuspec-be-bc. ``Engine`` is the same API with no pyhdl-if, for
tests and other hosts.
"""
from zuspec.be.bc.share.py import pssvm_dpi_shim as _base
from zuspec.be.bc.share.py.pssvm_dpi_shim import (  # noqa: F401 -- re-exported
    HOOK_KINDS, _s64, _u64, hif, make_api)

from zuspec.be.bc.interp.ops_orch import MSG_INFO, MSG_PRINT

#: pssunit_pkg imports the bench serves (pssvm_tb_pkg ``pssvm_tb_plat.backdoor``)
BENCH_IMPORTS = frozenset(("mem_poke", "mem_peek"))


class Engine(_base.Engine):
    """be-bc's engine on pssc images and ``testing.vm.Session``."""

    # pssunit_pkg's imports are served here, never by the host
    from pssc.image_api import HOST_APIS

    # -- set-up ------------------------------------------------------------ #

    def _load_image(self, path: str):
        """Image ``path`` (``pssc build -o``): its tests are the
        function items not skipped, its hooks and root from META
        ``pssc.image``. Any other .zbc (a corpus image whose entries are
        actions) loads as be-bc's engine loads it."""
        from pssc.devenv import build_cmd
        if build_cmd.PYVM not in build_cmd.read(path)[1]:
            return super()._load_image(path)
        image, items, meta = build_cmd.load(path)
        doc = meta[build_cmd.IMAGE]
        tests = [it for it in items
                 if it.kind == "function" and not it.meta.skip]
        return image.model, tests, doc, doc.get("root", "")

    def load_model(self, model, root_type=None, platform: str = "",
                   root: str = ""):
        """``platform`` "fake": the register fake backs pssunit's
        back-door reads (``peek_reg``); bus accesses still go to SV."""
        from pssc.testing import runner
        from pssc.testing import vm as _vm
        plat = (runner._FakeRunPlatform(model) if platform == "fake"
                else runner._RunPlatform(model))
        self.session = _vm.Session(model, platform=plat)
        keep = self.session.out     # the platform's log; SV prints too

        def out(line, keep=keep):
            if keep is not None:
                keep(line)
            self.message(line)      # SV prints it in time order (bug 22)
        self.session.out = out

        def on_message(sev, level, text, keep=keep):
            if keep is not None and sev in (MSG_INFO, MSG_PRINT):
                keep(text)
            self.on_message(sev, level, text)
        self.session.on_message = on_message
        self.session.construct(root_type)
        self.root_type = root_type
        self.root = root
        self.run_started = False

    # -- calls ------------------------------------------------------------- #

    def _local(self, fn_id: int) -> bool:
        """An import Python serves: pssunit_pkg's own, or a double's. The
        memory back door (``mem_poke``/``mem_peek``) goes to SV: the
        bench's memory is the simulation's, not the Python platform's. So
        does a user's own import that has the name of a library one
        (``check``): the package tells them apart."""
        from pssc.testing import imports as _imports
        if super()._local(fn_id):
            return True
        prov = self.session.vm.import_provider
        qname = getattr(prov, "qnames", {}).get(fn_id, "")
        base = qname.rpartition("::")[2]
        if base in BENCH_IMPORTS or not _imports.is_library(qname):
            return False
        return f"{_imports.PACKAGE}::{base}" in _imports.IMPORTS

    # -- results ------------------------------------------------------------ #

    def checks_failed(self) -> int:
        """pssunit_pkg checks failed so far in this engine."""
        from pssc.testing import bc_session
        s = self.session
        return super().checks_failed() + bc_session.ledger(s.model, s.comp_obj)[1]

    def _trace_checks(self) -> None:
        from pssc.testing import bc_session
        bc_session.watch_checks(self.session.vm)

    # -- server mode -------------------------------------------------------- #

    def serve(self, name: str = "", top: str = "") -> str:
        """Register with the workspace daemon's sim socket (env
        ``PSSC_SIM_SOCKET``, else the daemon of the cwd's workspace, which
        is not started from here) as ``name``. Returns the session id, or
        "" (``error(0)``)."""
        try:
            from pssc.devenv.sim import serve
            self.server = serve.Server(name, {
                "top": top, "image": getattr(self, "image", "")},
                handlers={"run": self._on_run, "reload": self._on_reload,
                          "resume": self._on_resume},
                direct={"debug": self._on_debug},
                clock=lambda: self.now_fs)
            self._run = None
            return self.server.connect(start=False)
        except Exception as e:
            self.server = None
            self._fail(0, e)
            return ""

    def _on_run(self, args: dict):
        from pssc.devenv.sim import serve
        if getattr(self, "_held", None) is not None:
            raise RuntimeError("held after a failed test: resume it first")
        if self._run is not None:
            raise RuntimeError("a run is in progress")
        sel = args.get("sel") or []
        if isinstance(sel, str):
            sel = [sel]
        self._run = (self.server.seq, ",".join(sel))
        return serve.DEFER

    def _on_reload(self, args: dict):
        """Hot reload (plan P3.6c): the image at ``args["image"]`` (default:
        the one loaded, rebuilt in place) becomes the engine's next
        generation. Requests are answered between runs, so it applies at
        once, at a test boundary; the tests and hooks are the new image's.
        A refusal is error ``refused`` (its ``detail``: be-bc's
        ``ReloadRefused.to_json()``) and leaves the engine as it was."""
        from pssc.devenv import build_cmd
        from pssc.devenv.sim import serve
        path = args.get("image") or getattr(self, "image", "")
        if not path:
            raise RuntimeError("no image: give one to reload")
        image, items, meta = build_cmd.load(path)
        try:
            r = self.session.reload(image.model, cancel=bool(args.get("cancel")),
                                    strict=bool(args.get("strict")))
        except RuntimeError as e:
            if not hasattr(e, "to_json"):
                raise
            self.server.reply(self.server.seq, code="refused", detail=e.to_json(),
                              err=f"reload refused ({e.reason}): {e}")
            return serve.DEFER
        doc = meta[build_cmd.IMAGE]
        self.image = path
        self.server.info["image"] = path
        self.tests = [it for it in items
                      if it.kind == "function" and not it.meta.skip]
        self.hooks = {k: list(doc.get(k) or []) for k in HOOK_KINDS}
        return dict(r, image=path, reimported=self.session.reimport())


if hif is not None:
    ZspRtBcPy = make_api(Engine)
