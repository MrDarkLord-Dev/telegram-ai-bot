from aiogram import Bot, F, Router, types
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.config import AVAILABLE_MODELS
from bot.database import (
    GENERAL_CHAT_THEME,
    add_messages,
    clear_theme_history,
    get_active_theme,
    get_messages,
    get_role,
    get_user_model,
    reset_theme_and_role,
    set_active_theme,
    set_role,
    set_user_model,
)
from bot.keyboards import (
    back_to_main,
    get_models_keyboard,
    get_talk_menu,
    get_talk_reply_inline,
    main_keyboard,
)
from bot.services import ask_gpt
from bot.states import BotStates
from bot.utils import send_long_answer

router = Router()


@router.message(F.text == "😀 Поговорить")
async def enter_talk_mode(message: Message, state: FSMContext):
    await state.set_state(BotStates.talk_mode)
    user_id = message.from_user.id
    theme = await get_active_theme(user_id)
    role = await get_role(user_id, theme) if theme else None
    model = await get_user_model(user_id)

    theme_info = f"📌 Текущая тема: {theme}" if theme else "📌 Тема пока не задана"
    role_info = f"🎭 Текущая роль: {role}" if role else "🎭 Роль пока не задана"

    await message.answer(
        "💬 Режим диалога активирован.",
        reply_markup=back_to_main,
    )

    await message.answer(
        f"{theme_info}\n"
        f"{role_info}\n"
        f"🤖 Модель: {AVAILABLE_MODELS.get(model, model)}\n\n"
        f"Используйте кнопки ниже для настройки или просто пишите сообщение:",
        reply_markup=get_talk_menu(),
    )


@router.callback_query(F.data == "back_from_talk")
async def talk_back_callback(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer(
        "Выберите действие с помощью кнопок или просто задайте вопрос:",
        reply_markup=main_keyboard,
    )
    await callback.answer()


@router.callback_query(F.data == "back_to_talk_menu")
async def back_to_talk_menu_callback(callback: types.CallbackQuery):
    await callback.message.edit_text("Настройки диалога:", reply_markup=get_talk_menu())
    await callback.answer()


@router.callback_query(F.data == "add_theme")
async def talk_add_theme_callback(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(BotStates.waiting_for_theme)
    await callback.message.answer(
        "✍️ Укажите тему разговора (история предыдущей темы будет очищена):",
        reply_markup=back_to_main,
    )
    await callback.answer()


@router.callback_query(F.data == "add_role")
async def talk_add_role_callback(callback: types.CallbackQuery, state: FSMContext):
    theme = await get_active_theme(callback.from_user.id)
    if not theme:
        await state.set_state(BotStates.waiting_for_theme)
        await callback.message.answer("Сначала задайте тему общения:", reply_markup=back_to_main)
    else:
        await state.set_state(BotStates.waiting_for_role)
        await callback.message.answer(
            f"🎭 Задайте роль ИИ-собеседнику для темы «{theme}»:",
            reply_markup=back_to_main,
        )
    await callback.answer()


@router.callback_query(F.data == "choose_model")
async def choose_model_callback(callback: types.CallbackQuery):
    current_model = await get_user_model(callback.from_user.id)
    await callback.message.edit_text(
        "⚙️ Выберите предпочитаемую нейросеть:",
        reply_markup=get_models_keyboard(current_model),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("set_model_"))
async def set_model_callback(callback: types.CallbackQuery):
    model_id = callback.data.removeprefix("set_model_")
    await set_user_model(callback.from_user.id, model_id)
    await callback.message.edit_text(
        f"✅ Выбрана модель: {AVAILABLE_MODELS.get(model_id, model_id)}",
        reply_markup=get_talk_menu(),
    )
    await callback.answer("Модель обновлена!")


@router.callback_query(F.data == "clear_history")
async def clear_history_callback(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    theme = await get_active_theme(user_id)
    if not theme:
        await callback.answer("Активная тема не задана.", show_alert=True)
        return

    await clear_theme_history(user_id, theme)
    await callback.answer(f"История по теме «{theme}» очищена!", show_alert=True)


@router.message(BotStates.waiting_for_theme)
async def process_theme(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Пожалуйста, введите тему текстом:", reply_markup=back_to_main)
        return

    theme = message.text.strip()
    if not theme or theme == GENERAL_CHAT_THEME:
        await message.answer("Некорректное название темы. Введите другое название:", reply_markup=back_to_main)
        return

    await set_active_theme(message.from_user.id, theme, clear_history=True)
    await state.set_state(BotStates.talk_mode)
    await message.reply(
        f"✅ Тема «{theme}» установлена, история диалога очищена! Можем общаться.",
        reply_markup=back_to_main,
    )


@router.message(BotStates.waiting_for_role)
async def process_role(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Пожалуйста, введите роль текстом:", reply_markup=back_to_main)
        return

    user_id = message.from_user.id
    theme = await get_active_theme(user_id)
    if not theme:
        await state.set_state(BotStates.waiting_for_theme)
        await message.answer("Сначала задайте тему общения:", reply_markup=back_to_main)
        return

    await set_role(user_id, theme, message.text.strip())
    await state.set_state(BotStates.talk_mode)
    await message.reply("✅ Роль для ИИ сохранена!", reply_markup=back_to_main)


@router.message(BotStates.talk_mode)
async def handle_talk_messages(message: Message, state: FSMContext, bot: Bot):
    if not message.text:
        await message.answer("В режиме диалога я понимаю только текстовые сообщения.", reply_markup=back_to_main)
        return

    user_id = message.from_user.id
    text_lower = message.text.lower()

    if text_lower.startswith("тема общения:"):
        theme = message.text.split(":", 1)[1].strip()
        if not theme or theme == GENERAL_CHAT_THEME:
            await message.answer("Некорректное название темы. Укажите другое название:", reply_markup=back_to_main)
            return
        await set_active_theme(user_id, theme, clear_history=True)
        await message.reply(
            f"✅ Тема «{theme}» установлена, история диалога очищена!",
            reply_markup=back_to_main,
        )
        return

    if text_lower.startswith("новая роль:"):
        theme = await get_active_theme(user_id)
        if not theme:
            await state.set_state(BotStates.waiting_for_theme)
            await message.answer("Вы не задали тему общения! Задайте её:", reply_markup=back_to_main)
            return
        role = message.text.split(":", 1)[1].strip()
        await set_role(user_id, theme, role)
        await message.reply("✅ Роль сохранена!", reply_markup=back_to_main)
        return

    theme = await get_active_theme(user_id)
    if not theme:
        await state.set_state(BotStates.waiting_for_theme)
        await message.answer("Вы не задали тему общения! Задайте её:", reply_markup=back_to_main)
        return

    role = await get_role(user_id, theme)
    history = await get_messages(user_id, theme, limit=16)
    user_model = await get_user_model(user_id)

    system_parts = [f"Тема текущего диалога: «{theme}». Придерживайся этой темы в ответах."]
    if role:
        system_parts.append(f"Твоя роль и стиль общения: {role}")

    payload = [{"role": "system", "content": "\n".join(system_parts)}]

    for msg in history:
        if msg.get("content") and msg["role"] in ("user", "assistant"):
            if payload[-1]["role"] == msg["role"]:
                payload[-1]["content"] += f"\n{msg['content']}"
            else:
                payload.append({"role": msg["role"], "content": msg["content"]})

    if payload[-1]["role"] == "user":
        payload[-1]["content"] += f"\n{message.text}"
    else:
        payload.append({"role": "user", "content": message.text})

    status_msg = await message.answer("💭 Думаю над ответом...", reply_markup=back_to_main)
    await bot.send_chat_action(message.chat.id, "typing")
    answer = await ask_gpt(payload, preferred_model=user_model)

    if not answer.startswith("⚠️"):
        await add_messages(user_id, theme, message.text, answer)

    await send_long_answer(status_msg, answer, reply_markup=get_talk_reply_inline())


@router.callback_query(F.data == "open_talk_settings")
async def open_talk_settings_callback(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    theme = await get_active_theme(user_id)
    role = await get_role(user_id, theme) if theme else None
    model = await get_user_model(user_id)

    theme_line = f"📌 Тема: {theme}" if theme else "📌 Тема: не задана"
    role_line = f"🎭 Роль: {role}" if role else "🎭 Роль: не задана"

    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.message.answer(
        f"⚙️ Настройки диалога:\n"
        f"{theme_line}\n"
        f"{role_line}\n"
        f"🤖 Модель: {AVAILABLE_MODELS.get(model, model)}",
        reply_markup=get_talk_menu(),
    )
    await callback.answer()


@router.callback_query(F.data == "reset_theme_role")
async def reset_theme_role_callback(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    await reset_theme_and_role(user_id)
    await state.set_state(BotStates.waiting_for_theme)
    await callback.message.edit_text(
        "🗑 Тема, роль и история диалога сброшены!\n\n✍️ Введите новую тему общения:"
    )
    await callback.answer("Тема и роль сброшены!")
