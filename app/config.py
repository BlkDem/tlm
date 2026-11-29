"""Настройки: файл config/tlm.toml + переменные окружения TLM_*.

Ключи доступа — отдельный файл (TLM_KEYS, по умолчанию config/keys.toml, в .gitignore):

    [keys.autoban]
    sha256 = "<sha256 ключа в hex>"   # сам ключ на сервере не хранится
    rpm = 120

Ключ генерируется командой `python -m app.keys new <имя> [rpm]`.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .engines import ModelSpec

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class ApiKey:
    name: str
    sha256: str
    rpm: int


@dataclass
class Settings:
    models_dir: Path
    lid_model: Path
    redis_url: str
    threads: int
    max_loaded: int
    max_chars: int
    max_texts: int
    max_queue: int
    queue_timeout: float
    cache_ttl: int
    anonymous_rpm: int
    trusted_proxies: set[str]
    vi_accents: Path | None = None
    models: dict[str, ModelSpec] = field(default_factory=dict)
    routes: dict[str, list[list[str]]] = field(default_factory=dict)
    keys: dict[str, ApiKey] = field(default_factory=dict)  # sha256 -> ключ


def _env(name: str, default):
    v = os.environ.get(name)
    if v is None:
        return default
    return type(default)(v) if not isinstance(default, Path) else Path(v)


def load() -> Settings:
    cfg_path = Path(os.environ.get("TLM_CONFIG", ROOT / "config" / "tlm.toml"))
    with open(cfg_path, "rb") as f:
        cfg = tomllib.load(f)
    svc, lim = cfg.get("service", {}), cfg.get("limits", {})

    s = Settings(
        models_dir=_env("TLM_MODELS_DIR", Path(svc.get("models_dir", ROOT / "models"))),
        lid_model=_env("TLM_LID_MODEL", Path(svc.get("lid_model", ROOT / "models" / "lid.176.ftz"))),
        redis_url=_env("TLM_REDIS_URL", svc.get("redis_url", "redis://127.0.0.1:6379/5")),
        threads=_env("TLM_THREADS", int(svc.get("threads", 2))),
        max_loaded=_env("TLM_MAX_LOADED", int(svc.get("max_loaded_models", 2))),
        max_chars=int(lim.get("max_chars", 2000)),
        max_texts=int(lim.get("max_texts", 16)),
        max_queue=int(lim.get("max_queue", 16)),
        queue_timeout=float(lim.get("queue_timeout_seconds", 20)),
        cache_ttl=int(svc.get("cache_ttl_seconds", 7 * 86400)),
        anonymous_rpm=_env("TLM_ANON_RPM", int(lim.get("anonymous_rpm", 20))),
        trusted_proxies=set(svc.get("trusted_proxies", ["127.0.0.1", "::1"])),
    )
    acc = cfg.get("accents", {}).get("vi")
    if acc:
        p = Path(acc)
        p = p if p.is_absolute() else s.models_dir / p
        s.vi_accents = p if (p / "model.onnx").exists() else None
    for name, m in cfg.get("models", {}).items():
        path = Path(m.get("path", name))
        full = path if path.is_absolute() else s.models_dir / path
        if not (full / "model.bin").exists():
            continue  # модели нет на этой машине — маршруты её пропустят
        s.models[name] = ModelSpec(
            name=name, engine=m["engine"], path=str(full),
            sources=list(m.get("sources", [])), targets=list(m.get("targets", [])), beam=int(m.get("beam", 2)),
        )
    for pair, chains in cfg.get("routes", {}).items():
        s.routes[pair] = [c.split(">") if isinstance(c, str) else list(c) for c in chains]

    keys_path = Path(os.environ.get("TLM_KEYS", ROOT / "config" / "keys.toml"))
    if keys_path.exists():
        with open(keys_path, "rb") as f:
            for name, k in tomllib.load(f).get("keys", {}).items():
                s.keys[k["sha256"].lower()] = ApiKey(name=name, sha256=k["sha256"].lower(), rpm=int(k.get("rpm", 60)))
    return s
