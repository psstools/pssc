// pssvm_pkg -- the PSS face of running a pssc image (`pssc build -o
// x.zbc`) inside a simulation; pssc's (`pssc sv-pssvm-path`). Compile it
// after zsp_rt_bc_pkg -- either variant: pyvm's (zuspec-be-bc) or the C
// engine's (zuspec-rt-eng) -- which holds the generic run model (the
// engine, its requests, the platform and the run loop zsp_rt_bc_ctxt).
// Holds:
//   * pssvm::load, pssvm_if -- a loaded image in PSS terms: root
//                              candidates, exported actions by name with
//                              field overrides, listeners; what a package
//                              `pssc sv-api` writes makes a root of it
//   * pssvm_report, pssvm_bench_fail -- the bench reports a failure to the
//                                       engines loaded (bench failure
//                                       attribution)
//   * pssvm_dbg_wait   -- hold sim time for a debugger
//   * pssvm_runner     -- runs the image's pssunit tests
//   * module pssvm_dbg -- where the model is, as signals (load option `dbg_signal=1`, `+pssvm.dbg_signal=1`)
//
// Design: docs/design/pss-test-debug-env-design.md (§10),
// docs/design/pssvm-in-practice.md (§2.1, §3.0.3).

package pssvm_pkg;
  import zsp_rt_bc_pkg::*;

  // Hold sim time for a debugger (`zsp_rt_bc::dbg_wait`) on the first
  // engine loaded; what a testbench calls where it wants to stop.
  function int pssvm_dbg_wait(string why = "");
    if (zsp_rt_bc_engines.size() == 0) return -1;
    return zsp_rt_bc_engines[0].dbg_wait(why);
  endfunction

  // `s` as a JSON string literal.
  function automatic string pssvm_json_str(string s);
    string r = "\"";
    for (int i = 0; i < s.len(); i++) begin
      byte unsigned c = s[i];
      if (c == "\"" || c == "\\") r = {r, "\\", string'(c)};
      else if (c == 8'h0a) r = {r, "\\n"};
      else if (c == 8'h09) r = {r, "\\t"};
      else if (c < 8'h20) r = {r, $sformatf("\\u%04x", c)};
      else r = {r, string'(c)};
    end
    return {r, "\""};
  endfunction

  // Report something the bench saw to each engine loaded (bench failure
  // attribution): `kind` names the source ("uvm", "bench", "sva"),
  // `severity` "info", "warning", "error" or "fatal"; `keys` the context
  // keys that name the transaction (`stim` = the action run's id, when
  // the bench knows it). An error or fatal fails the test running. 0, or
  // -1 (no engine loaded, or an engine's `error(0)`).
  function automatic int pssvm_report(string kind, string severity,
                                      string id, string msg,
                                      string keys[string]);
    string js, sep;
    int rc = 0;
    if (zsp_rt_bc_engines.size() == 0) return -1;
    js = {"{\"severity\":", pssvm_json_str(severity), ",\"id\":",
          pssvm_json_str(id), ",\"msg\":", pssvm_json_str(msg),
          ",\"keys\":{"};
    foreach (keys[k]) begin
      js = {js, sep, pssvm_json_str(k), ":", pssvm_json_str(keys[k])};
      sep = ",";
    end
    js = {js, "}}"};
    foreach (zsp_rt_bc_engines[i])
      if (zsp_rt_bc_engines[i].report(kind, zsp_rt_bc_now_fs(), js) != 0) rc = -1;
    return rc;
  endfunction

  // A scoreboard's structured failure: `kind` names the check (it is the
  // report's id), `keys` its context keys, e.g. '{"stim": "pss#3"} or the
  // address it compared.
  function automatic int pssvm_bench_fail(string kind, string keys[string],
                                          string msg);
    return pssvm_report("bench", "error", kind, msg, keys);
  endfunction

  // Runtime options (docs/runtime-options.rst). An engine is named when
  // the face loads it (`pssvm::load`: `name=`, else its root type) and
  // reads `+pssvm.<name>.<key>=<value>`, else `+pssvm.<key>=<value>` while
  // it is the only engine; with several engines a global engine option is
  // a load error. Every option has a value (`=1` for a flag). This package
  // is the only reader of plusargs: zsp_rt_bc_pkg gets load options.
  class pssvm_plusargs;
    static string         names[$];   // engines the face loaded, in order
    static zsp_rt_bc_base engines[$];

    // What an engine reads. The load options among them (`load_key`) go to
    // zsp_rt_bc::load, a plusarg winning over the bench's `opts`.
    static function void engine_keys(output string keys[$]);
      keys = '{"img", "root", "platform", "seed", "seed_mode", "traverse_seed", "verbosity",
               "dbg_signal", "dbg_start", "dbg_on_fail", "trace", "serve",
               "run", "impl"};
    endfunction

    static function bit load_key(string key);
      return key inside {"root", "platform", "seed", "seed_mode", "traverse_seed", "verbosity",
                         "dbg_signal", "dbg_start"};
    endfunction

    // `+pssvm.<key>=<value>`, whatever is loaded.
    static function bit global_opt(string key, output string v);
      return $value$plusargs({"pssvm.", key, "=%s"}, v);
    endfunction

    // Option `key` of engine `name`: `+pssvm.<name>.<key>`, else the global
    // `+pssvm.<key>` while at most one engine is loaded.
    static function bit get(string name, string key, output string v);
      if (name != "" && $value$plusargs({"pssvm.", name, ".", key, "=%s"}, v))
        return 1;
      if (engines.size() <= 1 && global_opt(key, v)) return 1;
      return 0;
    endfunction

    // A flag: given, and not "0".
    static function bit flag(string name, string key);
      string v;
      return get(name, key, v) && v != "0" && v != "";
    endfunction

    // The name the face loaded `e` under ("" for an engine it did not).
    static function string name_of(zsp_rt_bc_base e);
      foreach (engines[i]) if (engines[i] == e) return names[i];
      return "";
    endfunction

    // Why engine `name` cannot be loaded now ("": it can).
    static function string refusal(string name);
      string keys[$], v, given = "", all = "";
      if (name == "tb")
        return "the engine name 'tb' is reserved (+pssvm.tb.* is the generic bench's)";
      foreach (names[i])
        if (names[i] == name)
          return $sformatf("an engine named '%s' is loaded already: name the second one (name=)",
                           name);
      if (engines.size() == 0) return "";
      engine_keys(keys);
      foreach (keys[i])
        if (global_opt(keys[i], v))
          given = {given, given == "" ? "" : ", ", "+pssvm.", keys[i]};
      if (given == "") return "";
      foreach (names[i]) all = {all, names[i], ", "};
      return $sformatf({"%s applies to one engine, and %s%s makes two: ",
                        "give it per engine, +pssvm.<name>.<key>"},
                       given, all, name);
    endfunction

    static function void add(string name, zsp_rt_bc_base e);
      names.push_back(name);
      engines.push_back(e);
    endfunction
  endclass

  // Runs the image's tests: those `+pssunit.tests=SEL` selects (comma-separated
  // globs, `*` and `?`, on `comp::fn` or `fn`), or every test. Each test
  // runs between the setup and teardown hooks; it passes when its calls
  // complete and no pssunit check fails (or, for a test that expects an
  // error, when one of them does). Prints one `PSSVM-TEST: PASS|FAIL name
  // @start..end` line per test (the sim time it started and ended at) and a `PSSVM-SUMMARY:` line.
  //
  // Each test starts on a fresh model and design: before every test but
  // the first, the runner builds the component tree again (engine
  // `fresh`) and resets the design (platform `reset`). A platform that
  // cannot (`can_reset` 0) runs only the first test; the others print
  // `PSSVM-TEST: SKIP name (...)` and count as neither passed nor failed.
  // An image with `@pssunit_pkg::session` functions runs them once, before
  // the first test, and then keeps the model and design from one test to
  // the next (no fresh tree, no reset).
  //
  // With `+pssvm.serve=<name>` (`=1`: the default) the runner is in server mode instead: it
  // registers with the workspace daemon (`PSSC_SIM_SOCKET`, else the
  // cwd's) and answers its requests until the daemon ends the session;
  // each `run {sel}` request runs the tests `sel` selects, as above.
  //
  // With `+pssvm.dbg_on_fail=1` a failing test holds the simulation instead
  // of going on (`PSSVM-DBG: held name @t`; `pssvm_dbg_wait`): a debugger
  // can attach (`pssc sim attach`), the code be reloaded (`pssc sim
  // reload`), and `pssc sim resume [--rerun]` goes on, or runs the test
  // again first. Only the last run of a test counts.
  //
  // With `+pssvm.trace=DIR` each run of a test writes a trace of its
  // events, setup and teardown included, to `DIR/<test-id>.ndjson`
  // (`PSSVM-TRACE: file`), each event with its sim time: `pssc trace show
  // FILE --at 1.234us`.
  class pssvm_runner;
    zsp_rt_bc_ctxt ctxt;
    string     sel[$];
    int        n_pass;
    int        n_fail;
    bit        serving;
    string     serve_name;
    string     top = "";
    bit        dbg_on_fail;
    string     trace_dir = "";
    int        n_skip;
    int        n_runs;      // tests run so far in this simulation
    bit        session_ok = 1;

    function new(zsp_rt_bc_ctxt c);
      string arg;
      string name = pssvm_plusargs::name_of(c.engine);
      ctxt = c;
      if ($value$plusargs("pssunit.tests=%s", arg)) split(arg);
      // +pssvm.[<name>.]serve=<daemon name>; "1": the default one
      if (pssvm_plusargs::get(name, "serve", serve_name) && serve_name != "0") begin
        serving = 1;
        if (serve_name == "1") serve_name = "";
      end
      dbg_on_fail = pssvm_plusargs::flag(name, "dbg_on_fail");
      void'(pssvm_plusargs::get(name, "trace", trace_dir));
    endfunction

    // Server mode: register, then answer requests (simulation time moves
    // by 1 between polls) until the session ends. 0, or 1 when the
    // registration failed.
    task serve(output int failed);
      string sid = ctxt.engine.serve(serve_name, top);
      failed = 0;
      if (sid == "") begin
        $display("PSSVM-SERVE: failed %s", ctxt.engine.error(0));
        failed = 1;
        return;
      end
      $display("PSSVM-SERVE: %s", sid);
      forever begin
        int r = ctxt.engine.poll(100);
        if (r < 0) break;
        if (r == 2) serve_run();
        #1;
      end
      $display("PSSVM-SERVE: end");
    endtask

    // Run the pending `run` request's tests and answer it.
    protected task serve_run();
      sel.delete();
      split(ctxt.engine.pending_sel());
      n_pass = 0;
      n_fail = 0;
      n_skip = 0;
      for (int i = 0; ; i++) begin
        string name = ctxt.engine.test_name(i);
        int was_fail = n_fail;
        if (name == "") break;
        if (!selected(name)) continue;
        run_test(i, name);
        ctxt.engine.serve_test(name, (n_fail == was_fail) ? 1 : 0);
      end
      summary();
      ctxt.engine.serve_done(n_pass, n_fail);
    endtask

    // Does `name` (`comp::fn`) match the selection?
    function bit selected(string name);
      string leaf = name;
      if (sel.size() == 0) return 1;
      for (int i = name.len() - 1; i > 0; i--)
        if (name[i] == ":" && name[i-1] == ":") begin
          leaf = name.substr(i + 1, name.len() - 1);
          break;
        end
      foreach (sel[i])
        if (glob(sel[i], name) || glob(sel[i], leaf)) return 1;
      return 0;
    endfunction

    // Run the selected tests; returns the number that failed.
    task run(output int failed);
      if (serving) begin
        serve(failed);
        return;
      end
      for (int i = 0; ; i++) begin
        string name = ctxt.engine.test_name(i);
        if (name == "") break;
        if (selected(name)) run_test(i, name);
      end
      summary();
      failed = n_fail;
    endtask

    // The `PSSVM-SUMMARY:` line ("..., N skipped" only when some were).
    protected function void summary();
      if (n_skip > 0)
        $display("PSSVM-SUMMARY: %0d passed, %0d failed, %0d skipped", n_pass,
                 n_fail, n_skip);
      else
        $display("PSSVM-SUMMARY: %0d passed, %0d failed", n_pass, n_fail);
    endfunction

    // Does the image have `@pssunit_pkg::session` functions?
    function bit has_session();
      return ctxt.engine.hook("session", 0) != "";
    endfunction

    // Run test `i`. Its set-up, body and tear-down share one tree, the one
    // whose failed checks count, so the engine's `share_tree` is on until the
    // test ends; scenarios the bench starts afterwards get their own again.
    task run_test(int i, string name);
      bit pass;
      if (n_runs > 0 && !has_session() && !ctxt.plat.can_reset()) begin
        $display("PSSVM-TEST: SKIP %s (platform cannot reset: one test per sim)",
                 name);
        n_skip++;
        return;
      end
      void'(ctxt.engine.share_tree(1));
      forever begin
        run_once(i, name, pass);
        if (pass || !dbg_on_fail) break;
        $display("PSSVM-DBG: held %s @%0t", name, $time);
        if (ctxt.engine.dbg_wait(name) != 1) break;
      end
      void'(ctxt.engine.share_tree(0));
      if (pass) n_pass++; else n_fail++;
    endtask

    protected task run_once(int i, string name, output bit pass);
      longint unsigned none[$];
      longint unsigned ret;
      string expect_ = ctxt.engine.test_expect(i);
      int checks, bench;
      time t0 = $time;
      bit ok;
      bit all_ok = 1;
      if (has_session()) begin
        if (n_runs == 0) begin
          hooks("session", session_ok);
          if (!session_ok)
            $display("PSSVM-ERROR: a session function failed: every test fails");
        end
      end else if (n_runs > 0 && ctxt.plat.can_reset()) begin
        if (ctxt.engine.fresh() != 0) begin
          $display("PSSVM-ERROR: fresh tree: %s", ctxt.engine.error(0));
          all_ok = 0;
        end
        ctxt.plat.reset();
      end
      n_runs++;
      all_ok &= session_ok;
      checks = ctxt.engine.checks_failed();
      bench = ctxt.engine.bench_failed();
      if (trace_dir != "") begin
        string f = ctxt.engine.trace(trace_dir, name);
        if (f == "") $display("PSSVM-TRACE: failed %s", ctxt.engine.error(0));
        else $display("PSSVM-TRACE: %s", f);
      end
      hooks("setup", all_ok);
      if (all_ok) begin
        ctxt.call(name, "", none, ret, ok);
        all_ok = ok;
      end
      hooks("teardown", all_ok);
      if (trace_dir != "") void'(ctxt.engine.trace(trace_dir, ""));
      if (ctxt.engine.checks_failed() != checks) all_ok = 0;
      if (ctxt.engine.bench_failed() != bench) all_ok = 0;
      pass = (expect_ == "") ? all_ok : !all_ok;
      $display("PSSVM-TEST: %s %s @%0t..%0t", pass ? "PASS" : "FAIL", name,
               t0, $time);
    endtask

    protected task hooks(string kind, inout bit all_ok);
      longint unsigned none[$];
      longint unsigned ret;
      bit ok;
      for (int j = 0; ; j++) begin
        string fn = ctxt.engine.hook(kind, j);
        if (fn == "") break;
        ctxt.call(fn, "", none, ret, ok);
        if (!ok) all_ok = 0;
      end
    endtask

    protected function void split(string arg);
      int b = 0;
      for (int i = 0; i <= arg.len(); i++)
        if (i == arg.len() || arg[i] == ",") begin
          if (i > b) sel.push_back(arg.substr(b, i - 1));
          b = i + 1;
        end
    endfunction

    // `*` and `?` glob match of the whole of `s`.
    static function bit glob(string p, string s);
      int pi = 0, si = 0, star = -1, mark = 0;
      while (si < s.len()) begin
        if (pi < p.len() && (p[pi] == "?" || p[pi] == s[si])) begin
          pi++; si++;
        end else if (pi < p.len() && p[pi] == "*") begin
          star = pi++; mark = si;
        end else if (star >= 0) begin
          pi = star + 1; si = ++mark;
        end else return 0;
      end
      while (pi < p.len() && p[pi] == "*") pi++;
      return pi == p.len();
    endfunction
  endclass

  // ======================================================================
  // The PSS face (docs/design/pssvm-in-practice.md §3.0.3): a loaded image
  // in PSS terms -- root candidates, instances, exported actions and their
  // fields, executors, listeners. `pssvm::load` gives a `pssvm_if`; a
  // generated `<type>_rt::create(vm, imp, ...)` (`pssc sv-api`) makes a
  // root of it. The generic runtime underneath is `runtime()`.
  // ======================================================================

  // ---- string helpers ------------------------------------------------------

  // The index of the first `ch` (one character) in `s`; -1 if none.
  function automatic int pssvm_str_find(string s, string ch);
    for (int i = 0; i < s.len(); i++) if (s[i] == ch[0]) return i;
    return -1;
  endfunction

  // `s` cut at each `sep` (one character).
  function automatic void pssvm_split(string s, string sep, output string parts[$]);
    int b = 0;
    parts.delete();
    for (int i = 0; i <= s.len(); i++)
      if (i == s.len() || s[i] == sep[0]) begin
        parts.push_back((i > b) ? s.substr(b, i - 1) : "");
        b = i + 1;
      end
  endfunction

  function automatic string pssvm_join(string parts[$], string sep);
    string r;
    foreach (parts[i]) r = (i == 0) ? parts[i] : {r, sep, parts[i]};
    return r;
  endfunction

  // The value of key `key` of the flat JSON object `js`, as text (a
  // string's unescaped, a number's or literal's as written); "" when
  // `js` is not one or has no such key.
  function automatic string pssvm_json_get(string js, string key);
    string pat = {"\"", key, "\":"};
    int n = js.len();
    if (n == 0 || js[0] != "{") return "";
    for (int i = 0; i + pat.len() <= n; i++) begin
      int j;
      string r;
      if (js.substr(i, i + pat.len() - 1) != pat) continue;
      j = i + pat.len();
      while (j < n && js[j] == " ") j++;
      if (j >= n) return "";
      if (js[j] != "\"") begin
        int b = j;
        while (j < n && js[j] != "," && js[j] != "}") j++;
        return (j > b) ? js.substr(b, j - 1) : "";
      end
      j++;
      while (j < n && js[j] != "\"") begin
        if (js[j] == "\\" && j + 1 < n) begin
          j++;
          case (js[j])
            "n": r = {r, "\n"};
            "t": r = {r, "\t"};
            default: r = {r, string'(js[j])};
          endcase
        end else r = {r, string'(js[j])};
        j++;
      end
      return r;
    end
    return "";
  endfunction

  // The default base class of a generated `<type>_imp_base #(BaseT)`.
  // The default base of a generated `<T>_imp_base #(BaseT)`: no
  // behaviour, and a constructor that takes the name a `uvm_object` base
  // would.
  class pssvm_void;
    function new(string name = "");
    endfunction
  endclass

  typedef enum { PSSVM_ERROR, PSSVM_FATAL } pssvm_severity_e;

  // A field override: '{"sz", "64"}, '{"mode", "MEM2PERIPH"}, '{"x1.sz",
  // "8"}; the reserved name "comp" chooses the instance (a path under the
  // root: "dma1").
  typedef struct { string name; string value; } pssvm_override_t;
  typedef pssvm_override_t pssvm_overrides_t[$];
  // One run of a run list (`+pssvm.<name>.run=A:ov;A:ov`, pssvm_if::runs).
  typedef struct { string action; pssvm_overrides_t ov; } pssvm_run_t;

  // What a listener hears.
  class pssvm_event;
    pssvm_severity_e sev;      // PSSVM_ERROR: the call failed; PSSVM_FATAL: the VM cannot go on
    string           action;   // the action or function the call ran
    string           comp_path;
    string           file;     // the PSS location ("" when none)
    int              line;
    string           msg;
    int              call_id;  // tells concurrent calls apart
    // A PSS fatal() that the import object has reported (pss_fatal): the call
    // failed, but do not report it a second time.
    bit              reported;

    function string located();
      return (file == "") ? msg : $sformatf("%s:%0d: %s", file, line, msg);
    endfunction
  endclass

  // Functions: a listener may not consume time.
  interface class pssvm_listener;
    pure virtual function void on_error(pssvm_event e);
    pure virtual function void on_fatal(pssvm_event e);
  endclass

  // An exported action of the image.
  class pssvm_action;
    string           name;     // qualified: "dma_c::xfer_a"
    protected string paths[$];
    protected string types[$];
    protected string root;

    function new(zsp_rt_bc eng, string name, string root);
      this.name = name;
      this.root = root;
      for (int i = 0; ; i++) begin
        string row = eng.action_field(name, i);
        int sp;
        if (row == "") break;
        sp = pssvm_str_find(row, " ");
        paths.push_back(row.substr(0, sp - 1));
        types.push_back(row.substr(sp + 1, row.len() - 1));
      end
    endfunction

    // The fields an override can fix, by dotted path ("sz", "x1.sz").
    function void fields(output string p[$]);
      p = paths;
    endfunction

    // A field's type as PSS writes it ("bit[16]", "enum xfer_mode_e");
    // "" when it has none of that path.
    function string field_type(string path);
      foreach (paths[i]) if (paths[i] == path) return types[i];
      return "";
    endfunction

    // The root candidates it runs under: the VM's root.
    function void roots(output string t[$]);
      t.delete();
      if (root != "") t.push_back(root);
    endfunction
  endclass

  interface class pssvm_if;
    // ---- the image --------------------------------------------------------
    // Root candidates ("dma_c", "pss_top").
    pure virtual function void   roots(output string types[$]);
    // The root's type; "" until a <type>_rt::create.
    pure virtual function string root_type();

    // ---- the model, once a root exists -------------------------------------
    pure virtual function void   instances(output string paths[$]);
    pure virtual function void   executors(output string paths[$]);

    // ---- exported actions, by name -----------------------------------------
    // A qualified name, or a unique `::`-aligned suffix ("xfer_a"); null
    // and error() when ambiguous or unknown.
    pure virtual function pssvm_action find_action(string name);
    pure virtual function void         actions(output pssvm_action list[$]);

    // Traverse exported action `action` with field overrides, in the
    // root's context. A bad override is refused before anything runs;
    // either way a failure reaches the listeners. With `+pssvm.trace=DIR`
    // the run writes a trace, `DIR/<action>.<n>.ndjson` (`pssc cov
    // from-trace`).
    pure virtual task traverse(string action, pssvm_overrides_t ov = '{});

    // ---- outcomes ----------------------------------------------------------
    // Adding one again does nothing: it hears each failure once.
    pure virtual function void   add_listener(pssvm_listener l);
    // Of the calling process's last call: 1 passed, 0 failed.
    pure virtual function int    status();
    // Its failure, located; "" when it passed.
    pure virtual function string error();

    // The generic runtime underneath.
    pure virtual function zsp_rt_bc runtime();

    // ---- runtime options (docs/runtime-options.rst) -------------------------
    // The engine's name: `+pssvm.<name>.<key>` reaches it.
    pure virtual function string name();
    // Option `key` of this engine: `+pssvm.<name>.<key>=<value>`, else
    // `+pssvm.<key>` while it is the only engine. 1 when given.
    pure virtual function bit    option(string key, output string value);
    // Its run list, `+pssvm.<name>.run=A:ov;A:ov` ("A:ov" as parse_run):
    // what a sequence that runs actions by name iterates.
    pure virtual function void   runs(output pssvm_run_t list[$]);
  endclass

  typedef class pssvm_vm;
  typedef class pssvm;

  // Carries the generic runtime's events to a pssvm_vm.
  class pssvm_relay implements zsp_rt_bc_listener;
    pssvm_vm vm;
    function new(pssvm_vm vm);
      this.vm = vm;
    endfunction
    virtual function void on_error(zsp_rt_bc_event e);
      vm.relay(PSSVM_ERROR, e.call_id, e.entry, e.msg, e.reported);
    endfunction
    virtual function void on_fatal(zsp_rt_bc_event e);
      vm.relay(PSSVM_FATAL, e.call_id, e.entry, e.msg, e.reported);
    endfunction
  endclass

  // pssvm_if over a loaded zsp_rt_bc (`pssvm::load`). The methods past
  // pssvm_if are for generated packages (`pssc sv-api`), not testbenches.
  class pssvm_vm implements pssvm_if;
    protected zsp_rt_bc      eng;
    protected zsp_rt_bc_ctxt ctxt;
    protected int            root_h;
    protected string         root_t = "";
    protected pssvm_listener lsn[$];
    protected int            st_of[process];
    protected string         err_of[process];
    protected string         nm;

    function new(zsp_rt_bc eng, string name = "");
      pssvm_relay r = new(this);
      this.eng = eng;
      this.nm  = name;
      eng.add_listener(r);
    endfunction

    virtual function string name();
      return nm;
    endfunction

    virtual function bit option(string key, output string value);
      return pssvm_plusargs::get(nm, key, value);
    endfunction

    virtual function void runs(output pssvm_run_t list[$]);
      string v, items[$];
      list.delete();
      if (!option("run", v)) return;
      pssvm_split(v, ";", items);
      foreach (items[i]) begin
        pssvm_run_t r;
        if (items[i] == "") continue;
        pssvm::parse_run(items[i], r.action, r.ov);
        list.push_back(r);
      end
    endfunction

    // ---- pssvm_if ------------------------------------------------------- //

    virtual function void roots(output string types[$]);
      types.delete();
      for (int i = 0; ; i++) begin
        string t = eng.root_candidate(i);
        if (t == "") break;
        types.push_back(t);
      end
    endfunction

    virtual function string root_type();
      return root_t;
    endfunction

    virtual function void instances(output string paths[$]);
      paths.delete();
      if (root_t == "") return;
      for (int i = 0; eng.instance_type(i) != ""; i++)
        paths.push_back(eng.instance_path(i));
    endfunction

    virtual function void executors(output string paths[$]);
      paths.delete();
      for (int i = 0; ; i++) begin
        string p = eng.exec_path(i);
        if (p == "") break;
        paths.push_back(p);
      end
    endfunction

    virtual function pssvm_action find_action(string name);
      string why;
      string q = resolve(name, why);
      pssvm_action a;
      if (q == "") begin
        set_status(0, why);
        return null;
      end
      a = new(eng, q, root_t);
      return a;
    endfunction

    virtual function void actions(output pssvm_action list[$]);
      string names[$];
      list.delete();
      exported(names);
      foreach (names[i]) begin
        pssvm_action a = new(eng, names[i], root_t);
        list.push_back(a);
      end
    endfunction

    virtual task traverse(string action, pssvm_overrides_t ov = '{});
      string why, comp = "";
      string q;
      int parent, obj;
      longint unsigned ret, none[$];
      bit ok;
      if (root_h == 0) begin
        refuse(action, "", "no root: make one first (<type>_rt::create)");
        return;
      end
      q = resolve(action, why);
      if (q == "") begin
        refuse(action, "", why);
        return;
      end
      foreach (ov[i]) if (ov[i].name == "comp") comp = ov[i].value;
      parent = root_h;
      if (comp != "") begin
        parent = eng.sub(root_h, comp);
        if (parent == 0) begin
          refuse(q, comp, eng.error(0));
          return;
        end
      end
      obj = eng.new_obj(q, parent);
      if (obj == 0) begin
        refuse(q, comp, eng.error(0));
        return;
      end
      foreach (ov[i]) begin
        if (ov[i].name == "comp") continue;
        if (eng.pin(obj, ov[i].name, ov[i].value) != 0) begin
          refuse(q, comp, eng.error(0));
          void'(eng.release_obj(obj));
          return;
        end
      end
      call_traced(obj, q, none, ret, ok);
      set_status(ok, ok ? "" : ctxt.last_error);
      void'(eng.release_obj(obj));
    endtask

    virtual function void add_listener(pssvm_listener l);
      foreach (lsn[i]) if (lsn[i] == l) return;
      lsn.push_back(l);
    endfunction

    virtual function int status();
      process p = process::self();
      return st_of.exists(p) ? st_of[p] : 1;
    endfunction

    virtual function string error();
      process p = process::self();
      return err_of.exists(p) ? err_of[p] : "";
    endfunction

    virtual function zsp_rt_bc runtime();
      return eng;
    endfunction

    // ---- for generated packages ------------------------------------------ //

    // Make root candidate `type_name` the root, its requests served by
    // `plat`, a generated package's implementation of the imports. The
    // package passes `import_hash`, its import API's hash, and
    // `import_sigs`, the same API one import at a time ("<qname> <hash>",
    // joined by ";", as `import_sigs()` gives the image's; "" serves none).
    // When the hashes differ, the image is refused only if it declares an
    // import the package does not serve, or serves with another signature,
    // and the refusal names each; an import the package serves and the
    // image does not declare is no mismatch. An `import_hash` of "" skips
    // the check. An image may add or change
    // actions: the typed actions a package calls are checked by
    // `check_entries`. One root per VM. 1, or 0 with error() and an error
    // event.
    function bit make_root(string type_name, zsp_rt_bc_platform_if plat,
                           string import_hash = "", string import_sigs = "");
      string have, why;
      int sev;
      zsp_rt_bc_ctxt c;
      if (root_h != 0) begin
        refuse(type_name, "", $sformatf("the VM's root is %s already (one root per VM)",
                                         root_t));
        return 0;
      end
      // Loading may have built a tree already. `new_obj` builds it again, and
      // prints the same again: drop what the first one printed.
      while (eng.message_next(sev) != "") ;
      eng.construct_with(plat);
      c = new(eng, plat);
      root_h = eng.new_obj(type_name, 0);
      if (root_h == 0) why = eng.error(0);
      c.drain_messages();    // what init_down and init_up printed
      if (root_h == 0) begin
        // `why` does not name a fatal(); `c` is new, so one it saw is the cause
        refuse(type_name, "", why, c.platform_reported());
        return 0;
      end
      have = eng.import_hash();
      if (import_hash != "" && have != import_hash) begin
        if (have == "")
          why = "this engine or image cannot tell its import API: rebuild the image with this pssc, on pssc's Python VM";
        else
          why = import_mismatch(import_sigs);
        if (why != "") begin
          void'(eng.release_obj(root_h));
          root_h = 0;
          refuse(type_name, "", why);
          return 0;
        end
      end
      root_t = type_name;
      ctxt = c;
      return 1;
    endfunction

    // Why a package serving `served` ("<qname> <hash>;...") cannot serve
    // the image's imports, naming each one; "" when it can.
    protected function string import_mismatch(string served);
      string img[$], pkg[$], kv[$], bad[$];
      string by_name[string];
      if (served != "") pssvm_split(served, ";", pkg);
      foreach (pkg[i]) begin
        pssvm_split(pkg[i], " ", kv);
        if (kv.size() == 2) by_name[kv[0]] = kv[1];
      end
      pssvm_split(eng.import_sigs(), ";", img);
      foreach (img[i]) begin
        pssvm_split(img[i], " ", kv);
        if (kv.size() != 2) continue;
        if (!by_name.exists(kv[0]))
          bad.push_back({kv[0], " (not served)"});
        else if (by_name[kv[0]] != kv[1])
          bad.push_back({kv[0], " (signature differs)"});
      end
      if (bad.size() == 0) return "";
      return {"the image declares imports this package does not serve: ",
              pssvm_join(bad, ", "),
              ". The package serves the imports of the PSS it was generated from; ",
              "either the testbench serves these too (declare them there and ",
              "regenerate the package with pssc sv-api), or the image must not ",
              "declare them"};
    endfunction

    // Check that the root's image has each entry `entries` names, as
    // "<symbol> <hash>" (a generated package's typed actions), with that
    // signature. On a mismatch the root is released. 1, or 0 with error()
    // naming every entry that is missing or changed.
    function bit check_entries(string entries[$]);
      string bad = "";
      foreach (entries[i]) begin
        string sym, want, have;
        int sp = pssvm_str_find(entries[i], " ");
        sym  = (sp > 0) ? entries[i].substr(0, sp - 1) : entries[i];
        want = (sp > 0) ? entries[i].substr(sp + 1, entries[i].len() - 1) : "";
        have = eng.entry_hash(sym);
        if (have == "")
          bad = {bad, bad == "" ? "" : ", ", sym, " (not in the image)"};
        else if (want != "" && have != want)
          bad = {bad, bad == "" ? "" : ", ", sym, " (signature changed)"};
      end
      if (bad == "") return 1;
      if (root_h != 0) void'(eng.release_obj(root_h));
      root_h = 0;
      refuse(root_t, "", {"this package's typed actions do not match the image: ", bad,
                          "; run pssc sv-api on this image, or run them by name"});
      root_t = "";
      return 0;
    endfunction

    // Call function `fn` of the root without letting time pass (a
    // constructor: construction calls solve imports only). It runs on the
    // initial tree, so every scenario starts from what it wrote. 1, or 0.
    function bit call_now(string fn, longint unsigned args[$]);
      int h;
      zsp_rt_bc_status_e st;
      void'(eng.share_tree(1));
      h = eng.call_obj(root_h, fn, args);
      void'(eng.share_tree(0));
      if (h == 0) begin
        refuse(fn, "", eng.error(0));
        return 0;
      end
      eng.set_time(zsp_rt_bc_now_fs());
      st = eng.run(h);
      if (ctxt != null) ctxt.drain_messages();
      if (st != ZSP_RT_BC_DONE) begin
        string e = (st == ZSP_RT_BC_ERROR) ? eng.error(h)
                   : $sformatf("%s waits (%s): a constructor may not", fn, st.name());
        eng.call_end(h);
        refuse(fn, "", e, ctxt != null && ctxt.platform_reported(e));
        return 0;
      end
      eng.call_end(h);
      return 1;
    endfunction

    // Call function `fn` of the instance at `path` ("" the root), in the
    // scenario of `ctx` (0: the one whose import calls this, else the only
    // one running). Its result.
    task call_fn(string path, string fn, longint unsigned args[$],
                 output longint unsigned ret, input longint unsigned ctx = 0);
      int c = root_h;
      bit ok;
      ret = 0;
      if (path != "") c = eng.sub(root_h, path);
      if (c == 0) begin
        refuse(fn, path, eng.error(0));
        return;
      end
      ctxt.call_obj(c, fn, args, ret, ok, ctx);
      set_status(ok, ok ? "" : ctxt.last_error);
    endtask

    // Call interrupt handler `fn` of the root for line `line` (bug 28): a
    // handler with a parameter (notify_irq(int irq)) gets the line; one with
    // none is called with none. `ctx` as for `call_fn`.
    task call_irq(string fn, int unsigned line, output longint unsigned ret,
                  input longint unsigned ctx = 0);
      longint unsigned args[$] = '{longint'(line)}, none[$];
      string want = "takes 0 arguments", e;
      int h;
      bit ok;
      ctxt.engine.set_time(zsp_rt_bc_now_fs());
      ctxt.plat.time_exp = ctxt.engine.time_exp();
      h = ctxt.start_obj(root_h, fn, args, ctx);
      if (h == 0) begin
        e = ctxt.engine.error(0);
        for (int i = 0; i + want.len() <= e.len(); i++)
          if (e.substr(i, i + want.len() - 1) == want) begin
            h = ctxt.start_obj(root_h, fn, none, ctx);
            break;
          end
      end
      ctxt.run_call(h, fn, ret, ok);
      set_status(ok, ok ? "" : ctxt.last_error);
    endtask

    // Traverse exported action `qname` with its export's arguments.
    task run_action(string qname, longint unsigned args[$]);
      longint unsigned ret;
      bit ok;
      int obj = eng.new_obj(qname, root_h);
      if (obj == 0) begin
        refuse(qname, "", eng.error(0));
        return;
      end
      call_traced(obj, qname, args, ret, ok);
      set_status(ok, ok ? "" : ctxt.last_error);
      void'(eng.release_obj(obj));
    endtask

    // Run action object `obj`; with `+pssvm.trace=DIR`, into a trace of its
    // own, `DIR/<qname>.<n>.ndjson` (`PSSVM-TRACE: file`), n counting the
    // runs traced. A run that starts while another is traced is in that
    // trace: the engine records one at a time.
    protected int n_traced;
    protected int tracing;
    protected task call_traced(int obj, string qname, longint unsigned args[$],
                               output longint unsigned ret, output bit ok);
      string dir, f = "";
      if (tracing == 0 && option("trace", dir) && dir != "") begin
        f = eng.trace(dir, $sformatf("%s.%0d", qname, ++n_traced));
        if (f == "") $display("PSSVM-TRACE: failed %s", eng.error(0));
        else $display("PSSVM-TRACE: %s", f);
      end
      if (f != "") tracing++;
      ctxt.call_obj(obj, qname, args, ret, ok);
      if (f != "") begin
        tracing--;
        void'(eng.trace(dir, ""));
      end
    endtask

    // The run context, for a testbench that notifies (`ctxt().notify`).
    function zsp_rt_bc_ctxt run_ctxt();
      return ctxt;
    endfunction

    // ---- events ------------------------------------------------------------ //

    // A generic event, in PSS terms, to the listeners; with none, a fatal
    // ends the simulation (an error was printed where it happened).
    function void relay(pssvm_severity_e sev, int call_id, string entry,
                        string msg, bit reported = 0);
      pssvm_event e = new;
      e.sev = sev;
      e.reported = reported;
      e.call_id = call_id;
      e.action = entry;
      e.msg = pssvm_json_get(msg, "message");
      if (e.msg == "") e.msg = msg;
      e.file = pssvm_json_get(msg, "file");
      e.line = pssvm_json_get(msg, "line").atoi();
      if (sev == PSSVM_FATAL && lsn.size() == 0)
        $fatal(1, "PSSVM FATAL: %s", e.located());
      foreach (lsn[i])
        if (sev == PSSVM_FATAL) lsn[i].on_fatal(e);
        else lsn[i].on_error(e);
    endfunction

    protected function void set_status(bit ok, string why);
      process p = process::self();
      st_of[p] = int'(ok);
      err_of[p] = why;
    endfunction

    // A call refused before it ran: printed, an error event, and status.
    // `reported`: as pssvm_event's (a constructor's fatal()).
    protected function void refuse(string action, string comp, string why,
                                   bit reported = 0);
      pssvm_event e = new;
      string m = pssvm_json_get(why, "message");
      if (m == "") m = why;
      $display("PSSVM-ERROR: %s: %s", action, m);
      set_status(0, m);
      e.sev = PSSVM_ERROR;
      e.action = action;
      e.comp_path = comp;
      e.msg = m;
      e.reported = reported;
      foreach (lsn[i]) lsn[i].on_error(e);
    endfunction

    protected function void exported(output string names[$]);
      names.delete();
      for (int i = 0; ; i++) begin
        string n = eng.action_name(i);
        if (n == "") break;
        names.push_back(n);
      end
    endfunction

    // The exported action `name` denotes (pssc qnames.lookup): itself, or
    // the one name ending "::<name>". "" with `why` otherwise.
    function string resolve(string name, output string why);
      string names[$], hits[$], all;
      exported(names);
      foreach (names[i]) if (names[i] == name) return name;
      foreach (names[i])
        if (names[i].len() > name.len() + 2 &&
            names[i].substr(names[i].len() - name.len() - 2, names[i].len() - 1)
              == {"::", name})
          hits.push_back(names[i]);
      if (hits.size() == 1) return hits[0];
      if (hits.size() > 1) begin
        why = {name, " is ambiguous: ", pssvm_join(hits, ", ")};
        return "";
      end
      why = (names.size() == 0)
          ? {"no exported action '", name, "' (the image under ", root_t,
             " exports none)"}
          : {"no exported action '", name, "'; exported: ", pssvm_join(names, ", ")};
      return "";
    endfunction
  endclass

  // The factory, and helpers for strings from plusargs and tables.
  class pssvm;
    // What PSS is asking of the calling process: these three are for the body
    // of an import or a bus access. The first two hold until that task
    // returns, however long it takes and whatever else runs. A process the
    // task forks is outside: read them before the fork and pass them on.

    // The context (scenario and executor) that made the access or import:
    // the first argument of an exported function. null outside one, and
    // during construction.
    static function chandle get_context();
      zsp_rt_bc_req r = zsp_rt_bc_ctxt::served();
      return zsp_rt_bc_to_handle((r != null) ? r.ctx : 0);   // 0 is null
    endfunction

    // The action run (stimulus id, `top_a#0.l2#0`) that made it; "" outside
    // an action.
    static function string stim_id();
      zsp_rt_bc_req r = zsp_rt_bc_ctxt::served();
      return (r != null) ? r.stim_id : "";
    endfunction

    // Whether `ctxt` can still be used: 0 once its scenario has ended, and
    // for null. With several engines, whether it is live in any of them.
    static function bit is_live(chandle ctxt);
      longint unsigned c = zsp_rt_bc_from_handle(ctxt);
      if (c == 0) return 0;
      foreach (pssvm_plusargs::engines[i])
        if (pssvm_plusargs::engines[i].is_live(c) > 0) return 1;
      return 0;
    endfunction

    // Load image `img` as an engine named by `opts`'s `name=`, else its
    // root type (`root=`, else the image's own). `img` "": the image of
    // `+pssvm.<name>.img` / `+pssvm.img`. Each load option given as
    // `+pssvm.[<name>.]<key>` wins over `opts` ("seed=7", ...). null, with
    // the error printed (`PSSVM-ERROR: pssvm::load: ...`), on failure.
    static function pssvm_if load(string img = "", string opts = "");
      return load_as("", img, opts);
    endfunction

    // `load`, naming the engine `name` (an instance path, say).
    static function pssvm_if load_as(string name, string img = "",
                                     string opts = "");
      string n = name, v, why;
      zsp_rt_bc e;
      pssvm_vm vm;
      v = zsp_rt_bc_take_opt(opts, "name");
      if (n == "") n = v;
      if (n == "" && img == "" && pssvm_plusargs::engines.size() > 0)
        return refuse_load(n, {"a second engine needs a name: pssvm::load_as(name) ",
                               "and +pssvm.<name>.img=FILE"});
      if (img == "" && !pssvm_plusargs::get(n, "img", img))
        return refuse_load(n, (n == "")
          ? "no image: pass one, or +pssvm.img=FILE"
          : $sformatf("no image: pass one, or +pssvm.%s.img=FILE", n));
      if (n == "") begin
        string ro = opts;
        n = zsp_rt_bc_take_opt(ro, "root");
      end
      if (n == "") n = zsp_rt_bc::image_root(img);
      // An engine that cannot read the image's root (the C variant) runs
      // unnamed while it is the only one: the global options reach it.
      if (n == "" && pssvm_plusargs::engines.size() > 0)
        return refuse_load(n, $sformatf({"%s: cannot tell its root (this engine ",
                                         "cannot read it): name the engine (name=)"},
                                        img));
      why = pssvm_plusargs::refusal(n);
      if (why != "") return refuse_load(n, why);
      begin
        string keys[$];
        pssvm_plusargs::engine_keys(keys);
        foreach (keys[i])
          if (pssvm_plusargs::load_key(keys[i]) && pssvm_plusargs::get(n, keys[i], v)) begin
            void'(zsp_rt_bc_take_opt(opts, keys[i]));
            opts = {opts, opts == "" ? "" : ",", keys[i], "=", v};
          end
      end
      e = zsp_rt_bc::load(img, opts);
      if (e == null) return null;
      pssvm_plusargs::add(n, e);
      vm = new(e, n);
      return vm;
    endfunction

    local static function pssvm_if refuse_load(string name, string why);
      $display("PSSVM-ERROR: pssvm::load%s: %s",
               name == "" ? "" : {" ", name}, why);
      return null;
    endfunction

    // "sz=64,mode=MEM2PERIPH" -> '{'{"sz","64"}, '{"mode","MEM2PERIPH"}}.
    static function pssvm_overrides_t parse_overrides(string s);
      pssvm_overrides_t ov;
      string items[$];
      pssvm_split(s, ",", items);
      foreach (items[i]) begin
        pssvm_override_t o;
        int eq = pssvm_str_find(items[i], "=");
        if (items[i] == "") continue;
        if (eq < 0) begin
          o.name = items[i];
          o.value = "";
        end else begin
          o.name = (eq > 0) ? items[i].substr(0, eq - 1) : "";
          o.value = (eq + 1 < items[i].len())
                    ? items[i].substr(eq + 1, items[i].len() - 1) : "";
        end
        ov.push_back(o);
      end
      return ov;
    endfunction

    // "xfer_a:sz=64,mode=MEM2PERIPH" -> "xfer_a" and its overrides.
    static function void parse_run(string s, output string action,
                                   output pssvm_overrides_t ov);
      int c = -1;
      // the first ':' not in a '::' ("dma_c::xfer_a:sz=64")
      for (int i = 0; i < s.len(); i++)
        if (s[i] == ":") begin
          if (i + 1 < s.len() && s[i + 1] == ":") begin
            i++;
            continue;
          end
          c = i;
          break;
        end
      ov.delete();
      if (c < 0) begin
        action = s;
        return;
      end
      action = (c > 0) ? s.substr(0, c - 1) : "";
      if (c + 1 < s.len()) ov = parse_overrides(s.substr(c + 1, s.len() - 1));
    endfunction
  endclass
endpackage

// Where the PSS model is, as signals (load option `dbg_signal=1`, `+pssvm.dbg_signal=1`): instantiate it
// anywhere (`pssvm_dbg u_pssvm_dbg();`) and add its signals to the
// waveform. `cur_op` is the function a call runs, `cur_file`/`cur_line`
// the statement it last stopped at; `seq` counts the updates.
module pssvm_dbg;
  string cur_op;
  string cur_file;
  int    cur_line;
  int    seq;

  always @(zsp_rt_bc_pkg::zsp_rt_bc_dbg_seq) begin
    cur_op   = zsp_rt_bc_pkg::zsp_rt_bc_dbg_op;
    cur_file = zsp_rt_bc_pkg::zsp_rt_bc_dbg_file;
    cur_line = zsp_rt_bc_pkg::zsp_rt_bc_dbg_line;
    seq      = zsp_rt_bc_pkg::zsp_rt_bc_dbg_seq;
  end
endmodule
