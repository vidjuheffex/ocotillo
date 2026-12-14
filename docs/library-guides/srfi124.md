# Ephemerons

Native mutable/immutable pairs, records, mutable strings and ephemerons
have stable object identity and private key-owned conditional storage.
Their key/datum cycles can be reclaimed by normal cyclic GC while a
reachable ephemeron observes the broken association. Dead ephemerons
normally detach their datums from surviving keys; a datum retaining its
own ephemeron can delay detachment. Python vectors, bytevectors, other
foreign or immediate keys, and logical random-access pair locations use
the nonbreaking fallback permitted by SRFI 124. There is no promise that
an eligible ephemeron breaks, or when it breaks. This withdrawn Red Edition
interface does not implement the broader SRFI 254 guardian contract.
