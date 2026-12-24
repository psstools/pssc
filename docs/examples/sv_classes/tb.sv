module tb;
  import zsp_rt_pkg::*;
  import zsp_gen_pkg::*;

  class my_api extends import_api_base;
    virtual task start_transfer(bit [31:0] src, bit [15:0] len);
      $display("[%0t] %0d bytes from 0x%08x", $time, len, src);
      #10;  // drive the bus here
    endtask
  endclass

  initial begin
    my_api api = new();
    export_api_if model = dma_c::type_id().create(api);
    repeat (3) model.test_a();
    $finish;
  end
endmodule
