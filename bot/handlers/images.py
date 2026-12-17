from collections import OrderedDict

from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.keyboards import IMAGE_RATIOS, back_to_main, get_image_ratio_keyboard
from bot.services import generate_image_bytes, translate_prompt_to_en
from bot.states import BotStates

router = Router()

ORIGINAL_IMAGES_CACHE: OrderedDict[str, bytes] = OrderedDict()
MAX_CACHED_IMAGES = 50


def _cache_original_image(file_unique_id: str, img_bytes: bytes) -> None:
    ORIGINAL_IMAGES_CACHE[file_unique_id] = img_bytes
    ORIGINAL_IMAGES_CACHE.move_to_end(file_unique_id)
    while len(ORIGINAL_IMAGES_CACHE) > MAX_CACHED_IMAGES:
        ORIGINAL_IMAGES_CACHE.popitem(last=False)


def _get_uncompressed_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📎 Прислать без сжатия (файлом)", callback_data="send_img_uncompressed")]
        ]
    )


async def _replace_status_message(status_msg: Message, text: str, parse_mode: str | None = None) -> Message:
    try:
        await status_msg.edit_text(text, parse_mode=parse_mode)
        return status_msg
    except TelegramBadRequest as e:
        if "message is not modified" in str(e).lower():
            return status_msg
        try:
            await status_msg.delete()
        except Exception:
            pass
        return await status_msg.answer(text, parse_mode=parse_mode, reply_markup=back_to_main)


@router.message(F.text == "🖼 Генерировать изображения")
async def enter_img_mode(message: Message, state: FSMContext):
    data = await state.get_data()
    current_ratio = data.get("img_ratio", "1:1")
    await state.set_state(BotStates.img_mode)
    await state.update_data(img_ratio=current_ratio)

    await message.answer(
        "🎨 <b>Режим генерации изображений включён!</b>\n"
        "Выберите желаемый формат картинки ниже и напишите описание (промпт).\n"
        "Чтобы выйти, нажмите «🔙 Вернуться в главное меню».",
        parse_mode="HTML",
        reply_markup=back_to_main,
    )
    prompt_msg = await message.answer(
        f"📐 Текущий формат: <b>{IMAGE_RATIOS[current_ratio][0]}</b>",
        parse_mode="HTML",
        reply_markup=get_image_ratio_keyboard(current_ratio),
    )
    await state.update_data(last_img_prompt_msg_id=prompt_msg.message_id)


@router.callback_query(F.data.startswith("img_ratio_"))
async def select_img_ratio_callback(callback: types.CallbackQuery, state: FSMContext):
    ratio_key = callback.data.removeprefix("img_ratio_")
    if ratio_key not in IMAGE_RATIOS:
        await callback.answer("Неизвестный формат", show_alert=True)
        return

    await state.update_data(img_ratio=ratio_key)
    label, width, height = IMAGE_RATIOS[ratio_key]
    new_text = f"📐 Текущий формат: <b>{label}</b> ({width}×{height})"

    try:
        if callback.message.text:
            await callback.message.edit_text(
                new_text,
                parse_mode="HTML",
                reply_markup=get_image_ratio_keyboard(ratio_key),
            )
        else:
            await callback.message.edit_caption(
                caption=new_text,
                parse_mode="HTML",
                reply_markup=get_image_ratio_keyboard(ratio_key),
            )
    except Exception:
        pass

    await callback.answer(f"Выбран формат {ratio_key}")


@router.callback_query(F.data == "send_img_uncompressed")
async def send_uncompressed_image_callback(callback: types.CallbackQuery, state: FSMContext, bot: Bot):
    if not callback.message or not callback.message.photo:
        await callback.answer("Изображение не найдено.", show_alert=True)
        return

    await callback.answer("Отправляю оригинал файлом...")
    await bot.send_chat_action(callback.message.chat.id, "upload_document")

    largest_photo = callback.message.photo[-1]
    cached_bytes = ORIGINAL_IMAGES_CACHE.get(largest_photo.file_unique_id)

    if cached_bytes:
        raw_bytes = cached_bytes
    else:
        file_info = await bot.get_file(largest_photo.file_id)
        downloaded_io = await bot.download_file(file_info.file_path)
        raw_bytes = downloaded_io.read()

    doc_file = BufferedInputFile(raw_bytes, filename="generated_image.png")
    await callback.message.answer_document(
        document=doc_file,
        caption="📎 Оригинал без сжатия",
    )

    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass

    data = await state.get_data()
    old_prompt_msg_id = data.get("last_img_prompt_msg_id")
    if old_prompt_msg_id:
        try:
            await bot.delete_message(chat_id=callback.message.chat.id, message_id=old_prompt_msg_id)
        except Exception:
            pass

    ratio_key = data.get("img_ratio", "1:1")
    label = IMAGE_RATIOS.get(ratio_key, IMAGE_RATIOS["1:1"])[0]
    new_prompt_msg = await callback.message.answer(
        f"✨ <b>Готово! Что ещё сгенерировать?</b>\n"
        f"📐 Текущий формат: <b>{label}</b>",
        parse_mode="HTML",
        reply_markup=get_image_ratio_keyboard(ratio_key),
    )
    await state.update_data(last_img_prompt_msg_id=new_prompt_msg.message_id)


@router.message(BotStates.img_mode)
async def handle_img_generation(message: Message, state: FSMContext, bot: Bot):
    if not message.text:
        await message.answer("Пожалуйста, опишите картинку текстом.", reply_markup=back_to_main)
        return

    data = await state.get_data()
    ratio_key = data.get("img_ratio", "1:1")
    label, width, height = IMAGE_RATIOS.get(ratio_key, IMAGE_RATIOS["1:1"])

    status_msg = await message.answer("⏳ Перевожу промпт и готовлю запрос...", reply_markup=back_to_main)
    await bot.send_chat_action(message.chat.id, "upload_photo")

    en_prompt = await translate_prompt_to_en(message.text)
    status_msg = await _replace_status_message(
        status_msg,
        f"🎨 Рисую картинку ({label}), это займёт пару секунд...",
    )

    img_bytes, error_msg = await generate_image_bytes(en_prompt, width=width, height=height)

    if img_bytes:
        try:
            await status_msg.delete()
        except Exception:
            pass
        photo_file = BufferedInputFile(img_bytes, filename="generated.png")
        sent_photo = await message.answer_photo(
            photo_file,
            caption=f"📐 Формат: {label}",
            reply_markup=_get_uncompressed_inline(),
        )
        if sent_photo.photo:
            _cache_original_image(sent_photo.photo[-1].file_unique_id, img_bytes)

        prompt_msg = await message.answer(
            f"✨ <b>Готово! Что ещё сгенерировать?</b>\n"
            f"📐 Текущий формат: <b>{label}</b> ({width}×{height})",
            parse_mode="HTML",
            reply_markup=get_image_ratio_keyboard(ratio_key),
        )
        await state.update_data(last_img_prompt_msg_id=prompt_msg.message_id)
    else:
        await _replace_status_message(
            status_msg,
            error_msg or "⚠️ Не удалось сгенерировать изображение.",
        )
