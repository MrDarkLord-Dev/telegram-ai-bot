from aiogram import Bot, F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.database import (
    add_general_messages,
    clear_general_history,
    get_general_messages,
    get_user_model,
)
from bot.keyboards import get_general_reply_inline, main_keyboard
from bot.services import ask_gpt
from bot.utils import send_long_answer

router = Router()
general_router = Router()


@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Привет! Я многофункциональный ИИ-ассистент в Telegram 🤖\n\n"
        "Вот всё, что я умею:\n"
        "💬 <b>Умный чат с памятью контекста</b> — отвечаю на любые вопросы и помню историю диалога.\n"
        "🎭 <b>Тематические диалоги с ролями</b> — можно задать тему, роль собеседника и выбрать нейросеть.\n"
        "🖼 <b>Генерация изображений</b> — рисую картинки по описанию в форматах 1:1, 16:9 и 9:16 с возможностью скачать оригинал без сжатия.\n"
        "👀 <b>Распознавание изображений</b> — анализирую фотографии и отвечаю на вопросы по ним.\n"
        "📄 <b>Работа с документами и кодом</b> — читаю PDF (включая сканы), DOCX, TXT, MD, CSV, JSON и исходный код, разбиваю на разделы и отдаю результат в чат или файлом .docx.\n"
        "🎙 <b>Понимание голосовых сообщений</b> — расшифровываю аудио и сразу отвечаю на ваш запрос.\n"
        "📔 <b>Планировщик задач с напоминаниями</b> — веду список дел и присылаю уведомления в нужное время.\n\n"
        "Выберите нужный раздел в меню ниже или просто отправьте текст, фото, документ или голосовое сообщение!",
        parse_mode="HTML",
        reply_markup=main_keyboard,
    )


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📖 Доступные команды:\n"
        "/start — начать работу и посмотреть возможности\n"
        "/help — показать справку\n"
        "/tasks — показать список задач\n"
        "/clear — очистить историю обычного чата",
        reply_markup=main_keyboard,
    )


@router.message(Command("clear"))
async def cmd_clear_general(message: Message, state: FSMContext):
    await state.clear()
    await clear_general_history(message.from_user.id)
    await message.answer(
        "🧹 История обычного чата очищена! Можем начать новый разговор.",
        reply_markup=main_keyboard,
    )


@router.callback_query(F.data == "clear_general_history")
async def clear_general_history_callback(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await clear_general_history(callback.from_user.id)
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.message.answer(
        "🧹 История обычного чата очищена! Контекст сброшен.",
        reply_markup=main_keyboard,
    )
    await callback.answer("Контекст очищен!")


@router.message(F.text.in_({"🔙 Вернуться в главное меню", "🔙 Вернуться в меню"}))
async def back_to_main_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Возвращаю в главное меню...", reply_markup=main_keyboard)


@general_router.message()
async def handle_general_question(message: Message, bot: Bot):
    if not message.text:
        await message.answer(
            "Отправьте текстовый вопрос или выберите раздел в меню.",
            reply_markup=main_keyboard,
        )
        return

    user_id = message.from_user.id
    status_msg = await message.answer(
        "⏳ Нейросеть генерирует ответ...",
        reply_markup=main_keyboard,
    )
    await bot.send_chat_action(message.chat.id, "typing")

    user_model = await get_user_model(user_id)
    history = await get_general_messages(user_id, limit=15)

    payload = []
    for msg in history:
        if msg.get("content") and msg["role"] in ("user", "assistant"):
            if payload and payload[-1]["role"] == msg["role"]:
                payload[-1]["content"] += f"\n{msg['content']}"
            else:
                payload.append({"role": msg["role"], "content": msg["content"]})

    if payload and payload[-1]["role"] == "user":
        payload[-1]["content"] += f"\n{message.text}"
    else:
        payload.append({"role": "user", "content": message.text})

    response_text = await ask_gpt(payload, preferred_model=user_model)

    if not response_text.startswith("⚠️"):
        await add_general_messages(user_id, message.text, response_text)

    await send_long_answer(status_msg, response_text, reply_markup=get_general_reply_inline())
