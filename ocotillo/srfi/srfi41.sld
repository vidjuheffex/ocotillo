;;> Memoized even streams with separately delayed heads and tails.
;;> Iterative delay-force chaining supports unbounded streams without growing
;;> the Python call stack while skipping elements. Stream matching and
;;> comprehensions use hygienic syntax-rules.
(define-library (srfi 41)
  (export define-stream list->stream port->stream stream stream->list stream-append stream-concat stream-constant stream-drop stream-drop-while stream-filter stream-fold stream-for-each stream-from stream-iterate stream-length stream-let stream-map stream-match _ stream-of stream-range stream-ref stream-reverse stream-scan stream-take stream-take-while stream-unfold stream-unfolds stream-zip stream-null stream-cons stream? stream-null? stream-pair? stream-car stream-cdr stream-lambda)
  (import (scheme base) (scheme lazy) (only (srfi 1) any))
  (include "41.primitive.scm" "41.derived.scm"))
