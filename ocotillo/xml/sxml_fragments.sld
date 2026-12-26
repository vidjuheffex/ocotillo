;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (sxml fragments)
  (export sxml:display-fragments SRV:send-reply sxml:display-feed
          sxml:clean-fragments sxml:clean-feed sxml:shtml->http
          sxml:fragments->http)
  (import (scheme base) (scheme write) (sxml sxml-tools))
  (include "sxml-tools/upstream/fragments.scm"))
