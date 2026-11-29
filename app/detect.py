"""Определение языка: fastText lid.176 (176 языков, ~1 МБ) + правила для коротких SMS.

fastText ошибается на двух частых в SMS случаях, их правим правилами:
- вьетнамский без диакритики («Ma OTP cua ban la 482913») — похож на итальянский;
- короткий русский («Ваш код 1234») — уходит в украинский/болгарский.
Клиент может передать подсказки (`hints`): например, страну SIM. При низкой уверенности
fastText выигрывает язык из подсказок, если он есть среди кандидатов.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import fasttext

# fastText печатает предупреждение при загрузке модели — оно ни о чём.
fasttext.FastText.eprint = lambda *args, **kwargs: None

# Частые вьетнамские слоги без диакритики. Слова из других языков (la, ma, ban, don…)
# встречаются и тут, поэтому решение принимается по доле таких слов в тексте.
VI_ASCII = set(
    "anh ban bao bat cac cam chi cho chuc chung chuyen cong cua cuoc da dang dat den dich dien dong duoc dung "
    "giao gio gui hang hay hen het hoac hom hop huy khach khoan khong khuyen kiem lai lam lien long luc luong mai "
    "mat moi mot muc nam nay nen ngan ngay nguoi nhan nhat nhe nhu nhung noi phai phi quy roi sach sau so tai tam "
    "than thanh the theo thi thoai thong thu tien tin toan tra tri trong truy tu tuc uu va vao ve vi vien voi vui "
    "xac xin xem chia ky giu nhap mua gia qua tren sang chieu toi gom kich hoat dinh danh".split()
)
UK_LETTERS = set("іїєґІЇЄҐ")
BE_LETTERS = set("ўЎ")
WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
CYRILLIC = re.compile(r"[А-Яа-яЁё]")
LATIN = re.compile(r"[A-Za-z]")
FASTTEXT_ALIASES = {"he": "he", "iw": "he", "jv": "jv", "zh": "zh", "sh": "sr"}


@dataclass
class Detection:
    lang: str | None
    confidence: float
    candidates: list[tuple[str, float]]
    method: str  # fasttext | rule | hint | none


class Detector:
    def __init__(self, model_path: str):
        self.model = fasttext.load_model(model_path)

    def candidates(self, text: str, k: int = 5) -> list[tuple[str, float]]:
        labels, probs = self.model.predict(text.replace("\n", " "), k=k)
        out = []
        for label, p in zip(labels, probs):
            code = label.removeprefix("__label__")
            out.append((FASTTEXT_ALIASES.get(code, code), round(float(min(p, 1.0)), 4)))
        return out

    def detect(self, text: str, hints: list[str] | None = None) -> Detection:
        hints = [h.lower() for h in (hints or [])]
        words = WORD.findall(text)
        if not words:
            return Detection(None, 0.0, [], "none")
        cands = self.candidates(text)
        top, p = cands[0]

        # Кириллица: fastText путает короткие русские фразы с украинскими/болгарскими.
        cyr = sum(1 for w in words if CYRILLIC.search(w))
        if cyr >= max(1, len(words) // 2) and top != "ru" and p < 0.9:
            letters = set("".join(words))
            if not letters & UK_LETTERS and not letters & BE_LETTERS:
                return Detection("ru", max(p, 0.6), cands, "rule")

        # Вьетнамский без диакритики.
        latin_words = [w.lower() for w in words if LATIN.match(w)]
        if top != "vi" and latin_words:
            share = sum(1 for w in latin_words if w in VI_ASCII) / len(latin_words)
            if share >= 0.45 and len(latin_words) >= 3:
                return Detection("vi", round(min(0.95, 0.5 + share / 2), 4), cands, "rule")

        # Подсказки клиента — при неуверенном fastText.
        if hints and p < 0.6:
            for code, _ in cands:
                if code in hints:
                    return Detection(code, p, cands, "hint")
        return Detection(top, p, cands, "fasttext")
