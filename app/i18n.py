"""Тексты ответов на языке клиента (Accept-Language или ?ui=) и названия языков.

Названия языков — app/data/languages.json (генерируется tools/gen_languages.py из CLDR через Babel).
"""

from __future__ import annotations

import json
from pathlib import Path

UI_LANGS = ("en", "ru", "vi")

MESSAGES = {
    "rate_limited": {
        "en": "Too many requests. Try again in {reset} s.",
        "ru": "Слишком много запросов. Повторите через {reset} с.",
        "vi": "Quá nhiều yêu cầu. Vui lòng thử lại sau {reset} giây.",
    },
    "invalid_key": {
        "en": "Unknown API key.",
        "ru": "Неизвестный ключ API.",
        "vi": "Khóa API không hợp lệ.",
    },
    "text_required": {
        "en": "Pass `text` or `texts`.",
        "ru": "Передайте `text` или `texts`.",
        "vi": "Cần truyền `text` hoặc `texts`.",
    },
    "text_too_long": {
        "en": "Text is longer than {max} characters.",
        "ru": "Текст длиннее {max} символов.",
        "vi": "Văn bản dài hơn {max} ký tự.",
    },
    "too_many_texts": {
        "en": "No more than {max} texts per request.",
        "ru": "Не больше {max} текстов в одном запросе.",
        "vi": "Không quá {max} văn bản mỗi yêu cầu.",
    },
    "unsupported_pair": {
        "en": "Translation {pair} is not supported. See /v1/languages.",
        "ru": "Перевод {pair} не поддерживается. Список — /v1/languages.",
        "vi": "Không hỗ trợ dịch {pair}. Xem /v1/languages.",
    },
    "unknown_language": {
        "en": "Unknown language code: {code}.",
        "ru": "Неизвестный код языка: {code}.",
        "vi": "Mã ngôn ngữ không xác định: {code}.",
    },
    "overloaded": {
        "en": "The service is busy. Try again in a few seconds.",
        "ru": "Сервис занят. Повторите через несколько секунд.",
        "vi": "Dịch vụ đang bận. Vui lòng thử lại sau vài giây.",
    },
    "not_found": {"en": "Not found.", "ru": "Не найдено.", "vi": "Không tìm thấy."},
    "invalid_request": {"en": "Invalid request.", "ru": "Неверный запрос.", "vi": "Yêu cầu không hợp lệ."},
}

_NAMES: dict[str, dict[str, str]] = json.loads(
    (Path(__file__).parent / "data" / "languages.json").read_text(encoding="utf-8")
)


def ui_lang(accept_language: str | None, ui: str | None = None) -> str:
    if ui and ui.lower()[:2] in UI_LANGS:
        return ui.lower()[:2]
    for part in (accept_language or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in UI_LANGS:
            return code
    return "en"


def message(error: str, lang: str, **kw) -> str:
    texts = MESSAGES.get(error, MESSAGES["invalid_request"])
    return texts.get(lang, texts["en"]).format(**kw)


def language_name(code: str, lang: str) -> str:
    names = _NAMES.get(code, {})
    return names.get(lang) or names.get("en") or code


def known(code: str) -> bool:
    return code in _NAMES
