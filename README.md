# TLM API

Перевод текста с автоопределением языка: `https://api.tlm.umolab.ru`. Сейчас основной сценарий — вьетнамские SMS на русский, но работает любая пара из ~100 языков модели.

- **Модель перевода** — NLLB-200 distilled 600M (CTranslate2 int8, ~0,7 ГБ памяти), запасная — M2M100 418M. Маршруты «пара → модель» в `config/tlm.toml`, модели подключаются по мере надобности.
- **Определение языка** — fastText lid.176 (176 языков) + правила для коротких SMS: кириллица без і/ї/є/ґ → русский, вьетнамский без диакритики — по словарю частых слогов. Клиент может передать подсказки (`hints`), например язык страны SIM.
- **Вьетнамский без диакритики** («Ma OTP cua ban la…») перед переводом проходит восстановление диакритики (XLM-RoBERTa, ONNX int8) — без этого модели перевода выдают бред.
- **Ссылки и почта** не переводятся: заменяются метками и возвращаются на место.

## API

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/v1/translate` | `{"text": "...", "source": "auto", "target": "ru", "hints": ["vi"]}` или `{"texts": [...]}` |
| GET | `/v1/translate?q=...&target=ru&hints=vi` | то же для простых вызовов |
| POST/GET | `/v1/detect` | только определить язык (с кандидатами) |
| GET | `/v1/languages?ui=ru` | языки; названия на `ui` или `Accept-Language` (en, ru, vi) |
| GET | `/v1/health` | состояние, загруженные модели, очередь |
| GET | `/v1/docs` | Swagger UI: документация и проверка запросов (`/docs`, `/swagger` — перенаправляют сюда) |
| GET | `/v1/redoc` | то же в ReDoc (`/redoc`) |
| GET | `/v1/openapi.json` | схема OpenAPI 3 (`/openapi.json`) |

Ответ перевода:

```json
{"target": "ru", "took_ms": 812, "results": [{
  "source": "vi", "detected": {"lang": "vi", "confidence": 0.95, "method": "rule", "candidates": [...]},
  "model": "nllb-600m", "source_restored": "Đơn hàng của bạn đang được giao...",
  "text": "Ваш заказ доставляется...", "translated": true, "cached": false}]}
```

Если язык текста уже целевой — `translated: false`, `text` — оригинал. Ошибки: `{"error": {"code": "...", "message": "..."}}`, `message` — на языке `Accept-Language`. Коды: `rate_limited` (429), `invalid_key` (401), `text_required`/`unknown_language`/`unsupported_pair`/`too_many_texts` (422), `text_too_long` (413), `overloaded` (503).

## Лимиты и защита

- **nginx**: 5 запросов/с с IP (всплеск 20), до 10 соединений с IP, тело до 32 КБ — первая линия от флуда.
- **Приложение**: RPM в Redis. Без ключа — `anonymous_rpm` (20) на IP; с ключом (`X-API-Key` или `Authorization: Bearer`) — свой RPM. Каждый текст пакета считается за запрос. Заголовки `X-RateLimit-Limit/Remaining/Reset`, при превышении — 429 + `Retry-After`.
- **CPU**: один перевод за раз, очередь до `max_queue` (16), дальше — 503 сразу. Повторы — из кэша Redis (неделя).
- Тексты не логируются: ни приложением, ни nginx (`access_log off` для `/v1/`).

Ключ: `python -m app.keys new <имя> [rpm]` → строки для `config/keys.toml` на сервере (хранится только sha256), затем `systemctl restart tlm-api`.

## Разработка (WSL)

```
bash tools/dev_env.sh      # окружение ~/tlm-build/rt, fastText, названия языков
bash tools/convert_local.sh facebook/nllb-200-distilled-600M:3.2   # модель перевода → ~/tlm-build/models
python tools/prepare_accents.py ~/tlm-build/models/vi-accents     # модель диакритики (в venv с torch)
bash tools/run_dev.sh      # сервис на 127.0.0.1:8790
bash tools/test.sh         # pytest
bash tools/smoke.sh        # проверка живого сервиса
```

Модели крупнее ~600M локально не конвертировать: файл подкачки WSL лежит на C: и съедает диск.

## Деплой

`bash deploy/models.sh` — модели (сервер качает их сам: NLLB с Hugging Face, диакритику из релиза `models-v1` этого репозитория; канал с машины разработчика до сервера ~100 КБ/с). `bash deploy/deploy.sh` — код, зависимости, nginx, перезапуск (из WSL). Код — в `/var/www/fastuser/data/tlm-api` (вне веб-корня), сервис `tlm-api.service` (uvicorn, 127.0.0.1:8790, `MemoryMax=1800M`), nginx — `fastpanel2-sites/fastuser/api.tlm.umolab.ru.includes` (FastPanel его не перезаписывает) и `conf.d/tlm-api-limits.conf`.

## Лицензии моделей

NLLB-200 — CC-BY-NC-4.0 (некоммерческое использование; для платного API заменить на M2M100, MIT). M2M100 — MIT. Диакритика (peterhung/vietnamese-accent-marker-xlm-roberta) — Apache-2.0. fastText lid.176 — CC-BY-SA-3.0.
