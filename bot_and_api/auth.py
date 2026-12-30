import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException


class InitDataError(HTTPException):
    """Ошибка проверки Telegram Mini App initData."""


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = 86400,
    allow_dev_auth: bool = False,
) -> dict[str, Any]:
    if not init_data or not init_data.strip():
        raise InitDataError(status_code=401, detail="Missing X-Telegram-Init-Data")

    raw = init_data.strip()

    if allow_dev_auth and raw.startswith("dev:"):
        raw_id = raw.split(":", 1)[1].strip()
        if raw_id.isdigit():
            return {"id": int(raw_id), "first_name": "Dev", "username": "dev_user"}
        raise InitDataError(status_code=401, detail="Invalid dev auth header")

    if not bot_token:
        raise InitDataError(status_code=500, detail="BOT_TOKEN is not configured")

    parsed = dict(parse_qsl(raw, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise InitDataError(status_code=401, detail="Missing hash in initData")

    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        raise InitDataError(status_code=401, detail="Invalid initData signature")

    auth_date_raw = parsed.get("auth_date", "0")
    try:
        auth_date = int(auth_date_raw or "0")
    except ValueError as exc:
        raise InitDataError(status_code=401, detail="Invalid auth_date") from exc

    if max_age_seconds > 0 and auth_date > 0:
        age = time.time() - auth_date
        if age > max_age_seconds:
            raise InitDataError(status_code=401, detail="initData expired")
        if age < -300:
            raise InitDataError(status_code=401, detail="initData auth_date is in the future")

    user_raw = parsed.get("user")
    if not user_raw:
        raise InitDataError(status_code=401, detail="Missing user in initData")

    try:
        user_obj = json.loads(user_raw)
    except json.JSONDecodeError as exc:
        raise InitDataError(status_code=401, detail="Malformed user JSON") from exc

    if not isinstance(user_obj, dict) or "id" not in user_obj:
        raise InitDataError(status_code=401, detail="Missing user.id")

    return user_obj


def make_init_data_dependency(
    bot_token: str,
    *,
    max_age_seconds: int = 86400,
    allow_dev_auth: bool = False,
):
    async def _auth_user(x_telegram_init_data: str = Header(default="")) -> dict[str, Any]:
        return verify_telegram_init_data(
            x_telegram_init_data,
            bot_token,
            max_age_seconds=max_age_seconds,
            allow_dev_auth=allow_dev_auth,
        )

    return _auth_user
