"""Public SRFI 13 inventory and binding isolation regression tests."""

import unittest

from ocotillo import libraries


EXPORTS = set("""
string? make-string string string-length string-ref string-set!
string-null? string-every string-any string-tabulate string->list list->string
reverse-list->string string-join string-copy string-copy! substring/shared
string-take string-drop string-take-right string-drop-right string-pad
string-pad-right string-trim string-trim-right string-trim-both string-fill!
string-compare string-compare-ci string= string<> string< string> string<= string>=
string-ci= string-ci<> string-ci< string-ci> string-ci<= string-ci>=
string-hash string-hash-ci string-prefix-length string-suffix-length
string-prefix-length-ci string-suffix-length-ci string-prefix? string-suffix?
string-prefix-ci? string-suffix-ci? string-index string-index-right
string-skip string-skip-right string-count string-contains string-contains-ci
string-titlecase string-upcase string-downcase string-titlecase!
string-upcase! string-downcase! string-reverse string-reverse!
string-append string-concatenate string-append/shared string-concatenate/shared
string-concatenate-reverse string-concatenate-reverse/shared string-map
string-map! string-fold string-fold-right string-unfold string-unfold-right
string-for-each string-for-each-index xsubstring string-xcopy! string-replace
string-tokenize string-filter string-delete string-parse-start+end
string-parse-final-start+end let-string-start+end check-substring-spec
substring-spec-ok? make-kmp-restart-vector kmp-step string-kmp-partial-search
""".split())


class Srfi13ExportsTests(unittest.TestCase):
    def test_exports(self):
        exports = libraries.load(("srfi", 13)).__scheme_exports__
        self.assertEqual(set(exports), EXPORTS - {"let-string-start+end"})
        base = libraries.load(("scheme", "base")).__scheme_exports__
        self.assertIs(exports["string-copy!"], base["string-copy!"])
        self.assertIsNot(exports["string-map"], base["string-map"])
