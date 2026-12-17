from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.config import AVAILABLE_MODELS


def get_talk_menu() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="💬 Задать / сменить тему", callback_data="add_theme")],
        [InlineKeyboardButton(text="🎭 Задать роль ИИ", callback_data="add_role")],
        [InlineKeyboardButton(text="⚙️ Выбрать модель ИИ", callback_data="choose_model")],
        [InlineKeyboardButton(text="🧹 Очистить историю темы", callback_data="clear_history")],
        [InlineKeyboardButton(text="🗑 Сбросить тему и роль", callback_data="reset_theme_role")],
        [InlineKeyboardButton(text="🔙 В главное меню", callback_data="back_from_talk")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_models_keyboard(current_model: str) -> InlineKeyboardMarkup:
    buttons = []
    for model_id, label in AVAILABLE_MODELS.items():
        prefix = "✅ " if model_id == current_model else ""
        buttons.append(
            [InlineKeyboardButton(text=f"{prefix}{label}", callback_data=f"set_model_{model_id}")]
        )
    buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_talk_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_talk_reply_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⚙️ Настройки диалога", callback_data="open_talk_settings"),
                InlineKeyboardButton(text="🔙 В меню", callback_data="back_from_talk"),
            ]
        ]
    )
