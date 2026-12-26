# XML and HTML library provenance

Ocotillo bundles the Scheme implementations under native R7RS import
names. The [usage guide](../libraries.md#process-xml-and-html) walks
through parsing, selecting, editing and rendering a document.
[Standards & Compatibility](../compatibility.md#xml-and-html) describes
normalization and resource access.

## Source inventory

Each name in the SXML Tools rows below is an import under `(sxml ...)`.
The other rows give the complete import name. The WAK packaging prefix
and R6RS library versions are omitted.

| Upstream component | Native libraries | Disposition |
| --- | --- | --- |
| SXML Tools, tree and output | `sxml-tools`, `fragments`, `serializer` | Ported, including SRL XML and HTML output |
| SXML Tools, queries | `sxpathlib`, `sxpath`, `sxpath-ext`, `sxpath-plus`, `txpath` | Ported, with the SXPath Plus macros adapted to R7RS |
| SXML Tools, XPath internals | `xpath-parser`, `xpath-ast` | Ported as public parser and syntax tree interfaces |
| SXML Tools, linking | `xlink-parser`, `xpath-context--xlink` | Ported with in-memory traversal. The combined library avoids circular imports |
| SXML Tools, ordered queries | `ddo-axes`, `ddo-txpath` | Ported, preserving node identity and distinct document order |
| SXML Tools, editing and summaries | `modif`, `guides` | Ported, including destructive edits and streaming guides |
| SXML Tools, delayed queries | `lazy-xpath` | Ported using R7RS promises |
| SXML Tools, stylesheets | `stx-engine` | Ported with symbol and procedure matchers. Procedure matchers require parent links |
| SSAX | `(ssax parsing)`, `(ssax raise)` | Ported with R7RS diagnostics |
| SSAX tree transformations | `(ssax tree-trans)` | Ported, sharing the `SRV:send-reply` binding with `(sxml fragments)` |
| SSAX HTML authoring | `(ssax html)` | Excluded. The page layout rules are specific to the author's website. Use `(sxml serializer)` for HTML output |
| Legacy SSAX queries | `(ssax sxpath)` | Excluded. Ocotillo supports `(sxml sxpath)` with different wildcard and embedded procedure conventions |
| SSAX extensions | `(ssax multi-parser)` | Ported for ID indexing, parent links and XLink |
| HTMLPrag | `(htmlprag)` | Ported with standard SXML markers for parsing and emission |

WAK Common has no public libraries. Its optional argument macros are
unused. R7RS supplies `include` and `define-values` directly.
The R6RS include helpers, implementation-specific file lookup and
installation scripts are excluded because Ocotillo loads R7RS libraries.
The historical Gambit HTTP client and other platform glue are excluded.
The additional [`(ocotillo xml)`](../libraries.md#load-linked-documents-and-dtds)
extension supplies opt-in file and Fetch helpers. A shared private library
passes the resource type and text to XLink together so a type check does
not require a separate request.
URI resolution uses SRFI 275, and diagnostics use SRFI 192 when the port
supports positions.

## Provenance and adaptations

* [WAK SXML Tools](https://gitlab.com/wak/wak-sxml-tools/-/tree/5c1473052d306536f770b065ed65e72df4c5c16c)
  at `5c1473052d306536f770b065ed65e72df4c5c16c`.
* [WAK SSAX](https://gitlab.com/wak/wak-ssax/-/tree/1f7fad4bb6092d17a0123b31cdab048385d98662)
  at `1f7fad4bb6092d17a0123b31cdab048385d98662`.
* [WAK Common](https://gitlab.com/wak/wak-common/-/tree/353719d22054a0dc604c7d81b036b74432477de6)
  at `353719d22054a0dc604c7d81b036b74432477de6`.
* [WAK HTMLPrag 0.19](https://gitlab.com/weinholt/wak-htmlprag/-/tree/9a12716f904d1450b3ce71bd913cb399b6f1615f)
  at `9a12716f904d1450b3ce71bd913cb399b6f1615f`. Its upstream history
  credits Alejandro Forero Cuervo, Maurice Davis, Peter Barabas and
  Scott G. Miller for suggestions, reports and fixes.
* [SSAX-SXML for Gambit, 2006-05-29](https://sourceforge.net/projects/ssax/files/ssax-sxml-gambit/2006.05.29/ssax-sxml-gambit-060529.tgz/download)
  supplies `id.scm` and `multi-parser.scm`. The originals
  in commit `144fca9` match the archive. The multi-parser shares
  name conversion and text collection with SSAX.

The Scheme bodies retain their source notices. Derick Eddington's MIT-style
notices are in the SSAX and SXML Tools directories. WAK Common's MIT and
BSD notices are in `private/LICENSE`. HTMLPrag ships `COPYING`,
`LICENSE-LGPL` and `LICENSE-X11`. These notices apply to their respective
components. The installed-wheel test compares each XML source and notice
with the checkout.

The port restores [SXML](https://okmij.org/ftp/Scheme/SXML.html) attribute
and auxiliary markers throughout. DDO axes expect distinct document order
on input. The singleton `preceding` case now returns document order too.
WAK exports `ddo:generate-pred-id` but disables its definition. A local
counter supplies successive symbols while compiled predicates retain
upstream vector offsets. Cloning recurses through every sibling so edits
to a clone cannot mutate later siblings of the original.

Lazy XPath uses `promise?`, `delay` and `force` from `(scheme lazy)`.
It preserves remaining siblings when a promise returns multiple nodes,
keeps the element as the parent of each attribute, and accepts scalar
arguments to `id()`. Streaming guides preserve resolved SSAX name pairs.
Tree guides use the namespace-qualified symbols already in the tree.

## Verification

`make test-xml` runs the XML programs under Ocotillo, including the
adapted HTMLPrag, SSAX parser and tree transformation suites.
`tests/xml/exports.txt` records the public names from the 22 retained
WAK declarations. `tests/test_xml_exports.py` compares these with
loaded procedure and syntax exports.

To replay the additional Gambit suites, download the archive linked above
and run the following commands at the repository root. The preparation
script checks the archive digest, adapts the test macros to SRFI 64 and
uses the case-sensitive WAK node tests.

```sh
out=$(mktemp -d)
uv run python tests/xml/prepare_gambit.py ssax-sxml-gambit-060529.tgz "$out"
for suite in "$out"/*.scm; do
    uv run ocotillo "$suite" || exit 1
done
```

## Documentation

[Ocotillo Scribble](../libraries.md#generate-an-api-reference) uses SXML for
documentation trees and SRL for HTML and XML output.
