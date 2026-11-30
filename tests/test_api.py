"""API целиком: нужны модели (TLM_MODELS_DIR) и Redis (TLM_REDIS_URL); без них тесты пропускаются."""

import os

import pytest
from fastapi.testclient import TestClient

from .conftest import needs_lid, needs_models

pytestmark = [needs_models, needs_lid]

os.environ.setdefault("TLM_ANON_RPM", "1000")


@pytest.fixture(scope="module")
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_translate_unaccented_vietnamese(client):
    r = client.post("/v1/translate", json={"text": "Don hang cua ban dang duoc giao, vui long giu dien thoai."})
    assert r.status_code == 200
    res = r.json()["results"][0]
    assert res["source"] == "vi" and res["translated"]
    assert res["source_restored"].startswith("Đơn hàng")
    assert "заказ" in res["text"].lower()
    assert "X-RateLimit-Limit" in r.headers


def test_link_survives(client):
    r = client.post("/v1/translate", json={"text": "Chi tiết https://kmttqg.vietrade.gov.vn ."})
    assert "https://kmttqg.vietrade.gov.vn" in r.json()["results"][0]["text"]


def test_russian_not_translated_and_batch(client):
    r = client.post("/v1/translate", json={"texts": ["Ваш код 1234", "Hello"], "target": "ru"})
    a, b = r.json()["results"]
    assert not a["translated"] and a["text"] == "Ваш код 1234"
    assert b["translated"]


def test_cache_hit(client):
    body = {"text": "Your parcel has arrived.", "source": "en"}
    client.post("/v1/translate", json=body)
    assert client.post("/v1/translate", json=body).json()["results"][0]["cached"] is True


def test_errors_are_localized(client):
    r = client.post("/v1/translate", json={"text": "x", "target": "zz"}, headers={"Accept-Language": "ru"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_language"
    assert "Неизвестный код языка" in r.json()["error"]["message"]
    r = client.post("/v1/translate", json={}, headers={"Accept-Language": "vi"})
    assert r.json()["error"]["code"] == "text_required" and "Cần truyền" in r.json()["error"]["message"]
    assert client.post("/v1/translate", json={"text": "a"}, headers={"X-API-Key": "nope"}).status_code == 401
    assert client.post("/v1/translate", json={"text": "a" * 5000}).status_code == 413


def test_rate_limit(client):
    from app.main import S
    old = S.settings.anonymous_rpm
    S.settings.anonymous_rpm = 2
    S.settings.trusted_proxies.add("testclient")  # иначе X-Real-IP не учитывается
    try:
        import uuid
        hdr = {"X-Real-IP": f"198.51.100.{uuid.uuid4().int % 250}"}
        codes = [client.get("/v1/detect", params={"q": "hello there"}, headers=hdr).status_code for _ in range(4)]
    finally:
        S.settings.anonymous_rpm = old
    assert codes[:2] == [200, 200] and codes[-1] == 429


def test_overload_returns_503(client):
    from app.main import S
    S.waiting = S.settings.max_queue
    try:
        r = client.post("/v1/translate", json={"text": "Một văn bản mới chưa có trong bộ nhớ đệm 777."})
    finally:
        S.waiting = 0
    assert r.status_code == 503 and r.headers["Retry-After"] == "5"


def test_languages_and_health(client):
    langs = client.get("/v1/languages", params={"ui": "ru"}).json()
    assert {"code": "vi", "name": "вьетнамский"} in langs["sources"]
    h = client.get("/v1/health").json()
    assert h["status"] == "ok" and "nllb-600m" in h["models_loaded"]


def test_docs_routes(client):
    assert client.get("/v1/openapi.json").json()["info"]["title"] == "TLM API"
    for path in ("/v1/docs", "/v1/redoc"):
        r = client.get(path)
        assert r.status_code == 200 and "/v1/openapi.json" in r.text
    for short, target in (("/docs", "/v1/docs"), ("/swagger", "/v1/docs"), ("/redoc", "/v1/redoc"), ("/openapi.json", "/v1/openapi.json")):
        r = client.get(short, follow_redirects=False)
        assert r.status_code == 308 and r.headers["location"] == target
