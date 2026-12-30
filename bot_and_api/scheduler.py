import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from db import ChronicleDB

logger = logging.getLogger("chronicle_scheduler")


def _webapp_keyboard(webapp_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Открыть Хронику", web_app=WebAppInfo(url=webapp_url))]]
    )


def _today_iso(tz: timezone) -> str:
    return datetime.now(tz).strftime("%Y-%m-%d")


async def send_evening_reminders(
    bot: Bot,
    db: ChronicleDB,
    webapp_url: str,
    month_data: dict[str, Any],
    *,
    tz_offset_hours: int = 3,
    delay_between_sends: float = 0.05,
) -> int:
    tz = timezone(timedelta(hours=tz_offset_hours))
    today_iso = _today_iso(tz)
    user_ids = await db.list_users_for_reminder(today_iso)
    if not user_ids:
        return 0

    quotes = month_data.get("quotes") or {}
    char_name = str(month_data.get("character_name") or "Сигрид Буревестница")
    line = str(quotes.get("delay") or "Вечер уже сгущается. Один короткий шаг удержит серию.")
    text = f"<b>{char_name}</b>\n{line}"
    keyboard = _webapp_keyboard(webapp_url)

    sent_count = 0
    for tg_id in user_ids:
        try:
            await bot.send_message(chat_id=tg_id, text=text, parse_mode="HTML", reply_markup=keyboard)
            await db.mark_reminded(tg_id, today_iso)
            sent_count += 1
        except TelegramForbiddenError:
            await db.mark_reminded(tg_id, today_iso)
        except TelegramRetryAfter as exc:
            await asyncio.sleep(float(exc.retry_after) + 0.5)
        except Exception as exc:
            logger.error("Failed to send reminder to %s: %s", tg_id, exc)
        if delay_between_sends > 0:
            await asyncio.sleep(delay_between_sends)
    return sent_count


def create_scheduler(
    bot: Bot,
    db: ChronicleDB,
    webapp_url: str,
    month_data: dict[str, Any],
    *,
    hour: int = 20,
    minute: int = 0,
    tz_offset_hours: int = 3,
) -> AsyncIOScheduler:
    tz = timezone(timedelta(hours=tz_offset_hours))
    scheduler = AsyncIOScheduler(timezone=tz)
    scheduler.add_job(
        send_evening_reminders,
        trigger=CronTrigger(hour=hour, minute=minute, timezone=tz),
        kwargs={
            "bot": bot,
            "db": db,
            "webapp_url": webapp_url,
            "month_data": month_data,
            "tz_offset_hours": tz_offset_hours,
        },
        id="evening_ritual_reminder",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    return scheduler
