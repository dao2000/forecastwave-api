# forecastwave-api

Serverless-замена Django-бэкенда `dao2000.pythonanywhere.com` на **Cloudflare Workers + KV** (`https://waves.forecastwave.com`) и **GitHub Actions** (\$0/мес).

## Архитектура

- **API:** `src/worker.js` развёрнут как Cloudflare Worker `forecastwave-api` на домене `https://waves.forecastwave.com`.
- **Хранилище:** Cloudflare KV namespace `SURF_DATA` (`4b3230b39f634504b37a5aecb45de997`) с ключами `waves`, `waves_om`, `tides`, `tides2`, `tides3`, `currency`.
- **Кроны:** 4 workflow в `.github/workflows/` запускаются по расписанию и загружают свежие JSON через `PUT https://waves.forecastwave.com/_upload/<dataset>`.

## Эндпоинты (100% совместимы со старым API)

- `GET /waves_key/<spot>` (заголовок `Key`, Stormglass)
- `GET /waves1/<key>-<spot>` (Stormglass)
- `GET /waves_om_key/<spot>` (заголовок `Key`, Open-Meteo — все 12 спотов, без API-ключа, формат 1-в-1 как Stormglass)
- `GET /waves_om/<key>-<spot>` (Open-Meteo — все 12 спотов, формат 1-в-1 как `/waves1/`)
- `GET /tides/<key>-<spot>`
- `GET /tides2/<key>-<spot>`
- `GET /tides3/<key>-<spot>`
- `GET /currency/<mode>-<cur1>-<cur2>` (режимы `1..5`)
- `GET /health` — проверка доступности
- `GET /_status` (`Authorization: Bearer <UPLOAD_SECRET>`) — время последнего обновления всех 5 датасетов

## Запуск GitHub Actions (3 шага)

1. Создай **приватный** репозиторий на GitHub (например, `forecastwave-api`) и запушь содержимое этой папки:
   ```bash
   git init
   git add .
   git commit -m "Initial forecastwave-api on Cloudflare Workers + GitHub Actions"
   git branch -M main
   git remote add origin https://github.com/<твой-логин>/forecastwave-api.git
   git push -u origin main
   ```
2. В настройках репозитория **Settings → Secrets and variables → Actions** добавь секреты:
   - `UPLOAD_SECRET` — токен загрузки в Worker (установлен в Worker Secrets)
   - `STORMGLASS_API_KEY` — рабочий ключ Stormglass (для Bali и Lombok)
   - `EXCHANGERATE_API_KEY` — ключ `exchangerate-api.com` из `PrepareCurrency.py`
   - *(опционально)* `STORMGLASS_API_KEY_EXTRA` — если включишь остальные споты в `data/wavespots.csv`
   - *(опционально, рекомендуется)* `TELEGRAM_BOT_TOKEN` и `TELEGRAM_CHAT_ID` — чтобы при любом сбое крона сразу приходило сообщение в Telegram
3. Открой вкладку **Actions** → запусти вручную каждый из 3 workflow кнопкой **Run workflow**, чтобы убедиться, что всё проходит зелёным.

## Важно про `/tides2/` (`TideListVer2.json`)

Исходный архивный файл `TideListVer2.json` на PythonAnywhere содержит заранее просчитанные приливы только до **30 декабря 2026 года**. После этой даты нужно либо переключить клиентов с `/tides2/` на `/tides/` (или `/tides3/`), либо загрузить новый просчитанный файл на 2027+ годы.
