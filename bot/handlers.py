import asyncio
from collections.abc import Awaitable, Callable
from html import escape
from typing import Any

from aiogram import BaseMiddleware, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    TelegramObject,
)

from bot.formatters import (
    format_duration,
    format_number,
    format_pace,
    format_progress,
    format_signed,
    format_timestamp,
    format_weight,
    now_local,
)
from bot.keyboards import (
    CANCEL_KEYBOARD,
    MAIN_KEYBOARD,
    RUN_TYPE_KEYBOARD,
    SKIP_KEYBOARD,
    SKIP_CONFIRM_KEYBOARD,
    SKIP_REASON_KEYBOARD,
    SETTINGS_KEYBOARD,
    TIMEZONE_KEYBOARD,
    WORKOUT_STATUS_KEYBOARD,
    TRAINING_BASE_KEYBOARD,
    edit_exercise_fields_keyboard,
    edit_program_fields_keyboard,
    exercise_list_keyboard,
    program_actions_keyboard,
    program_list_keyboard,
)
from bot.states import (
    AddExerciseState,
    EditExerciseState,
    EditProgramState,
    RunState,
    SettingsState,
    SkipWorkoutState,
    WeightState,
    WorkoutState,
)
from bot.validators import (
    ValidationError,
    calculate_pace,
    normalize_weight_value,
    parse_clock_time,
    parse_distance,
    parse_heart_rate,
    parse_run_time,
    parse_weight,
    parse_weight_days,
    parse_wellbeing,
)
from google_sheets import (
    GoogleSheetsError,
    append_exercise_results,
    append_exercise,
    append_run,
    append_weight,
    append_workout,
    deactivate_exercise,
    ensure_telegram_chat_id,
    init_google,
    move_exercise,
    read_active_exercises,
    read_active_programs,
    read_all_exercises,
    read_all_programs,
    read_last_strength,
    read_settings,
    read_recent_runs,
    read_recent_workouts,
    read_weight_history,
    test_google_sheets,
    update_exercise,
    update_program,
    update_setting,
    update_skip_reason_for_date,
)
from notification_scheduler import (
    refresh_notification_schedule,
    schedule_delayed_evening,
    schedule_summary,
)
from notification_service import (
    evening_preview,
    prepare_weekly_report,
    send_morning_notification,
)
from training_catalog import (
    format_program_details,
    format_weekly_plan_from_programs,
    load_active_programs,
    load_program,
    load_today_program,
)
from workouts import get_today_workout
from workout_status import (
    STATUS_COMPLETED,
    STATUS_PARTIAL,
    STATUS_SKIPPED,
    format_today_status,
    is_exact_skip_confirmation,
    normalize_workout_status,
    read_today_status,
    save_skip,
)


router = Router()

MAIN_MENU_BUTTONS = {
    "⚖️ Записать вес",
    "✅ Отчёт о тренировке",
    "🏃 Записать пробежку",
    "📊 Мой прогресс",
    "🏋️ Мои тренировки",
    "📅 План на неделю",
    "⏭ Пропустить тренировку",
    "⚙️ Настройки",
    "❌ Отмена",
}
MAIN_MENU_COMMANDS = {
    "/start",
    "/weight",
    "/workout",
    "/run",
    "/progress",
    "/trainingbase",
    "/week",
    "/settings",
    "/skipworkout",
    "/todaysstatus",
    "/cancel",
    "/testsheet",
    "/testmorning",
    "/testevening",
    "/testweekly",
    "/testschedules",
}


class AllowedUserMiddleware(BaseMiddleware):
    def __init__(self, allowed_user_id: int | None) -> None:
        self.allowed_user_id = allowed_user_id

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if (
            self.allowed_user_id is not None
            and (user is None or user.id != self.allowed_user_id)
        ):
            if isinstance(event, Message):
                await event.answer(
                    "Этот бот является личным и недоступен для использования."
                )
            elif isinstance(event, CallbackQuery):
                await event.answer(
                    "Этот бот является личным и недоступен для использования.",
                    show_alert=True,
                )
            return None
        return await handler(event, data)


class MenuNavigationMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        text = event.text.strip() if isinstance(event, Message) and event.text else ""
        command = text.split("@", 1)[0].split(maxsplit=1)[0].lower() if text else ""
        if isinstance(event, Message) and (
            text in MAIN_MENU_BUTTONS or command in MAIN_MENU_COMMANDS
        ):
            state: FSMContext | None = data.get("state")
            if state is not None and await state.get_state() is not None:
                await state.clear()
        return await handler(event, data)


def _message_text(message: Message) -> str:
    return (message.text or "").strip()


async def _sheets_error(message: Message, error: GoogleSheetsError) -> None:
    await message.answer(
        f"Не удалось выполнить операцию с Google Sheets: {escape(str(error))}",
        reply_markup=MAIN_KEYBOARD,
    )


@router.message(Command("cancel"))
@router.message(F.text == "❌ Отмена")
async def cancel_action(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=MAIN_KEYBOARD)


@router.message(CommandStart())
async def handle_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    try:
        await asyncio.to_thread(init_google)
        await asyncio.to_thread(ensure_telegram_chat_id, message.chat.id)
    except GoogleSheetsError as error:
        await message.answer(
            f"Не удалось подключиться к Google Sheets.\n\n{escape(str(error))}\n\n"
            "Выполните раздел «Подключение Google Sheets» из README.md.",
            reply_markup=MAIN_KEYBOARD,
        )
        return

    name = escape(message.from_user.first_name) if message.from_user else "спортсмен"
    await message.answer(
        f"Привет, {name}! Я Morning Coach — ваш персональный помощник "
        "по тренировкам, бегу и контролю веса.",
        reply_markup=MAIN_KEYBOARD,
    )
    program, _, fallback_used = await asyncio.to_thread(load_today_program)
    if program:
        today_text = (
            f"🏋️ Тренировка на сегодня — {program.get('День недели')}\n\n"
            f"{program.get('Название')}\n{program.get('Описание', '')}"
        )
    else:
        today_text = get_today_workout()
    if fallback_used:
        today_text += "\n\n⚠️ Google Sheets временно недоступен, показан встроенный план."
    await message.answer(today_text, parse_mode=None)


@router.message(Command("testsheet"))
async def handle_test_sheet(message: Message) -> None:
    try:
        await asyncio.to_thread(test_google_sheets)
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    await message.answer("Google Sheets работает.", reply_markup=MAIN_KEYBOARD)


@router.message(Command("week"))
@router.message(F.text == "📅 План на неделю")
async def handle_week(message: Message) -> None:
    programs, fallback_used = await asyncio.to_thread(load_active_programs)
    text = format_weekly_plan_from_programs(programs)
    if fallback_used:
        text += "\n\n⚠️ Google Sheets временно недоступен, показан встроенный план."
    await message.answer(text, reply_markup=MAIN_KEYBOARD, parse_mode=None)


@router.message(Command("weight"))
@router.message(F.text == "⚖️ Записать вес")
async def start_weight(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(WeightState.waiting_for_weight)
    await message.answer(
        "Введите текущий вес в кг, например: 64.3",
        reply_markup=CANCEL_KEYBOARD,
    )


def _save_weight(weight: float) -> float | None:
    history = read_weight_history()
    previous: float | None = None
    if history:
        try:
            previous = normalize_weight_value(history[-1].get("Вес", ""))
        except ValidationError:
            previous = None
    append_weight(format_timestamp(), weight)
    return previous


@router.message(WeightState.waiting_for_weight)
async def receive_weight(message: Message, state: FSMContext) -> None:
    try:
        weight = parse_weight(_message_text(message))
    except ValidationError as error:
        await message.answer(f"{error} Попробуйте ещё раз.")
        return

    try:
        previous = await asyncio.to_thread(_save_weight, weight)
    except GoogleSheetsError as error:
        await state.clear()
        await _sheets_error(message, error)
        return

    await state.clear()
    response = f"✅ Вес {format_weight(weight)} кг сохранён."
    if previous is not None:
        response += (
            "\nИзменение с прошлого замера: "
            f"{format_signed(weight - previous)} кг"
        )
    await message.answer(response, reply_markup=MAIN_KEYBOARD)


@router.message(Command("workout"))
@router.message(F.text == "✅ Отчёт о тренировке")
async def start_workout(message: Message, state: FSMContext) -> None:
    await state.clear()
    program, exercises, fallback_used = await asyncio.to_thread(load_today_program)
    if program is None:
        await message.answer(
            "На сегодня активная программа не найдена.",
            reply_markup=MAIN_KEYBOARD,
        )
        return
    await state.update_data(
        program_id=program["ID"],
        workout_type=program["Название"],
        day_name=program["День недели"],
        exercises=exercises if program.get("Тип") == "Силовая" else [],
        strength_results=[],
    )
    await state.set_state(WorkoutState.waiting_for_status)
    warning = (
        "\n⚠️ Используется встроенный список упражнений."
        if fallback_used
        else ""
    )
    await message.answer(
        f"Сегодня: {program['Название']}.\n\nТренировка выполнена?{warning}",
        reply_markup=WORKOUT_STATUS_KEYBOARD,
        parse_mode=None,
    )


@router.message(WorkoutState.waiting_for_status)
async def receive_workout_status(message: Message, state: FSMContext) -> None:
    if _message_text(message) == "⏭ Пропустить тренировку":
        await state.clear()
        await start_skip_scenario(message, state)
        return
    statuses = {"✅ Да": "Да", "⏭ Частично": "Частично"}
    status = statuses.get(_message_text(message))
    if status is None:
        await message.answer(
            "Выберите: ✅ Да, ⏭ Частично или ⏭ Пропустить тренировку."
        )
        return
    await state.update_data(completed=status)
    await state.set_state(WorkoutState.waiting_for_wellbeing)
    await message.answer(
        "Оцените самочувствие от 1 до 10",
        reply_markup=CANCEL_KEYBOARD,
    )


@router.message(WorkoutState.waiting_for_wellbeing)
async def receive_workout_wellbeing(message: Message, state: FSMContext) -> None:
    try:
        wellbeing = parse_wellbeing(_message_text(message))
    except ValidationError as error:
        await message.answer(f"{error} Попробуйте ещё раз.")
        return
    await state.update_data(wellbeing=wellbeing)
    await state.set_state(WorkoutState.waiting_for_comment)
    await message.answer(
        "Добавьте короткий комментарий или нажмите «Пропустить».",
        reply_markup=SKIP_KEYBOARD,
    )


async def _finish_workout(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    timestamp = format_timestamp()

    def save() -> None:
        append_workout(
            timestamp,
            data["day_name"],
            data["workout_type"],
            data["completed"],
            data["wellbeing"],
            data["comment"],
        )
        results = data.get("strength_results", [])
        if results:
            append_exercise_results(
                timestamp,
                data["program_id"],
                data["workout_type"],
                results,
            )

    try:
        await asyncio.to_thread(save)
    except GoogleSheetsError as error:
        await state.clear()
        await _sheets_error(message, error)
        return

    await state.clear()
    await message.answer(
        "✅ Отчёт о тренировке сохранён.\n"
        f"{escape(data['workout_type'])}: {data['completed']}, "
        f"самочувствие {data['wellbeing']}/10.",
        reply_markup=MAIN_KEYBOARD,
    )


@router.message(WorkoutState.waiting_for_comment)
async def receive_workout_comment(message: Message, state: FSMContext) -> None:
    text = _message_text(message)
    if not text:
        await message.answer("Введите комментарий или нажмите «Пропустить».")
        return
    await state.update_data(comment="" if text == "Пропустить" else text)
    data = await state.get_data()
    exercises: list[dict[str, Any]] = data["exercises"]
    if not exercises:
        await _finish_workout(message, state)
        return
    await state.update_data(exercise_index=0)
    await state.set_state(WorkoutState.waiting_for_strength_result)
    await message.answer(
        f"Результат упражнения «{exercises[0]['Название']}»?\n"
        "Например: 12 10 8, 3x12, 60 сек или «не делал».",
        reply_markup=CANCEL_KEYBOARD,
        parse_mode=None,
    )


@router.message(WorkoutState.waiting_for_strength_result)
async def receive_strength_result(message: Message, state: FSMContext) -> None:
    result = _message_text(message)
    if not result:
        await message.answer("Введите результат текстом, например: 3x12.")
        return

    data = await state.get_data()
    exercises: list[dict[str, Any]] = data["exercises"]
    index: int = data["exercise_index"]
    results: list[dict[str, Any]] = data["strength_results"]
    exercise = exercises[index]
    results.append(
        {
            "id": exercise["ID"],
            "name": exercise["Название"],
            "order": exercise["Порядок"],
            "result": result,
        }
    )
    index += 1
    await state.update_data(strength_results=results, exercise_index=index)

    if index >= len(exercises):
        await _finish_workout(message, state)
        return
    await message.answer(
        f"Результат упражнения «{exercises[index]['Название']}»?",
        parse_mode=None,
    )


RUN_TYPES = {"Лёгкая", "Темповая", "Длительная", "Интервальная", "Другая"}


@router.message(Command("run"))
@router.message(F.text == "🏃 Записать пробежку")
async def start_run(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(RunState.waiting_for_type)
    await message.answer("Выберите тип пробежки:", reply_markup=RUN_TYPE_KEYBOARD)


@router.message(RunState.waiting_for_type)
async def receive_run_type(message: Message, state: FSMContext) -> None:
    run_type = _message_text(message)
    if run_type not in RUN_TYPES:
        await message.answer("Выберите тип пробежки кнопкой.")
        return
    await state.update_data(run_type=run_type)
    await state.set_state(RunState.waiting_for_distance)
    await message.answer(
        "Введите дистанцию в километрах, например: 5.2",
        reply_markup=CANCEL_KEYBOARD,
    )


@router.message(RunState.waiting_for_distance)
async def receive_run_distance(message: Message, state: FSMContext) -> None:
    try:
        distance = parse_distance(_message_text(message))
    except ValidationError as error:
        await message.answer(f"{error} Попробуйте ещё раз.")
        return
    await state.update_data(distance=distance)
    await state.set_state(RunState.waiting_for_time)
    await message.answer("Введите время: 25:30, 1:05:20 или 65 минут.")


@router.message(RunState.waiting_for_time)
async def receive_run_time(message: Message, state: FSMContext) -> None:
    try:
        total_seconds = parse_run_time(_message_text(message))
    except ValidationError as error:
        await message.answer(f"{error} Попробуйте ещё раз.")
        return
    await state.update_data(total_seconds=total_seconds)
    await state.set_state(RunState.waiting_for_heart_rate)
    await message.answer(
        "Введите средний пульс от 40 до 230 или нажмите «Пропустить».",
        reply_markup=SKIP_KEYBOARD,
    )


@router.message(RunState.waiting_for_heart_rate)
async def receive_run_heart_rate(message: Message, state: FSMContext) -> None:
    text = _message_text(message)
    if text == "Пропустить":
        heart_rate: int | str = ""
    else:
        try:
            heart_rate = parse_heart_rate(text)
        except ValidationError as error:
            await message.answer(f"{error} Попробуйте ещё раз.")
            return
    await state.update_data(heart_rate=heart_rate)
    await state.set_state(RunState.waiting_for_wellbeing)
    await message.answer(
        "Оцените самочувствие от 1 до 10",
        reply_markup=CANCEL_KEYBOARD,
    )


@router.message(RunState.waiting_for_wellbeing)
async def receive_run_wellbeing(message: Message, state: FSMContext) -> None:
    try:
        wellbeing = parse_wellbeing(_message_text(message))
    except ValidationError as error:
        await message.answer(f"{error} Попробуйте ещё раз.")
        return
    await state.update_data(wellbeing=wellbeing)
    await state.set_state(RunState.waiting_for_comment)
    await message.answer(
        "Добавьте комментарий или нажмите «Пропустить».",
        reply_markup=SKIP_KEYBOARD,
    )


@router.message(RunState.waiting_for_comment)
async def receive_run_comment(message: Message, state: FSMContext) -> None:
    comment = _message_text(message)
    if not comment:
        await message.answer("Введите комментарий или нажмите «Пропустить».")
        return
    if comment == "Пропустить":
        comment = ""

    data = await state.get_data()
    total_seconds: int = data["total_seconds"]
    distance: float = data["distance"]
    duration = format_duration(total_seconds)
    pace = format_pace(calculate_pace(total_seconds, distance))

    try:
        await asyncio.to_thread(
            append_run,
            format_timestamp(),
            data["run_type"],
            distance,
            duration,
            pace,
            data["heart_rate"],
            data["wellbeing"],
            comment,
        )
    except GoogleSheetsError as error:
        await state.clear()
        await _sheets_error(message, error)
        return

    await state.clear()
    await message.answer(
        "✅ Пробежка сохранена:\n"
        f"{format_number(distance)} км\n"
        f"Время: {duration}\n"
        f"Темп: {pace} мин/км",
        reply_markup=MAIN_KEYBOARD,
    )


def _load_progress() -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, Any] | None,
    int,
]:
    programs = read_active_programs()
    planned_count = sum(
        str(program.get("Тип", "")) not in {"Отдых", "Восстановление"}
        and bool(str(program.get("День недели", "")).strip())
        for program in programs
    )
    return (
        read_weight_history(),
        read_recent_workouts(7),
        read_recent_runs(7),
        read_last_strength(),
        planned_count,
    )


@router.message(Command("progress"))
@router.message(F.text == "📊 Мой прогресс")
async def handle_progress(message: Message) -> None:
    try:
        weights, workouts, runs, strength, planned_count = await asyncio.to_thread(
            _load_progress
        )
        today_record = await asyncio.to_thread(read_today_status, now_local())
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    reply_markup: InlineKeyboardMarkup | Any = MAIN_KEYBOARD
    if (
        today_record is not None
        and normalize_workout_status(today_record) == STATUS_SKIPPED
    ):
        reply_markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✏️ Изменить причину пропуска",
                        callback_data="skip:edit",
                    )
                ]
            ]
        )
    await message.answer(
        format_progress(weights, workouts, runs, strength, planned_count),
        reply_markup=reply_markup,
    )


@router.message(Command("trainingbase"))
@router.message(F.text == "🏋️ Мои тренировки")
async def open_training_base(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "🏋️ Мои тренировки\n\nВыберите раздел:",
        reply_markup=TRAINING_BASE_KEYBOARD,
    )


@router.callback_query(F.data.in_({"tb:menu", "tb:close"}))
async def training_base_navigation(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    await state.clear()
    if callback.message is None:
        await callback.answer()
        return
    if callback.data == "tb:close":
        await callback.message.answer("Главное меню", reply_markup=MAIN_KEYBOARD)
    else:
        await callback.message.edit_text(
            "🏋️ Мои тренировки\n\nВыберите раздел:",
            reply_markup=TRAINING_BASE_KEYBOARD,
        )
    await callback.answer()


@router.callback_query(F.data == "tb:week")
async def training_base_week(callback: CallbackQuery) -> None:
    programs, fallback_used = await asyncio.to_thread(load_active_programs)
    text = format_weekly_plan_from_programs(programs)
    if fallback_used:
        text += "\n\n⚠️ Показан встроенный план."
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="⬅️ Назад", callback_data="tb:menu")]
                ]
            ),
            parse_mode=None,
        )
    await callback.answer()


@router.callback_query(F.data == "tb:runs")
async def training_base_runs(callback: CallbackQuery) -> None:
    programs, _ = await asyncio.to_thread(load_active_programs)
    runs = [program for program in programs if program.get("Тип") == "Бег"]
    if callback.message:
        await callback.message.edit_text(
            "🏃 Беговые тренировки",
            reply_markup=program_list_keyboard(runs, "program"),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("tb:program:"))
async def show_program(callback: CallbackQuery) -> None:
    program_id = callback.data.rsplit(":", 1)[-1]
    program, exercises, fallback_used = await asyncio.to_thread(load_program, program_id)
    if callback.message is None:
        await callback.answer()
        return
    if program is None:
        await callback.answer("Программа не найдена.", show_alert=True)
        return
    text = format_program_details(program, exercises)
    if fallback_used:
        text += "\n\n⚠️ Показана встроенная версия."
    await callback.message.edit_text(
        text,
        reply_markup=program_actions_keyboard(program_id),
        parse_mode=None,
    )
    await callback.answer()


async def _active_programs_or_error(
    callback: CallbackQuery,
) -> list[dict[str, Any]] | None:
    try:
        return await asyncio.to_thread(read_active_programs)
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return None


@router.callback_query(F.data == "tb:add")
async def choose_program_for_new_exercise(callback: CallbackQuery) -> None:
    programs = await _active_programs_or_error(callback)
    if programs is not None and callback.message:
        await callback.message.edit_text(
            "Выберите программу для нового упражнения:",
            reply_markup=program_list_keyboard(programs, "addp"),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("tb:addp:"))
async def start_add_exercise(callback: CallbackQuery, state: FSMContext) -> None:
    program_id = callback.data.rsplit(":", 1)[-1]
    await state.clear()
    await state.update_data(program_id=program_id)
    await state.set_state(AddExerciseState.waiting_for_name)
    if callback.message:
        await callback.message.answer(
            "Введите название упражнения:",
            reply_markup=CANCEL_KEYBOARD,
        )
    await callback.answer()


@router.message(AddExerciseState.waiting_for_name)
async def add_exercise_name(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    if not value:
        await message.answer("Название не должно быть пустым.")
        return
    await state.update_data(name=value)
    await state.set_state(AddExerciseState.waiting_for_sets)
    await message.answer("Введите количество подходов:")


@router.message(AddExerciseState.waiting_for_sets)
async def add_exercise_sets(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    if not value:
        await message.answer("Введите количество подходов текстом.")
        return
    await state.update_data(sets=value)
    await state.set_state(AddExerciseState.waiting_for_repetitions)
    await message.answer("Введите повторения или длительность:")


@router.message(AddExerciseState.waiting_for_repetitions)
async def add_exercise_repetitions(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    if not value:
        await message.answer("Введите повторения или длительность.")
        return
    await state.update_data(repetitions=value)
    await state.set_state(AddExerciseState.waiting_for_rest)
    await message.answer("Введите время отдыха:")


@router.message(AddExerciseState.waiting_for_rest)
async def add_exercise_rest(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    if not value:
        await message.answer("Введите время отдыха.")
        return
    await state.update_data(rest=value)
    await state.set_state(AddExerciseState.waiting_for_description)
    await message.answer(
        "Введите описание или нажмите «Пропустить».",
        reply_markup=SKIP_KEYBOARD,
    )


@router.message(AddExerciseState.waiting_for_description)
async def add_exercise_description(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    if not value:
        await message.answer("Введите описание или нажмите «Пропустить».")
        return
    await state.update_data(description="" if value == "Пропустить" else value)
    data = await state.get_data()
    await state.set_state(AddExerciseState.waiting_for_confirmation)
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Да", callback_data="tb:addconfirm:yes"),
                InlineKeyboardButton(text="❌ Нет", callback_data="tb:addconfirm:no"),
            ]
        ]
    )
    await message.answer(
        "Добавить упражнение?\n\n"
        f"{escape(data['name'])}\n"
        f"Подходы: {escape(data['sets'])}\n"
        f"Повторения: {escape(data['repetitions'])}\n"
        f"Отдых: {escape(data['rest'])}",
        reply_markup=keyboard,
    )


@router.callback_query(
    AddExerciseState.waiting_for_confirmation,
    F.data.startswith("tb:addconfirm:"),
)
async def confirm_add_exercise(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.data.endswith(":no"):
        await state.clear()
        if callback.message:
            await callback.message.answer(
                "Добавление отменено.",
                reply_markup=MAIN_KEYBOARD,
            )
        await callback.answer()
        return
    data = await state.get_data()
    try:
        await asyncio.to_thread(
            append_exercise,
            data["program_id"],
            data["name"],
            data["sets"],
            data["repetitions"],
            data["rest"],
            data["description"],
        )
    except GoogleSheetsError as error:
        await state.clear()
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    await state.clear()
    if callback.message:
        await callback.message.answer(
            "✅ Упражнение добавлено.",
            reply_markup=MAIN_KEYBOARD,
        )
    await callback.answer()


async def _show_exercise_list(
    callback: CallbackQuery,
    program_id: str,
    action: str,
    title: str,
) -> None:
    try:
        reader = read_all_exercises if action == "exedit" else read_active_exercises
        exercises = await asyncio.to_thread(reader, program_id)
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    if callback.message:
        if not exercises:
            await callback.answer("Активных упражнений нет.", show_alert=True)
            return
        await callback.message.edit_text(
            title,
            reply_markup=exercise_list_keyboard(exercises, action, program_id),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("tb:editlist:"))
async def choose_exercise_to_edit(callback: CallbackQuery) -> None:
    program_id = callback.data.rsplit(":", 1)[-1]
    await _show_exercise_list(
        callback,
        program_id,
        "exedit",
        "Выберите упражнение для редактирования:",
    )


@router.callback_query(F.data.startswith("tb:exedit:"))
async def choose_exercise_field(callback: CallbackQuery, state: FSMContext) -> None:
    _, _, program_id, exercise_id = callback.data.split(":", 3)
    await state.clear()
    await state.update_data(program_id=program_id, exercise_id=exercise_id)
    if callback.message:
        await callback.message.edit_text(
            "Какое поле изменить?",
            reply_markup=edit_exercise_fields_keyboard(),
        )
    await callback.answer()


EXERCISE_FIELD_MAP = {
    "name": ("Название", "Введите новое название:"),
    "sets": ("Подходы", "Введите количество подходов:"),
    "reps": ("Повторения", "Введите повторения или длительность:"),
    "rest": ("Отдых", "Введите время отдыха:"),
    "description": ("Описание", "Введите описание или «Пропустить»:"),
    "order": ("Порядок", "Введите новый положительный номер порядка:"),
    "active": ("Активно", "Введите «Да» или «Нет»:"),
}


@router.callback_query(F.data.startswith("tb:exfield:"))
async def request_exercise_field_value(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    field_key = callback.data.rsplit(":", 1)[-1]
    if field_key not in EXERCISE_FIELD_MAP:
        await callback.answer("Неизвестное поле.", show_alert=True)
        return
    await state.update_data(field_key=field_key)
    await state.set_state(EditExerciseState.waiting_for_value)
    if callback.message:
        await callback.message.answer(
            EXERCISE_FIELD_MAP[field_key][1],
            reply_markup=CANCEL_KEYBOARD,
        )
    await callback.answer()


@router.message(EditExerciseState.waiting_for_value)
async def save_exercise_field(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    data = await state.get_data()
    field_key = data["field_key"]
    if field_key == "order":
        if not value.isdigit() or int(value) < 1:
            await message.answer("Порядок должен быть положительным целым числом.")
            return
        value = str(int(value))
    elif field_key == "active":
        normalized = value.lower()
        if normalized not in {"да", "нет"}:
            await message.answer("Введите «Да» или «Нет».")
            return
        value = "Да" if normalized == "да" else "Нет"
    elif field_key == "description" and value == "Пропустить":
        value = ""
    elif not value:
        await message.answer("Значение не должно быть пустым.")
        return
    try:
        await asyncio.to_thread(
            update_exercise,
            data["exercise_id"],
            {EXERCISE_FIELD_MAP[field_key][0]: value},
        )
    except GoogleSheetsError as error:
        await state.clear()
        await _sheets_error(message, error)
        return
    await state.clear()
    await message.answer("✅ Упражнение обновлено.", reply_markup=MAIN_KEYBOARD)


@router.callback_query(F.data.startswith("tb:dellist:"))
async def choose_exercise_to_delete(callback: CallbackQuery) -> None:
    program_id = callback.data.rsplit(":", 1)[-1]
    await _show_exercise_list(
        callback,
        program_id,
        "delask",
        "Выберите упражнение, которое нужно отключить:",
    )


@router.callback_query(F.data.startswith("tb:delask:"))
async def ask_delete_confirmation(callback: CallbackQuery) -> None:
    _, _, program_id, exercise_id = callback.data.split(":", 3)
    try:
        exercises = await asyncio.to_thread(read_all_exercises, program_id)
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    exercise = next(
        (item for item in exercises if str(item.get("ID")) == exercise_id),
        None,
    )
    if exercise is None:
        await callback.answer("Упражнение не найдено.", show_alert=True)
        return
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Да",
                    callback_data=f"tb:deldo:{program_id}:{exercise_id}",
                ),
                InlineKeyboardButton(
                    text="❌ Нет",
                    callback_data=f"tb:program:{program_id}",
                ),
            ]
        ]
    )
    if callback.message:
        await callback.message.edit_text(
            f"Отключить упражнение «{escape(str(exercise['Название']))}»?",
            reply_markup=keyboard,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("tb:deldo:"))
async def delete_exercise_soft(callback: CallbackQuery) -> None:
    _, _, program_id, exercise_id = callback.data.split(":", 3)
    try:
        await asyncio.to_thread(deactivate_exercise, exercise_id)
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    if callback.message:
        await callback.message.edit_text(
            "✅ Упражнение отключено. Строка сохранена для истории.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="⬅️ К программе",
                            callback_data=f"tb:program:{program_id}",
                        )
                    ]
                ]
            ),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("tb:movelist:"))
async def choose_exercise_to_move(callback: CallbackQuery) -> None:
    program_id = callback.data.rsplit(":", 1)[-1]
    await _show_exercise_list(
        callback,
        program_id,
        "moveask",
        "Выберите упражнение для перемещения:",
    )


@router.callback_query(F.data.startswith("tb:moveask:"))
async def ask_move_direction(callback: CallbackQuery) -> None:
    _, _, program_id, exercise_id = callback.data.split(":", 3)
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬆️ Выше",
                    callback_data=f"tb:movedo:{program_id}:{exercise_id}:up",
                ),
                InlineKeyboardButton(
                    text="⬇️ Ниже",
                    callback_data=f"tb:movedo:{program_id}:{exercise_id}:down",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"tb:program:{program_id}",
                )
            ],
        ]
    )
    if callback.message:
        await callback.message.edit_text(
            "Куда переместить упражнение?",
            reply_markup=keyboard,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("tb:movedo:"))
async def perform_exercise_move(callback: CallbackQuery) -> None:
    _, _, program_id, exercise_id, direction = callback.data.split(":", 4)
    try:
        await asyncio.to_thread(move_exercise, exercise_id, -1 if direction == "up" else 1)
    except GoogleSheetsError as error:
        await callback.answer(str(error), show_alert=True)
        return
    if callback.message:
        await callback.message.edit_text(
            "✅ Порядок обновлён.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="⬅️ К программе",
                            callback_data=f"tb:program:{program_id}",
                        )
                    ]
                ]
            ),
        )
    await callback.answer()


@router.callback_query(F.data == "tb:programs")
async def choose_program_to_edit(callback: CallbackQuery) -> None:
    try:
        programs = await asyncio.to_thread(read_all_programs)
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    if callback.message:
        await callback.message.edit_text(
            "Выберите программу:",
            reply_markup=program_list_keyboard(programs, "predit"),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("tb:predit:"))
async def choose_program_field(callback: CallbackQuery, state: FSMContext) -> None:
    program_id = callback.data.rsplit(":", 1)[-1]
    await state.clear()
    await state.update_data(program_id=program_id)
    if callback.message:
        await callback.message.edit_text(
            "Какое поле программы изменить?",
            reply_markup=edit_program_fields_keyboard(),
        )
    await callback.answer()


PROGRAM_FIELD_MAP = {
    "name": ("Название", "Введите новое название программы:"),
    "day": ("День недели", "Введите день недели, например «Вторник»:"),
    "description": ("Описание", "Введите описание или «Пропустить»:"),
    "active": ("Активна", "Введите «Да» или «Нет»:"),
}


@router.callback_query(F.data.startswith("tb:prfield:"))
async def request_program_field_value(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    field_key = callback.data.rsplit(":", 1)[-1]
    if field_key not in PROGRAM_FIELD_MAP:
        await callback.answer("Неизвестное поле.", show_alert=True)
        return
    await state.update_data(field_key=field_key)
    await state.set_state(EditProgramState.waiting_for_value)
    if callback.message:
        await callback.message.answer(
            PROGRAM_FIELD_MAP[field_key][1],
            reply_markup=CANCEL_KEYBOARD,
        )
    await callback.answer()


@router.message(EditProgramState.waiting_for_value)
async def save_program_field(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    data = await state.get_data()
    field_key = data["field_key"]
    if field_key == "active":
        normalized = value.lower()
        if normalized not in {"да", "нет"}:
            await message.answer("Введите «Да» или «Нет».")
            return
        value = "Да" if normalized == "да" else "Нет"
    elif field_key == "day":
        valid_days = {
            "Понедельник",
            "Вторник",
            "Среда",
            "Четверг",
            "Пятница",
            "Суббота",
            "Воскресенье",
        }
        value = value.capitalize()
        if value not in valid_days:
            await message.answer("Введите корректное русское название дня недели.")
            return
    elif field_key == "description" and value == "Пропустить":
        value = ""
    elif not value:
        await message.answer("Значение не должно быть пустым.")
        return
    try:
        await asyncio.to_thread(
            update_program,
            data["program_id"],
            {PROGRAM_FIELD_MAP[field_key][0]: value},
        )
    except GoogleSheetsError as error:
        await state.clear()
        await _sheets_error(message, error)
        return
    await state.clear()
    await message.answer("✅ Программа обновлена.", reply_markup=MAIN_KEYBOARD)


@router.message(Command("settings"))
@router.message(F.text == "⚙️ Настройки")
async def open_settings(message: Message, state: FSMContext) -> None:
    await state.clear()
    try:
        settings = await asyncio.to_thread(read_settings)
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    status = (
        "включены"
        if settings.get("notifications_enabled", "true").lower() == "true"
        else "выключены"
    )
    await message.answer(
        f"⚙️ Настройки\n\nУведомления: {status}",
        reply_markup=SETTINGS_KEYBOARD,
    )


SETTING_PROMPTS = {
    "morning": ("morning_time", "Введите время утреннего сообщения, например 08:00:", "time"),
    "evening": ("evening_time", "Введите время вечернего отчёта, например 20:30:", "time"),
    "weekly": ("weekly_report_time", "Введите время недельного отчёта, например 19:00:", "time"),
    "weightdays": (
        "weight_days",
        "Введите дни через запятую, например monday,wednesday,friday:",
        "days",
    ),
    "name": ("user_name", "Введите имя для обращения:", "text"),
}


@router.callback_query(F.data.in_({f"settings:{key}" for key in SETTING_PROMPTS}))
async def request_setting_value(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    action = callback.data.split(":", 1)[1]
    key, prompt, kind = SETTING_PROMPTS[action]
    await state.clear()
    await state.update_data(setting_key=key, setting_kind=kind)
    await state.set_state(SettingsState.waiting_for_value)
    if callback.message:
        await callback.message.answer(prompt, reply_markup=CANCEL_KEYBOARD)
    await callback.answer()


@router.message(SettingsState.waiting_for_value)
async def save_setting_value(message: Message, state: FSMContext) -> None:
    value = _message_text(message)
    data = await state.get_data()
    try:
        if data["setting_kind"] == "time":
            value = parse_clock_time(value)
        elif data["setting_kind"] == "days":
            value = parse_weight_days(value)
        elif not value:
            raise ValidationError("Значение не должно быть пустым.")
    except ValidationError as error:
        await message.answer(f"{error} Попробуйте ещё раз.")
        return
    try:
        await asyncio.to_thread(update_setting, data["setting_key"], value)
        await refresh_notification_schedule(message.bot)
    except GoogleSheetsError as error:
        await state.clear()
        await _sheets_error(message, error)
        return
    await state.clear()
    await message.answer("✅ Настройка сохранена.", reply_markup=MAIN_KEYBOARD)


@router.callback_query(F.data == "settings:toggle")
async def toggle_notifications(callback: CallbackQuery) -> None:
    try:
        settings = await asyncio.to_thread(read_settings)
        enabled = settings.get("notifications_enabled", "true").lower() == "true"
        new_value = "false" if enabled else "true"
        await asyncio.to_thread(update_setting, "notifications_enabled", new_value)
        await refresh_notification_schedule(callback.bot)
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    await callback.answer(
        "Уведомления выключены." if enabled else "Уведомления включены.",
        show_alert=True,
    )


@router.callback_query(F.data == "settings:timezone")
async def choose_timezone(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "Выберите часовой пояс:",
            reply_markup=TIMEZONE_KEYBOARD,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("settings:tz:"))
async def save_timezone(callback: CallbackQuery) -> None:
    timezone = callback.data.removeprefix("settings:tz:")
    allowed = {"Europe/Minsk", "Europe/Riga", "Europe/Moscow", "UTC"}
    if timezone not in allowed:
        await callback.answer("Недоступный часовой пояс.", show_alert=True)
        return
    try:
        await asyncio.to_thread(update_setting, "timezone", timezone)
        await refresh_notification_schedule(callback.bot)
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    await callback.answer("Часовой пояс обновлён.", show_alert=True)


@router.callback_query(F.data == "settings:back")
async def close_settings(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.answer("Главное меню", reply_markup=MAIN_KEYBOARD)
    await callback.answer()


@router.callback_query(F.data == "notify:weight")
async def notification_start_weight(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.message:
        await start_weight(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "notify:workout")
async def notification_start_workout(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.message:
        await start_workout(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "notify:run")
async def notification_start_run(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.message:
        await start_run(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "notify:open")
async def notification_open_training(callback: CallbackQuery) -> None:
    program, exercises, fallback_used = await asyncio.to_thread(load_today_program)
    if callback.message and program:
        text = format_program_details(program, exercises)
        if fallback_used:
            text += "\n\n⚠️ Показана встроенная версия."
        await callback.message.answer(text, parse_mode=None)
    await callback.answer()


@router.callback_query(F.data == "notify:delay")
async def notification_delay_evening(callback: CallbackQuery) -> None:
    scheduled = await schedule_delayed_evening(callback.bot)
    await callback.answer(
        (
            "Напомню через час."
            if scheduled
            else "Лимит повторных напоминаний исчерпан."
        ),
        show_alert=True,
    )


async def _owner_command_allowed(message: Message) -> bool:
    try:
        settings = await asyncio.to_thread(read_settings)
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return False
    configured_chat = settings.get("telegram_chat_id", "")
    if configured_chat and configured_chat != str(message.chat.id):
        await message.answer("Команда доступна только владельцу бота.")
        return False
    return True


@router.message(Command("testmorning"))
async def test_morning_command(message: Message) -> None:
    if not await _owner_command_allowed(message):
        return
    sent = await send_morning_notification(
        message.bot,
        chat_id_override=message.chat.id,
        record=False,
        force=True,
    )
    if not sent:
        await message.answer("Не удалось сформировать тестовое утреннее сообщение.")


@router.message(Command("testevening"))
async def test_evening_command(message: Message) -> None:
    if not await _owner_command_allowed(message):
        return
    try:
        text, fallback_used = await asyncio.to_thread(evening_preview)
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    if text is None:
        text = "Вечернее уведомление сейчас не отправлялось бы: отчёт уже есть или сегодня день отдыха."
    if fallback_used:
        text += "\n⚠️ Использован fallback-план."
    await message.answer(text, parse_mode=None)


@router.message(Command("testweekly"))
async def test_weekly_command(message: Message) -> None:
    if not await _owner_command_allowed(message):
        return
    try:
        report = await asyncio.to_thread(prepare_weekly_report)
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    await message.answer(report, parse_mode=None)


@router.message(Command("testschedules"))
async def test_schedules_command(message: Message) -> None:
    if not await _owner_command_allowed(message):
        return
    try:
        settings = await asyncio.to_thread(read_settings)
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    await message.answer(schedule_summary(settings), parse_mode=None)


SKIP_REASONS = {
    "health": "Плохо себя чувствую",
    "recovery": "Не восстановился",
    "time": "Не хватило времени",
    "important": "Важные обстоятельства",
    "rest": "День отдыха",
}


def _skip_edit_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✏️ Изменить причину",
                    callback_data="skip:edit",
                )
            ],
            [InlineKeyboardButton(text="↩️ Назад", callback_data="skip:back")],
        ]
    )


async def start_skip_scenario(message: Message, state: FSMContext) -> None:
    await state.clear()
    program, _, fallback_used = await asyncio.to_thread(load_today_program)
    if program is None or program.get("Тип") in {"Отдых", "Восстановление"}:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🏋️ Мои тренировки", callback_data="tb:menu")],
                [InlineKeyboardButton(text="📅 План на неделю", callback_data="tb:week")],
                [InlineKeyboardButton(text="⬅️ Назад", callback_data="skip:back")],
            ]
        )
        await message.answer(
            "Сегодня по плану нет обязательной тренировки.",
            reply_markup=keyboard,
        )
        return
    try:
        existing = await asyncio.to_thread(read_today_status, now_local())
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    if existing is not None:
        status = normalize_workout_status(existing)
        if status in {STATUS_COMPLETED, STATUS_PARTIAL}:
            await message.answer(
                "Сегодняшняя тренировка уже отмечена как выполненная. "
                "Заменить её на пропуск нельзя.",
                reply_markup=MAIN_KEYBOARD,
            )
            return
        if status == STATUS_SKIPPED:
            await message.answer(
                "Сегодняшняя тренировка уже отмечена как пропущенная.",
                reply_markup=_skip_edit_keyboard(),
            )
            return
    await state.update_data(
        skip_program=program,
        skip_edit_existing=False,
        skip_fallback=fallback_used,
    )
    await state.set_state(SkipWorkoutState.choosing_reason)
    warning = "\n⚠️ Использован fallback-план." if fallback_used else ""
    await message.answer(
        "⏭ Пропустить тренировку?\n\n"
        f"Сегодня: {escape(str(program.get('Название', 'Тренировка')))}\n\n"
        f"Укажите причину:{warning}",
        reply_markup=SKIP_REASON_KEYBOARD,
    )


@router.message(Command("skipworkout"))
@router.message(F.text == "⏭ Пропустить тренировку")
async def skip_workout_command(message: Message, state: FSMContext) -> None:
    await start_skip_scenario(message, state)


@router.callback_query(F.data == "notify:skip")
async def notification_skip_workout_with_reason(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if callback.message:
        await start_skip_scenario(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "skip:edit")
async def edit_existing_skip_reason(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    try:
        existing = await asyncio.to_thread(read_today_status, now_local())
    except GoogleSheetsError as error:
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    if existing is None or normalize_workout_status(existing) != STATUS_SKIPPED:
        await callback.answer("Сегодняшний пропуск не найден.", show_alert=True)
        return
    program, _, _ = await asyncio.to_thread(load_today_program)
    await state.clear()
    await state.update_data(skip_program=program, skip_edit_existing=True)
    await state.set_state(SkipWorkoutState.editing_reason)
    if callback.message:
        await callback.message.answer(
            "Выберите новую причину пропуска:",
            reply_markup=SKIP_REASON_KEYBOARD,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("skip:reason:"))
async def choose_skip_reason(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    current_state = await state.get_state()
    allowed_states = {
        SkipWorkoutState.choosing_reason.state,
        SkipWorkoutState.editing_reason.state,
    }
    if current_state not in allowed_states:
        await callback.answer("Сценарий пропуска не активен.", show_alert=True)
        return
    reason_id = callback.data.rsplit(":", 1)[-1]
    if reason_id == "other":
        await state.set_state(SkipWorkoutState.entering_custom_reason)
        if callback.message:
            await callback.message.answer(
                "Кратко укажите причину пропуска.",
                reply_markup=CANCEL_KEYBOARD,
            )
        await callback.answer()
        return
    reason = SKIP_REASONS.get(reason_id)
    if reason is None:
        await callback.answer("Неизвестная причина.", show_alert=True)
        return
    await state.update_data(skip_reason=reason)
    await _show_skip_confirmation(callback, state)


@router.message(SkipWorkoutState.entering_custom_reason)
async def receive_custom_skip_reason(
    message: Message,
    state: FSMContext,
) -> None:
    reason = _message_text(message)
    if not reason:
        await message.answer("Причина не должна быть пустой.")
        return
    await state.update_data(skip_reason=reason)
    await state.set_state(SkipWorkoutState.confirming)
    data = await state.get_data()
    program = data.get("skip_program") or {}
    await message.answer(
        "Подтвердите пропуск тренировки.\n\n"
        f"Тренировка: {escape(str(program.get('Название', 'Тренировка')))}\n"
        f"Причина: {escape(reason)}",
        reply_markup=SKIP_CONFIRM_KEYBOARD,
    )


async def _show_skip_confirmation(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    await state.set_state(SkipWorkoutState.confirming)
    data = await state.get_data()
    program = data.get("skip_program") or {}
    if callback.message:
        await callback.message.answer(
            "Подтвердите пропуск тренировки.\n\n"
            f"Тренировка: {escape(str(program.get('Название', 'Тренировка')))}\n"
            f"Причина: {escape(str(data['skip_reason']))}",
            reply_markup=SKIP_CONFIRM_KEYBOARD,
        )
    await callback.answer()


@router.callback_query(
    SkipWorkoutState.confirming,
    F.data == "skip:confirm",
)
async def confirm_skip_workout(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if not is_exact_skip_confirmation(callback.data):
        await callback.answer("Требуется точное подтверждение.", show_alert=True)
        return
    data = await state.get_data()
    program = data.get("skip_program")
    reason = str(data.get("skip_reason", "")).strip()
    if not program or not reason:
        await state.clear()
        await callback.answer("Данные пропуска устарели.", show_alert=True)
        return
    try:
        if data.get("skip_edit_existing"):
            updated = await asyncio.to_thread(
                update_skip_reason_for_date,
                now_local(),
                reason,
            )
            result = "updated" if updated else "missing"
        else:
            result = await asyncio.to_thread(
                save_skip,
                now_local(),
                program,
                reason,
            )
    except GoogleSheetsError as error:
        await state.clear()
        if callback.message:
            await _sheets_error(callback.message, error)
        await callback.answer()
        return
    await state.clear()
    messages = {
        "saved": "✅ Тренировка отмечена как пропущенная.",
        "updated": "✅ Причина пропуска обновлена.",
        "skipped": "Сегодняшняя тренировка уже отмечена как пропущенная.",
        "completed": (
            "Сегодняшняя тренировка уже отмечена как выполненная. "
            "Заменить её на пропуск нельзя."
        ),
        "missing": "Сегодняшний пропуск не найден.",
    }
    if callback.message:
        await callback.message.answer(
            messages[result],
            reply_markup=MAIN_KEYBOARD,
        )
    await callback.answer()


@router.callback_query(
    SkipWorkoutState.confirming,
    F.data == "skip:change",
)
async def change_skip_reason(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    data = await state.get_data()
    next_state = (
        SkipWorkoutState.editing_reason
        if data.get("skip_edit_existing")
        else SkipWorkoutState.choosing_reason
    )
    await state.set_state(next_state)
    if callback.message:
        await callback.message.answer(
            "Выберите причину заново:",
            reply_markup=SKIP_REASON_KEYBOARD,
        )
    await callback.answer()


@router.callback_query(F.data.in_({"skip:cancel", "skip:back"}))
async def cancel_skip_callback(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    await state.clear()
    if callback.message:
        await callback.message.answer("Действие отменено.", reply_markup=MAIN_KEYBOARD)
    await callback.answer()


def _today_status_keyboard(status: str | None) -> InlineKeyboardMarkup:
    if status == STATUS_SKIPPED:
        rows = [
            [InlineKeyboardButton(text="✏️ Изменить причину", callback_data="skip:edit")]
        ]
    elif status in {STATUS_COMPLETED, STATUS_PARTIAL}:
        rows = [
            [InlineKeyboardButton(text="📊 Посмотреть прогресс", callback_data="status:progress")]
        ]
    else:
        rows = [
            [InlineKeyboardButton(text="✅ Заполнить отчёт", callback_data="notify:workout")],
            [InlineKeyboardButton(text="⏭ Пропустить тренировку", callback_data="notify:skip")],
        ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("todaysstatus"))
async def todays_status_command(message: Message) -> None:
    program, _, fallback_used = await asyncio.to_thread(load_today_program)
    if program is None:
        await message.answer("Сегодня активная программа не найдена.")
        return
    try:
        record = await asyncio.to_thread(read_today_status, now_local())
    except GoogleSheetsError as error:
        await _sheets_error(message, error)
        return
    status = normalize_workout_status(record) if record else None
    text = format_today_status(program, record)
    if fallback_used:
        text += "\n⚠️ Использован fallback-план."
    await message.answer(
        text,
        reply_markup=_today_status_keyboard(status),
        parse_mode=None,
    )


@router.callback_query(F.data == "status:progress")
async def status_open_progress(callback: CallbackQuery) -> None:
    if callback.message:
        await handle_progress(callback.message)
    await callback.answer()
