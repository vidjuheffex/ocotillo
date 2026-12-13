"""File formatter must close its port on a lazy truncation escape."""
import io
import unittest
from unittest.mock import patch

from ocotillo import libraries


class FormattingResourceTests(unittest.TestCase):
    def test_from_file_closes_on_trimmed_lazy(self):
        show = libraries.load(("srfi", 166)).__scheme_exports__
        source = io.StringIO("abcdef\nsecond line\n")
        formatter = show["from-file"]("unused")
        with patch("ocotillo.runtime.formatting_state.Path.open", return_value=source):
            result = show["show"](False, show["trimmed/lazy"](3, formatter))
        self.assertEqual(str(result), "abc")
        self.assertTrue(source.closed)
