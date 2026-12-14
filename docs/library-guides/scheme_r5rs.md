# R5RS compatibility

`(scheme r5rs)` exports the R5RS names, including `exact->inexact` and
`inexact->exact`, `eval`, `load`, `interaction-environment`,
`(scheme-report-environment 5)` and `(null-environment 5)`. The last two make
a new environment each time: the first has the `(scheme r5rs)` bindings and
the second only the syntax. `transcript-on` and `transcript-off` aren't
provided.
