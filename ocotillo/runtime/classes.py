"""Native instance types behind non-callable Scheme class descriptors."""

from __future__ import annotations

from dataclasses import dataclass
from types import MemberDescriptorType


@dataclass(frozen=True, slots=True, eq=False)
class _Class:
    native: type
    fields: MemberDescriptorType | None = None


def new_class(name, base, fields):
    if not isinstance(base, _Class):
        raise TypeError("define-class expects a Scheme superclass")
    parent = base.native

    def initialize(instance, *args):
        def initialize_parent(*actuals):
            parent.__init__(instance, *actuals)

        slot.__set__(instance, fields(initialize_parent, *args))

    # Keep shadowed fields separate without redeclaring an inherited slot.
    key = f"_fields_{len(parent.__mro__)}"
    native = type(
        name.name,
        (parent,),
        {
            "__slots__": (key,),
            "__init__": initialize,
        },
    )
    slot = vars(native)[key]
    descriptor = _Class(native, slot)
    native._scheme_class = descriptor
    return descriptor


root = _Class(type("<root>", (), {"__slots__": ()}))
root.native._scheme_class = root


def construct(cls, *args):
    return cls.native(*args)


def class_fields(cls, instance):
    return cls.fields.__get__(instance, cls.native)


def class_q(value):
    return isinstance(value, (_Class, type))


def object_class(obj):
    native = type(obj)
    descriptor = vars(native).get("_scheme_class")
    if isinstance(descriptor, _Class) and descriptor.native is native:
        return descriptor
    return native


def _native(cls):
    if isinstance(cls, _Class):
        return cls.native
    if isinstance(cls, type):
        return cls
    raise TypeError("expected a class")


def class_name(cls):
    return _native(cls).__name__


def is_a_q(obj, cls):
    return isinstance(obj, _native(cls))


def subclass_q(subclass, superclass):
    return issubclass(_native(subclass), _native(superclass))


__all__ = [
    "root",
    "new_class",
    "construct",
    "class_fields",
    "class_q",
    "object_class",
    "class_name",
    "is_a_q",
    "subclass_q",
]
