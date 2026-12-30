import re
import time
import aiosqlite
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

router = Router()

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS custom_quests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    month_id INTEGER NOT NULL DEFAULT 1,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    xp INTEGER NOT NULL DEFAULT 50,
    is_done INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
"""


async def init_custom_quests_db(db_path: str) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(CREATE_TABLE_SQL)
        await db.commit()


def _parse_addquest_args(raw: str) -> tuple[str, str, int] | None:
    parts = [p.strip() for p in raw.split("|")]
    if not parts or not parts[0]:
        return None
    title = parts[0][:80]
    description = parts[1][:240] if len(parts) >= 2 else ""
    xp = 50
    if len(parts) >= 3 and parts[2]:
        match = re.search(r"\d+", parts[2])
        if not match:
            return None
        xp = max(10, min(300, int(match.group(0))))
    return title, description, xp


def make_custom_quests_router(db_path: str, active_month_id: int = 1) -> Router:
    @router.message(Command("addquest"))
    async def cmd_add_quest(message: Message) -> None:
        if not message.from_user or not message.text:
            return
        payload = message.text.partition(" ")[2].strip()
        parsed = _parse_addquest_args(payload)
        if not parsed:
            await message.answer(
                "Формат: <code>/addquest Название | Описание | XP</code>",
                parse_mode="HTML",
            )
            return
        title, description, xp = parsed
        now = int(time.time())
        async with aiosqlite.connect(db_path) as db:
            cursor = await db.execute(
                "INSERT INTO custom_quests (tg_id, month_id, title, description, xp, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (message.from_user.id, active_month_id, title, description, xp, now),
            )
            await db.commit()
            quest_id = cursor.lastrowid
        await message.answer(f"Квест <b>#{quest_id}</b> добавлен: <b>{title}</b> (+{xp} XP)", parse_mode="HTML")

    @router.message(Command("quests"))
    async def cmd_list_quests(message: Message) -> None:
        if not message.from_user:
            return
        async with aiosqlite.connect(db_path) as db:
            db.row_factory = aiosqlite.Row
            rows = await db.execute_fetchall(
                "SELECT id, title, xp, is_done FROM custom_quests WHERE tg_id = ? AND month_id = ? ORDER BY is_done ASC, id DESC LIMIT 20",
                (message.from_user.id, active_month_id),
            )
        if not rows:
            await message.answer("Своих квестов пока нет.")
            return
        lines = ["<b>Твои квесты:</b>"]
        for r in rows:
            mark = "✅" if r["is_done"] else "⬜"
            lines.append(f"{mark} <b>#{r['id']}</b> {r['title']} (+{r['xp']} XP)")
        await message.answer("\n".join(lines), parse_mode="HTML")

    @router.message(Command("done"))
    async def cmd_done_quest(message: Message) -> None:
        if not message.from_user or not message.text:
            return
        arg = message.text.partition(" ")[2].strip()
        if not arg.isdigit():
            await message.answer("Укажи номер: <code>/done 1</code>", parse_mode="HTML")
            return
        quest_id = int(arg)
        async with aiosqlite.connect(db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT id, title, xp, is_done FROM custom_quests WHERE id = ? AND tg_id = ?", (quest_id, message.from_user.id))
            row = await cur.fetchone()
            if not row:
                await message.answer("Такого квеста не найдено.")
                return
            await db.execute("UPDATE custom_quests SET is_done = 1 WHERE id = ?", (quest_id,))
            await db.commit()
        await message.answer(f"Слово сдержано: <b>{row['title']}</b> (+{row['xp']} XP).", parse_mode="HTML")

    @router.message(Command("delquest"))
    async def cmd_del_quest(message: Message) -> None:
        if not message.from_user or not message.text:
            return
        arg = message.text.partition(" ")[2].strip()
        if not arg.isdigit():
            await message.answer("Укажи номер: <code>/delquest 1</code>", parse_mode="HTML")
            return
        quest_id = int(arg)
        async with aiosqlite.connect(db_path) as db:
            cur = await db.execute("DELETE FROM custom_quests WHERE id = ? AND tg_id = ?", (quest_id, message.from_user.id))
            await db.commit()
        await message.answer("Удалено." if cur.rowcount else "Такого квеста не найдено.")

    return router
