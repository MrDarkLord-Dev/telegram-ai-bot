from datetime import datetime

from .db import get_connection


async def add_user_task(user_id: int, task_text: str, remind_at: str | None = None) -> dict:
    created_at = datetime.now().strftime("%d.%m.%Y %H:%M")
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            """
            INSERT INTO tasks (user_id, text, completed, created_at, remind_at)
            VALUES (?, ?, 0, ?, ?)
            """,
            (user_id, task_text, created_at, remind_at),
        )
        await conn.commit()
        task_id = cursor.lastrowid

        count_cursor = await conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE user_id = ?",
            (user_id,),
        )
        row = await count_cursor.fetchone()
        display_id = row[0] if row else 1

        return {
            "id": task_id,
            "display_id": display_id,
            "text": task_text,
            "completed": False,
            "created_at": created_at,
            "remind_at": remind_at,
        }
    finally:
        await conn.close()


async def get_user_tasks(user_id: int) -> list[dict]:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            """
            SELECT id, text, completed, created_at, remind_at
            FROM tasks
            WHERE user_id = ?
            ORDER BY id ASC
            """,
            (user_id,),
        )
        rows = await cursor.fetchall()
        tasks = []
        for idx, row in enumerate(rows, start=1):
            tasks.append(
                {
                    "id": row["id"],
                    "display_id": idx,
                    "text": row["text"],
                    "completed": bool(row["completed"]),
                    "created_at": row["created_at"],
                    "remind_at": row["remind_at"],
                }
            )
        return tasks
    finally:
        await conn.close()


async def complete_user_task(user_id: int, task_id: int) -> bool:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            "UPDATE tasks SET completed = 1 WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        )
        await conn.commit()
        return cursor.rowcount > 0
    finally:
        await conn.close()


async def delete_user_task(user_id: int, task_id: int) -> bool:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            "DELETE FROM tasks WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        )
        await conn.commit()
        return cursor.rowcount > 0
    finally:
        await conn.close()


async def clear_user_tasks(user_id: int) -> None:
    conn = await get_connection()
    try:
        await conn.execute("DELETE FROM tasks WHERE user_id = ?", (user_id,))
        await conn.commit()
    finally:
        await conn.close()


async def get_due_reminders(now_iso: str) -> list[dict]:
    conn = await get_connection()
    try:
        cursor = await conn.execute(
            """
            SELECT id, user_id, text, remind_at
            FROM tasks
            WHERE completed = 0
              AND remind_at IS NOT NULL
              AND reminder_sent = 0
              AND remind_at <= ?
            """,
            (now_iso,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        await conn.close()


async def mark_reminder_sent(task_id: int) -> None:
    conn = await get_connection()
    try:
        await conn.execute(
            "UPDATE tasks SET reminder_sent = 1 WHERE id = ?",
            (task_id,),
        )
        await conn.commit()
    finally:
        await conn.close()
