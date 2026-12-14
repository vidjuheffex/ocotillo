# Mappings

The two mapping types are disjoint. Ordered mappings use immutable AVL
nodes with cached size and height; ordinary updates and lookup follow
logarithmic tree paths, as do predecessor, successor, split and range
selection. Joining ordered subtrees shares their unchanged structure.
The ordered constructors and monotone map build balanced trees directly
from validated sorted input. Hash mappings use bitmap-indexed persistent
HAMTs with portable 64-bit hash codes and comparator-based collision
buckets. Colliding keys may require a linear scan of their bucket.
Both interfaces share one higher-level implementation. Linear-update
procedures are purely functional and callers must use their results.
Multiple-map operations require identical key comparator objects,
except equality returns false for distinct comparators and explicit
catenation may build under a different comparator. Keys must remain
stable. Mapping and hashmap comparators can be registered explicitly
with SRFI 128; importing the libraries does not register them globally.
Set-like mapping comparisons are subset tests, distinct from a mapping
comparator's lexicographic ordering. No new dependencies are required.
