"""dv-flow task: `hdlsim.vlt.SimUVMCase` with the model running in pyvm.

The run itself is the stock Verilator UVM case; the `+pssvm.impl=vm
+pssvm.img=...` plusargs come from `pss.op-model-vm-img`'s SimRunArgs. What the
stock case cannot say is the simulator's environment, which pyhdl-if needs to
start this repo's Python (`PYHDL_IF_PYTHON=$PSSC_PYTHON`) and import the pssvm
shim (`PYTHONPATH` = `pssc sv-pssvm-path --py`).

A test may also print `PSSVM-EXPECT: <regex>`: a line the engine must log
(F7.7b). When no `PSSVM: ` line matches, the run fails (`** TEST FAILED **`
is appended to the log, which the stock log parser reads as a fail).
"""
import os
import re
from dv_flow.libhdlsim.vlt_sim_uvm_case import UVMCaseRunner


class _VmCaseRunner(UVMCaseRunner):

    async def exec_sim(self, cmd, logfile="sim.log", **kwargs):
        root = os.environ["PSSC_ROOT"]
        env = dict(self.ctxt.env)
        env.update(
            PYHDL_IF_PYTHON=os.environ["PSSC_PYTHON"],
            PYTHONPATH=os.pathsep.join([
                os.path.join(root, "src"),
                os.path.join(root, "src", "pssc", "share", "py")]),
            PSSC_NO_DAEMON="1")
        status = await super().exec_sim(cmd, logfile=logfile, env=env, **kwargs)
        check_expects(os.path.join(self.rundir, logfile))
        return status


def check_expects(log: str) -> list:
    """The `PSSVM-EXPECT: <regex>` lines of `log` that no `PSSVM: ` line
    matches; when any, appends them and `** TEST FAILED **` to the log."""
    if not os.path.isfile(log):
        return []
    with open(log, errors="replace") as f:
        lines = f.read().splitlines()
    pssvm = [ln for ln in lines if ln.startswith("PSSVM: ")]
    missed = [m.group(1) for m in (re.match(r"PSSVM-EXPECT: (.*)", ln) for ln in lines)
              if m and not any(re.search(m.group(1), ln) for ln in pssvm)]
    if missed:
        with open(log, "a") as f:
            for e in missed:
                f.write("PSSVM-EXPECT: not in the log: %s\n" % e)
            f.write("** TEST FAILED **\n")
    return missed


class _NativeCaseRunner(UVMCaseRunner):
    """The native build: no Python in the simulator, so the stock environment;
    only the `PSSVM-EXPECT` check is added."""

    async def exec_sim(self, cmd, logfile="sim.log", **kwargs):
        status = await super().exec_sim(cmd, logfile=logfile, **kwargs)
        check_expects(os.path.join(self.rundir, logfile))
        return status


async def SimUVMCaseVm(runner, input):
    return await _VmCaseRunner().run(runner, input)


async def SimUVMCaseNative(runner, input):
    return await _NativeCaseRunner().run(runner, input)
