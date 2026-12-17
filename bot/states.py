from aiogram.fsm.state import State, StatesGroup


class BotStates(StatesGroup):
    todo_menu = State()
    waiting_for_task = State()
    waiting_for_reminder_choice = State()
    waiting_for_custom_reminder = State()

    talk_mode = State()
    waiting_for_theme = State()
    waiting_for_role = State()

    img_mode = State()
