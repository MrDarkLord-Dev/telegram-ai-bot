import asyncio
import json
from pathlib import Path
from typing import Any

import aiosqlite
from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StorageKey
from aiogram.types import BotCommand, ErrorEvent

from bot.config import BOT_TOKEN
from bot.database import init_db
from bot.database.db import DB_PATH
from bot.handlers import get_main_router
from bot.services import setup_scheduler


class SQLiteFSMStorage(BaseStorage):
    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self._initialized = False

    async def _ensure_table(self) -> None:
        if self._initialized:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS fsm_storage (
                    storage_key TEXT PRIMARY KEY,
                    state TEXT,
                    data TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            await db.commit()
        self._initialized = True

    @staticmethod
    def _make_key(key: StorageKey) -> str:
        return f"{key.bot_id}:{key.chat_id}:{key.user_id}:{key.destiny}"

    async def set_state(self, key: StorageKey, state: State | str | None = None) -> None:
        await self._ensure_table()
        raw_state = state.state if isinstance(state, State) else state
        s_key = self._make_key(key)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO fsm_storage (storage_key, state, data)
                VALUES (?, ?, '{}')
                ON CONFLICT(storage_key) DO UPDATE SET state = excluded.state
                """,
                (s_key, raw_state),
            )
            await db.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        await self._ensure_table()
        s_key = self._make_key(key)
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT state FROM fsm_storage WHERE storage_key = ?",
                (s_key,),
            ) as cursor:
                row = await cursor.fetchone()
                return row[0] if row else None

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        await self._ensure_table()
        s_key = self._make_key(key)
        serialized = json.dumps(data, ensure_ascii=False)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO fsm_storage (storage_key, state, data)
                VALUES (?, NULL, ?)
                ON CONFLICT(storage_key) DO UPDATE SET data = excluded.data
                """,
                (s_key, serialized),
            )
            await db.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        await self._ensure_table()
        s_key = self._make_key(key)
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT data FROM fsm_storage WHERE storage_key = ?",
                (s_key,),
            ) as cursor:
                row = await cursor.fetchone()
                if not row or not row[0]:
                    return {}
                try:
                    return json.loads(row[0])
                except json.JSONDecodeError:
                    return {}

    async def close(self) -> None:
        pass


async def setup_bot_commands(bot: Bot) -> None:
    commands = [
        BotCommand(command="start", description="🏠 Главное меню и перезапуск"),
        BotCommand(command="tasks", description="📋 Показать список задач"),
        BotCommand(command="clear", description="🧹 Очистить историю обычного чата"),
        BotCommand(command="help", description="📖 Справка по возможностям бота"),
    ]
    await bot.set_my_commands(commands)


async def main() -> None:
    await init_db()

    session = AiohttpSession(timeout=120)
    bot = Bot(token=BOT_TOKEN, session=session)
    dp = Dispatcher(storage=SQLiteFSMStorage(DB_PATH))

    @dp.error()
    async def global_error_handler(event: ErrorEvent) -> bool:
        if isinstance(event.exception, TelegramNetworkError):
            print(f"[Telegram Network Warning] Временный сбой сети: {event.exception}")
            return True
        if isinstance(event.exception, TelegramBadRequest) and (
            "query is too old" in str(event.exception)
            or "message is not modified" in str(event.exception)
        ):
            print(f"[Telegram BadRequest Ignored] {event.exception}")
            return True
        raise event.exception

    dp.include_router(get_main_router())
    await setup_bot_commands(bot)

    scheduler = setup_scheduler(bot)
    scheduler.start()

    print("Бот и планировщик напоминаний запущены! Для остановки нажмите Ctrl+C.")
    try:
        await dp.start_polling(bot, drop_pending_updates=True)
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот остановлен.")
