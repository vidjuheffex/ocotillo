(import (scheme base)
        (ocotillo python)
        (srfi 64)
        (srfi 69)
        (only builtins bool int)
        (only types SimpleNamespace MappingProxyType NoneType)
        (only json dumps loads)
        (only builtins dict)
        (prefix (only (ocotillo keywords) apply/kw) extension-))

(test-begin "ocotillo python")
(test-group "Python None"
  (test-eq "the Python singleton" (NoneType) None)
  (test-equal "only None satisfies none?"
              '(#t #f #f #f #f #f #f)
              (map none? (list None #f #t '() "" 0 'None)))
  (test-eq "None is true in Scheme" None (or None "default"))
  (test-equal "explicit fallback" "" (if (none? None) "" None))
  (test-eq "Python JSON round trip" None (loads (dumps None)))
  (let ((record (make-dict "due_date" None)))
    (test-assert "stored None" (none? (record.get 'due_date 'missing)))
    (test-eq "present None keeps its value" None (dict-ref/default record "due_date" #f))
    (test-equal "missing key uses the default" #f (dict-ref/default record "missing" #f))
    (test-eq "hash table round trip" None
             (dict-ref (hash-table->dict (dict->hash-table record)) "due_date"))
    (test-assert "Python method returning None" (none? (record.clear))))
  (let ((opaque (builtins..type "Opaque" (make-tuple)
                  (make-dict "__class__" (builtins..property)))))
    (test-equal "none? needs no access to __class__" #f (none? (opaque)))))

(define dictionary (make-dict "name" "terrain" "height" 120))
(test-assert "dict?" (dict? dictionary))
(test-equal "dict-ref" "terrain" (dict-ref dictionary "name"))
(test-equal "dict-ref/default present"
            120
            (dict-ref/default dictionary "height" 0))
(test-equal "dict-ref/default missing"
            "fallback"
            (dict-ref/default dictionary "missing" "fallback"))
(dict-set! dictionary "active" #t)
(test-assert "dict-set!" (dict-ref dictionary "active"))
(test-assert "dict-exists?" (dict-exists? dictionary "name"))
(dict-delete! dictionary "name")
(test-equal "dict-delete!" #f (dict-exists? dictionary "name"))
(test-equal "dict-keys" 2 (length (dict-keys dictionary)))
(test-equal "dict-values" 2 (length (dict-values dictionary)))
(test-equal "dict-items" 2 (length (dict-items dictionary)))

(define copied-dictionary (dict-copy dictionary))
(dict-set! copied-dictionary "copy-only" 1)
(test-equal "dict-copy independent"
            #f
            (dict-exists? dictionary "copy-only"))
(dict-update! dictionary (make-dict "updated" 99))
(test-equal "dict-update!" 99 (dict-ref dictionary "updated"))

(define hash-table (dict->hash-table dictionary))
(test-assert "dict->hash-table" (hash-table? hash-table))
(test-equal "dict->hash-table value"
            120
            (hash-table-ref hash-table "height"))
(define round-tripped-dict (hash-table->dict hash-table))
(test-assert "hash-table->dict" (dict? round-tripped-dict))
(test-equal "hash-table->dict value"
            120
            (dict-ref round-tripped-dict "height"))

(define tuple-value (make-tuple 1 2 3))
(test-assert "tuple?" (tuple? tuple-value))
(test-equal "tuple-length" 3 (tuple-length tuple-value))
(test-equal "tuple-ref" 2 (tuple-ref tuple-value 1))
(test-equal "tuple->list" (list 1 2 3) (tuple->list tuple-value))
(test-assert "list->tuple" (operator..eq tuple-value (list->tuple (list 1 2 3))))
(test-equal "tuple->vector" (vector 1 2 3) (tuple->vector tuple-value))
(test-assert "vector->tuple" (operator..eq tuple-value (vector->tuple (vector 1 2 3))))

(define python-list (list->python-list (list "a" "b")))
(test-equal "python-list->list"
            (list "a" "b")
            (python-list->list python-list))
(test-equal "python-list->vector"
            (vector "a" "b")
            (python-list->vector python-list))
(test-equal "vector->python-list"
            python-list
            (vector->python-list (vector "a" "b")))

(test-equal "item-ref tuple" 2 (item-ref tuple-value 1))
(test-equal "item-ref dict" 120 (item-ref round-tripped-dict "height"))
(item-set! round-tripped-dict "height" 121)
(test-equal "item-set!" 121 (dict-ref round-tripped-dict "height"))
(item-delete! round-tripped-dict "height")
(test-equal "item-delete!" #f (dict-exists? round-tripped-dict "height"))

(test-assert "object?" (object? dictionary))
(test-assert "attribute-exists?" (attribute-exists? dictionary '__class__))
(test-assert "attribute-ref" (attribute-ref dictionary '__class__))
(test-equal "attribute-ref/default"
            "fallback"
            (attribute-ref/default dictionary 'missing-attribute "fallback"))

(define attribute-target (SimpleNamespace))
(attribute-set! attribute-target 'custom-attr "value")
(test-equal "attribute-set!" "value" (attribute-ref attribute-target 'custom-attr))
(attribute-delete! attribute-target 'custom-attr)
(test-equal "attribute-delete!" #f (attribute-exists? attribute-target 'custom-attr))

(test-assert "class?" (class? SimpleNamespace))
(test-equal "object-class" SimpleNamespace (object-class attribute-target))
(test-equal "class-name" "SimpleNamespace" (class-name SimpleNamespace))
(test-assert "is-a?" (is-a? attribute-target SimpleNamespace))
(test-assert "subclass?" (subclass? bool int))

(define constructed (make-object SimpleNamespace))
(attribute-set! constructed 'name "terrain")
(test-equal "make-object" "terrain" (attribute-ref constructed 'name))

(test-assert "method-ref" (method-ref "abc" 'upper))
(test-equal "call-method no args" "ABC" (call-method "abc" 'upper))
(test-equal "call-method args" "jello" (call-method "hello" 'replace "h" "j"))
(test-error "method-ref rejects non-callable"
            TypeError
            (method-ref constructed 'name))

;; Importing `(ocotillo python)` brings its `dot-syntax`: a name with a dot in
;; it reaches into Python.
(define dotted-target (SimpleNamespace))
(attribute-set! dotted-target 'name "terrain")
(test-equal "an attribute" "terrain" dotted-target.name)
(test-equal "a method call" "ABC" (.upper "abc"))
(test-equal "a name in a module" 3 (math..floor 3.5))
(test-equal "an attribute of a name in a module" "floor" math..floor.__name__)
(define dotted-target.name "valley")
(test-equal "defining a dotted name sets the attribute" "valley"
            (attribute-ref dotted-target 'name))
(define-syntax upper-of
  (syntax-rules () ((_ text) (.upper text))))
(test-equal "a method call in a template" "ABC" (upper-of "abc"))
(define-syntax name-of
  (syntax-rules () ((_ object) object.name)))
(test-equal "an attribute of a pattern variable" "valley" (name-of dotted-target))
(test-equal "an attribute of a pattern variable's expression" "valley"
            (name-of (begin dotted-target)))
(define-syntax target-name
  (syntax-rules () ((_) dotted-target.name)))
(test-equal "an attribute of a template's variable" "valley"
            (let ((dotted-target #f)) (target-name)))
(define-syntax floor-name
  (syntax-rules () ((_ name) (let ((procedure math..floor)) procedure.__name__))))
(test-equal "an attribute of a variable the template binds" "floor"
            (let ((procedure #f)) (floor-name procedure)))
(define-syntax rename!
  (syntax-rules () ((_ object value) (set! object.name value))))
(rename! dotted-target "ridge")
(test-equal "assigning an attribute of a pattern variable" "ridge" dotted-target.name)
(define-syntax name!
  (syntax-rules () ((_ object value) (define object.name value))))
(name! dotted-target "shore")
(test-equal "defining an attribute of a pattern variable" "shore" dotted-target.name)
(test-equal "and in a body" "coast"
            (let () (name! (begin dotted-target) "coast") dotted-target.name))
(include-ci "include_ci_python.scm")
(test-equal "include-ci keeps the case of a name in a Python module"
            '("ValueError" "KEPT") (list ci-error-name ci-upper))
(define trailing... 7)
(test-equal "a name that can't reach into Python is a variable" 7 trailing...)
(test-equal "a dotted symbol" "a.b" (symbol->string 'a.b))
(test-assert "a dotted symbol is the one its string names"
             (eq? 'a.b (string->symbol "a.b")))
(test-group "Python keyword application"
  (define payload (call/kw dict (name "terrain" height 120 active #t)))
  (test-equal "explicit Python keyword call"
              "{\"active\": true, \"height\": 120, \"name\": \"terrain\"}"
              (call/kw dumps payload (sort-keys #t)))
  (test-equal "Python keyword spellings"
              "{\"class\": 3, \"else\": 2, \"if\": 1}"
              (call/kw dumps (call/kw dict (if 1 else 2 class 3)) (sort-keys #t)))
  (test-equal "apply/kw Python mapping"
              "{\"active\": true, \"height\": 120, \"name\": \"terrain\"}"
              (apply/kw dumps payload (make-dict "sort_keys" #t)))
  (test-equal "apply/kw accepts the mapping protocol"
              "{\"active\": true, \"height\": 120, \"name\": \"terrain\"}"
              (apply/kw dumps payload (MappingProxyType (make-dict "sort_keys" #t))))
  (test-equal "Scheme alist translates keyword names for Python"
              (call/kw dumps payload (indent 2 sort-keys #t))
              (apply/kw dumps payload '((indent . 2) (sort-keys . #t))))
  (test-assert "Python mapping keys are not translated"
               (operator..eq (make-dict "sort-keys" 1 "sort_keys" 2)
                             (apply/kw dict (make-dict "sort-keys" 1 "sort_keys" 2))))
  (test-equal "Python mapping keys name Scheme keywords literally" '(1 2 3)
              (apply/kw (lambda/kw ((wave-height wave_height **))
                          (list wave-height wave_height **))
                        (make-dict "wave-height" 1 "wave_height" 2 "**" 3)))
  (test-error "alist keys colliding after Python translation" #t
              (apply/kw dict '((sort-keys . 1) (sort_keys . 2))))
  (test-error "Python mapping keys must be strings" #t
              (apply/kw dict (make-dict 1 2)))
  (test-assert "re-export preserves apply/kw binding"
               (eq? extension-apply/kw apply/kw)))
(import (only ocotillo Session))
(test-group "embedded sessions"
  (let ((a (Session)) (b (Session)))
    (.eval a "(define (call-host f x) (f x)) (define n 7)")
    (.eval b "(define n 9)")
    (test-equal "independent definitions" '(7 9) (list (.eval a "n") (.eval b "n")))
    (test-equal "Scheme callback across sessions"
                10 ((item-ref a "call-host") (.eval b "(lambda (x) (+ n x))") 1))))
(test-group "embedded program reload"
  (let ((app (Session)))
    (call/kw app.load (source "(define n 1)"))
    (.eval app "(set! n 3)")
    (test-assert "unchanged input" (not (.reload app)))
    (test-equal "no-op keeps state" 3 (item-ref app "n"))
    (test-assert "replay the loaded program" (call/kw app.reload (force #t)))
    (test-equal "interactive effects are transient" 1 (item-ref app "n"))))
(test-end "ocotillo python")
