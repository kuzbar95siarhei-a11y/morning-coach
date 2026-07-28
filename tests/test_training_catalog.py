import unittest
from unittest.mock import patch

import training_catalog
from google_sheets import GoogleSheetsError


class TrainingCatalogTests(unittest.TestCase):
    def test_active_programs_are_sorted_by_day_and_order(self) -> None:
        programs = [
            {"ID": "fri", "День недели": "Пятница", "Порядок": 1},
            {"ID": "mon", "День недели": "Понедельник", "Порядок": 7},
            {"ID": "tue", "День недели": "Вторник", "Порядок": 2},
        ]
        with patch.object(training_catalog, "read_active_programs", return_value=programs):
            result, fallback = training_catalog.load_active_programs()
        self.assertFalse(fallback)
        self.assertEqual([item["ID"] for item in result], ["mon", "tue", "fri"])

    def test_fallback_when_google_is_unavailable(self) -> None:
        with patch.object(
            training_catalog,
            "read_active_programs",
            side_effect=GoogleSheetsError("offline"),
        ):
            result, fallback = training_catalog.load_active_programs()
        self.assertTrue(fallback)
        self.assertGreaterEqual(len(result), 7)
        self.assertEqual(result[0]["День недели"], "Понедельник")

    def test_fallback_strength_uses_dynamic_exercises(self) -> None:
        exercises = training_catalog.fallback_exercises("strength_a")
        self.assertEqual(len(exercises), 5)
        self.assertTrue(all(item["Активно"] == "Да" for item in exercises))


if __name__ == "__main__":
    unittest.main()
