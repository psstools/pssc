"""Register objects: what a generated register-group class is built from.

A generated group class is a subclass of `RegGroup` whose class attributes are
`Reg`, `RegArray`, `Group` and `GroupArray` descriptors, one per PSS field:

    class dma_ch_regs_c(RegGroup):
        csr = Reg("csr", 0x0, 32, dma_csr_s, "READWRITE")   # regs.csr @ 0x0
        sz = Reg("sz", 0x4, 32, None, "READONLY")

    regs = dma_regs_c(bus, base=0x1000)
    regs.csr.write_val(1)          # bus.write32(0x1000, 1)
    regs.ch[2].sz.read_val()       # bus.read32(<folded address>)

Reading an attribute gives a bound register (`BoundReg`): the register, its
group and its address. It is made the first time it is reached and kept on
the group, and its address is read from the group's base on each access, so a
later `set_handle` moves it too. It has only the methods its direction allows, so a
write to a READONLY register is an `AttributeError` naming the register, and
`hasattr` answers honestly.

The port is the object whose `read<N>`/`write<N>` the accesses call: the
model's import object, or an `ExecutorPort` for a model with executors. The
async half (`aio.RegGroup`) shares these descriptors and binds to coroutine
registers instead.
"""
from __future__ import annotations

__all__ = ["Reg", "RegArray", "Group", "GroupArray", "RegGroup", "BoundReg",
           "ExecutorPort"]

#: The PSS register directions, in the order of `RegGroup._pss_bound`.
_ACCESS = ("READONLY", "WRITEONLY", "READWRITE")

#: The methods a bound register may have; the ones its direction forbids are
#: absent, and asking for one gives the direction in the message.
_METHODS = ("read_val", "read", "write_val", "write", "write_val_masked")


def _join(path, name):
    return f"{path}.{name}" if path else name


class Reg(object):
    """One register of a group, at *offset* from the group's base.

    *bits* is the bus width: it picks `read<N>`/`write<N>`. *value_bits* is the
    width of the register's value type, kept for tools and `repr`; the runtime
    masks nothing (field masking is `RegValue.pack`'s). *value_type* is the
    `RegValue` subclass `read`/`write` convert through, or None for a plain
    integer register, where `read` is `read_val`.
    """

    __slots__ = ("name", "offset", "bits", "value_type", "access", "path",
                 "value_bits", "_kind", "_rd", "_wr")

    def __init__(self, name, offset, bits, value_type=None, access="READWRITE",
                 path=None, value_bits=None):
        if access not in _ACCESS:
            raise ValueError(f"{name}: access must be one of {_ACCESS}, "
                             f"not {access!r}")
        self.name = name
        self.offset = offset
        self.bits = bits
        self.value_type = value_type
        self.access = access
        self.path = path
        self.value_bits = bits if value_bits is None else value_bits
        self._kind = _ACCESS.index(access)
        self._rd = f"read{bits}"
        self._wr = f"write{bits}"

    def __get__(self, group, owner=None):
        if group is None:
            return self
        bound = group._pss_children.get(self)
        if bound is None:
            bound = group._pss_bound[self._kind](group, self, self.offset)
            group._pss_children[self] = bound
        return bound

    def __set__(self, group, value):
        raise AttributeError(f"{self.name}: a register is not assignable; "
                             f"use write() or write_val()")

    def __repr__(self):
        return (f"{type(self).__name__}({self.name!r}, {self.offset:#x}, "
                f"{self.bits}, {self.access})")


class RegArray(Reg):
    """*count* registers, *stride* bytes apart. `group.R[i]` is register i."""

    __slots__ = ("count", "stride")

    def __init__(self, name, offset, bits, value_type=None, access="READWRITE",
                 count=1, stride=None, path=None, value_bits=None):
        super().__init__(name, offset, bits, value_type, access, path,
                         value_bits)
        self.count = count
        self.stride = bits // 8 if stride is None else stride

    def __get__(self, group, owner=None):
        if group is None:
            return self
        view = group._pss_children.get(self)
        if view is None:
            view = _RegArrayView(group, self)
            group._pss_children[self] = view
        return view


def _check_index(i, count, what):
    # PSS has no negative indices, so -1 is refused, not wrapped.
    if not isinstance(i, int) or isinstance(i, bool):
        raise TypeError(f"{what}: index must be an int, not {type(i).__name__}")
    if not 0 <= i < count:
        raise IndexError(f"{what}[{i}]: index out of range 0..{count - 1}")


class _RegArrayView(object):
    __slots__ = ("_group", "_spec", "_items")

    def __init__(self, group, spec):
        self._group = group
        self._spec = spec
        self._items = {}

    def __getitem__(self, i):
        bound = self._items.get(i) if i.__class__ is int else None
        if bound is None:
            spec = self._spec
            group = self._group
            _check_index(i, spec.count, _join(group._pss_path, spec.name))
            bound = group._pss_bound[spec._kind](
                group, spec, spec.offset + i * spec.stride, i)
            self._items[i] = bound
        return bound

    def __len__(self):
        return self._spec.count

    def __iter__(self):
        for i in range(self._spec.count):
            yield self[i]

    def __repr__(self):
        spec = self._spec
        return (f"<{_join(self._group._pss_path, spec.name)}"
                f"[{spec.count}] stride {spec.stride:#x}>")


class BoundReg(object):
    """A register of one group instance: its address and its accesses.

    The concrete class is one of `_RO`, `_WO`, `_RW`, chosen by the register's
    direction; a method the direction forbids is absent.
    """

    __slots__ = ("_group", "_spec", "_offset", "_index")

    def __init__(self, group, spec, offset, index=None):
        self._group = group
        self._spec = spec
        self._offset = offset
        self._index = index

    @property
    def addr(self):
        """The register's address now: the group's base plus its offset in
        the group, so a `set_handle` after the register was first reached is
        seen."""
        return self._group._pss_addr() + self._offset

    @property
    def path(self):
        p = _join(self._group._pss_path, self._spec.name)
        return p if self._index is None else f"{p}[{self._index}]"

    def __getattr__(self, name):
        if name in _METHODS:
            raise AttributeError(f"{self.path} is {self._spec.access}: "
                                 f"no {name}")
        raise AttributeError(f"{type(self).__name__!r} object has no "
                             f"attribute {name!r}")

    def __repr__(self):
        return f"<{self.path} @ {self.addr:#x}>"


class _ReadMixin(object):
    __slots__ = ()

    def read_val(self):
        return getattr(self._group._pss_port, self._spec._rd)(self.addr)

    def read(self):
        raw = self.read_val()
        vt = self._spec.value_type
        return raw if vt is None else vt.unpack(raw)


class _WriteMixin(object):
    __slots__ = ()

    def write_val(self, value):
        getattr(self._group._pss_port, self._spec._wr)(self.addr, value)

    def write(self, value):
        self.write_val(value if self._spec.value_type is None
                       else value.pack())


class _RO(_ReadMixin, BoundReg):
    __slots__ = ()


class _WO(_WriteMixin, BoundReg):
    __slots__ = ()


class _RW(_ReadMixin, _WriteMixin, BoundReg):
    __slots__ = ()

    def write_val_masked(self, mask, val):
        cur = self.read_val()
        self.write_val((cur & ~mask) | (val & mask))


class Group(object):
    """A sub-group field: an instance of group class *cls* at *offset*.

    The child is made once per parent instance and cached; its base follows
    the parent's, so a parent's `set_handle` is seen through it.
    """

    __slots__ = ("cls", "offset", "name")

    def __init__(self, cls, offset, name=None):
        self.cls = cls
        self.offset = offset
        self.name = name

    def __set_name__(self, owner, name):
        if self.name is None:
            self.name = name

    def __get__(self, group, owner=None):
        if group is None:
            return self
        child = group._pss_children.get(self.name)
        if child is None:
            child = self.cls._pss_child(group, self.offset,
                                        _join(group._pss_path, self.name))
            group._pss_children[self.name] = child
        return child

    def __set__(self, group, value):
        raise AttributeError(f"{self.name}: a register group is not assignable")


class GroupArray(Group):
    """*count* sub-groups of class *cls*, *stride* bytes apart."""

    __slots__ = ("count", "stride")

    def __init__(self, cls, offset, count, stride, name=None):
        super().__init__(cls, offset, name)
        self.count = count
        self.stride = stride

    def __get__(self, group, owner=None):
        if group is None:
            return self
        view = group._pss_children.get(self.name)
        if view is None:
            view = _GroupArrayView(group, self)
            group._pss_children[self.name] = view
        return view


class _GroupArrayView(object):
    __slots__ = ("_group", "_spec", "_items")

    def __init__(self, group, spec):
        self._group = group
        self._spec = spec
        self._items = {}

    def __getitem__(self, i):
        child = self._items.get(i) if i.__class__ is int else None
        if child is None:
            spec = self._spec
            path = _join(self._group._pss_path, spec.name)
            _check_index(i, spec.count, path)
            child = spec.cls._pss_child(self._group,
                                        spec.offset + i * spec.stride,
                                        f"{path}[{i}]")
            self._items[i] = child
        return child

    def __len__(self):
        return self._spec.count

    def __iter__(self):
        for i in range(self._spec.count):
            yield self[i]

    def __repr__(self):
        spec = self._spec
        return (f"<{_join(self._group._pss_path, spec.name)}"
                f"[{spec.count}] stride {spec.stride:#x}>")


class RegGroup(object):
    """The base of a generated register-group class.

    A root group is made with the port its accesses go through and its base
    address; `set_handle` moves it. A sub-group is made by its parent's
    `Group` field and follows the parent's base; its own `set_handle` raises.
    """

    #: Bound-register classes by direction (`_ACCESS` order). The async
    #: `aio.RegGroup` replaces them with coroutine ones.
    _pss_bound = (_RO, _WO, _RW)

    def __init__(self, port, base=0, path=""):
        self._pss_port = port
        self._pss_base = base
        self._pss_parent = None
        self._pss_path = path
        self._pss_children = {}

    @classmethod
    def _pss_child(cls, parent, offset, path):
        child = cls.__new__(cls)
        child._pss_port = parent._pss_port
        child._pss_base = offset
        child._pss_parent = parent
        child._pss_path = path
        child._pss_children = {}
        return child

    def _pss_addr(self):
        """This group's address: its base, plus its parents' for a child (where
        `_pss_base` is the offset in the parent)."""
        if self._pss_parent is None:
            return self._pss_base
        return self._pss_parent._pss_addr() + self._pss_base

    def set_handle(self, base):
        """Move this group to *base*. Only a root group can be moved."""
        if self._pss_parent is not None:
            raise AttributeError(f"{self._pss_path}: a sub-group follows its "
                                 f"parent; call set_handle on the root")
        self._pss_base = base

    def _pss_walk(self):
        """Yield `(path, Reg|RegArray, group)` for every register under this
        group, in declaration order, sub-groups (each element of an array)
        included. For tools; PROVISIONAL, and may change."""
        for cls in reversed(type(self).__mro__):
            for name, attr in vars(cls).items():
                if isinstance(attr, Reg):
                    yield _join(self._pss_path, attr.name), attr, self
                elif isinstance(attr, GroupArray):
                    for child in getattr(self, name):
                        yield from child._pss_walk()
                elif isinstance(attr, Group):
                    yield from getattr(self, name)._pss_walk()

    __iter_regs__ = _pss_walk

    def __repr__(self):
        return (f"<{type(self).__name__} {self._pss_path or '(root)'} "
                f"@ {self._pss_addr():#x}>")


class ExecutorPort(object):
    """The port of a component with executors: each access goes to the
    component's executor, with a fresh descriptor.

    The executor is looked up at access time (`comp._pss_xtr` is bound after
    construction); *make_desc* is called once per access, as the accessor
    methods build their descriptor today. For an async model the executor's
    methods are coroutines, which this returns for the caller to await.
    """

    __slots__ = ("_comp", "_make_desc")

    def __init__(self, comp, make_desc):
        self._comp = comp
        self._make_desc = make_desc

    def read8(self, addr):   return self._comp._pss_xtr.read8(addr, self._make_desc())

    def read16(self, addr):  return self._comp._pss_xtr.read16(addr, self._make_desc())

    def read32(self, addr):  return self._comp._pss_xtr.read32(addr, self._make_desc())

    def read64(self, addr):  return self._comp._pss_xtr.read64(addr, self._make_desc())

    def write8(self, addr, data):
        return self._comp._pss_xtr.write8(addr, data, self._make_desc())

    def write16(self, addr, data):
        return self._comp._pss_xtr.write16(addr, data, self._make_desc())

    def write32(self, addr, data):
        return self._comp._pss_xtr.write32(addr, data, self._make_desc())

    def write64(self, addr, data):
        return self._comp._pss_xtr.write64(addr, data, self._make_desc())
