# Деплой Telegram-бота (вариант без домена — polling)

Инструкции по быстрому развёртыванию бота без привязки собственного домена. Подойдёт для Railway, Render, Heroku, Replit и VPS.

## Требования
- Python 3.10+
- Виртуальное окружение

## Переменные окружения
Создайте файл `.env` в корне проекта с данными:

```
BOT_TOKEN=ваш_токен_бота
WEBAPP_DOMAIN=необязательно (например, serene-piroshki-bf5287.netlify.app)
ADMIN_USERNAME=UsmanoffCode
```

## Локально (быстрый запуск)

1. Активировать виртуальное окружение и установить зависимости:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Запустить бота:

```powershell
python bot.py
```

## Тестирование webhook через ngrok (опционально)
Если хотите тестировать webhook локально (не обязательно для polling):

1. Скачайте и запустите ngrok:

```powershell
ngrok http 5000
```

2. Возьмите выданный HTTPS-URL и используйте его в качестве webhook (если реализовали webhook в коде).

## Деплой на Railway / Render / Heroku (Poll-based, простой)
1. Инициализируйте репозиторий и запушьте на GitHub.
2. Подключите проект к Railway/Render/Heroku.
3. В настройках проекта задайте переменные окружения (`BOT_TOKEN`, `WEBAPP_DOMAIN`, `ADMIN_USERNAME`).
4. Укажите команду `python bot.py` как запуск.

`Procfile` уже содержит:

```
worker: python bot.py
```

Это запустит процесс polling на выбранной платформе.

## Примечания
- Polling прост в настройке и стабилен на большинстве хостингов.
- Если потребуется webhook для экономии ресурсов или масштабирования, можно добавить Flask/ASGI-сервер и настроить обработку входящих обновлений.

Если хотите — сделаю автоматические правки в `bot.py`, чтобы поддерживать режим `WEBHOOK` через переменную `USE_WEBHOOK=true`.