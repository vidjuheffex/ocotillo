# String libraries

SRFI 13 provides bounded string operations, character-set searches, destructive
transformations, shared-storage variants and incremental KMP search.

```scheme
(import (scheme base) (prefix (srfi 13) s:) (srfi 14))
(s:string-index "abc123" char-set:digit) ; 3
(s:string-trim-both "  hello  ")        ; "hello"
(s:string-contains-ci "Hello" "EL")     ; 1
```

Use a prefix when importing alongside R7RS-small or SRFI 152: some procedures
have different signatures. Indexes count Unicode code points. Shared variants
may return an existing string or a fresh copy; shared mutable substring views
are not required and are not provided.
