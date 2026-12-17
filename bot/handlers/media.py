import asyncio
import os
import tempfile

from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.database import (
    GENERAL_CHAT_THEME,
    add_general_messages,
    add_messages,
    get_active_theme,
    get_general_messages,
    get_messages,
    get_role,
    get_user_model,
)
from bot.keyboards import get_general_reply_inline, get_talk_reply_inline, main_keyboard
from bot.services import (
    analyze_image_bytes,
    ask_gpt,
    build_docx_from_text_sync,
    extract_document_text,
    process_document_section,
    split_document_by_topics,
    transcribe_voice_file,
)
from bot.states import BotStates
from bot.utils import latex_to_unicode, send_long_answer

router = Router()

MAX_DOC_SIZE_BYTES = 20 * 1024 * 1024
LARGE_RESULT_THRESHOLD_CHARS = 4500


async def _update_status_message(
    status_msg: Message,
    text: str,
    is_talk: bool,
    parse_mode: str | None = "HTML",
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    try:
        await status_msg.edit_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
        return status_msg
    except TelegramBadRequest as e:
        if "message is not modified" in str(e).lower():
            return status_msg
        try:
            await status_msg.delete()
        except Exception:
            pass
        kb = reply_markup if reply_markup is not None else (None if is_talk else main_keyboard)
        return await status_msg.answer(text, parse_mode=parse_mode, reply_markup=kb)


def _build_clean_history(raw_history: list[dict], new_user_content: str) -> list[dict]:
    clean_history = []
    for msg in raw_history:
        if clean_history and clean_history[-1]["role"] == msg["role"]:
            clean_history[-1]["content"] += f"\n\n{msg['content']}"
        else:
            clean_history.append({"role": msg["role"], "content": msg["content"]})

    if clean_history and clean_history[-1]["role"] == "user":
        clean_history[-1]["content"] += f"\n\n{new_user_content}"
    else:
        clean_history.append({"role": "user", "content": new_user_content})

    return clean_history


def _get_output_format_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📄 Скачать файлом (.docx)", callback_data="doc_out_docx"),
                InlineKeyboardButton(text="💬 Вывести в чат", callback_data="doc_out_chat"),
            ]
        ]
    )


async def _deliver_sections_to_chat(
    target_msg: Message,
    bot: Bot,
    sections: list[dict],
    answers: list[str],
    is_talk: bool,
) -> None:
    total_parts = len(sections)
    reply_kb = get_talk_reply_inline() if is_talk else get_general_reply_inline()

    if total_parts == 1:
        await send_long_answer(target_msg, answers[0], reply_markup=reply_kb)
        return

    await _update_status_message(
        target_msg,
        f"💬 Отправляю результат в чат по всем <b>{total_parts}</b> разделам...",
        is_talk=is_talk,
        parse_mode="HTML",
    )
    for idx, (sec, part_ans) in enumerate(zip(sections, answers), start=1):
        is_last = idx == total_parts
        placeholder = await target_msg.answer(f"📑 Загружаю раздел {idx}/{total_parts}...")
        await bot.send_chat_action(target_msg.chat.id, "typing")
        formatted_part = f"📑 **Раздел {idx}/{total_parts}: {sec['title']}**\n\n{part_ans}"
        await send_long_answer(placeholder, formatted_part, reply_markup=reply_kb if is_last else None)


async def _deliver_sections_as_docx(
    target_msg: Message,
    bot: Bot,
    file_name: str,
    sections: list[dict],
    answers: list[str],
    is_talk: bool,
) -> None:
    target_msg = await _update_status_message(
        target_msg,
        "📄 Формирую готовый Word-документ (.docx)...",
        is_talk=is_talk,
        parse_mode="HTML",
    )
    await bot.send_chat_action(target_msg.chat.id, "upload_document")

    base_name = os.path.splitext(file_name)[0]
    if len(sections) == 1:
        full_plain = latex_to_unicode(answers[0])
    else:
        blocks = []
        for idx, (sec, ans) in enumerate(zip(sections, answers), start=1):
            blocks.append(f"📑 Раздел {idx}/{len(sections)}: {sec['title']}\n\n{latex_to_unicode(ans)}")
        full_plain = "\n\n──────────\n\n".join(blocks)

    docx_bytes = await asyncio.to_thread(build_docx_from_text_sync, f"Результат обработки: {file_name}", full_plain)
    out_filename = f"{base_name}_результат.docx"
    doc_file = BufferedInputFile(docx_bytes, filename=out_filename)

    reply_kb = get_talk_reply_inline() if is_talk else get_general_reply_inline()
    try:
        await target_msg.delete()
    except Exception:
        pass
    await target_msg.answer_document(
        document=doc_file,
        caption=f"✅ Готово! Результат по файлу <b>{file_name}</b> сохранён в документ <b>{out_filename}</b>.",
        parse_mode="HTML",
        reply_markup=reply_kb,
    )


@router.callback_query(F.data.in_({"doc_out_docx", "doc_out_chat"}))
async def handle_doc_output_choice(callback: types.CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    pending = data.get("pending_doc_result")
    if not pending:
        await callback.answer("Данные документа устарели. Отправьте файл заново.", show_alert=True)
        return

    choice = callback.data
    await state.update_data(pending_doc_result=None)
    await callback.answer()

    sections = pending["sections"]
    answers = pending["answers"]
    file_name = pending["file_name"]
    is_talk = pending["is_talk"]

    if choice == "doc_out_docx":
        await _deliver_sections_as_docx(callback.message, bot, file_name, sections, answers, is_talk)
    else:
        await _deliver_sections_to_chat(callback.message, bot, sections, answers, is_talk)


@router.message(F.photo)
async def handle_photo_message(message: Message, state: FSMContext, bot: Bot):
    current_state = await state.get_state()
    if current_state == BotStates.img_mode.state:
        await message.answer(
            "🖼 Вы сейчас в режиме генерации картинок. Отправьте текстовое описание, "
            "чтобы я нарисовал изображение, или нажмите «🔙 Вернуться в главное меню»."
        )
        return

    is_talk = current_state == BotStates.talk_mode.state
    status_msg = await message.answer(
        "👀 Рассматриваю изображение...",
        reply_markup=None if is_talk else main_keyboard,
    )
    await bot.send_chat_action(message.chat.id, "typing")

    largest_photo = message.photo[-1]
    file_info = await bot.get_file(largest_photo.file_id)
    downloaded_io = await bot.download_file(file_info.file_path)
    image_bytes = downloaded_io.read()

    short_answer, detailed_desc = await analyze_image_bytes(image_bytes, caption=message.caption)

    user_id = message.from_user.id
    user_note = f"[Пользователь отправил фото{': ' + message.caption if message.caption else ''}]"
    if detailed_desc:
        user_note += f"\n[Подробное содержимое фото (для памяти диалога): {detailed_desc}]"

    if is_talk:
        theme = (await get_active_theme(user_id)) or GENERAL_CHAT_THEME
        if not short_answer.startswith("⚠️"):
            await add_messages(
                user_id=user_id,
                prompt=user_note,
                answer_ai=short_answer,
                theme=theme,
            )
        await send_long_answer(status_msg, short_answer, reply_markup=get_talk_reply_inline())
    else:
        if not short_answer.startswith("⚠️"):
            await add_general_messages(
                user_id=user_id,
                prompt=user_note,
                answer_ai=short_answer,
            )
        await send_long_answer(status_msg, short_answer, reply_markup=get_general_reply_inline())


@router.message(F.document)
async def handle_document_message(message: Message, state: FSMContext, bot: Bot):
    current_state = await state.get_state()
    if current_state == BotStates.img_mode.state:
        await message.answer(
            "🖼 Вы сейчас в режиме генерации картинок. Опишите изображение текстом "
            "или нажмите «🔙 Вернуться в главное меню», чтобы работать с документами."
        )
        return

    is_talk = current_state == BotStates.talk_mode.state
    doc = message.document
    file_name = doc.file_name or "document.txt"

    if doc.file_size and doc.file_size > MAX_DOC_SIZE_BYTES:
        await message.answer(
            "⚠️ Файл слишком большой (максимум 20 МБ). Попробуйте отправить файл поменьше.",
            reply_markup=None if is_talk else main_keyboard,
        )
        return

    status_msg = await message.answer(
        f"📄 Читаю документ <b>{file_name}</b>...",
        parse_mode="HTML",
        reply_markup=None if is_talk else main_keyboard,
    )
    await bot.send_chat_action(message.chat.id, "typing")

    file_info = await bot.get_file(doc.file_id)
    downloaded_io = await bot.download_file(file_info.file_path)
    file_bytes = downloaded_io.read()

    async def update_ocr_status(text_html: str):
        nonlocal status_msg
        await bot.send_chat_action(message.chat.id, "typing")
        status_msg = await _update_status_message(status_msg, text_html, is_talk=is_talk, parse_mode="HTML")

    doc_text, err_msg = await extract_document_text(file_bytes, file_name, on_ocr_progress=update_ocr_status)
    if err_msg or not doc_text:
        await _update_status_message(
            status_msg,
            err_msg or "⚠️ Не удалось извлечь текст из документа.",
            is_talk=is_talk,
            parse_mode="HTML",
        )
        return

    sections, is_too_large, total_chars = split_document_by_topics(doc_text, file_name=file_name)

    if is_too_large:
        await _update_status_message(
            status_msg,
            f"⚠️ Документ <b>{file_name}</b> слишком объёмный ({total_chars:,} симв., более {len(sections)} разделов).\n\n"
            f"📌 <b>Пожалуйста, разделите файл на несколько частей поменьше</b> и отправьте их по очереди — "
            f"так я смогу обработать каждый раздел максимально точно.",
            is_talk=is_talk,
            parse_mode="HTML",
        )
        return

    caption = (message.caption or "").strip()
    user_task = (
        caption
        if caption
        else "Изучи содержание документа, выдели ключевые темы, определения, аргументы и основные выводы."
    )

    user_id = message.from_user.id
    theme = ((await get_active_theme(user_id)) or GENERAL_CHAT_THEME) if is_talk else None
    role_prompt = (await get_role(user_id, theme=theme)) if (is_talk and theme != GENERAL_CHAT_THEME) else None
    preferred_model = await get_user_model(user_id)

    total_parts = len(sections)
    answers: list[str] = []

    if total_parts == 1:
        status_msg = await _update_status_message(
            status_msg,
            f"🤔 Обрабатываю содержимое файла <b>{file_name}</b>...",
            is_talk=is_talk,
            parse_mode="HTML",
        )
        await bot.send_chat_action(message.chat.id, "typing")

        sec = sections[0]
        ans = await process_document_section(
            section_text=sec["text"],
            section_title=sec["title"],
            part_num=1,
            total_parts=1,
            file_name=file_name,
            user_task=user_task,
            preferred_model=preferred_model,
            system_prompt=role_prompt,
        )
        answers.append(ans)
    else:
        for idx, sec in enumerate(sections, start=1):
            await bot.send_chat_action(message.chat.id, "typing")
            status_msg = await _update_status_message(
                status_msg,
                f"📚 Документ <b>{file_name}</b> разделён на <b>{total_parts}</b> логических разделов.\n"
                f"⏳ Обрабатываю раздел <b>{idx} из {total_parts}</b>: «{sec['title']}»...",
                is_talk=is_talk,
                parse_mode="HTML",
            )

            part_ans = await process_document_section(
                section_text=sec["text"],
                section_title=sec["title"],
                part_num=idx,
                total_parts=total_parts,
                file_name=file_name,
                user_task=user_task,
                preferred_model=preferred_model,
                system_prompt=role_prompt,
            )
            answers.append(part_ans)

    memory_preview = "\n".join(
        f"• {sec['title']}: {ans[:450]}" for sec, ans in zip(sections, answers)
    )[:3500]
    history_entry = (
        f"[Пользователь отправил файл «{file_name}» ({total_parts} разд.)]\n"
        f"[Сводка обработанного материала:\n{memory_preview}\n]\n"
        f"Запрос пользователя: {user_task}"
    )

    if is_talk and theme:
        await add_messages(user_id=user_id, prompt=history_entry, answer_ai="Документ успешно обработан.", theme=theme)
    else:
        await add_general_messages(user_id=user_id, prompt=history_entry, answer_ai="Документ успешно обработан.")

    total_output_chars = sum(len(a) for a in answers)

    if total_output_chars > LARGE_RESULT_THRESHOLD_CHARS or total_parts > 1:
        await state.update_data(
            pending_doc_result={
                "file_name": file_name,
                "sections": sections,
                "answers": answers,
                "is_talk": is_talk,
            }
        )
        await _update_status_message(
            status_msg,
            f"✅ Обработка документа <b>{file_name}</b> завершена!\n"
            f"📊 Итоговый объём: <b>{total_parts}</b> разд. (~{total_output_chars:,} симв.).\n\n"
            f"Как вам удобнее получить результат?",
            is_talk=is_talk,
            parse_mode="HTML",
            reply_markup=_get_output_format_keyboard(),
        )
        return

    await _deliver_sections_to_chat(status_msg, bot, sections, answers, is_talk)


@router.message(F.voice)
async def handle_voice_message(message: Message, state: FSMContext, bot: Bot):
    current_state = await state.get_state()
    if current_state == BotStates.img_mode.state:
        await message.answer("🖼 В режиме генерации изображений опишите картинку текстом.")
        return

    is_talk = current_state == BotStates.talk_mode.state
    status_msg = await message.answer(
        "🎙 Распознаю голосовое сообщение...",
        reply_markup=None if is_talk else main_keyboard,
    )
    await bot.send_chat_action(message.chat.id, "typing")

    file_info = await bot.get_file(message.voice.file_id)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as tmp_file:
        tmp_path = tmp_file.name

    try:
        await bot.download_file(file_info.file_path, destination=tmp_path)
        recognized_text = await transcribe_voice_file(tmp_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    if not recognized_text:
        await _update_status_message(
            status_msg,
            "⚠️ Не удалось разобрать речь в голосовом сообщении. Попробуйте сказать чётче.",
            is_talk=is_talk,
            parse_mode=None,
        )
        return

    status_msg = await _update_status_message(
        status_msg,
        f"🗣 Вы сказали: «{recognized_text}»\n\n🤔 Думаю над ответом...",
        is_talk=is_talk,
        parse_mode=None,
    )

    user_id = message.from_user.id
    user_model = await get_user_model(user_id)

    if is_talk:
        theme = (await get_active_theme(user_id)) or GENERAL_CHAT_THEME
        role_prompt = (await get_role(user_id, theme=theme)) if theme != GENERAL_CHAT_THEME else None

        messages: list[dict] = []
        if role_prompt:
            messages.append({"role": "system", "content": role_prompt})

        history = await get_messages(user_id, theme=theme, limit=15)
        messages.extend(_build_clean_history(history, recognized_text))

        answer = await ask_gpt(messages, preferred_model=user_model)
        if not answer.startswith("⚠️"):
            await add_messages(
                user_id=user_id,
                prompt=recognized_text,
                answer_ai=answer,
                theme=theme,
            )
        final_text = f"🗣 Вы сказали: «{recognized_text}»\n\n{answer}"
        await send_long_answer(status_msg, final_text, reply_markup=get_talk_reply_inline())
    else:
        history = await get_general_messages(user_id, limit=15)
        messages = _build_clean_history(history, recognized_text)

        answer = await ask_gpt(messages, preferred_model=user_model)
        if not answer.startswith("⚠️"):
            await add_general_messages(
                user_id=user_id,
                prompt=recognized_text,
                answer_ai=answer,
            )
        final_text = f"🗣 Вы сказали: «{recognized_text}»\n\n{answer}"
        await send_long_answer(status_msg, final_text, reply_markup=get_general_reply_inline())
