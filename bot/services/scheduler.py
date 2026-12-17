from datetime import datetime

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bot.database import get_due_reminders, mark_reminder_sent


async def check_and_send_reminders(bot: Bot) -> None:
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M")
    due_tasks = await get_due_reminders(now_iso)

    for task in due_tasks:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Отметить выполненной", callback_data=f"complete_{task['id']}")]
            ]
        )
        try:
            await bot.send_message(
                chat_id=task["user_id"],
                text=f"⏰ <b>Напоминание о задаче!</b>\n\n📝 {task['text']}",
                parse_mode="HTML",
                reply_markup=kb,
            )
            await mark_reminder_sent(task["id"])
        except Exception:
            await mark_reminder_sent(task["id"])


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        check_and_send_reminders,
        trigger="interval",
        seconds=30,
        args=[bot],
    )
    return scheduler
