;;> Build reference pages from source without running the documented program.
;;> Scribble commands are data. Only supported markup is converted to SXML.
(define-library (ocotillo scribble)
  (export scribble->sxml documentation-source documentation-reference
          documentation->markdown documentation->html documentation->xml)
  (import (scheme base) (scheme char) (scheme cxr) (scheme write)
          (only (chibi scribble) scribble-parse)
          (only (srfi 1) append-map filter filter-map find any every)
          (only (srfi 152) string-concatenate string-join string-prefix? string-suffix?
                string-split string-trim string-trim-both string-drop)
          (only (srfi 275 uri) string->uri uri-scheme uri-host)
          (only (sxml serializer) srl:sxml->html-noindent srl:sxml->xml-noindent
                srl:string->char-data)
          (only ocotillo.documentation located_forms))
  (include "scribble.scm" "documentation-source.scm" "documentation-reference.scm"))
