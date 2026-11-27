# PSS VM Design

PSS VM is a PSS interpreter built on top of the Zuspec bytecode interpreter.

rt-bc interprets a bytecode description of objects. Currently, the canonical
implemnentation is Python. We may have a C implementation in the future --
possibly with JIT execution. 

rt-bc must implement a consistent access API in SV and Python. If the C 
runtime is built, it will offer its own API as well.

An instance of the rt-bc is constructed from a .zbc stream -- most likely
a file, but potentially a stream of bytes.

A rt-bc instance:
- exposes global exported methods that may be called
- exposes global imported methods that must be linked before calling
- provides methods for constructing object instances
- provides methods for calling global and object methods, and managing arguments and return values
  - Marshal 
  - Interpret returns
  - method calls can either be blocking or non-blocking
    - a blocking method call returns a continuation object
- Provides methods for vm evaluation
  - Any pending activity that can be evaluated?
  - Evaluate next elegeable thread

This has a very similar shape to the Python C API, in a sense
- It's likely that we'll need to manage object ref counts as well

Might want to consder a native-execution model based on host memory layout
- BC instructions operate directly on natively-represented data structures
- Interop with native code snippets

## PSS on be-bc
PSS semantics are built on top of be-bc:
- component is a data object with:
  - exposed target and solve methods
  - exposed process methods -- do_init
  - constructor with no arguments
- action is a data object with:
  - constructor that accepts parent context (typically root)
  - 'traverse' method that handles lifecycle
    - select real context
    - bind I/O and resources
    - evaluate body or activity

We'll likely want a 'pssc_vm_pkg' with utilities for working with
rt-bc in PSS terms. 

We generate a concrete SV interface custom to the import/export functions. 
- Factory is the constructor for a runtime context
  - Accepts import-API interface handle
    - Generated package provides a base implementation with backstops for unimplemented functions
    - Generated package provides an adapter to interface-class type
  - Accepts parameters of the root 'initializae' method if defined
- Return is a root interface that extends from the export interface API and provides action-traversal tasks
  - Ours will provide a generic action-traversal task
- Need a way to provide executor context as an abstract interface type


- TBD: Handling generic types in SV
  - pss_pkg::chandle_if -- this allows us to cast to a derived interface type (?)

## Standalone
The PSS VM runs in a custom Python environment for unit testing and 
when a Python device model is provided.

## Python Integration

## SystemVerilog Integration

##