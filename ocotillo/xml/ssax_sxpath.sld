;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (ssax sxpath)
  (export
    nodeset?
    node-typeof?
    node-eq?
    node-equal?
    node-pos
    (rename filter node-filter)
    take-until
    take-after
    map-union
    node-reverse
    node-trace
    select-kids
    node-self
    node-join
    node-reduce
    node-or
    node-closure
    node-parent
    sxpath)
  (import
    (scheme base) (scheme cxr) (scheme write)
    (rename (only (scheme write) write) (write pretty-print))
    (only (ssax private output) cout nl)
    (rename
      (only (sxml sxpathlib)
            nodeset? node-eq? node-equal? node-pos sxml:filter take-until
            take-after map-union node-reverse select-kids node-self
            node-join node-reduce node-or)
      (sxml:filter filter)))
  (include "ssax/private/SXPath-old.scm"))
