# Loading Scheme source

`(scheme load)` lets a program compute a filename at runtime and evaluate
the Scheme source in that file.

```scheme
(import (scheme base) (scheme load))
(define level "forest")
(load (string-append "levels/" level ".scm"))
```

`load` reads UTF-8 source and evaluates each form in order. Relative filenames
resolve from the process working directory. Definitions and macros are
available in the importing program, library, or REPL after the load.
To select a different top-level environment, pass a specifier obtained there
from `(interaction-environment)` in `(scheme repl)` as the second argument.
