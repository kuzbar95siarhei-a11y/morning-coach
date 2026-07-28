import unittest
from datetime import timedelta

from bot.formatters import format_progress, format_timestamp, format_weight, now_local
from bot.validators import (
    ValidationError,
    calculate_pace,
    normalize_weight_value,
    parse_distance,
    parse_heart_rate,
    parse_clock_time,
    parse_run_time,
    parse_weight,
    parse_weight_days,
    parse_wellbeing,
)


class ValidatorTests(unittest.TestCase):
    def test_weight_with_dot(self) -> None:
        self.assertEqual(parse_weight("64.3"), 64.3)

    def test_weight_with_comma(self) -> None:
        self.assertEqual(parse_weight("64,3"), 64.3)

    def test_weight_normalization_from_sheet_values(self) -> None:
        for value in ("64.4", "64,4", 64.4, 64):
            with self.subTest(value=value):
                self.assertEqual(normalize_weight_value(value), float(str(value).replace(",", ".")))

    def test_weight_is_never_turned_into_644(self) -> None:
        self.assertEqual(normalize_weight_value("64.4"), 64.4)
        self.assertNotEqual(normalize_weight_value("64.4"), 644)
        self.assertEqual(normalize_weight_value(644), 64.4)
        with self.assertRaises(ValidationError):
            parse_weight("644")

    def test_weight_formatting_has_no_extra_zeroes(self) -> None:
        self.assertEqual(format_weight(64.0), "64")
        self.assertEqual(format_weight(64.4), "64.4")
        self.assertEqual(format_weight(64.45), "64.45")

    def test_weight_change_in_progress(self) -> None:
        now = now_local()
        weights = [
            {"Дата": format_timestamp(now - timedelta(days=31)), "Вес": "64,0"},
            {"Дата": format_timestamp(now - timedelta(days=1)), "Вес": "64.4"},
        ]
        report = format_progress(weights, [], [], None)
        self.assertIn("⚖️ Вес: 64.4 кг", report)
        self.assertIn("С прошлого замера: +0.4 кг", report)
        self.assertIn("За 30 дней: +0.4 кг", report)

    def test_invalid_weight(self) -> None:
        for value in ("тяжёлый", "34.9", "200.1"):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    parse_weight(value)

    def test_distance(self) -> None:
        self.assertEqual(parse_distance("5"), 5.0)
        self.assertEqual(parse_distance("5,2"), 5.2)
        with self.assertRaises(ValidationError):
            parse_distance("0")

    def test_time_minutes_and_seconds(self) -> None:
        self.assertEqual(parse_run_time("25:30"), 1530)

    def test_time_hours_minutes_and_seconds(self) -> None:
        self.assertEqual(parse_run_time("1:05:20"), 3920)

    def test_time_in_words(self) -> None:
        self.assertEqual(parse_run_time("65 минут"), 3900)

    def test_pace(self) -> None:
        self.assertEqual(calculate_pace(28 * 60 + 10, 5.2), 325)

    def test_heart_rate(self) -> None:
        self.assertEqual(parse_heart_rate("140"), 140)
        for value in ("39", "231", "сто"):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    parse_heart_rate(value)

    def test_wellbeing(self) -> None:
        self.assertEqual(parse_wellbeing("10"), 10)
        for value in ("0", "11", "хорошо"):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    parse_wellbeing(value)

    def test_clock_time(self) -> None:
        self.assertEqual(parse_clock_time("8:00"), "08:00")
        self.assertEqual(parse_clock_time("08:00"), "08:00")
        with self.assertRaises(ValidationError):
            parse_clock_time("25:00")

    def test_weight_days(self) -> None:
        self.assertEqual(
            parse_weight_days("monday,wednesday,friday"),
            "monday,wednesday,friday",
        )
        self.assertEqual(
            parse_weight_days("Понедельник, среда"),
            "monday,wednesday",
        )
        with self.assertRaises(ValidationError):
            parse_weight_days("когда-нибудь")


if __name__ == "__main__":
    unittest.main()
