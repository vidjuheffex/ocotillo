"""Native instance types behind non-callable Scheme class descriptors."""

from __future__ import annotations

from dataclasses import dataclass
from types import MemberDescriptorType

from ocotillo.runtime.control_runtime import TailCall, make_procedure


@dataclass(frozen=True, slots=True, eq=False)
class _Class:
    native: type
    fields: MemberDescriptorType | None = None


def _dispatch(cls, generic, receiver, args):
    # The generic procedure itself is the key. Unrelated classes can have
    # identically spelled methods without sharing a dispatch table.
    methods = getattr(cls, "_scheme_methods", {}).get(generic, {})
    for arity, bind in methods.items():
        if arity == len(args) or (arity < 0 and len(args) >= -arity - 1):
            return TailCall(bind(receiver), *args)
    raise TypeError(f"{generic.__name__}: no applicable method for {len(args)} arguments")


def make_generic(name):
    def dispatch(receiver, *args):
        return _dispatch(type(receiver), generic, receiver, args)

    generic = make_procedure(dispatch, name.name)
    return generic


def super_method(base, generic, receiver):
    def dispatch(*args):
        return _dispatch(base.native, generic, receiver, args)

    return make_procedure(dispatch, "super")


def new_class(name, base, fields, *methods):
    if not isinstance(base, _Class):
        raise TypeError("define-class expects a Scheme superclass")
    parent = base.native

    # Copy only the overload sets this class changes. Replacing a method
    # keeps its original position for overlapping rest-argument clauses.
    table = parent._scheme_methods.copy()
    for generic, arity, bind in methods:
        inherited = parent._scheme_methods.get(generic)
        if inherited is not None and arity not in inherited:
            raise TypeError(f"{generic.__name__}: unsupported inherited method arity")
        if table.get(generic) is inherited:
            table[generic] = {} if inherited is None else inherited.copy()
        table[generic][arity] = bind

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
            "_scheme_methods": table,
        },
    )
    slot = vars(native)[key]
    descriptor = _Class(native, slot)
    native._scheme_class = descriptor
    return descriptor


root = _Class(type("<root>", (), {"__slots__": (), "_scheme_methods": {}}))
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
    "make_generic",
    "super_method",
    "construct",
    "class_fields",
    "class_q",
    "object_class",
    "class_name",
    "is_a_q",
    "subclass_q",
]
