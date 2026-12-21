"""Syntax parameters, identifier macros and coroutine generators across libraries.

Each program is run twice. The first run compiles the libraries it imports.
The second loads them from the build directory, where each macro is made
again by the Python that was generated for its definition.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

LOOPS = """
(define-library (loops)
  (export abort forever (rename abort leave))
  (import (scheme base) (srfi 139))
  (begin
    (define-syntax-parameter abort
      (syntax-rules ()
        ((_ . _) (syntax-error "abort used outside of a loop"))))
    (define-syntax forever
      (syntax-rules ()
        ((_ body1 body2 ...)
         (call-with-current-continuation
          (lambda (escape)
            (syntax-parameterize
                ((abort (syntax-rules ()
                          ((_ value (... ...)) (escape value (... ...))))))
              (let loop () body1 body2 ... (loop))))))))))
"""

# A library that has the parameter of another under a prefix: in a template,
# adjusted, and in a procedure of its own.
LOOP_TOOLS = """
(define-library (loop tools)
  (export abort-when quietly count-to)
  (import (scheme base) (srfi 139) (prefix (loops) l:))
  (begin
    (define-syntax abort-when
      (syntax-rules () ((_ test value) (when test (l:abort value)))))
    (define-syntax quietly
      (syntax-rules ()
        ((_ body ...)
         (syntax-parameterize
             ((l:abort (syntax-rules () ((_ value) (list 'ignored value)))))
           body ...))))
    (define (count-to n)
      (let ((i 0))
        (l:forever
          (set! i (+ i 1))
          (abort-when (= i n) i))))))
"""

LOOPS_PROGRAM = """
(import (scheme base) (scheme write) (srfi 139)
        (rename (loops) (abort stop))
        (loop tools))
(define n 0)
(write
 (list (forever (set! n (+ n 1)) (when (= n 3) (stop n)))
       (forever (leave 'left))
       (forever (abort-when #t 'tool))
       (count-to 5)
       (quietly (stop 1))
       (forever (stop (quietly (stop 2))))
       (syntax-parameterize ((stop (syntax-rules () ((_ value) (list 'mine value)))))
         (list (stop 1) (leave 2) (abort-when #t 3)))))
(newline)
"""

PLACES = """
(define-library (places)
  (export counter next! total answer (rename counter tally))
  (import (scheme base)
          (srfi 211 explicit-renaming)
          (srfi 211 identifier-syntax)
          (srfi 211 variable-transformer))
  (begin
    (define cell (vector 0))
    (define-syntax counter
      (identifier-syntax
       (_ (vector-ref cell 0))
       ((set! _ value) (vector-set! cell 0 value))))
    (define-syntax next!
      (identifier-syntax (begin (set! counter (+ counter 1)) counter)))
    (define-syntax total
      (make-variable-transformer
       (er-macro-transformer
        (lambda (form rename compare)
          (cond ((identifier? form)
                 (list (rename 'vector-ref) (rename 'cell) 0))
                ((compare (car form) (rename 'set!))
                 (list (rename 'vector-set!) (rename 'cell) 0 (car (cddr form))))
                (else (cons (rename 'list) (cdr form))))))))
    (define-syntax answer
      (er-macro-transformer
       (lambda (form rename compare)
         (if (identifier? form) 42 (cons (rename 'list) (cdr form))))))))
"""

PLACES_PROGRAM = """
(import (scheme base) (scheme write) (places))
(set! counter 10)
(write
 (list counter next! next! tally
       (begin (set! tally 1) counter)
       (begin (set! total 7) total)
       (total 1 2)
       answer
       (answer 3)))
(newline)
"""

# A library whose keywords' transformers are the values of expressions, and
# that exports a procedure returning one.
MAKERS = """
(define-library (makers)
  (export constant-transformer seven chosen settable (rename make-er er))
  (import (scheme base)
          (srfi 211 explicit-renaming)
          (srfi 211 variable-transformer))
  (begin
    (define make-er er-macro-transformer)
    (define (constant-transformer value)
      (er-macro-transformer
       (lambda (form rename compare) (list (rename 'quote) value))))
    (define-syntax seven (constant-transformer 7))
    (define-syntax chosen
      (let ((transformers (list (constant-transformer 'first)
                                (constant-transformer 'second))))
        (cadr transformers)))
    (define quoting
      (make-er (lambda (form rename compare) (list (rename 'quote) form))))
    (define-syntax settable (make-variable-transformer quoting))))
"""

MAKERS_PROGRAM = """
(import (scheme base) (scheme write) (makers))
(define-syntax nine (constant-transformer 9))
(define-syntax ten (er (lambda (form rename compare) 10)))
(write (list (seven) (chosen) (set! settable 1) (nine) (ten)
             (let-syntax ((local (constant-transformer 'local))) (local))))
(newline)
"""

STREAMS = """
(define-library (streams)
  (export numbers yield-each (rename yield emit))
  (import (scheme base) (srfi 190))
  (begin
    (define-coroutine-generator (numbers n)
      (do ((i 0 (+ i 1)))
          ((= i n))
        (yield i)))
    (define-syntax yield-each
      (syntax-rules () ((_ items) (for-each yield items))))))
"""

STREAMS_PROGRAM = """
(import (scheme base) (scheme write) (srfi 158) (srfi 190) (streams))
(write
 (list (generator->list (numbers 3))
       (generator->list
        (coroutine-generator
          (yield-each '(a b))
          (emit 'c)
          (yield 'd)))))
(newline)
"""

# The first example of SRFI 139, as the document has it.
ABORT_EXAMPLE = """
 (import (scheme base)
         (scheme write)
         (srfi 139))

 (define-syntax-parameter abort
   (syntax-rules ()
     ((_ . _)
      (syntax-error "abort used outside of a loop"))))

 (define-syntax forever
   (syntax-rules ()
     ((forever body1 body2 ...)
      (call-with-current-continuation
       (lambda (escape)
  	 (syntax-parameterize
	     ((abort
	      (syntax-rules ()
	        ((abort value (... ...))
	 	 (escape value (... ...))))))
	   (let loop ()
 	     body1 body2 ... (loop))))))))

 (define i 0)
 (forever
   (display i)
   (newline)
   (set! i (+ 1 i))
   (when (= i 10)
     (abort)))
"""

# The second, with calls of `product` where the document has an ellipsis.
RETURN_EXAMPLE = """
 (import (scheme base)
         (scheme write)
         (srfi 1)
         (srfi 139))

 (define-syntax-parameter return
   (syntax-rules ()
     ((_ . _)
      (syntax-error "return used outside of a lambda^"))))

 (define-syntax lambda^
   (syntax-rules ()
     ((lambda^ formals body1 body2 ...)
      (lambda formals
        (call-with-current-continuation
         (lambda (escape)
          (syntax-parameterize
              ((return
                (syntax-rules ()
                  ((return value (... ...))
                   (escape value (... ...))))))
            body1 body2 ...)))))))

 (define product
   (lambda^ (list)
     (fold (lambda (n o)
             (if (zero? n)
                 (return 0)
                 (* n o)))
           1 list)))

 (display (product '(1 2 3 4)))
 (newline)
 (display (product '(1 2 0 4)))
 (newline)
"""

# The example of SRFI 211's second note on explicit renaming, as the document
# has it. `exit` is the name it uses, so a `loop` whose symbol isn't the one
# in the template of `foo` ends the program with status 42.
LOOP_EXAMPLE = """
    (import (scheme base) (scheme write) (srfi 211 explicit-renaming))

    (define-syntax loop
      (er-macro-transformer
        (lambda (x r c)
          (let ((body (cdr x)))
            `(,(r 'call-with-current-continuation)
              (,(r 'lambda) (exit)
               (,(r 'let) ,(r 'f) () ,@body (,(r 'f)))))))))

    (define-syntax foo
      (syntax-rules ()
        ((foo x) (loop (exit x)))))

    (write (foo 42))
    (newline)
    (write (let ((exit 42))
             (foo exit)))
    (newline)
"""


CLIP = """
(define-library (demo clip)
  (export play make-clip)
  (import (scheme base) (only (ocotillo classes) define-class) (only builtins object))
  (begin
    (define-class (clip) (object)
      (methods (play () 42)))))
"""


class MacroLibraryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.lib = self.root / "lib"
        self.build = self.root / "build"
        (self.lib / "loop").mkdir(parents=True)
        (self.lib / "loops.sld").write_text(LOOPS, "utf8")
        (self.lib / "loop" / "tools.sld").write_text(LOOP_TOOLS, "utf8")
        (self.lib / "places.sld").write_text(PLACES, "utf8")
        (self.lib / "streams.sld").write_text(STREAMS, "utf8")
        (self.lib / "makers.sld").write_text(MAKERS, "utf8")

    def run_program(self, source, check=True):
        program = self.root / "program.scm"
        program.write_text(source, "utf8")
        env = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith("OCOTILLO_") and name not in ("AKKU_ENV", "R7RS_PATH")
        }
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo", "--library-path", str(self.lib),
             "--build-dir", str(self.build), str(program)],
            env=env,
            text=True,
            capture_output=True,
        )
        if check:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def run_cached(self, source, *modules):
        """Run a fresh process and check that it reused the compiled libraries."""
        manifests = [self.build / ".manifest" / f"{module}.json" for module in modules]
        compiled = [manifest.stat().st_mtime_ns for manifest in manifests]
        output = self.run_program(source).stdout
        self.assertEqual([manifest.stat().st_mtime_ns for manifest in manifests], compiled)
        return output

    def run_twice(self, source, *modules):
        """The program's output, the same from compiled and from loaded libraries."""
        first = self.run_program(source).stdout
        self.assertEqual(first, self.run_cached(source, *modules))
        return first

    def test_low_level_templates_keep_their_lexical_bindings_on_reload(self):
        (self.lib / "singletons.sld").write_text("""
            (define-library (singletons)
              (export singleton matches? private via-local define-getter)
              (import (scheme base) (srfi 211 low-level))
              (begin
                (define (list-id) #'list)
                (define private 10)
                (define (helper)
                  (define-syntax bind-hidden (syntax-rules () ((_) (define hidden 4))))
                  (bind-hidden)
                  (let-syntax ((local (lambda (_) #'private))) #'(local)))
                (define-syntax via-local (lambda (_) (helper)))
                (define-syntax define-getter
                  (lambda (form)
                    (list #'define-syntax (cadr form) #'(syntax-rules () ((_) private)))))
                (define-syntax singleton
                  (lambda (form) (cons (list-id) (cdr (unwrap-syntax form)))))
                (define-syntax matches?
                  (lambda (form) (free-identifier=? (cadr form) #'private)))))
        """, "utf8")
        result = self.run_twice("""
            (import (scheme base) (scheme write)
                    (rename (singletons) (private renamed)))
            (define private 10)
            (write (let ((list #f) (x 42)) (singleton x)))
            (write (matches? renamed))
            (write (matches? private))
            (define-getter get)
            (write (list (via-local) (get)))
        """, "singletons")
        self.assertEqual(result, "(42)#t#f(10 10)")

    def test_classes_across_library_boundaries(self):
        (self.lib / "points.sld").write_text("""
            (define-library (points)
              (export point make-point point? point-x)
              (import (scheme base) (ocotillo classes))
              (begin
                (define-class (point x) (<root>)
                  (ivars (public x x)))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (ocotillo classes) (points))
            (define-class (pixel n) (point (+ n 1)))
            (define p (make-pixel 41))
            (write (list (point? p) (point-x p) (subclass? pixel point)
                         (eq? point (object-class (make-point 0)))))
        """, "points", "ocotillo_classes"), "(#t 42 #t #t)")

    def test_interface_signatures_follow_renamed_imports(self):
        (self.lib / "metrics.sld").write_text("""
            (define-library (metrics)
              (export measurable measure)
              (import (scheme base) (ocotillo classes))
              (begin (define-interface measurable (measure ()))))
        """, "utf8")
        (self.lib / "units.sld").write_text("""
            (define-library (units)
              (export named-metric label make-unit)
              (import (scheme base) (ocotillo classes) (metrics))
              (begin
                (define-interface named-metric measurable (label ()))
                (define-class (unit) (<root>)
                  (implements measurable) (methods (measure () 1)))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (ocotillo classes)
                    (rename (metrics) (measure size)) (prefix (units) u:))
            (define-class (pair-size) (<root>)
              (implements u:named-metric)
              (methods (size () 2) (u:label () 'pair)))
            (write (list (size (u:make-unit)) (size (make-pair-size))
                         (u:label (make-pair-size))))
        """, "metrics", "units", "ocotillo_classes"), "(1 2 pair)")

    def test_python_super_across_library_boundaries(self):
        (self.lib / "buffers.sld").write_text("""
            (define-library (buffers)
              (export buffer insert)
              (import (scheme base) (ocotillo classes) (only collections UserList))
              (begin
                (define-class (buffer) (UserList)
                  (methods (insert (i x) (super i (+ x 1)))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (ocotillo classes) (ocotillo python)
                    (rename (buffers) (insert put)))
            (define-class (scaled) (buffer)
              (methods (put (i x) (super i (* 2 x)))
                       (pop (i) (+ 1 (super i)))))
            (define b (make-scaled))
            (.insert b 0 20)
            (write (.pop b 0))
        """, "buffers", "ocotillo_classes"), "42")

    def test_computed_parent_reuses_renamed_method(self):
        (self.lib / "sources.sld").write_text("""
            (define-library (sources)
              (export source fetch client)
              (import (scheme base) (ocotillo classes))
              (begin
                (define-class (source) (<root>) (methods (fetch () 41)))
                (define (client x) (fetch x))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (ocotillo classes)
                    (rename (sources) (source original) (fetch retrieve)))
            (define (derive base)
              (define-class (derived) (base)
                (methods (retrieve () (+ 1 (super)))))
              (client (make-derived)))
            (write (derive original))
        """, "sources", "ocotillo_classes"), "42")

    def test_method_identity_on_import_and_reload(self):
        (self.lib / "meters.sld").write_text("""
            (define-library (meters)
              (export meter read-meter public-value secret-value)
              (import (scheme base) (ocotillo classes))
              (begin
                (define-class (meter n) (<root>)
                  (ivars (value n))
                  (init (set! value (+ 1 value)))
                  (methods (read-meter () value)
                           (secret () value)
                           (public-value () (read-meter self))
                           (secret-value () (secret self))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (ocotillo classes)
                    (rename (meters) (read-meter measure)))
            (define-class (scaled n) (meter n)
              (methods (measure () (* 2 (super)))
                       (secret () 'local)))
            (define-class (biased n) (scaled n)
              (methods (measure () (+ 1 (super)))))
            (define m (make-biased 10))
            (write (list (measure m) (public-value m) (secret-value m) (secret m)))
        """, "meters", "ocotillo_classes"), "(23 23 11 local)")

    def test_syntax_case_cached_transformer(self):
        (self.lib / "scmacros.sld").write_text("""
            (define-library (scmacros)
              (export collect choose)
              (import (scheme base) (srfi 211 syntax-case))
              (begin
                (define private 40)
                (define-syntax collect
                  (lambda (stx)
                    (syntax-case stx ()
                      ((_ x ...)
                       (with-syntax ((y #'private))
                         #`(list y #,@#'(x ...)))))))
                (define-syntax choose
                  (lambda (stx)
                    (syntax-case stx (else)
                      ((_ else) #'1)
                      ((_ x) (identifier? #'x) #'2)
                      (_ #'3))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (scmacros))
            (write (let ((private #f) (list #f) (x 2)) (collect x (+ x 1))))
            (write (choose else))
            (write (let ((else 0)) (choose else)))
            (write (choose 10))
        """, "scmacros"), "(40 2 3)123")

    def test_srfi_211_composite_library(self):
        (self.lib / "combined.sld").write_text("""
            (define-library (combined)
              (export collect)
              (import (scheme base) (srfi 211))
              (begin
                (with-ellipsis :::
                  (define-syntax collect
                    (lambda (form)
                      (syntax-case form ()
                        ((_ x :::) #'(list x :::))))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (combined))
            (write (let ((list #f) (x 2)) (collect 1 x 3)))
        """, "combined"), "(1 2 3)")

    def test_implicit_renaming_survives_cache(self):
        (self.lib / "implicit.sld").write_text("""
            (define-library (implicit)
              (export read-both)
              (import (scheme base) (srfi 211 implicit-renaming))
              (begin
                (define private 7)
                (define-syntax read-both
                  (ir-macro-transformer
                    (lambda (form inject compare)
                      (list 'list 'private (inject 'private) (cadr form)))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (implicit))
            (write (let ((list #f) (private 42)) (read-both (+ private 1))))
        """, "implicit"), "(7 42 43)")

    def test_syntactic_closures_survive_cache(self):
        (self.lib / "closures.sld").write_text("""
            (define-library (closures)
              (export read-both reversed-read)
              (import (scheme base) (srfi 211 syntactic-closures))
              (begin
                (define private 7)
                (define-syntax read-both
                  (sc-macro-transformer
                    (lambda (form use)
                      (list 'list 'private (close-syntax (cadr form) use)))))
                (define-syntax reversed-read
                  (rsc-macro-transformer
                    (lambda (form definition)
                      (list (close-syntax 'list definition)
                            (close-syntax 'private definition) (cadr form)))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (closures))
            (let ((list #f) (private 42))
              (write (read-both private))
              (write (reversed-read private)))
        """, "closures"), "(7 42)(7 42)")

    def test_with_ellipsis_survives_cache(self):
        (self.lib / "marked.sld").write_text("""
            (define-library (marked)
              (export collect gather)
              (import (scheme base) (srfi 211 syntax-case)
                      (rename (srfi 211 with-ellipsis) (with-ellipsis repeat)))
              (begin
                (repeat :::
                  (define-syntax collect
                    (lambda (stx)
                      (syntax-case stx ()
                        ((_ item :::) #'(list item :::)))))
                  (define-syntax gather
                    (syntax-rules () ((_ item :::) (list item :::)))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (marked))
            (write (let ((list #f) (x 2)) (collect x (+ x 1))))
            (write (gather 4 5))
        """, "marked"), "(2 3)(4 5)")

    def test_splicing_syntax_scope_survives_cache(self):
        (self.lib / "spliced.sld").write_text("""
            (define-library (spliced)
              (export answer exported)
              (import (scheme base) (srfi 188))
              (begin
                (splicing-let-syntax
                    ((private (syntax-rules () ((_) 42))))
                  (define answer (private))
                  (define-syntax exported
                    (syntax-rules () ((_) (private)))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (spliced))
            (write (list answer (exported)))
        """, "spliced"), "(42 42)")

    def property_libraries(self):
        (self.lib / "metadata.sld").write_text("""
            (define-library (metadata)
              (export (rename object item) key other get)
              (import (scheme base) (srfi 211 syntax-case) (srfi 213))
              (begin
                (define object 5)
                (define key #f)
                (define other #f)
                (define-property object key 12)
                (define-syntax get
                  (lambda (stx)
                    (capture-lookup
                      (lambda (lookup)
                        (syntax-case stx ()
                          ((_ target tag) (lookup #'target #'tag)))))))))
        """, "utf8")
        for name in ("left", "right"):
            (self.lib / f"{name}.sld").write_text(f"""
                (define-library ({name})
                  (export item key other)
                  (import (scheme base) (metadata) (srfi 213))
                  (begin (define-property item other 30)))
            """, "utf8")

    def test_property_import_sets_and_reexport(self):
        self.property_libraries()
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write)
                    (metadata) (left)
                    (prefix (rename (only (left) item key) (item target)) p:))
            (write (list item (get item key) (get item other)
                         (get p:target p:key) (get p:target other)))
        """, "metadata", "left"), "(5 12 30 12 30)")

    def test_distinct_expansions_conflict_even_for_equal_properties(self):
        self.property_libraries()
        for _ in range(2):
            result = self.run_program("(import (left) (right))", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("conflicting imported properties for item", result.stderr)

    def test_retranspiled_class_imports_in_a_fresh_process(self):
        clip = self.lib / "demo_clip.sld"
        clip.write_text(CLIP, "utf8")
        program = f"""
            (import (scheme base) (scheme write) (only ocotillo transpile-scheme-file)
                    (demo clip))
            (write (play (make-clip)))
            (transpile-scheme-file "{clip}" "" "{self.build}")
        """
        for _ in range(2):
            self.assertEqual(self.run_program(program).stdout, "42")

    def test_retranspile_provider_then_live_consumer(self):
        clip = self.lib / "demo_clip.sld"
        edited = self.root / "edited.sld"
        consumer = self.lib / "demo_consumer.sld"
        clip.write_text(CLIP, "utf8")
        edited.write_text(CLIP.replace("42", "43"), "utf8")
        consumer.write_text("""
            (define-library (demo consumer)
              (import (scheme base) (only (demo clip) play))
              (export run)
              (begin (define run play)))
        """, "utf8")
        self.run_program(f"""
            (import (scheme base) (scheme process-context) (srfi 64)
                    (only ocotillo transpile-scheme-file) (only shutil copyfile)
                    (demo clip) (demo consumer))
            (define (reload)
              (transpile-scheme-file "{clip}" "" "{self.build}")
              (transpile-scheme-file "{consumer}" "" "{self.build}"))
            (test-begin "retranspile")
            (test-equal 42 (run (make-clip)))
            (reload)
            (test-equal 42 (run (make-clip)))
            (copyfile "{edited}" "{clip}")
            (reload)
            (test-equal 43 (run (make-clip)))
            (test-end "retranspile")
            (exit (test-exit-code))
        """)
        self.assertEqual(self.run_cached("""
            (import (scheme base) (scheme write) (demo clip) (demo consumer))
            (write (run (make-clip)))
        """, clip.stem, consumer.stem), "43")

    def test_macro_retains_lexical_property_on_reload(self):
        (self.lib / "privateprops.sld").write_text("""
            (define-library (privateprops)
              (export query)
              (import (scheme base) (srfi 211 syntax-case) (srfi 213))
              (begin
                (define target 0)
                (define key #f)
                (define-syntax query
                  (let ()
                    (define-property target key 42)
                    (lambda (stx)
                      (capture-lookup
                        (lambda (lookup) (lookup #'target #'key))))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (privateprops))
            (write (query))
        """, "privateprops"), "42")

    def test_pattern_and_spliced_aliases_survive_cache_reload(self):
        (self.lib / "patterns.sld").write_text("""
            (define-library (patterns)
              (export collect answer)
              (import (scheme base) (srfi 188) (srfi 211 syntax-case) (srfi 212))
              (begin
                (splicing-let-syntax ((hidden (syntax-rules () ((_) 42))))
                  (alias answer hidden))
                (define-syntax collect
                  (lambda (form)
                    (syntax-case form ()
                      ((_ x ...)
                       (let ()
                         (alias item x)
                         #'(list item ...))))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (patterns))
            (write (let ((item 2) (list #f)) (collect (answer) item)))
            (write (collect))
        """, "patterns"), "(42 2)()")

    def test_aliases_share_exported_binding_after_cache_load(self):
        (self.lib / "aliased.sld").write_text("""
            (define-library (aliased)
              (export original alternate bump! choose)
              (import (scheme base) (srfi 212))
              (begin
                (define original 1)
                (alias alternate original)
                (alias choose if)
                (define (bump!) (set! alternate (+ alternate 1)))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (srfi 212)
                    (srfi 211 low-level)
                    (rename (aliased) (alternate other)))
            (alias another other)
            (define-syntax same?
              (lambda (_) (free-identifier=? #'original #'another)))
            (write (same?))
            (bump!)
            (write (list original other another (choose #t 42 #f)))
            (set! another 7)
            (write (list original other another))
        """, "aliased"), "#t(2 2 2 42)(7 7 7)")

    def test_alias_reexport_keeps_live_location(self):
        (self.lib / "source.sld").write_text("""
            (define-library (source)
              (export original)
              (import (scheme base))
              (begin (define original 1)))
        """, "utf8")
        (self.lib / "reexport.sld").write_text("""
            (define-library (reexport)
              (export alternate)
              (import (scheme base) (source) (srfi 212))
              (begin (alias alternate original)))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (source) (reexport))
            (import (srfi 212))
            (alias other alternate)
            (set! other 42)
            (write (list original alternate other))
        """, "source", "reexport"), "(42 42 42)")

    def test_local_syntax_alias_in_cached_transformer(self):
        (self.lib / "aliasmacro.sld").write_text("""
            (define-library (aliasmacro)
              (export emit)
              (import (scheme base) (srfi 212) (srfi 211 low-level))
              (begin
                (define-syntax emit
                  (let ()
                    (alias make-list list)
                    (lambda (_) #'(make-list 42))))))
        """, "utf8")
        self.assertEqual(self.run_twice("""
            (import (scheme base) (scheme write) (aliasmacro))
            (write (emit))
        """, "aliasmacro"), "(42)")

    def test_a_syntax_parameter_across_libraries(self):
        self.assertEqual(
            self.run_twice(LOOPS_PROGRAM, "loops", "loop_tools"),
            "(3 left tool 5 (ignored 1) (ignored 2) ((mine 1) (mine 2) (mine 3)))\n",
        )

    def test_a_syntax_parameters_own_transformer_across_libraries(self):
        program = "(import (scheme base) (rename (loops) (abort stop)))\n(stop 1)\n"
        for _ in range(2):
            result = self.run_program(program, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("abort used outside of a loop", result.stderr)

    def test_identifier_macros_and_variable_transformers_across_libraries(self):
        self.assertEqual(
            self.run_twice(PLACES_PROGRAM, "places"),
            "(10 11 12 12 1 7 (1 2) 42 (3))\n",
        )

    def test_transformers_that_are_values_across_libraries(self):
        self.assertEqual(
            self.run_twice(MAKERS_PROGRAM, "makers"),
            "(7 second (set! settable 1) 9 10 local)\n",
        )

    def test_coroutine_generators_across_libraries(self):
        self.assertEqual(
            self.run_twice(STREAMS_PROGRAM, "streams", "srfi190"),
            "((0 1 2) (a b c d))\n",
        )

    def test_the_examples_of_srfi_139(self):
        self.assertEqual(
            self.run_program(ABORT_EXAMPLE).stdout, "".join(f"{i}\n" for i in range(10))
        )
        self.assertEqual(self.run_program(RETURN_EXAMPLE).stdout, "24\n0\n")

    def test_the_explicit_renaming_example_of_srfi_211(self):
        result = self.run_program(LOOP_EXAMPLE, check=False)
        self.assertEqual((result.returncode, result.stdout), (0, "42\n42\n"), result.stderr)


if __name__ == "__main__":
    unittest.main()
