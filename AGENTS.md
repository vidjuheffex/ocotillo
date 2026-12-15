# Working on Ocotillo

Ocotillo is a standards-oriented Scheme implementation that compiles to Python.
Read [Development](docs/development.md) and the relevant specification before
changing a library or compiler behavior.

## Libraries and standards

- Use `(ocotillo ...)` for implementation-specific extensions bundled with
  the interpreter. Reserve `(scheme ...)` for standard libraries and
  `(srfi ...)` for SRFI implementations. Separately distributed packages
  choose their own namespaces.
- **SRFI first.** Implement the canonical public `(srfi N ...)` library under
  `ocotillo/srfi/`. When R7RS-large adopts it, expose the corresponding
  `(scheme ...)` library as a thin import/re-export facade. Do not ship an
  adopted facade without its backing SRFI import name. Preserve binding
  identity where interfaces overlap.
- Preserve existing R7RS-small bindings when an SRFI extends them. Share
  representations and implementation code between related SRFIs; do not
  silently substitute newer or withdrawn specifications for adopted ones.
  Do not invent provisional `(scheme ...)` names for unfinished ballots.
- Prefer Scheme library code. Change Python runtime/compiler machinery only
  when necessary for semantics, interoperability or justified performance.
  Explicitly call out such changes, explain why a library implementation is
  insufficient, and test the affected compiler/runtime behavior.
- Follow the specification, not just its reference implementation or one
  application's needs. Include all required sublibraries and exports;
  distinguish required behavior, optional features, extensions and real
  deviations. Advertise feature identifiers only when justified.
- Keep private support libraries private in the documentation inventory
  (`web/doc_inventory.py`). Preserve source attribution and upstream licenses.

## Validation and workflow

- Work on a branch and open a focused PR. Do not merge, tag or publish a
  release unless requested. Documentation-only changes deploy from main
  and need no package release.
- Add executable SRFI 64 regression tests; use pinned upstream suites when
  available. Test exports, facade binding identity, edge cases and any
  specified complexity bounds. Run focused checks first, then `make test`;
  preserve desktop Python 3.12–3.14 and browser portability. Exercise the
  browser or language server when affected. Report what actually ran and
  any failures or remaining conformance gaps.
- Keep the README's compatibility matrix and library counts accurate.
  Document real limitations in [Standards & Compatibility](docs/compatibility.md),
  library-specific details in source `;;>` annotations or reference guides,
  and usage in the relevant guide. Avoid repeating the standard or dumping
  test cases into prose. Update the changelog for user-visible package changes.
