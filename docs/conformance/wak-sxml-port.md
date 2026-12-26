# WAK SXML ecosystem: R7RS port proposal

## Goal

Bring the complete WAK SXML ecosystem to Ocotillo as a portable R7RS port, not an Ocotillo-specific rewrite or a reduced HTML-only dialect. Use SXML 3.0 and the original SRL serializer as the foundation for subsequent Scribble tooling.

## Upstream and scope

- [wak-sxml-tools](https://akkuscm.org/packages/wak-sxml-tools/): audit every library in the upstream package, including serialization, tree utilities, XPath and transformation facilities.
- [wak-ssax](https://akkuscm.org/packages/wak-ssax/): XML parsing dependency.
- [wak-common](https://akkuscm.org/packages/wak-common/): required compatibility utilities.
- [SXML specification](https://okmij.org/ftp/Scheme/SXML.html): representation and semantics.

Inventory actual dependencies, including any HTMLPrag imports, before selecting a pinned upstream revision. Verify license notices for each component and preserve them in source and distributions. Do not assume that package-level metadata covers every upstream file.

## Porting policy

Preserve upstream public procedure names and algorithms. Use native R7RS library names `(htmlprag)`, `(ssax ...)`, and `(sxml ...)` rather than the WAK packaging namespace. Prefer unchanged implementation bodies and R7RS library declarations; isolate unavoidable compatibility adaptations. Audit R6RS condition handling, ports, mutable pairs, Unicode/string operations, macro semantics, include paths, and SRFI dependencies. Avoid importing a full R6RS compatibility layer solely for this port. Document any intentional semantic deviations.

## Implementation sequence

1. Pin upstream revisions and inventory all libraries, imports, licenses and tests.
2. Port the required WAK common utilities and SSAX; resolve remaining dependencies.
3. Port every public WAK SXML Tools library, including the original serializer.
4. Run upstream tests on Ocotillo and a second R7RS implementation (prefer Chibi). Add regression tests for XML namespaces, mixed content, processing instructions, comments, escaping, Unicode, XPath and transformations. Test malformed input and external entity behavior; avoid network access by default in documentation builds.
5. Verify bundled-library discovery, installed-wheel imports, license distribution and offline operation. Keep runtime and browser compatibility claims limited to tested configurations.
6. Document public libraries and examples. Consider upstreaming the portable changes separately.
7. In a follow-up, bundle the existing pinned Chibi Scribble parser once and build reusable Scribble transformations and documentation tooling on top of SXML. Update Shotgun's draft documentation PR to consume the shared tooling instead of vendoring a parser.

## Acceptance criteria

- All upstream public libraries are accounted for; exclusions require explicit rationale.
- Upstream tests and added regression tests pass under Ocotillo and Chibi, or documented portability blockers are resolved before claiming cross-implementation support.
- Existing Ocotillo tests and packaging checks pass.
- No duplicate per-project Scribble parser or SXML implementation is required.
- No new public procedure API is invented for existing upstream functionality; library names follow the native namespaces above.

## Status

SSAX, SXML tree utilities, SRL serialization, XPath/SXPath and HTMLPrag have been imported. Native library declarations and regression tests are present. Remaining upstream libraries, cross-implementation testing, installed-wheel verification and final CI validation are outstanding.

The combined `(sxml xpath-context--xlink)` library preserves upstream
XPath context tracking and XLink APIs, using standard SXML `@`/ `@@`
markers shared with SSAX. Parsing, querying, and traversing already-loaded
SXML documents do not need a transport. As in the WAK source, automatic
resource loading (including `sxml:document` and loading new linked
documents by URI) is not implemented; those operations signal an error.
External DTD fetching is also outside the current port.
