from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup


def get_todo_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📝 Добавить задачу"), KeyboardButton(text="📋 Список задач")],
            [KeyboardButton(text="✅ Завершить задачу"), KeyboardButton(text="❌ Удалить задачу")],
            [KeyboardButton(text="🔄 Сбросить все задачи"), KeyboardButton(text="🔙 Вернуться в главное меню")],
        ],
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=False,
    )


def get_reminder_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚫 Без напоминания", callback_data="rem_none")],
            [
                InlineKeyboardButton(text="⏳ Через 15 мин", callback_data="rem_15m"),
                InlineKeyboardButton(text="🕐 Через 1 час", callback_data="rem_1h"),
            ],
            [
                InlineKeyboardButton(text="🌅 Завтра в 09:00", callback_data="rem_tomorrow"),
                InlineKeyboardButton(text="✍️ Ввести вручную", callback_data="rem_custom"),
            ],
        ]
    )


def get_tasks_keyboard(tasks: list[dict], action: str = "complete") -> InlineKeyboardMarkup:
    inline_kb = []
    for task in tasks:
        raw_text = task["text"]
        short_text = raw_text if len(raw_text) <= 35 else f"{raw_text[:35].rstrip()}…"

        if action == "complete":
            callback_data = f"complete_{task['id']}"
            button_text = f"⏳ {task['display_id']}. {short_text}"
        else:
            callback_data = f"delete_{task['id']}"
            button_text = f"🗑 {task['display_id']}. {short_text}"

        inline_kb.append([InlineKeyboardButton(text=button_text, callback_data=callback_data)])

    return InlineKeyboardMarkup(inline_keyboard=inline_kb)


def get_clear_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Да, удалить все", callback_data="confirm_clear")],
            [InlineKeyboardButton(text="❌ Нет, отменить", callback_data="cancel_clear")],
        ]
    )
