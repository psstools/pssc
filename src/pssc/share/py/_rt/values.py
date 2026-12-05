"""Bases of the generated value classes: register values and plain structs."""

__all__ = ["RegValue", "Struct", "copy_list"]


class RegValue(object):
    """Base of every register value class: a bit layout, packed and unpacked.

    A subclass declares `LAYOUT` -- `(name, lsb, width)` in declaration order,
    LSB first -- and `BITS`. Everything else is here.

    Fields are plain attributes, so a value is built and edited the way the PSS
    body does it (`csr.CH_EN = 1`) and `__slots__` turns a misspelled field name
    into an AttributeError instead of a silently ignored assignment.
    """

    # Annotated because a subclass narrows them and an unannotated `()` is
    # inferred as the empty-tuple TYPE, which nothing can override. The
    # generated module states its platform seam as a Protocol; a type checker
    # that has to be told to ignore the rest of the file would make that claim
    # worth less.
    __slots__: tuple = ()

    LAYOUT: tuple = ()
    BITS: int = 0

    def __init__(self, **fields):
        self._pss_defaults()
        for name, value in fields.items():
            if name not in self.__slots__:
                raise TypeError("%s has no field %r; it has: %s" % (
                    type(self).__name__, name,
                    ", ".join(n for n, _, _ in self.LAYOUT)))
            setattr(self, name, value)

    def _pss_defaults(self):
        """Every field at its default. A layout whose fields declare other
        defaults extends this."""
        for name, _, _ in self.LAYOUT:
            setattr(self, name, 0)

    def _pss_assign(self, other):
        """`self = other` in PSS: field by field, in place (LRM 8.3)."""
        for name, _, _ in self.LAYOUT:
            setattr(self, name, getattr(other, name))
        return self

    @classmethod
    def _pss_copy(cls, other):
        """A new value of this type, assigned from *other*."""
        return cls()._pss_assign(other)

    @classmethod
    def unpack(cls, raw):
        """The value a raw register word represents."""
        v = cls()
        for name, lsb, width in cls.LAYOUT:
            setattr(v, name, (raw >> lsb) & ((1 << width) - 1))
        return v

    def pack(self):
        """The raw register word this value represents.

        Each field is masked to its own width, so an out-of-range assignment
        corrupts that field rather than its neighbours.
        """
        raw = 0
        for name, lsb, width in self.LAYOUT:
            raw |= (int(getattr(self, name)) & ((1 << width) - 1)) << lsb
        return raw

    def __eq__(self, other):
        return type(other) is type(self) and other.pack() == self.pack()

    def __ne__(self, other):
        return not self.__eq__(other)

    def __repr__(self):
        return "%s(%s)" % (type(self).__name__, ", ".join(
            "%s=%d" % (n, getattr(self, n))
            for n, _, _ in self.LAYOUT if getattr(self, n)))


class Struct(object):
    """Base of every plain (non-register) struct: a PSS value.

    A subclass declares `FIELDS` -- every field, its bases' first, in
    declaration order -- and `__slots__` for the ones it adds. Fields start at
    their declared defaults (`_pss_defaults`), and may be set positionally or by
    keyword, so a caller writes `wb_dma_ch_cfg_s(prio=2)` and gets defined
    values for everything else.

    A PSS struct is a VALUE (LRM 8.3): assigning one copies it, element by
    element. A Python object is a reference, so the generated code never binds
    a second name to a struct it does not own -- it copies with `_pss_assign`
    or `_pss_copy` instead.
    """

    # Annotated for the reason `RegValue`'s are: a subclass assigns a
    # populated tuple, and an unannotated `()` is inferred as a type only `()`
    # satisfies.
    __slots__: tuple = ()

    FIELDS: tuple = ()

    def __init__(self, *args, **kwargs):
        if len(args) > len(self.FIELDS):
            raise TypeError("%s takes at most %d positional arguments" % (
                type(self).__name__, len(self.FIELDS)))
        self._pss_defaults()
        for name, value in zip(self.FIELDS, args):
            setattr(self, name, value)
        for name, value in kwargs.items():
            if name not in self.FIELDS:
                raise TypeError("%s has no field %r; it has: %s" % (
                    type(self).__name__, name, ", ".join(self.FIELDS)))
            setattr(self, name, value)

    def _pss_defaults(self):
        """Every field at its default. A class whose fields declare other
        defaults extends this."""
        for name in self.FIELDS:
            setattr(self, name, 0)

    def _pss_assign(self, other):
        """`self = other` in PSS: element by element, IN PLACE (LRM 8.3).

        In place is what an assignment to an aggregate parameter means -- the
        parameter is the caller's instance (20.3.2) -- and it is also what
        keeps a nested struct owned by exactly one parent. A derived `other`
        contributes the fields this type has.
        """
        for name in self.FIELDS:
            value = getattr(other, name)
            mine = getattr(self, name)
            if hasattr(mine, "_pss_assign"):
                mine._pss_assign(value)
            elif isinstance(value, list):
                setattr(self, name, copy_list(value))
            else:
                setattr(self, name, value)
        return self

    @classmethod
    def _pss_copy(cls, other):
        """A new value of this type, assigned from *other*."""
        return cls()._pss_assign(other)

    def __eq__(self, other):
        return type(other) is type(self) and all(
            getattr(other, n) == getattr(self, n) for n in self.FIELDS)

    def __ne__(self, other):
        return not self.__eq__(other)

    def __repr__(self):
        return "%s(%s)" % (type(self).__name__, ", ".join(
            "%s=%r" % (n, getattr(self, n)) for n in self.FIELDS))


def copy_list(values):
    """A PSS array value, copied: its struct elements too."""
    return [v._pss_copy(v) if hasattr(v, "_pss_copy") else
            copy_list(v) if isinstance(v, list) else v for v in values]
