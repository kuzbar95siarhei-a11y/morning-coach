import unittest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

from aiogram.types import CallbackQuery, Message

import workout_status
from bot.handlers import (
    MAIN_MENU_BUTTONS,
    cancel_skip_callback,
    confirm_skip_workout,
    receive_custom_skip_reason,
    start_skip_scenario,
)
from workout_status import (
    STATUS_COMPLETED,
    STATUS_PARTIAL,
    STATUS_SKIPPED,
    format_today_status,
    is_exact_skip_confirmation,
    save_skip,
)


NOW = datetime(2026, 7, 28, 10, 0, tzinfo=ZoneInfo("Europe/Minsk"))
STRENGTH = {
    "ID": "strength_a",
    "Название": "Силовая тренировка A",
    "День недели": "Вторник",
    "Тип": "Силовая",
}
RUN = {
    "ID": "easy_run",
    "Название": "Лёгкий бег",
    "День недели": "Понедельник",
    "Тип": "Бег",
}


class SkipWorkoutServiceTests(unittest.TestCase):
    def test_skip_strength_workout(self) -> None:
        with (
            patch.object(workout_status, "read_today_status", return_value=None),
            patch.object(workout_status, "append_workout") as append,
        ):
            result = save_skip(NOW, STRENGTH, "Не восстановился")
        self.assertEqual(result, "saved")
        self.assertEqual(append.call_args.kwargs["status"], STATUS_SKIPPED)
        self.assertEqual(append.call_args.kwargs["skip_reason"], "Не восстановился")

    def test_skip_running_workout(self) -> None:
        with (
            patch.object(workout_status, "read_today_status", return_value=None),
            patch.object(workout_status, "has_run_report", return_value=False),
            patch.object(workout_status, "append_workout") as append,
        ):
            result = save_skip(NOW, RUN, "Не хватило времени")
        self.assertEqual(result, "saved")
        append.assert_called_once()

    def test_existing_skip_does_not_create_duplicate(self) -> None:
        with (
            patch.object(
                workout_status,
                "read_today_status",
                return_value={"Статус": STATUS_SKIPPED},
            ),
            patch.object(workout_status, "append_workout") as append,
        ):
            result = save_skip(NOW, STRENGTH, "Другая причина")
        self.assertEqual(result, "skipped")
        append.assert_not_called()

    def test_completed_or_partial_cannot_be_replaced(self) -> None:
        for status in (STATUS_COMPLETED, STATUS_PARTIAL):
            with self.subTest(status=status):
                with (
                    patch.object(
                    workout_status,
                    "read_today_status",
                    return_value={"Статус": status},
                    ),
                    patch.object(workout_status, "append_workout") as append,
                ):
                    self.assertEqual(
                        save_skip(NOW, STRENGTH, "Причина"),
                        "completed",
                    )
                    append.assert_not_called()

    def test_existing_run_blocks_skip(self) -> None:
        with (
            patch.object(workout_status, "has_run_report", return_value=True),
            patch.object(workout_status, "append_workout") as append,
        ):
            self.assertEqual(save_skip(NOW, RUN, "Причина"), "completed")
        append.assert_not_called()

    def test_confirmation_is_exact(self) -> None:
        self.assertTrue(is_exact_skip_confirmation("skip:confirm"))
        self.assertFalse(is_exact_skip_confirmation("Подтвердить"))
        self.assertFalse(is_exact_skip_confirmation("skip:confirm:anything"))

    def test_today_status_all_variants(self) -> None:
        self.assertIn("Без отчёта", format_today_status(STRENGTH, None))
        self.assertIn(
            "Статус: Выполнено",
            format_today_status(STRENGTH, {"Статус": STATUS_COMPLETED}),
        )
        self.assertIn(
            "Статус: Частично",
            format_today_status(STRENGTH, {"Статус": STATUS_PARTIAL}),
        )
        skipped = format_today_status(
            STRENGTH,
            {"Статус": STATUS_SKIPPED, "Причина пропуска": "Не восстановился"},
        )
        self.assertIn("Статус: Пропущено", skipped)
        self.assertIn("Причина: Не восстановился", skipped)


class SkipWorkoutHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_rest_day_cannot_be_skipped(self) -> None:
        message = MagicMock(spec=Message)
        message.answer = AsyncMock()
        state = AsyncMock()
        rest = {"Название": "Отдых", "Тип": "Отдых"}
        with patch(
            "bot.handlers.asyncio.to_thread",
            AsyncMock(return_value=(rest, [], False)),
        ):
            await start_skip_scenario(message, state)
        state.set_state.assert_not_awaited()
        self.assertIn("нет обязательной тренировки", message.answer.await_args.args[0])

    async def test_empty_custom_reason_is_rejected(self) -> None:
        message = MagicMock(spec=Message)
        message.text = "   "
        message.answer = AsyncMock()
        state = AsyncMock()
        await receive_custom_skip_reason(message, state)
        state.update_data.assert_not_awaited()
        self.assertIn("не должна быть пустой", message.answer.await_args.args[0])

    def test_main_menu_button_is_known_navigation_not_reason(self) -> None:
        self.assertIn("🏋️ Мои тренировки", MAIN_MENU_BUTTONS)
        self.assertIn("⏭ Пропустить тренировку", MAIN_MENU_BUTTONS)

    async def test_state_is_cleared_after_skip_save(self) -> None:
        callback = MagicMock(spec=CallbackQuery)
        callback.data = "skip:confirm"
        callback.answer = AsyncMock()
        callback.message = MagicMock(spec=Message)
        callback.message.answer = AsyncMock()
        state = AsyncMock()
        state.get_data.return_value = {
            "skip_program": STRENGTH,
            "skip_reason": "Не восстановился",
            "skip_edit_existing": False,
        }
        with patch(
            "bot.handlers.asyncio.to_thread",
            AsyncMock(return_value="saved"),
        ):
            await confirm_skip_workout(callback, state)
        state.clear.assert_awaited_once()

    async def test_state_is_cleared_after_skip_cancel(self) -> None:
        callback = MagicMock(spec=CallbackQuery)
        callback.answer = AsyncMock()
        callback.message = MagicMock(spec=Message)
        callback.message.answer = AsyncMock()
        state = AsyncMock()
        await cancel_skip_callback(callback, state)
        state.clear.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
