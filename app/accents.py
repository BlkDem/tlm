"""Восстановление вьетнамской диакритики перед переводом.

Вьетнамские SMS часто пишут без диакритики («Ma OTP cua ban la 482913») — так дешевле.
Без неё модели перевода выдают бред. Модель peterhung/vietnamese-accent-marker-xlm-roberta
(Apache-2.0, XLM-RoBERTa, ONNX int8) для каждого слова предсказывает тег вида `a-ắ`.
"""

from __future__ import annotations

import os
import re
import threading

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

VI_DIACRITIC = re.compile(
    "[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE
)
WORD = re.compile(r"[A-Za-zÀ-ỹĐđ]+")
MAX_TOKENS = 500


def needs_accents(text: str) -> bool:
    """Текст на вьетнамском почти без диакритики: доля слов с диакритикой меньше 20%."""
    words = WORD.findall(text)
    if len(words) < 2:
        return False
    accented = sum(1 for w in words if VI_DIACRITIC.search(w))
    return accented / len(words) < 0.2


class Accenter:
    def __init__(self, path: str, threads: int):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(os.path.join(path, "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(os.path.join(path, "tokenizer.json"))
        with open(os.path.join(path, "selected_tags_names.txt"), encoding="utf-8") as f:
            self.tags = [line.strip() for line in f if line.strip()]
        self.lock = threading.Lock()

    def restore(self, text: str) -> str:
        return "\n".join(self._line(line) for line in text.split("\n"))

    def _line(self, line: str) -> str:
        words = line.split()
        if not words:
            return line
        enc = self.tokenizer.encode(words, is_pretokenized=True)
        ids = enc.ids[:MAX_TOKENS]
        word_ids = enc.word_ids[:MAX_TOKENS]
        with self.lock:
            logits = self.session.run(None, {
                "input_ids": np.array([ids], dtype=np.int64),
                "attention_mask": np.ones((1, len(ids)), dtype=np.int64),
            })[0][0]
        preds = logits.argmax(axis=-1)
        per_word: dict[int, list[int]] = {}
        for pos, w in enumerate(word_ids):
            if w is not None:
                per_word.setdefault(w, []).append(int(preds[pos]))
        alpha = [w for w in words if WORD.fullmatch(w.strip(".,:;!?()[]\"'"))]
        caps_line = bool(alpha) and sum(1 for w in alpha if w.isupper()) / len(alpha) > 0.6
        out = []
        for i, word in enumerate(words):
            out.append(self._apply(word, per_word.get(i, []), caps_line))
        return " ".join(out)

    def _apply(self, word: str, tag_ids: list[int], caps_line: bool) -> str:
        if VI_DIACRITIC.search(word):
            return word  # уже с диакритикой
        if word.isupper() and len(word) > 1 and not caps_line:
            return word  # аббревиатура (OTP, ATM, VND) в обычном тексте
        lower = word.lower()
        for t in dict.fromkeys(tag_ids):
            raw, _, accented = self.tags[t].partition("-")
            if raw and raw in lower:
                new = lower.replace(raw, accented, 1)
                # Вернуть регистр: ВСЕ ЗАГЛАВНЫЕ или Первая заглавная.
                if word.isupper() and len(word) > 1:
                    return new.upper()
                if word[0].isupper():
                    return new[0].upper() + new[1:]
                return new
        return word
