"""Лимит запросов в минуту (RPM) и кэш переводов — в Redis.

Счётчик — фиксированное окно в минуту: INCR + EXPIRE, одна операция на запрос.
Если Redis недоступен, лимит считается в памяти процесса (сервис один), кэш выключается —
API продолжает работать.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass

import redis.asyncio as aioredis

log = logging.getLogger("tlm")


@dataclass
class Quota:
    limit: int
    remaining: int
    reset: int  # секунд до сброса окна

    @property
    def exceeded(self) -> bool:
        return self.remaining < 0


class Store:
    def __init__(self, url: str, cache_ttl: int):
        self.r = aioredis.from_url(url, socket_timeout=0.3, socket_connect_timeout=0.3)
        self.ttl = cache_ttl
        self.mem: dict[str, tuple[int, int]] = {}

    async def hit(self, who: str, rpm: int) -> Quota:
        now = time.time()
        window = int(now // 60)
        reset = 60 - int(now % 60)
        key = f"tlm:rl:{who}:{window}"
        try:
            pipe = self.r.pipeline()
            pipe.incr(key)
            pipe.expire(key, 61)
            count = (await pipe.execute())[0]
        except Exception as e:  # noqa: BLE001 — Redis упал: считаем в памяти
            log.warning("redis rate limit unavailable: %s", e)
            w, c = self.mem.get(who, (window, 0))
            count = c + 1 if w == window else 1
            self.mem[who] = (window, count)
            if len(self.mem) > 50_000:
                self.mem = {k: v for k, v in self.mem.items() if v[0] == window}
        return Quota(limit=rpm, remaining=rpm - count, reset=reset)

    @staticmethod
    def _key(model: str, source: str, target: str, text: str) -> str:
        return "tlm:tr:" + hashlib.sha256(f"{model}|{source}|{target}|{text}".encode()).hexdigest()

    async def cached(self, model: str, source: str, target: str, text: str) -> str | None:
        try:
            v = await self.r.get(self._key(model, source, target, text))
            return v.decode() if v else None
        except Exception:  # noqa: BLE001
            return None

    async def remember(self, model: str, source: str, target: str, text: str, translation: str) -> None:
        try:
            await self.r.set(self._key(model, source, target, text), translation, ex=self.ttl)
        except Exception:  # noqa: BLE001
            pass

    async def ping(self) -> bool:
        try:
            return bool(await self.r.ping())
        except Exception:  # noqa: BLE001
            return False
