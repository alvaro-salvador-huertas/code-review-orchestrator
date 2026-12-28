"""Contrato compartido con la entrada guiada sin depender de Qt."""

import unittest

from code_review_orchestrator.diff_review import guided
from code_review_orchestrator.diff_review.question import diagnose


class DiagnosisTests(unittest.TestCase):
    def test_exact_printable_contract_and_lengths(self):
        for text in ("¿Hay algún daño?", "Check prices", "عربي 国 Ελληνικά", "n\u0303 🚀",
                     "", " ", "a" * 499, " " + "ñ" * 500 + "  ", "x" * 501, "a\t", "a\u200d"):
            with self.subTest(text=text[:15]):
                expected = text.strip(" ")
                valid = 1 <= len(expected) <= 500 and expected.isprintable()
                self.assertEqual(diagnose(text).length, len(expected))
                self.assertEqual(diagnose(text).valid, valid)
                self.assertEqual(guided.criterion_valid(text), valid)

    def test_positions_count_and_conservative_proposals(self):
        for char in "\xa0\u202f\ufeff\u200b\t\n\r\u2028\u2029\u2002":
            text = "  🚀e\u0301" + char + "ñ\t!"
            result = diagnose(text)
            self.assertEqual(result.positions, (6, 8))
            self.assertEqual(result.count, 2)
            self.assertEqual(result.proposal, "  🚀e\u0301 ñ !")
            self.assertIn(f"U+{ord(char):04X}", result.explanation(text))
        for char in "\0\x1b\u200d\u200c\u202e\u2066\u200f":
            result = diagnose("abc" + char + "\u00a0")
            self.assertFalse(result.valid)
            self.assertIsNone(result.proposal)
        long = "x" * 501
        self.assertIn("Retira 1 carácter", diagnose(long).explanation(long))
