# SRFI 101 tests

Pinned Chibi-Scheme R7RS adaptation: https://github.com/ashinn/chibi-scheme/blob/f4e6258c44a49fb58d91386c48f7de05c0dc7fd0/lib/srfi/101/test.sld

Blob: `ea7b597f111e632a94f3cd48e596805ea4009581`. The adapter uses the SRFI 64 test runner and preserves the original assertions. See Chibi-Scheme's upstream license. Independent tests cover persistence, improper lists, bounds, sharing, and both export surfaces.

The independent contracts cover canonical suffix identity for cons-built,
compressed, updated and appended lists; concurrent tail access; same-site
quotation, shared datum labels and car/vector cycles; and callback value
arity. The unmodified upstream fixture is retained. Complexity requirements
for append and list-tail are tracked separately.

The integrated location tests now check Scheme identity and identity hashes
instead of requiring independently reconstructed Python wrappers to be the
same object. The measured-kernel and runtime tests exercise bounded end
repairs, binary joins, index-sensitive drops and updates, and cyclic cdr
graphs. See measured-sequence.md for the complexity model and caveats.
