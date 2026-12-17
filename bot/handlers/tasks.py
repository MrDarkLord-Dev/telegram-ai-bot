from datetime import datetime, timedelta

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.database import (
    add_user_task,
    clear_user_tasks,
    complete_user_task,
    delete_user_task,
    get_user_tasks,
)
from bot.keyboards import (
    get_clear_confirm_keyboard,
    get_reminder_keyboard,
    get_tasks_keyboard,
    get_todo_keyboard,
)
from bot.states import BotStates
from bot.utils import format_tasks_list

router = Router()


def _parse_custom_time(raw_text: str) -> datetime | None:
    raw_text = raw_text.strip()
    now = datetime.now()

    try:
        parsed_time = datetime.strptime(raw_text, "%H:%M").time()
        candidate = datetime.combine(now.date(), parsed_time)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate
    except ValueError:
        pass

    try:
        return datetime.strptime(raw_text, "%d.%m.%Y %H:%M")
    except ValueError:
        return None


@router.message(Command("tasks"))
async def cmd_tasks(message: Message):
    tasks = await get_user_tasks(message.from_user.id)
    await message.answer(format_tasks_list(tasks))


@router.message(F.text == "📔 Список дел")
async def enter_todo_mode(message: Message, state: FSMContext):
    await state.set_state(BotStates.todo_menu)
    await message.answer(
        "👋 Добро пожаловать в ваш список дел!\n\nВыберите действие на клавиатуре ниже:",
        reply_markup=get_todo_keyboard(),
    )


@router.message(F.text == "📝 Добавить задачу")
async def add_task_handler(message: Message, state: FSMContext):
    await state.set_state(BotStates.waiting_for_task)
    await message.answer("✍️ Введите текст новой задачи:")


@router.message(BotStates.waiting_for_task)
async def process_new_task(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("❌ Пожалуйста, отправьте текстовое сообщение:")
        return

    task_text = message.text.strip()
    if not task_text:
        await message.answer("❌ Текст задачи не может быть пустым. Попробуйте снова:")
        return

    if len(task_text) > 200:
        await message.answer("❌ Текст задачи слишком длинный (максимум 200 символов). Попробуйте снова:")
        return

    await state.update_data(pending_task_text=task_text)
    await state.set_state(BotStates.waiting_for_reminder_choice)
    await message.answer(
        f"📝 Задача: «{task_text}»\n\n⏰ Когда напомнить об этой задаче?",
        reply_markup=get_reminder_keyboard(),
    )


@router.callback_query(BotStates.waiting_for_reminder_choice, F.data.startswith("rem_"))
async def process_reminder_choice(callback: types.CallbackQuery, state: FSMContext):
    choice = callback.data.removeprefix("rem_")
    data = await state.get_data()
    task_text = data.get("pending_task_text")

    if not task_text:
        await state.set_state(BotStates.todo_menu)
        await callback.message.edit_text("⚠️ Сессия создания задачи устарела. Попробуйте снова.")
        await callback.answer()
        return

    if choice == "custom":
        await state.set_state(BotStates.waiting_for_custom_reminder)
        await callback.message.edit_text(
            "✍️ Введите время напоминания в одном из форматов:\n"
            "• <code>18:30</code> (сегодня или завтра, если время прошло)\n"
            "• <code>25.12.2026 14:00</code> (точная дата и время)",
            parse_mode="HTML",
        )
        await callback.answer()
        return

    now = datetime.now()
    remind_dt = None

    if choice == "15m":
        remind_dt = now + timedelta(minutes=15)
    elif choice == "1h":
        remind_dt = now + timedelta(hours=1)
    elif choice == "tomorrow":
        remind_dt = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)

    remind_iso = remind_dt.strftime("%Y-%m-%d %H:%M") if remind_dt else None
    new_task = await add_user_task(callback.from_user.id, task_text, remind_at=remind_iso)

    await state.set_state(BotStates.todo_menu)
    await callback.message.delete()

    rem_info = f"\n⏰ Напоминание: {remind_dt.strftime('%d.%m.%Y %H:%M')}" if remind_dt else ""
    await callback.message.answer(
        f"✅ Задача добавлена!\n"
        f"📝 {new_task['text']}\n"
        f"🔢 Номер в списке: {new_task['display_id']}{rem_info}",
        reply_markup=get_todo_keyboard(),
    )
    await callback.answer()


@router.message(BotStates.waiting_for_custom_reminder)
async def process_custom_reminder(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("❌ Отправьте время текстом, например: 18:30 или 25.12.2026 14:00")
        return

    remind_dt = _parse_custom_time(message.text)
    if not remind_dt:
        await message.answer(
            "❌ Неверный формат времени.\n"
            "Используйте <code>ЧЧ:ММ</code> (например, <code>19:45</code>) или <code>ДД.ММ.ГГГГ ЧЧ:ММ</code>:",
            parse_mode="HTML",
        )
        return

    if remind_dt <= datetime.now():
        await message.answer("❌ Указанное время уже прошло. Введите время в будущем:")
        return

    data = await state.get_data()
    task_text = data.get("pending_task_text")
    if not task_text:
        await state.set_state(BotStates.todo_menu)
        await message.answer(
            "⚠️ Сессия создания задачи устарела. Попробуйте снова.",
            reply_markup=get_todo_keyboard(),
        )
        return

    remind_iso = remind_dt.strftime("%Y-%m-%d %H:%M")

    new_task = await add_user_task(message.from_user.id, task_text, remind_at=remind_iso)
    await state.set_state(BotStates.todo_menu)

    await message.answer(
        f"✅ Задача добавлена!\n"
        f"📝 {new_task['text']}\n"
        f"🔢 Номер в списке: {new_task['display_id']}\n"
        f"⏰ Напоминание: {remind_dt.strftime('%d.%m.%Y %H:%M')}",
        reply_markup=get_todo_keyboard(),
    )


@router.message(F.text == "📋 Список задач")
async def show_tasks_handler(message: Message):
    tasks = await get_user_tasks(message.from_user.id)
    if not tasks:
        await message.answer("📭 У вас пока нет задач. Добавьте первую задачу!")
        return
    await message.answer(format_tasks_list(tasks))


@router.message(F.text == "✅ Завершить задачу")
async def complete_task_handler(message: Message):
    tasks = await get_user_tasks(message.from_user.id)
    if not tasks:
        await message.answer("📭 Нет задач для завершения.")
        return

    incomplete_tasks = [task for task in tasks if not task["completed"]]
    if not incomplete_tasks:
        await message.answer("🎉 Все задачи уже выполнены!")
        return

    await message.answer(
        "Выберите задачу для отметки как выполненная:",
        reply_markup=get_tasks_keyboard(incomplete_tasks, "complete"),
    )


@router.message(F.text == "❌ Удалить задачу")
async def delete_task_handler(message: Message):
    tasks = await get_user_tasks(message.from_user.id)
    if not tasks:
        await message.answer("📭 Нет задач для удаления.")
        return

    await message.answer(
        "Выберите задачу для удаления:",
        reply_markup=get_tasks_keyboard(tasks, "delete"),
    )


@router.message(F.text == "🔄 Сбросить все задачи")
async def clear_tasks_handler(message: Message):
    tasks = await get_user_tasks(message.from_user.id)
    if not tasks:
        await message.answer("📭 Список задач уже пуст.")
        return

    await message.answer(
        "⚠️ Вы уверены, что хотите удалить ВСЕ задачи? Это действие нельзя отменить!",
        reply_markup=get_clear_confirm_keyboard(),
    )


@router.callback_query(F.data.startswith("complete_"))
async def complete_task_callback(callback: types.CallbackQuery):
    task_id = int(callback.data.split("_")[1])
    if await complete_user_task(callback.from_user.id, task_id):
        await callback.message.edit_text("✅ Задача отмечена как выполненная!")
        await callback.answer("Задача завершена!")
    else:
        await callback.answer("Ошибка: задача не найдена", show_alert=True)


@router.callback_query(F.data.startswith("delete_"))
async def delete_task_callback(callback: types.CallbackQuery):
    task_id = int(callback.data.split("_")[1])
    if await delete_user_task(callback.from_user.id, task_id):
        await callback.message.edit_text("🗑 Задача удалена!")
        await callback.answer("Задача удалена!")
    else:
        await callback.answer("Ошибка: задача не найдена", show_alert=True)


@router.callback_query(F.data == "confirm_clear")
async def confirm_clear_callback(callback: types.CallbackQuery):
    await clear_user_tasks(callback.from_user.id)
    await callback.message.edit_text("🔄 Все задачи удалены!")
    await callback.answer("Список очищен!")


@router.callback_query(F.data == "cancel_clear")
async def cancel_clear_callback(callback: types.CallbackQuery):
    await callback.message.edit_text("❌ Удаление отменено.")
    await callback.answer("Действие отменено")
