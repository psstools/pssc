// pssvm_uvm_pkg -- the PSS VM in a UVM bench, both ways. Compile after
// uvm_pkg, zsp_rt_bc_pkg and pssvm_pkg; a bench without UVM leaves this
// file out.
//
//   vm.add_listener(pssvm_uvm_listener::get());   // VM failures -> UVM
//   pssvm_report_catcher::install();              // UVM failures -> the VM
//
// The listener reports a call that failed as uvm_error and a fatal as
// uvm_fatal, under id "PSSVM", located at the PSS source. A PSS fatal() that
// the import object has reported (pss_out_if::pss_fatal) is not reported again.
//
// Every uvm_error and uvm_fatal (uvm_warning too with `warnings` set) goes
// to the engines loaded through `pssvm_report`, which records it against
// the action in flight and fails the test; the report itself passes
// through unchanged.
package pssvm_uvm_pkg;
  import uvm_pkg::*;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;

  // The VM's failures as UVM reports: a call that failed is a uvm_error,
  // a fatal a uvm_fatal (which ends the test), attributed to the action.
  class pssvm_uvm_listener implements pssvm_listener;
    static pssvm_uvm_listener inst;

    static function pssvm_uvm_listener get();
      if (inst == null) inst = new();
      return inst;
    endfunction

    virtual function void on_error(pssvm_event e);
      if (e.reported) return;
      `uvm_error("PSSVM", $sformatf("%s: %s", e.action, e.located()))
    endfunction

    virtual function void on_fatal(pssvm_event e);
      `uvm_fatal("PSSVM", $sformatf("%s: %s", e.action, e.located()))
    endfunction
  endclass

  class pssvm_report_catcher extends uvm_report_catcher;
    `uvm_object_utils(pssvm_report_catcher)

    // Forward uvm_warning reports too (recorded, not failing).
    bit warnings;
    // Forward only reports whose id matches this glob ("" = every id).
    string id_glob;

    static pssvm_report_catcher inst;

    function new(string name = "pssvm_report_catcher");
      super.new(name);
    endfunction

    // Add the catcher to every component (once).
    static function pssvm_report_catcher install();
      if (inst == null) begin
        inst = new();
        uvm_report_cb::add(null, inst);
      end
      return inst;
    endfunction

    virtual function action_e catch();
      string sev, keys[string];
      case (get_severity())
        UVM_FATAL:   sev = "fatal";
        UVM_ERROR:   sev = "error";
        UVM_WARNING: sev = warnings ? "warning" : "";
        default:     sev = "";
      endcase
      // the model's own failures are not the bench's: pssvm_uvm_listener's,
      // and a PSS fatal() an import object reports as uvm_fatal, id "PSS"
      if (sev == "" || get_id() == "PSSVM" ||
          (sev == "fatal" && get_id() == "PSS") ||
          (id_glob != "" && !uvm_is_match(id_glob, get_id())))
        return THROW;
      keys["component"] = get_client().get_full_name();
      keys["file"] = $sformatf("%s:%0d", get_fname(), get_line());
      void'(pssvm_report("uvm", sev, get_id(), get_message(), keys));
      return THROW;
    endfunction
  endclass
endpackage
