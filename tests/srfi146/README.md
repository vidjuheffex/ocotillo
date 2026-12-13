# SRFI 146 conformance

Pinned official suites from scheme-requests-for-implementation/srfi-146
commit 28bd72ed4d8445d8a91f84d919630d0f3a7564fb. Original source and MIT copyright notices are preserved:

- srfi/146/test.sld (Git blob e1804c30ee1e3c5a1cfbf0fa60ed382f2326dfdf)
- srfi/146/hash/test.sld (Git blob e11028f203516ea8c8e34667c33f81fa15c9f99a)

The adapter provides the SRFI 8 receive macro locally, uses the SRFI 64
error assertion signature, and explicitly registers the mapping comparator
in accordance with the post-finalization note. The tests are otherwise
unchanged. The reference implementation omitted mapping-min-entry,
mapping-max-entry and mapping-split! from its exports; the extra contracts
exercise all three as specified. Native storage tests verify AVL balance,
size caches, splits/joins, hash collisions and path sharing. Both library
names share one API implementation but have disjoint types.
