from aiogram.fsm.state import State, StatesGroup


class WeightState(StatesGroup):
    waiting_for_weight = State()


class WorkoutState(StatesGroup):
    waiting_for_status = State()
    waiting_for_wellbeing = State()
    waiting_for_comment = State()
    waiting_for_strength_result = State()


class RunState(StatesGroup):
    waiting_for_type = State()
    waiting_for_distance = State()
    waiting_for_time = State()
    waiting_for_heart_rate = State()
    waiting_for_wellbeing = State()
    waiting_for_comment = State()


class AddExerciseState(StatesGroup):
    waiting_for_name = State()
    waiting_for_sets = State()
    waiting_for_repetitions = State()
    waiting_for_rest = State()
    waiting_for_description = State()
    waiting_for_confirmation = State()


class EditExerciseState(StatesGroup):
    waiting_for_value = State()


class EditProgramState(StatesGroup):
    waiting_for_value = State()


class SettingsState(StatesGroup):
    waiting_for_value = State()


class SkipWorkoutState(StatesGroup):
    choosing_reason = State()
    entering_custom_reason = State()
    confirming = State()
    editing_reason = State()
