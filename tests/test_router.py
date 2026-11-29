from pathlib import Path

import pytest

from app.config import Settings
from app.engines import ModelSpec
from app.router import Router, UnsupportedPair


def settings(**routes):
    s = Settings(
        models_dir=Path("."), lid_model=Path("."), redis_url="", threads=1, max_loaded=1, max_chars=100,
        max_texts=2, max_queue=1, queue_timeout=1, cache_ttl=1, anonymous_rpm=1, trusted_proxies=set(),
    )
    s.models = {
        "nllb": ModelSpec("nllb", "nllb", "x"),
        "vi-en": ModelSpec("vi-en", "marian", "x", ["vi"], ["en"]),
        "en-ru": ModelSpec("en-ru", "marian", "x", ["en"], ["ru"]),
    }
    s.routes = {k.replace("_", "-"): v for k, v in routes.items()}
    return s


def test_default_multilingual_route():
    st = Router(settings()).plan("vi", "ru")
    assert [(x.model, x.source, x.target) for x in st] == [("nllb", "vi", "ru")]


def test_pivot_route_from_config():
    st = Router(settings(vi_ru=[["vi-en", "en-ru"]])).plan("vi", "ru")
    assert [(x.model, x.source, x.target) for x in st] == [("vi-en", "vi", "en"), ("en-ru", "en", "ru")]


def test_unknown_model_in_route_falls_back():
    st = Router(settings(vi_ru=[["missing"]])).plan("vi", "ru")
    assert st[0].model == "nllb"


def test_unsupported_pair():
    with pytest.raises(UnsupportedPair):
        Router(settings()).plan("xx", "ru")
