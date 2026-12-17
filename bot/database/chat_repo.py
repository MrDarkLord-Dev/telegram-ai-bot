from datetime import datetime

from bot.config import DEFAULT_MODEL

from .db import get_connection

GENERAL_CHAT_THEME = "__general_chat__"


async def _ensure_user_settings(conn, user_id: int) -> None:
    await conn.execute(
        "INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)",
        (user_id,),
    )


async def get_user_model(user_id: int, default_model: str = DEFAULT_MODEL) -> str:
    conn = await get_connection()
    try:
        await _ensure_user_settings(conn, user_id)
        await conn.commit()
        cursor = await conn.execute(
            "SELECT ai_model FROM user_settings WHERE user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
        return row["ai_model"] if row else default_model
    finally:
        await conn.close()


async def set_user_model(user_id: int, model: str) -> None:
    conn = await get_connection()
    try:
        await _ensure_user_settings(conn, user_id)
        await conn.execute(
            "UPDATE user_settings SET ai_model = ? WHERE user_id = ?",
            (model, user_id),
        )
        await conn.commit()
    finally:
        await conn.close()


async def get_active_theme(user_id: int) -> str | None:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            "SELECT active_theme FROM user_settings WHERE user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
        return row["active_theme"] if row and row["active_theme"] else None
    finally:
        await conn.close()


async def set_active_theme(user_id: int, theme: str, clear_history: bool = True) -> None:
    conn = await get_connection()
    try:
        await _ensure_user_settings(conn, user_id)

        if clear_history:
            cursor = await conn.execute(
                "SELECT active_theme FROM user_settings WHERE user_id = ?",
                (user_id,),
            )
            row = await cursor.fetchone()
            old_theme = row["active_theme"] if row and row["active_theme"] else None

            if old_theme and old_theme != GENERAL_CHAT_THEME:
                await conn.execute(
                    "DELETE FROM chat_messages WHERE user_id = ? AND theme = ?",
                    (user_id, old_theme),
                )
            if theme and theme != GENERAL_CHAT_THEME:
                await conn.execute(
                    "DELETE FROM chat_messages WHERE user_id = ? AND theme = ?",
                    (user_id, theme),
                )

        await conn.execute(
            "UPDATE user_settings SET active_theme = ? WHERE user_id = ?",
            (theme, user_id),
        )
        await conn.commit()
    finally:
        await conn.close()


async def set_role(user_id: int, theme: str, role: str) -> None:
    conn = await get_connection()
    try:
        await conn.execute(
            """
            INSERT INTO chat_roles (user_id, theme, role)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, theme) DO UPDATE SET role = excluded.role
            """,
            (user_id, theme, role),
        )
        await conn.commit()
    finally:
        await conn.close()


async def get_role(user_id: int, theme: str) -> str | None:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            "SELECT role FROM chat_roles WHERE user_id = ? AND theme = ?",
            (user_id, theme),
        )
        row = await cursor.fetchone()
        return row["role"] if row else None
    finally:
        await conn.close()


async def add_messages(user_id: int, theme: str, prompt: str, answer_ai: str) -> None:
    now = datetime.now().isoformat()
    conn = await get_connection()
    try:
        await conn.executemany(
            """
            INSERT INTO chat_messages (user_id, theme, role, content, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (user_id, theme, "user", prompt, now),
                (user_id, theme, "assistant", answer_ai, now),
            ],
        )
        await conn.commit()
    finally:
        await conn.close()


async def get_messages(user_id: int, theme: str, limit: int = 15) -> list[dict]:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            """
            SELECT role, content
            FROM (
                SELECT id, role, content
                FROM chat_messages
                WHERE user_id = ? AND theme = ?
                ORDER BY id DESC
                LIMIT ?
            )
            ORDER BY id ASC
            """,
            (user_id, theme, limit),
        )
        rows = await cursor.fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in rows]
    finally:
        await conn.close()


async def clear_theme_history(user_id: int, theme: str) -> None:
    conn = await get_connection()
    try:
        await conn.execute(
            "DELETE FROM chat_messages WHERE user_id = ? AND theme = ?",
            (user_id, theme),
        )
        await conn.commit()
    finally:
        await conn.close()


async def add_general_messages(user_id: int, prompt: str, answer_ai: str) -> None:
    await add_messages(user_id, GENERAL_CHAT_THEME, prompt, answer_ai)


async def get_general_messages(user_id: int, limit: int = 15) -> list[dict]:
    return await get_messages(user_id, GENERAL_CHAT_THEME, limit=limit)


async def clear_general_history(user_id: int) -> None:
    await clear_theme_history(user_id, GENERAL_CHAT_THEME)


async def reset_theme_and_role(user_id: int) -> None:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            "SELECT active_theme FROM user_settings WHERE user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
        theme = row["active_theme"] if row and row["active_theme"] else None

        if theme and theme != GENERAL_CHAT_THEME:
            await conn.execute(
                "DELETE FROM chat_roles WHERE user_id = ? AND theme = ?",
                (user_id, theme),
            )
            await conn.execute(
                "DELETE FROM chat_messages WHERE user_id = ? AND theme = ?",
                (user_id, theme),
            )

        await conn.execute(
            "UPDATE user_settings SET active_theme = NULL WHERE user_id = ?",
            (user_id,),
        )
        await conn.commit()
    finally:
        await conn.close()
