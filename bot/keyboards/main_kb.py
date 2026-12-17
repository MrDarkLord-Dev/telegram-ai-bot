from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

IMAGE_RATIOS = {
    "1:1": ("1:1 Квадрат", 1024, 1024),
    "16:9": ("16:9 Горизонтальный", 1280, 720),
    "9:16": ("9:16 Вертикальный", 720, 1280),
}

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📔 Список дел")],
        [KeyboardButton(text="😀 Поговорить")],
        [KeyboardButton(text="🖼 Генерировать изображения")],
    ],
    resize_keyboard=True,
    is_persistent=True,
    one_time_keyboard=False,
)

back_to_main = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="🔙 Вернуться в главное меню")]],
    resize_keyboard=True,
    is_persistent=True,
    one_time_keyboard=False,
)


def get_general_reply_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🧹 Очистить контекст", callback_data="clear_general_history")]
        ]
    )


def get_image_ratio_keyboard(selected_ratio: str = "1:1") -> InlineKeyboardMarkup:
    buttons = []
    for ratio_key, (label, _, _) in IMAGE_RATIOS.items():
        prefix = "✅ " if ratio_key == selected_ratio else ""
        buttons.append(
            InlineKeyboardButton(
                text=f"{prefix}{label}",
                callback_data=f"img_ratio_{ratio_key}",
            )
        )
    return InlineKeyboardMarkup(inline_keyboard=[buttons])
