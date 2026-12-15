"""Native instance types behind non-callable Scheme class descriptors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import MemberDescriptorType

from ocotillo.runtime.control_runtime import TailCall, make_procedure


@dataclass(frozen=True, slots=True, eq=False)
class _Class:
    native: type
    fields: MemberDescriptorType | None = None
    populate: Callable = object.__init__
    initializers: tuple[Callable, ...] = ()
    python_base: type | None = None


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


def _method_name(generic):
    return generic.__name__.replace("-", "_")


def super_method(owner, generic, receiver):
    parent = owner.native.__base__
    if generic not in getattr(parent, "_scheme_methods", {}):
        # Start after the defining class even on a more derived receiver.
        return getattr(super(owner.native, receiver), _method_name(generic))

    def dispatch(*args):
        return _dispatch(parent, generic, receiver, args)

    return make_procedure(dispatch, "super")


def new_class(name, base, fields, init, *methods):
    if isinstance(base, type):
        # Save the evaluated parent arguments until all slots are populated.
        # Python __init__ can immediately call a Scheme override.
        base = _Class(base, populate=lambda instance, *args: args, python_base=base)
    if not isinstance(base, _Class):
        raise TypeError("define-class expects a Scheme or Python superclass")
    parent = base.native

    # Copy only the overload sets this class changes. Replacing a method
    # keeps its original position for overlapping rest-argument clauses.
    inherited_methods = getattr(parent, "_scheme_methods", {})
    table = inherited_methods.copy()
    for generic, arity, bind in methods:
        inherited = inherited_methods.get(generic)
        if inherited is not None and arity not in inherited:
            raise TypeError(f"{generic.__name__}: unsupported inherited method arity")
        if table.get(generic) is inherited:
            table[generic] = {} if inherited is None else inherited.copy()
        table[generic][arity] = bind

    # A parent initializer may call an override that reads a child field.
    # Finish populating the entire instance before running any init clause.
    initializers = base.initializers if init is False else (*base.initializers, init)

    def populate(instance, *args):
        python_args = None

        def initialize_parent(*actuals):
            nonlocal python_args
            python_args = base.populate(instance, *actuals)

        slot.__set__(instance, fields(initialize_parent, *args))
        return python_args

    def initialize(instance, *args):
        python_args = populate(instance, *args)
        if base.python_base is not None:
            base.python_base.__init__(instance, *python_args)
        for initializer in initializers:
            initializer(instance)

    # Keep shadowed fields separate without redeclaring an inherited slot.
    key = f"_fields_{len(parent.__mro__)}"
    namespace = {"__slots__": (key,), "__init__": initialize, "_scheme_methods": table}

    def python_method(generic, spelling):
        def invoke(instance, *args):
            return _dispatch(native, generic, instance, args)

        return make_procedure(invoke, spelling)

    if base.python_base is not None:
        # Install callbacks before the metaclass runs. One Python method
        # handles all arities, including inherited clauses.
        reserved = {"__init__", "__new__", "__slots__", "_scheme_methods", "_scheme_class"}
        changed = {generic for generic, _, _ in methods}
        for generic in table:
            spelling = _method_name(generic)
            if spelling in reserved or spelling.startswith("_fields_"):
                raise TypeError(f"conflicting Python method name: {spelling}")
            reserved.add(spelling)
            if generic in changed:
                namespace[spelling] = python_method(generic, spelling)

    native = type(name.name, (parent,), namespace)
    slot = vars(native)[key]
    descriptor = _Class(native, slot, populate, initializers, base.python_base)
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
