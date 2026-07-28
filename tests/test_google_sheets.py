import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import google_sheets
from sheet_structure import SHEET_HEADERS, ensure_sheet_structure, validate_sheet_structure


class GoogleSheetsTests(unittest.TestCase):
    def test_structure_is_created_without_clearing(self) -> None:
        spreadsheet = MagicMock()
        created: list[MagicMock] = []
        spreadsheet.worksheets.side_effect = lambda: list(created)

        def add_worksheet(**kwargs: object) -> MagicMock:
            worksheet = MagicMock()
            worksheet.title = kwargs["title"]
            worksheet.col_count = int(kwargs["cols"])
            worksheet.row_values.return_value = []
            worksheet.get_all_values.return_value = []
            created.append(worksheet)
            return worksheet

        spreadsheet.add_worksheet.side_effect = add_worksheet
        result = ensure_sheet_structure(spreadsheet)

        self.assertEqual(set(result), set(SHEET_HEADERS))
        self.assertEqual(len(created), 10)
        for worksheet in created:
            worksheet.clear.assert_not_called()
            worksheet.delete_rows.assert_not_called()
            worksheet.row_values.return_value = list(SHEET_HEADERS[worksheet.title])
        validate_sheet_structure(spreadsheet)

    def test_append_functions_use_expected_sheets(self) -> None:
        worksheet = MagicMock()
        with patch.object(google_sheets, "_worksheet", return_value=worksheet):
            google_sheets.append_weight("01.01.2026 08:00", 64.3)
            google_sheets.append_workout(
                "01.01.2026 08:00", "Четверг", "Бег", "Да", 8, ""
            )
            google_sheets.append_strength(
                "01.01.2026 08:00",
                "Силовая A",
                [("Подтягивания", "3x10")],
            )
            google_sheets.append_run(
                "01.01.2026 08:00",
                "Лёгкая",
                5.2,
                "28:10",
                "5:25",
                140,
                8,
                "",
            )
            google_sheets.append_exercise_results(
                "01.01.2026 08:00",
                "strength_a",
                "Силовая тренировка A",
                [
                    {"id": "one", "name": "Первое", "order": 1, "result": "3x10"},
                    {"id": "two", "name": "Второе", "order": 2, "result": "60 сек"},
                ],
            )
        self.assertEqual(worksheet.append_row.call_count, 4)
        worksheet.append_rows.assert_called_once()
        self.assertEqual(len(worksheet.append_rows.call_args.args[0]), 2)

    def test_active_exercises_are_sorted_and_inactive_are_hidden(self) -> None:
        records = [
            {"ID": "b", "Программа ID": "strength_a", "Порядок": 2, "Активно": "Да"},
            {"ID": "off", "Программа ID": "strength_a", "Порядок": 1, "Активно": "Нет"},
            {"ID": "a", "Программа ID": "strength_a", "Порядок": 1, "Активно": "Да"},
        ]
        with patch.object(google_sheets, "_read_records", return_value=records):
            result = google_sheets.read_active_exercises("strength_a")
        self.assertEqual([item["ID"] for item in result], ["a", "b"])

    def test_append_and_deactivate_exercise(self) -> None:
        worksheet = MagicMock()
        worksheet.get_all_records.return_value = [
            {"ID": "old", "Программа ID": "strength_a", "Порядок": 1}
        ]
        with patch.object(google_sheets, "_worksheet", return_value=worksheet):
            exercise_id = google_sheets.append_exercise(
                "strength_a", "Новое", "3", "12", "60 сек", ""
            )
            google_sheets.deactivate_exercise("old")
        self.assertTrue(exercise_id.startswith("exercise_"))
        worksheet.append_row.assert_called_once()
        worksheet.batch_update.assert_called_once()

    def test_move_exercise_swaps_orders(self) -> None:
        worksheet = MagicMock()
        worksheet.get_all_records.return_value = [
            {"ID": "a", "Программа ID": "strength_a", "Порядок": 1, "Активно": "Да"},
            {"ID": "b", "Программа ID": "strength_a", "Порядок": 2, "Активно": "Да"},
        ]
        with patch.object(google_sheets, "_worksheet", return_value=worksheet):
            google_sheets.move_exercise("b", -1)
        requests = worksheet.batch_update.call_args.args[0]
        self.assertEqual(requests[0]["values"], [[1]])
        self.assertEqual(requests[1]["values"], [[2]])

    def test_legacy_weight_644_is_repaired_without_deleting_rows(self) -> None:
        worksheet = MagicMock()
        worksheet.get_all_records.return_value = [
            {"Дата": "01.01.2026 08:00", "Вес": 644},
            {"Дата": "02.01.2026 08:00", "Вес": "64,5"},
        ]
        with patch.object(google_sheets, "_worksheet", return_value=worksheet):
            repaired = google_sheets.repair_legacy_weight_values()
        self.assertEqual(repaired, 1)
        worksheet.batch_update.assert_called_once_with(
            [{"range": "B2", "values": [[64.4]]}],
            value_input_option="RAW",
        )
        worksheet.delete_rows.assert_not_called()

    def test_existing_skip_reason_is_updated_without_append(self) -> None:
        worksheet = MagicMock()
        worksheet.get_all_records.return_value = [
            {
                "Дата": "28.07.2026 10:00",
                "Статус": "Пропущено",
                "Причина пропуска": "Старая",
            }
        ]
        from datetime import datetime
        from zoneinfo import ZoneInfo

        target = datetime(2026, 7, 28, tzinfo=ZoneInfo("Europe/Minsk"))
        with patch.object(google_sheets, "_worksheet", return_value=worksheet):
            updated = google_sheets.update_skip_reason_for_date(target, "Новая")
        self.assertTrue(updated)
        worksheet.batch_update.assert_called_once()
        worksheet.append_row.assert_not_called()

    def test_old_workout_rows_are_migrated_without_clear(self) -> None:
        from sheet_structure import _migrate_workout_headers

        worksheet = MagicMock()
        worksheet.col_count = 6
        worksheet.row_values.return_value = [
            "Дата",
            "День недели",
            "Тип",
            "Выполнено",
            "Самочувствие",
            "Комментарий",
        ]
        worksheet.get_all_values.return_value = [
            worksheet.row_values.return_value,
            ["28.07.2026 10:00", "Вторник", "Силовая A", "Да", "8", "Хорошо"],
        ]
        headers = list(SHEET_HEADERS["Тренировки"])
        _migrate_workout_headers(worksheet, headers)
        values = worksheet.update.call_args.kwargs["values"][0]
        self.assertEqual(values[3], "Выполнено")
        self.assertEqual(values[4], "Да")
        worksheet.clear.assert_not_called()

    def test_skipped_status_counts_as_existing_report(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        target = datetime(2026, 7, 28, tzinfo=ZoneInfo("Europe/Minsk"))
        records = [
            {
                "Дата": "28.07.2026 10:00",
                "Статус": "Пропущено",
                "Выполнено": "Нет",
            }
        ]
        with patch.object(google_sheets, "_read_records", return_value=records):
            self.assertTrue(google_sheets.has_workout_report(target))

    def test_testsheet_adds_reads_and_deletes_test_row(self) -> None:
        worksheet = MagicMock()
        worksheet.find.return_value = SimpleNamespace(row=2)
        worksheet.row_values.return_value = [
            "ТЕСТ",
            "ТЕСТ",
            "Проверка",
            "Выполнено",
            "Да",
            "10",
            "Morning Coach test marker",
            "",
            "Тест",
        ]
        with (
            patch.object(google_sheets, "_worksheet", return_value=worksheet),
            patch.object(google_sheets, "uuid4", return_value="marker"),
        ):
            google_sheets.test_google_sheets()

        worksheet.append_row.assert_called_once()
        worksheet.row_values.assert_called_once_with(2)
        worksheet.delete_rows.assert_called_once_with(2)


if __name__ == "__main__":
    unittest.main()
