"""Подготовка текста к переводу: ссылки и почта не переводятся, текст режется на предложения.

Нейросеть портит URL и почтовые адреса, поэтому они заменяются на метки `[1]`, `[2]`…,
которые модели переносят как есть, а после перевода возвращаются на место.
"""

from __future__ import annotations

import re

PROTECT = re.compile(r"https?://\S+|www\.\S+|[\w.+-]+@[\w-]+\.[\w.-]+")
SENTENCE = re.compile(r"(?<=[.!?。！？])\s+(?=\S)")
MARK = re.compile(r"\[(\d{1,3})\]")


def protect(text: str) -> tuple[str, list[str]]:
    kept: list[str] = []

    def repl(m: re.Match) -> str:
        value = m.group(0).rstrip(".,;:)")
        tail = m.group(0)[len(value):]
        kept.append(value)
        return f"[{len(kept)}]{tail}"

    return PROTECT.sub(repl, text), kept


def restore(text: str, kept: list[str]) -> str:
    def repl(m: re.Match) -> str:
        i = int(m.group(1))
        if not 0 < i <= len(kept):
            return m.group(0)
        # Модель иногда съедает пробел перед меткой: «посетите[1]» → «посетите https://…».
        before = text[m.start() - 1] if m.start() > 0 else " "
        return (" " if before.isalnum() else "") + kept[i - 1]

    out = MARK.sub(repl, text)
    # Если модель потеряла метку — допишем ссылку в конец, чтобы она не пропала.
    for value in kept:
        if value not in out:
            out = f"{out} {value}"
    return out


def split(text: str) -> list[tuple[str, str]]:
    """Абзацы и предложения: [(предложение, разделитель после него)]. Пустые строки сохраняются."""
    parts: list[tuple[str, str]] = []
    lines = text.split("\n")
    for li, line in enumerate(lines):
        sep_line = "\n" if li < len(lines) - 1 else ""
        sentences = [s for s in SENTENCE.split(line.strip()) if s]
        if not sentences:
            parts.append(("", sep_line))
            continue
        for si, s in enumerate(sentences):
            parts.append((s, " " if si < len(sentences) - 1 else sep_line))
    return parts


def join(parts: list[tuple[str, str]], translated: list[str]) -> str:
    it = iter(translated)
    return "".join((next(it) if s else "") + sep for s, sep in parts).strip()
