import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.types import Chat, Message

from bot.handlers import (
    MenuNavigationMiddleware,
    receive_weight,
    receive_workout_status,
)


class FsmNavigationTests(unittest.IsolatedAsyncioTestCase):
    async def test_main_menu_button_clears_active_state(self) -> None:
        middleware = MenuNavigationMiddleware()
        state = AsyncMock()
        state.get_state.return_value = "AddExerciseState:waiting_for_name"
        handler = AsyncMock(return_value="handled")
        message = MagicMock(spec=Message)
        message.text = "🏋️ Мои тренировки"

        result = await middleware(handler, message, {"state": state})

        state.clear.assert_awaited_once()
        state.update_data.assert_not_awaited()
        handler.assert_awaited_once()
        self.assertEqual(result, "handled")

    async def test_regular_text_does_not_trigger_navigation(self) -> None:
        middleware = MenuNavigationMiddleware()
        state = AsyncMock()
        state.get_state.return_value = "WorkoutState:waiting_for_strength_result"
        handler = AsyncMock()
        message = MagicMock(spec=Message)
        message.text = "3x12"

        await middleware(handler, message, {"state": state})

        state.clear.assert_not_awaited()

    async def test_successful_weight_fsm_is_cleared(self) -> None:
        message = MagicMock(spec=Message)
        message.answer = AsyncMock()
        message.text = "64.4"
        state = AsyncMock()
        with patch("bot.handlers.asyncio.to_thread", AsyncMock(return_value=64.0)):
            await receive_weight(message, state)
        state.clear.assert_awaited_once()
        self.assertIn("64.4 кг", message.answer.await_args.args[0])

    async def test_arbitrary_text_does_not_confirm_workout(self) -> None:
        message = MagicMock(spec=Message)
        message.text = "да"
        message.answer = AsyncMock()
        state = AsyncMock()

        await receive_workout_status(message, state)

        state.update_data.assert_not_awaited()
        state.set_state.assert_not_awaited()
        message.answer.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
