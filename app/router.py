"""Выбор модели под пару языков и сам перевод.

Маршрут пары — цепочка моделей из config/tlm.toml (`routes`), например
`"vi-ru" = ["m2m100_1.2B"]` или перевод через английский `"th-ru" = ["mul-en>en-ru"]`.
Без явного маршрута берётся первая многоязычная модель, которая знает оба языка.
Модели грузятся при первом запросе; в памяти держится не больше `max_loaded_models`.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass

from . import text as textmod
from .accents import Accenter, needs_accents
from .config import Settings
from .engines import M2M100_LANGS, NLLB_CODES, Engine, ModelSpec

log = logging.getLogger("tlm")


class UnsupportedPair(Exception):
    pass


@dataclass
class Step:
    model: str
    source: str
    target: str


class Router:
    def __init__(self, s: Settings):
        self.s = s
        self.loaded: OrderedDict[str, Engine] = OrderedDict()
        self.lock = threading.Lock()
        self._accenter: Accenter | None = None

    def accenter(self) -> Accenter | None:
        if self.s.vi_accents is None:
            return None
        with self.lock:
            if self._accenter is None:
                log.info("load vi accents model")
                self._accenter = Accenter(str(self.s.vi_accents), self.s.threads)
            return self._accenter

    # ---------- языки ----------

    def model_langs(self, spec: ModelSpec) -> tuple[set[str], set[str]]:
        if spec.engine == "marian":
            return set(spec.sources), set(spec.targets)
        langs = set(spec.sources) or (set(M2M100_LANGS) if spec.engine == "m2m100" else set(NLLB_CODES))
        return langs, set(spec.targets) or langs

    def languages(self) -> tuple[set[str], set[str]]:
        sources, targets = set(), set()
        for spec in self.s.models.values():
            a, b = self.model_langs(spec)
            sources |= a
            targets |= b
        return sources, targets

    # ---------- маршрут ----------

    def plan(self, source: str, target: str) -> list[Step]:
        for key in (f"{source}-{target}", f"*-{target}", f"{source}-*", "*-*"):
            for chain in self.s.routes.get(key, []):
                steps = self._steps(chain, source, target)
                if steps:
                    return steps
        for name, spec in self.s.models.items():
            a, b = self.model_langs(spec)
            if source in a and target in b:
                return [Step(name, source, target)]
        raise UnsupportedPair(f"{source}-{target}")

    def _steps(self, chain: list[str], source: str, target: str) -> list[Step] | None:
        """Цепочка из 1–2 моделей; промежуточный язык — английский."""
        langs = [source] + ["en"] * (len(chain) - 1) + [target]
        steps = []
        for i, name in enumerate(chain):
            spec = self.s.models.get(name)
            if spec is None:
                return None
            a, b = self.model_langs(spec)
            if langs[i] not in a or langs[i + 1] not in b:
                return None
            steps.append(Step(name, langs[i], langs[i + 1]))
        return steps

    # ---------- модели ----------

    def engine(self, name: str) -> Engine:
        with self.lock:
            if name in self.loaded:
                self.loaded.move_to_end(name)
                return self.loaded[name]
            while len(self.loaded) >= self.s.max_loaded:
                old, _ = self.loaded.popitem(last=False)
                log.info("unload model %s", old)
            log.info("load model %s", name)
            e = Engine(self.s.models[name], self.s.threads)
            self.loaded[name] = e
            return e

    # ---------- перевод ----------

    def translate(self, text: str, source: str, target: str) -> tuple[str, list[Step], str | None]:
        """Перевод. Третий элемент — исходный текст с восстановленной диакритикой (если восстанавливали)."""
        steps = self.plan(source, target)
        protected, kept = textmod.protect(text)
        restored = None
        if source == "vi" and needs_accents(protected):
            acc = self.accenter()
            if acc is not None:
                protected = acc.restore(protected)
                restored = textmod.restore(protected, kept)
        parts = textmod.split(protected)
        sentences = [s for s, _ in parts if s]
        for st in steps:
            sentences = self.engine(st.model).translate(sentences, st.source, st.target)
        return textmod.restore(textmod.join(parts, sentences), kept), steps, restored
