// pssvm_tb -- the generic bench: runs an image's tests on pssvm_tb_plat.
//
//   simv +pssvm.img=x.zbc [+pssunit.tests=<globs>] [+pssvm.tb.mem=..]
//        [+pssvm.tb.reg=..] [+pssvm.tb.irq=..]
//   simv +pssvm.img=x.zbc +pssvm.tb.entry=<name>|. [+pssvm.tb.args=<v>,..]
//        [+pssvm.seed=<n>] [+pssvm.trace=DIR] [+pssvm.tb.opts=<load options>]
//
// Runtime options are docs/runtime-options.rst's: the engine's are
// `+pssvm.<key>` (this bench loads one engine, through pssvm::load), the
// bench's own `+pssvm.tb.<key>`.
//
// With +pssvm.tb.entry the bench runs one entry instead of the image's
// tests: <name>, or with `.` the image's own entry (an action root,
// `lower_module`), and prints `PSSVM-ENTRY: PASS|FAIL <name>` (FAIL, too,
// when the bench reported a failure: `pssvm_bench_fail`). +pssvm.tb.args
// are its arguments (decimal): a function's, or an exported action's
// parameters (`export A(bit[8] mode);`), which fix those fields.
// +pssvm.tb.opts are more load options for the engine (the C engine's
// `trace=<file>`, `step_limit=<n>`, ...); +pssvm.seed=<n> seeds either
// engine (pssc test --seed) and is recorded in the trace header: pyvm's
// +pssvm.trace=DIR file, the C engine's `trace=`. +pssvm.platform=<name>
// is pyvm's platform= (its default under SV: fake).
//
// The engine is whichever zsp_rt_bc_pkg variant the build compiled: the C
// engine over DPI-C (zuspec-rt-eng's) or pyvm under pyhdl-if (be-bc's).
// Prints the runner's PSSVM-TEST/PSSVM-SUMMARY lines, then
// `PSSVM-TB: done failed=<n> accesses=<n>`; a load failure counts as one.

`timescale 1ns/1ns
module pssvm_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssvm_tb_pkg::*;

  // The engine (+pssvm.img), or null (and why, on stdout).
  function automatic zsp_rt_bc load();
    string   opts = "";
    pssvm_if vm;
    void'($value$plusargs("pssvm.tb.opts=%s", opts));
    vm = pssvm::load("", opts);
    return (vm == null) ? null : vm.runtime();
  endfunction

  // Run one entry (+pssvm.tb.entry=<name>, `.` the image's own) to
  // completion.
  task automatic run_entry(zsp_rt_bc_ctxt ctxt, output int failed);
    string           entry = "";
    longint unsigned args[$], noargs[$];
    longint unsigned ret;
    bit              ok;
    string           dir = "", f = "", a = "";
    int              st = 0;
    int              bench = ctxt.engine.bench_failed();
    void'($value$plusargs("pssvm.tb.entry=%s", entry));
    if (entry == ".") entry = "";
    if ($value$plusargs("pssvm.tb.args=%s", a))
      for (int i = 0; i <= a.len(); i++)
        if (i == a.len() || a[i] == ",") begin
          args.push_back(longint'(a.substr(st, i - 1).atoi()));
          st = i + 1;
        end
    if (pssvm_plusargs::get(pssvm_plusargs::name_of(ctxt.engine), "trace", dir)) begin
      f = ctxt.engine.trace(dir, entry == "" ? "entry" : entry);
      if (f != "") $display("PSSVM-TRACE: %s", f);
    end
    ctxt.call(entry, "", args, ret, ok);
    // the end of the PSS run: the tree's exec run_end blocks (F2.5)
    if (ok) ctxt.call("$run_end", "", noargs, ret, ok);
    if (f != "") void'(ctxt.engine.trace(dir, ""));
    // a bench failure (pssvm_bench_fail, the UVM report catcher) fails it
    if (ctxt.engine.bench_failed() != bench) ok = 0;
    failed = ok ? 0 : 1;
    $display("PSSVM-ENTRY: %s %s", ok ? "PASS" : "FAIL", entry == "" ? "<entry>" : entry);
  endtask

  initial begin : run
    zsp_rt_bc  eng;
    pssvm_tb_out  out;
    pssvm_tb_plat plat;
    zsp_rt_bc_ctxt    ctxt;
    pssvm_runner  runner;
    pssvm_tb_irq  irq;
    string        entry;
    int           failed;
    out  = new;
    plat = new(out);
    eng  = load();
    if (eng == null) failed = 1;
    else begin
      plat.engine = eng;
      ctxt = new(eng, plat);
      irq  = new(ctxt, out);
      irq.start_plusargs();
      if ($value$plusargs("pssvm.tb.entry=%s", entry)) run_entry(ctxt, failed);
      else begin
        runner = new(ctxt);
        runner.run(failed);
      end
    end
    $display("PSSVM-TB: done failed=%0d accesses=%0d", failed, plat.n_access);
    out.close();
    $finish;
  end
endmodule
