
PSS supports an opaque handle type of 'chandle'. This can be used
to allow PSS to hold a handle produced by the environment without 
knowing type type or content. It can be used by PSS to pass an 
opaque handle to the environment without the environmnent knowing
about it.

Currently, PSS maps 'chandle' to SystemVerilog 'chandle'. This is
almost entirely wrong:
- chandle can only be created in SystemVerilog via DPI functions. 
  This means that users cannot give PSS a class handle to return.
- In some cases, we want to interpret handles passed from PSS as
  SystemVerilg classes. This cannot be done with 'chandle'.

## PSS SystemVerilog types package

```systemverilog
typedef longint unsigned addr_value_t;

interface class chandle_if;
  /**
   * Returns a chandle if available. null otherwise
   */
  pure virtual function chandle as_chandle();
endclass

interface class chandle_value_if #(type T=int) extends chandle_if;
  pure virtual function T as_value();
endclass

class chandle_factory #(type T=int) implements chandle_value_if #(T);

  static function chandle_value_if #(T) create(T val);
    // implementation-specific
  endfunction

endclass

interface class mem_if;
  pure virtual task read8(input addr_value_t addr, output byte unsigned data);
  pure virtual task write8(input addr_value_t addr, input byte unsigned data);
endclass
```

```systemverilog
interface class my_model_export_if extends chandle_if, mem_if;
  // This allows us to cast a context chandle to my_model_export_if
endclass

interface class my_model_engine_if extends my_model_export_if;
  // Has methods for running exported actions
endclass


```


Proposed: introduce an interface-class to represent 