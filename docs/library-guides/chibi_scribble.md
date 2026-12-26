# Chibi Scribble

Read a document with `scribble-parse` or one datum with `scribble-read`.
Both take a textual input port. The default escape character is a backslash.

```scheme
(import (scheme base) (chibi scribble))
(scribble-parse (open-input-string "A \\bold{word}."))
; => ("A " (bold "word") ".")
```

For rendering and source annotations see
[Generating an API reference](../libraries.md#generate-an-api-reference).
