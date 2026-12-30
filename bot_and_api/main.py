import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from auth import make_init_data_dependency
from custom_quests import make_custom_quests_router
from db import ChronicleDB
from ritual import deal_three_slots, get_reward_deltas
from scheduler import create_scheduler

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("chronicle_bot_api")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BOT_DIR = Path(__file__).resolve().parent

load_dotenv(BOT_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com/miniapp/").strip()
DB_PATH = os.getenv("DB_PATH", str(BOT_DIR / "chronicle.db"))
ACTIVE_MONTH_ID = int(os.getenv("ACTIVE_MONTH_ID", "1"))
REMINDER_HOUR = int(os.getenv("REMINDER_HOUR", "20"))
REMINDER_MINUTE = int(os.getenv("REMINDER_MINUTE", "0"))
TZ_OFFSET_HOURS = int(os.getenv("TZ_OFFSET_HOURS", "3"))
ALLOW_DEV_AUTH = os.getenv("ALLOW_DEV_AUTH", "0").strip() in ("1", "true", "yes")


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


CHRONICLE = load_json(DATA_DIR / "chronicle.json")
QUOTES_JAN = load_json(DATA_DIR / "quotes_january.json")


def get_active_month() -> dict[str, Any]:
    months = CHRONICLE.get("months") or []
    for m in months:
        if m.get("id") == ACTIVE_MONTH_ID:
            return m
    return months[0] if months else {}


def get_today_quote() -> str:
    day = time.localtime().tm_mday
    for item in QUOTES_JAN.get("quotes") or []:
        if item.get("day") == day:
            return str(item.get("text") or "")
    month = get_active_month()
    motivations = month.get("daily_motivations") or []
    if motivations:
        return str(motivations[min(day - 1, len(motivations) - 1)])
    return "Выбери одну цель и бей точно."


db = ChronicleDB(DB_PATH, active_month_id=ACTIVE_MONTH_ID)
auth_user = make_init_data_dependency(BOT_TOKEN, allow_dev_auth=ALLOW_DEV_AUTH)

bot: Bot | None = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()


def webapp_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Открыть Хронику", web_app=WebAppInfo(url=WEBAPP_URL))]
        ]
    )


@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    if not message.from_user:
        return
    await db.ensure_user(
        {
            "id": message.from_user.id,
            "username": message.from_user.username or "",
            "first_name": message.from_user.first_name or "",
        }
    )
    month = get_active_month()
    char_name = month.get("character_name", "Сигрид Буревестница")
    morning = (month.get("quotes") or {}).get(
        "morning",
        "Ветер уже в пути — выбирай одну цель и бей точно.",
    )
    await message.answer(
        f"<b>{char_name}</b>\n{morning}\n\n"
        "Команды своих квестов: <code>/addquest</code>, <code>/quests</code>, <code>/done</code>, <code>/delquest</code>.",
        parse_mode="HTML",
        reply_markup=webapp_keyboard(),
    )


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    if not message.from_user:
        return
    state = await db.get_state(message.from_user.id)
    key_status = "есть" if state["has_valkyrie_key"] else "нет"
    await message.answer(
        "<b>Статус порога:</b>\n"
        f"XP: <b>{state['xp']}</b> · Серия: <b>{state['streak']}</b> · Билеты: <b>{state['tickets']}</b>\n"
        f"Ключ Валькирии: <b>{key_status}</b>\n"
        f"Закрыто базовых квестов: <b>{len(state['completed_quests'])}</b>",
        parse_mode="HTML",
        reply_markup=webapp_keyboard(),
    )


@dp.message(Command("quote"))
async def cmd_quote(message: Message) -> None:
    await message.answer(f"<i>{get_today_quote()}</i>", parse_mode="HTML")


@dp.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "<b>Хроника Четырёх Порогов</b>\n"
        "• /start — вход и кнопка Mini App\n"
        "• /status — текущие XP, серия, билеты и ключ\n"
        "• /quote — фраза дня\n"
        "• /addquest Название | Описание | XP — добавить свой квест\n"
        "• /quests — список своих квестов\n"
        "• /done ID — отметить квест выполненным\n"
        "• /delquest ID — удалить свой квест",
        parse_mode="HTML",
    )


dp.include_router(make_custom_quests_router(DB_PATH, active_month_id=ACTIVE_MONTH_ID))


class QuestDoneRequest(BaseModel):
    quest_id: str


class RitualPickRequest(BaseModel):
    slot: int = 0


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.init()
    polling_task: asyncio.Task | None = None
    scheduler = None

    if bot is not None:
        polling_task = asyncio.create_task(dp.start_polling(bot, handle_signals=False))
        scheduler = create_scheduler(
            bot,
            db,
            WEBAPP_URL,
            get_active_month(),
            hour=REMINDER_HOUR,
            minute=REMINDER_MINUTE,
            tz_offset_hours=TZ_OFFSET_HOURS,
        )
        scheduler.start()
        logger.info("Telegram bot polling and scheduler started.")
    else:
        logger.warning("BOT_TOKEN is empty; running API without Telegram polling.")

    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)
        if polling_task is not None:
            polling_task.cancel()
            try:
                await polling_task
            except asyncio.CancelledError:
                pass
        if bot is not None:
            await bot.session.close()


app = FastAPI(title="Chronicle Bot & API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "active_month_id": ACTIVE_MONTH_ID}


@app.get("/state")
async def get_state(user: dict[str, Any] = Depends(auth_user)) -> dict[str, Any]:
    await db.ensure_user(user)
    return await db.get_state(int(user["id"]))


@app.post("/quest/done")
async def quest_done(
    body: QuestDoneRequest,
    user: dict[str, Any] = Depends(auth_user),
) -> dict[str, Any]:
    tg_id = int(user["id"])
    await db.ensure_user(user)

    month = get_active_month()
    quests = month.get("quests") or []
    quest = next((q for q in quests if q.get("id") == body.quest_id), None)
    if not quest:
        raise HTTPException(status_code=404, detail="Quest not found")

    xp_gain = int(quest.get("xp", 100))
    already_done, state = await db.complete_quest(tg_id, body.quest_id, xp_gain)
    return {"already_done": already_done, "xp_gained": xp_gain, "state": state}


@app.post("/ritual/pick")
async def ritual_pick(
    body: RitualPickRequest,
    user: dict[str, Any] = Depends(auth_user),
) -> dict[str, Any]:
    if body.slot not in (0, 1, 2):
        raise HTTPException(status_code=400, detail="Slot must be 0, 1, or 2")

    tg_id = int(user["id"])
    await db.ensure_user(user)
    current_state = await db.get_state(tg_id)
    if int(current_state["tickets"]) <= 0:
        raise HTTPException(status_code=409, detail="No ritual tickets left")

    slots, reward = deal_three_slots(
        body.slot,
        CHRONICLE.get("ritual_pool"),
        already_has_key=bool(current_state["has_valkyrie_key"]),
    )
    r_type = str(reward.get("type", "xp"))
    _ = get_reward_deltas(r_type)

    updated_state = await db.apply_ritual_reward(
        tg_id,
        body.slot,
        r_type,
        str(reward.get("label", r_type)),
    )
    if updated_state is None:
        raise HTTPException(status_code=409, detail="No ritual tickets left")

    return {"slots": slots, "reward": reward, "state": updated_state}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=False)
