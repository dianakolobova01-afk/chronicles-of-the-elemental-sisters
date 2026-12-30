# Хроники Четырёх Порогов — готовый пакет

Распакуй все папки так, чтобы в корне лежали:
- `bot_and_api/`
- `miniapp/`
- `data/`
- `assets/`

## Запуск бота и API
1. В папке `bot_and_api/` скопируй `.env.example` в `.env` и впиши `BOT_TOKEN` и `WEBAPP_URL`.
2. Установи зависимости: `pip install -r requirements.txt`
3. Запусти сервер: `uvicorn main:app --host 0.0.0.0 --port 8000`
