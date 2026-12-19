"""PERSON 3: Extend these boundary checks as integrations are implemented."""
import csv
import io
import unittest
from collections import Counter

from contracts import validate_plan
from planner import make_plan
from sample_data import make_sample_csv


class CoreTests(unittest.TestCase):
    def test_rejects_unsupported_and_extra_fields(self):
        invalid = [
            {"operation": "mean", "metric": "email", "group_by": "department"},
            {"operation": "count", "metric": "score", "group_by": "department"},
            {"operation": "count", "metric": None, "group_by": "name"},
            {"operation": "count", "metric": None, "group_by": "department", "filter": "x"},
        ]
        for plan in invalid:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                validate_plan(plan)

    def test_sample_has_small_group_and_is_reproducible(self):
        data = make_sample_csv()
        self.assertEqual(data, make_sample_csv())
        rows = list(csv.DictReader(io.StringIO(data.decode())))
        self.assertEqual(len(rows), 1000)
        groups = Counter(row["department"] for row in rows)
        self.assertEqual(groups["Small department"], 3)
        self.assertTrue(all(row["email"].endswith("@example.com") for row in rows))

    def test_empty_question_does_not_send_request(self):
        result = make_plan("  ")
        self.assertFalse(result["ok"])
        self.assertEqual(result["model_input"], "")


if __name__ == "__main__":
    unittest.main()
