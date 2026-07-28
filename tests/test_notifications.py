import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import notification_scheduler
import notification_service
from notification_service import (
    build_morning_message,
    build_weekly_report,
    morning_keyboard,
)


class NotificationFormattingTests(unittest.TestCase):
    def test_morning_strength(self) -> None:
        program = {"Название": "Силовая A", "Тип": "Силовая"}
        exercises = [{"Название": "Подтягивания", "Подходы": 5}]
        text = build_morning_message("Сергей", program, exercises)
        self.assertIn("Подтягивания — 5 подходов", text)
        self.assertIn("результаты тренировки", text)

    def test_morning_run(self) -> None:
        program = {
            "Название": "Лёгкий бег",
            "Тип": "Бег",
            "Описание": "6 км легко",
        }
        text = build_morning_message("Сергей", program, [])
        self.assertIn("Лёгкий бег", text)
        self.assertIn("6 км легко", text)

    def test_morning_rest(self) -> None:
        program = {
            "Название": "Отдых",
            "Тип": "Отдых",
            "Описание": "Лёгкая прогулка",
        }
        text = build_morning_message("Сергей", program, [])
        self.assertIn("Лёгкая прогулка", text)
        self.assertNotIn("результаты тренировки", text)

    def test_morning_skip_buttons_depend_on_day_type(self) -> None:
        strength_data = str(morning_keyboard("Силовая"))
        run_data = str(morning_keyboard("Бег"))
        rest_data = str(morning_keyboard("Отдых"))
        self.assertIn("notify:skip", strength_data)
        self.assertIn("notify:skip", run_data)
        self.assertIn("notify:run", run_data)
        self.assertNotIn("notify:skip", rest_data)

    def test_weekly_report_without_data(self) -> None:
        text = build_weekly_report([], [], [], [], [])
        self.assertIn("📊 Итоги недели", text)
        self.assertIn("- данных нет", text)

    def test_weekly_report_with_data(self) -> None:
        programs = [{"Тип": "Силовая", "День недели": "Вторник"}]
        workouts = [{"Выполнено": "Да"}]
        runs = [{"Дистанция": 5.2, "Время": "28:10"}]
        results = [
            {
                "Дата": "01.01.2026 20:00",
                "Тренировка": "Силовая A",
                "Упражнение": "Подтягивания",
                "Результат": "10 8 7",
            }
        ]
        text = build_weekly_report(programs, [], workouts, runs, results)
        self.assertIn("- выполнение: 100%", text)
        self.assertIn("- дистанция: 5.2 км", text)
        self.assertIn("Подтягивания: 10 8 7", text)

    def test_weekly_report_counts_partial_skipped_and_reasons(self) -> None:
        programs = [
            {"Тип": "Силовая", "День недели": "Вторник"},
            {"Тип": "Силовая", "День недели": "Пятница"},
            {"Тип": "Бег", "День недели": "Воскресенье"},
        ]
        workouts = [
            {"Статус": "Выполнено"},
            {"Статус": "Частично"},
            {
                "Статус": "Пропущено",
                "День недели": "Пятница",
                "Тип": "Силовая B",
                "Причина пропуска": "Плохо себя чувствую",
            },
        ]
        text = build_weekly_report(programs, [], workouts, [], [])
        self.assertIn("- выполнено: 1", text)
        self.assertIn("- частично: 1", text)
        self.assertIn("- пропущено: 1", text)
        self.assertIn("- выполнение: 50%", text)
        self.assertIn("Причина: Плохо себя чувствую", text)
        self.assertIn("самочувствием или восстановлением", text)


class NotificationBehaviorTests(unittest.IsolatedAsyncioTestCase):
    async def test_notifications_disabled(self) -> None:
        bot = AsyncMock()
        with patch.object(
            notification_service,
            "read_settings",
            return_value={
                "notifications_enabled": "false",
                "telegram_chat_id": "123",
            },
        ):
            sent = await notification_service.send_morning_notification(bot)
        self.assertFalse(sent)
        bot.send_message.assert_not_awaited()

    async def test_missing_chat_id(self) -> None:
        bot = AsyncMock()
        with patch.object(
            notification_service,
            "read_settings",
            return_value={"notifications_enabled": "true", "telegram_chat_id": ""},
        ):
            sent = await notification_service.send_morning_notification(bot)
        self.assertFalse(sent)
        bot.send_message.assert_not_awaited()

    async def test_duplicate_morning_is_blocked(self) -> None:
        bot = AsyncMock()
        with (
            patch.object(
                notification_service,
                "read_settings",
                return_value={
                    "notifications_enabled": "true",
                    "telegram_chat_id": "123",
                    "timezone": "UTC",
                },
            ),
            patch.object(notification_service, "was_notification_sent", return_value=True),
        ):
            sent = await notification_service.send_morning_notification(bot)
        self.assertFalse(sent)
        bot.send_message.assert_not_awaited()

    def test_evening_skipped_when_report_exists(self) -> None:
        with (
            patch.object(
                notification_service,
                "read_settings",
                return_value={"timezone": "UTC"},
            ),
            patch.object(
                notification_service,
                "load_today_program",
                return_value=({"Тип": "Силовая"}, [], False),
            ),
            patch.object(notification_service, "has_workout_report", return_value=True),
            patch.object(notification_service, "has_run_report", return_value=False),
        ):
            text, _ = notification_service.evening_preview()
        self.assertIsNone(text)

    def test_evening_created_without_report(self) -> None:
        with (
            patch.object(
                notification_service,
                "read_settings",
                return_value={"timezone": "UTC"},
            ),
            patch.object(
                notification_service,
                "load_today_program",
                return_value=({"Тип": "Силовая"}, [], False),
            ),
            patch.object(notification_service, "has_workout_report", return_value=False),
            patch.object(notification_service, "has_run_report", return_value=False),
        ):
            text, _ = notification_service.evening_preview()
        self.assertEqual(text, "Как прошла сегодняшняя тренировка?")


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    def test_schedule_is_built_with_stable_ids(self) -> None:
        fake_scheduler = MagicMock()
        fake_scheduler.get_job.return_value = None
        with patch.object(notification_scheduler, "scheduler", fake_scheduler):
            notification_scheduler.build_schedule(
                MagicMock(),
                {
                    "notifications_enabled": "true",
                    "morning_time": "08:00",
                    "evening_time": "20:30",
                    "weekly_report_time": "19:00",
                    "weekly_report_day": "sunday",
                    "timezone": "Europe/Minsk",
                },
            )
        ids = {call.kwargs["id"] for call in fake_scheduler.add_job.call_args_list}
        self.assertEqual(ids, set(notification_scheduler.STABLE_JOB_IDS))
        self.assertTrue(
            all(call.kwargs["replace_existing"] for call in fake_scheduler.add_job.call_args_list)
        )

    def test_disabled_schedule_has_no_jobs(self) -> None:
        fake_scheduler = MagicMock()
        fake_scheduler.get_job.return_value = None
        with patch.object(notification_scheduler, "scheduler", fake_scheduler):
            notification_scheduler.build_schedule(
                MagicMock(),
                {"notifications_enabled": "false"},
            )
        fake_scheduler.add_job.assert_not_called()

    async def test_refresh_rebuilds_schedule(self) -> None:
        with (
            patch.object(
                notification_scheduler,
                "read_settings",
                return_value={"notifications_enabled": "false"},
            ),
            patch.object(notification_scheduler, "build_schedule") as build,
        ):
            await notification_scheduler.refresh_notification_schedule(MagicMock())
        build.assert_called_once()


if __name__ == "__main__":
    unittest.main()
