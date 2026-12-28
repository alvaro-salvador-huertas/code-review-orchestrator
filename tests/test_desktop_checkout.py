"""Aritmética independiente y lectura estática del caso, sin importar sus fuentes."""

import ast
import unittest
from unittest.mock import patch

from code_review_orchestrator.desktop import checkout_demo, review, session


class CheckoutDemoTests(unittest.TestCase):
    def test_threshold_cases_in_cents_and_coverage_gap(self):
        def totals(order, discount=0):
            final = order - discount
            expected = final + (499 if final < 5000 else 0)
            observed = final + (499 if order < 5000 else 0)
            return expected, observed

        for order, discount, correct, defective in (
                (5500, 0, 5500, 5500), (5500, 499, 5001, 5001), (5500, 500, 5000, 5000),
                (5500, 1000, 4999, 4500), (6000, 1000, 5000, 5000),
                (5500, 501, 5498, 4999), (6500, 1000, 5500, 5500),
                (4500, 1000, 3999, 3999)):
            self.assertEqual(totals(order, discount), (correct, defective))
        candidate = checkout_demo.CANDIDATE
        policy = candidate["src/shipping.py"]
        self.assertIn("FREE_FROM = 5000", policy)
        self.assertIn("STANDARD_FEE = 499", policy)
        self.assertIn("0 if after_discount >= FREE_FROM else STANDARD_FEE", policy)
        self.assertIn("tras descontar", policy)
        self.assertIn("discounted = subtotal - discount\n    shipping = shipping_fee(subtotal)\n"
                      "    return discounted + shipping", candidate["src/checkout.py"])
        tree = ast.parse(candidate["tests/test_checkout.py"])
        assertions = [node.test for node in ast.walk(tree) if isinstance(node, ast.Assert)]
        self.assertEqual(len(assertions), 4)
        for test in assertions:
            amount = test.comparators[0].value
            self.assertEqual(totals(*(arg.value for arg in test.left.args)), (amount, amount))

    def test_reproducible_materials_and_verified_citation_only(self):
        with patch.object(session.diff, "invoke_reviewer", side_effect=AssertionError):
            view = session.checkout_demo()
            self.assertEqual(view.materials, session.checkout_demo().materials)
            files = view.materials["archivos"]
            self.assertEqual([f["archivo"] for f in files], list(checkout_demo.CANDIDATE))
            for file in files:
                self.assertEqual(file["base"]["texto"], checkout_demo.BASE[file["archivo"]])
                self.assertEqual(file["candidato"]["texto"], checkout_demo.CANDIDATE[file["archivo"]])
                self.assertTrue(file["diff"])
            self.assertIsNone(view.repo)
            self.assertIsNone(view.data)
            with self.assertRaises(ValueError):
                session.save(view)
            with self.assertRaises(ValueError):
                review.freeze(view)
            outcome = review.example(view)
            hit, = outcome.findings
            self.assertEqual(hit["linea"], 6)
            for value in ("55,00", "10,00", "45,00", "49,99", "4,99"):
                self.assertIn(value, hit["impacto"])
            files[0]["candidato"]["texto"] = "\n" + files[0]["candidato"]["texto"]
            with self.assertRaises(ValueError):
                review.example(view)
