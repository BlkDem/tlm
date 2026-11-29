"""Генерирует app/data/languages.json — названия языков на en/ru/vi из CLDR (Babel).

    pip install babel && python tools/gen_languages.py
"""

import json
import sys
from pathlib import Path

from babel import Locale

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.engines import M2M100_LANGS, NLLB_CODES  # noqa: E402

UI = ("en", "ru", "vi")
codes = sorted(set(M2M100_LANGS) | set(NLLB_CODES))
names = {}
for code in codes:
    entry = {}
    for ui in UI:
        name = Locale(ui).languages.get(code)
        if name:
            entry[ui] = name
    names[code] = entry or {"en": code}

out = Path(__file__).resolve().parent.parent / "app" / "data" / "languages.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(names, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
print(f"{len(names)} languages -> {out}")
