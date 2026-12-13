# SRFI 124 tests

The Red Edition selected the withdrawn [SRFI 124](https://srfi.schemers.org/srfi-124/),
including mandatory reference-barrier. Its specification explicitly permits
the conservative nonbreaking implementation on platforms without GC hooks.
The current [SRFI 254](https://srfi.schemers.org/srfi-254/) has a different,
broader contract including guardians; this library does not claim SRFI 254.

For native types with stable object identity and private storage, the key
owns the datum and the ephemeron holds a weak reference to the key. Normal
cyclic GC can reclaim otherwise unreachable key/datum cycles while a
reachable ephemeron observes the break. A weak-reference callback normally
detaches a dead ephemeron's datum from a surviving key. If the datum
retains its own ephemeron, detachment may be delayed while the key survives.

Other keys use the strong fallback. In particular, RPair's distinct Python
views can represent the same logical location; a weak reference to a view
would not reliably test that location's liveness. No global object-graph
scan or GC callback is installed.

Tests cover both portable API contracts and CPython-specific collection
behavior with explicit gc.collect(), including cycles, cross-ephemeron
reachability, cleanup, concurrency, #f fields and facade identity.
