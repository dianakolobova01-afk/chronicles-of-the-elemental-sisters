import time
from typing import Any

import aiosqlite

from custom_quests import init_custom_quests_db

CREATE_USERS_SQL = """
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    username TEXT DEFAULT '',
    first_name TEXT DEFAULT '',
    xp INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0,
    tickets INTEGER NOT NULL DEFAULT 1,
    fragments INTEGER NOT NULL DEFAULT 0,
    chests INTEGER NOT NULL DEFAULT 0,
    whirls INTEGER NOT NULL DEFAULT 0,
    has_valkyrie_key INTEGER NOT NULL DEFAULT 0,
    active_month_id INTEGER NOT NULL DEFAULT 1,
    last_reminder_date TEXT DEFAULT '',
    updated_at INTEGER NOT NULL
);
"""

CREATE_QUEST_PROGRESS_SQL = """
CREATE TABLE IF NOT EXISTS quest_progress (
    tg_id INTEGER NOT NULL,
    quest_id TEXT NOT NULL,
    done_at INTEGER NOT NULL,
    PRIMARY KEY (tg_id, quest_id)
);
"""

CREATE_RITUAL_LOG_SQL = """
CREATE TABLE IF NOT EXISTS ritual_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    slot INTEGER NOT NULL,
    reward_type TEXT NOT NULL,
    reward_label TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""


class ChronicleDB:
    def __init__(self, db_path: str, active_month_id: int = 1) -> None:
        self.db_path = db_path
        self.active_month_id = active_month_id

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute(CREATE_USERS_SQL)
            await db.execute(CREATE_QUEST_PROGRESS_SQL)
            await db.execute(CREATE_RITUAL_LOG_SQL)
            await db.commit()
        await init_custom_quests_db(self.db_path)

    async def ensure_user(self, user: dict[str, Any]) -> None:
        tg_id = int(user["id"])
        username = str(user.get("username") or "")
        first_name = str(user.get("first_name") or "")
        now = int(time.time())
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO users (tg_id, username, first_name, active_month_id, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(tg_id) DO UPDATE SET
                    username = excluded.username,
                    first_name = excluded.first_name,
                    updated_at = excluded.updated_at
                """,
                (tg_id, username, first_name, self.active_month_id, now),
            )
            await db.commit()

    async def get_state(self, tg_id: int) -> dict[str, Any]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
            row = await cur.fetchone()
            if not row:
                return {
                    "tg_id": tg_id,
                    "username": "",
                    "first_name": "",
                    "xp": 0,
                    "streak": 0,
                    "tickets": 1,
                    "fragments": 0,
                    "chests": 0,
                    "whirls": 0,
                    "has_valkyrie_key": False,
                    "active_month_id": self.active_month_id,
                    "completed_quests": [],
                    "custom_quests": [],
                }

            q_rows = await db.execute_fetchall(
                "SELECT quest_id FROM quest_progress WHERE tg_id = ?",
                (tg_id,),
            )
            completed_quests = [r["quest_id"] for r in q_rows]

            c_rows = await db.execute_fetchall(
                """
                SELECT id, title, description, xp, is_done, created_at
                FROM custom_quests
                WHERE tg_id = ? AND month_id = ?
                ORDER BY is_done ASC, id DESC
                """,
                (tg_id, self.active_month_id),
            )
            custom_quests = [dict(r) for r in c_rows]

            return {
                "tg_id": row["tg_id"],
                "username": row["username"],
                "first_name": row["first_name"],
                "xp": row["xp"],
                "streak": row["streak"],
                "tickets": row["tickets"],
                "fragments": row["fragments"],
                "chests": row["chests"],
                "whirls": row["whirls"],
                "has_valkyrie_key": bool(row["has_valkyrie_key"]),
                "active_month_id": row["active_month_id"],
                "completed_quests": completed_quests,
                "custom_quests": custom_quests,
            }

    async def complete_quest(self, tg_id: int, quest_id: str, xp_gain: int) -> tuple[bool, dict[str, Any]]:
        now = int(time.time())
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "SELECT 1 FROM quest_progress WHERE tg_id = ? AND quest_id = ?",
                (tg_id, quest_id),
            )
            if (await cur.fetchone()) is not None:
                return True, await self.get_state(tg_id)

            await db.execute(
                "INSERT INTO quest_progress (tg_id, quest_id, done_at) VALUES (?, ?, ?)",
                (tg_id, quest_id, now),
            )
            await db.execute(
                """
                UPDATE users
                SET xp = xp + ?, streak = streak + 1, tickets = tickets + 1, updated_at = ?
                WHERE tg_id = ?
                """,
                (xp_gain, now, tg_id),
            )
            await db.commit()
        return False, await self.get_state(tg_id)

    async def apply_ritual_reward(
        self,
        tg_id: int,
        slot: int,
        reward_type: str,
        reward_label: str,
    ) -> dict[str, Any] | None:
        now = int(time.time())
        xp_delta = 0
        ticket_delta = -1
        fragment_delta = 0
        chest_delta = 0
        whirl_delta = 0
        key_flag = 0

        if reward_type == "xp":
            xp_delta = 150
        elif reward_type == "ticket":
            ticket_delta += 1
        elif reward_type == "whirl":
            whirl_delta = 1
        elif reward_type == "card":
            fragment_delta = 1
        elif reward_type == "chest":
            chest_delta = 1
            xp_delta = 80
        elif reward_type == "key":
            key_flag = 1
            xp_delta = 250

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT tickets FROM users WHERE tg_id = ?", (tg_id,))
            row = await cur.fetchone()
            if not row or int(row["tickets"]) <= 0:
                return None

            await db.execute(
                """
                UPDATE users
                SET xp = xp + ?,
                    tickets = MAX(0, tickets + ?),
                    fragments = fragments + ?,
                    chests = chests + ?,
                    whirls = whirls + ?,
                    has_valkyrie_key = CASE WHEN ? = 1 THEN 1 ELSE has_valkyrie_key END,
                    updated_at = ?
                WHERE tg_id = ?
                """,
                (xp_delta, ticket_delta, fragment_delta, chest_delta, whirl_delta, key_flag, now, tg_id),
            )
            await db.execute(
                """
                INSERT INTO ritual_log (tg_id, slot, reward_type, reward_label, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (tg_id, slot, reward_type, reward_label, now),
            )
            await db.commit()
        return await self.get_state(tg_id)

    async def list_users_for_reminder(self, today_iso: str) -> list[int]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            rows = await db.execute_fetchall(
                "SELECT tg_id FROM users WHERE last_reminder_date != ?",
                (today_iso,),
            )
            return [int(r["tg_id"]) for r in rows]

    async def mark_reminded(self, tg_id: int, today_iso: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET last_reminder_date = ? WHERE tg_id = ?",
                (today_iso, tg_id),
            )
            await db.commit()
