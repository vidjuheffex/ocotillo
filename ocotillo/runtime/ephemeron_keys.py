"""Private opt-in storage for GC-owned conditional associations.

A key carries its conditional datums, not a global table. The slot is left
unset on instances that have never been ephemeron keys.
"""


class EphemeronKey:
    __slots__ = ("_Z_ephemeron_entries", "__weakref__")
