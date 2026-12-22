"""Smoke tests: helpers and packaging. No credentials needed."""

import ast
import re
import unittest

from _env import ROOT, ba


class SmokeTests(unittest.TestCase):
    def test_parse_json_fences_and_trailing_commas(self):
        self.assertEqual(ba.parse_json_robusto('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(ba.parse_json_robusto('Here it is: {"a": [1, 2,], }'), {"a": [1, 2]})

    def test_word_count(self):
        self.assertEqual(ba.contar_palabras("<p>Hello world</p><h2>Title here</h2>"), 4)

    def test_no_h1_policy(self):
        cleaned, informe = ba.sanear_html("<h1>Bad</h1><p>Good intro</p>", "example.com")
        self.assertNotIn("<h1", cleaned.lower())
        self.assertIn("Good intro", cleaned)
        self.assertEqual(ba.resumen_saneado(informe), "")  # dropping <h1> is policy, not an incident

    def test_source_parses_as_python39(self):
        # The oldest Python in the CI: no 3.10+ syntax (match, except*, ...).
        sources = [ROOT / "blog_automation.py", *(ROOT / "blog_agent").glob("*.py")]
        self.assertGreater(len(sources), 10)
        for source in sources:
            with self.subTest(source=source.name):
                ast.parse(source.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_requirements_are_pinned(self):
        for path in ROOT.glob("requirements*.txt"):
            lines = [line.split("#")[0].strip() for line in path.read_text(encoding="utf-8").splitlines()]
            lines = [line for line in lines if line and not line.startswith("-r ")]
            self.assertTrue(lines, path.name)
            for line in lines:
                with self.subTest(line=line):
                    self.assertRegex(line, re.compile(r'[\w.-]+==\d[\w.]*(; python_version (<|>=) "3\.\d+")?\Z'))


if __name__ == "__main__":
    unittest.main()
