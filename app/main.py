"""TLM API — перевод текста на нужный язык с автоопределением исходного.

Публичный: CORS открыт, без ключа — анонимный лимит по IP, с ключом — свой RPM.
Тексты не логируются и не хранятся (кроме кэша переводов в Redis на TTL).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import config, i18n
from .detect import Detector
from .limits import Quota, Store
from .router import Router, UnsupportedPair

VERSION = "1.0.0"
log = logging.getLogger("tlm")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


class ApiError(Exception):
    def __init__(self, status: int, error: str, headers: dict | None = None, **params):
        self.status, self.code, self.headers, self.params = status, error, headers or {}, params


class State:
    settings: config.Settings
    router: Router
    detector: Detector
    store: Store
    slots: asyncio.Semaphore
    waiting = 0


S = State()


@asynccontextmanager
async def lifespan(app: FastAPI):
    S.settings = config.load()
    S.detector = Detector(str(S.settings.lid_model))
    S.router = Router(S.settings)
    S.store = Store(S.settings.redis_url, S.settings.cache_ttl)
    # Одна модель переводит за раз (CTranslate2 сам занимает все потоки) — остальные ждут в очереди.
    S.slots = asyncio.Semaphore(1)
    for name in config_preload():
        await run_in_threadpool(S.router.engine, name)
    # Модель диакритики тоже сразу: иначе первый вьетнамский текст без диакритики ждёт загрузку (~8 с).
    await run_in_threadpool(S.router.accenter)
    log.info("tlm-api %s ready: %d models configured, %d keys", VERSION, len(S.settings.models), len(S.settings.keys))
    yield


def config_preload() -> list[str]:
    """Модель основного маршрута грузим сразу, чтобы первый запрос не ждал загрузку."""
    try:
        return list(dict.fromkeys(st.model for st in S.router.plan("vi", "ru")))
    except UnsupportedPair:
        return []


app = FastAPI(
    title="TLM API",
    version=VERSION,
    summary="Перевод текста с автоопределением языка",
    docs_url=None,  # свои /v1/docs и /v1/redoc ниже — с закреплёнными версиями скриптов
    redoc_url=None,
    openapi_url="/v1/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After"],
    max_age=86400,
)


# ---------------------------------------------------------------- ошибки


@app.exception_handler(ApiError)
async def api_error(request: Request, e: ApiError):
    lang = i18n.ui_lang(request.headers.get("accept-language"), request.query_params.get("ui"))
    return JSONResponse(
        {"error": {"code": e.code, "message": i18n.message(e.code, lang, **e.params)}},
        status_code=e.status, headers=e.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, e: RequestValidationError):
    lang = i18n.ui_lang(request.headers.get("accept-language"), request.query_params.get("ui"))
    details = [{"field": ".".join(str(p) for p in err["loc"][1:]), "problem": err["type"]} for err in e.errors()]
    return JSONResponse(
        {"error": {"code": "invalid_request", "message": i18n.message("invalid_request", lang), "details": details}},
        status_code=422,
    )


@app.exception_handler(404)
async def not_found(request: Request, e):
    lang = i18n.ui_lang(request.headers.get("accept-language"), request.query_params.get("ui"))
    return JSONResponse({"error": {"code": "not_found", "message": i18n.message("not_found", lang)}}, status_code=404)


# ---------------------------------------------------------------- клиент и лимиты


class Client:
    def __init__(self, who: str, key: str | None, quota: Quota, lang: str):
        self.who, self.key, self.quota, self.lang = who, key, quota, lang

    def headers(self) -> dict:
        q = self.quota
        return {
            "X-RateLimit-Limit": str(q.limit),
            "X-RateLimit-Remaining": str(max(q.remaining, 0)),
            "X-RateLimit-Reset": str(q.reset),
        }


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "?"
    if peer in S.settings.trusted_proxies:
        return request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", peer).split(",")[0].strip()
    return peer


def api_key(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-api-key") or request.query_params.get("key")


async def limited(request: Request, cost: int = 1) -> Client:
    lang = i18n.ui_lang(request.headers.get("accept-language"), request.query_params.get("ui"))
    raw = api_key(request)
    if raw:
        k = S.settings.keys.get(hashlib.sha256(raw.encode()).hexdigest())
        if k is None:
            raise ApiError(401, "invalid_key")
        who, rpm, name = f"key:{k.name}", k.rpm, k.name
    else:
        who, rpm, name = f"ip:{client_ip(request)}", S.settings.anonymous_rpm, None
    quota = None
    for _ in range(max(cost, 1)):
        quota = await S.store.hit(who, rpm)
    c = Client(who, name, quota, lang)
    if quota.exceeded:
        raise ApiError(429, "rate_limited", headers={**c.headers(), "Retry-After": str(quota.reset)}, reset=quota.reset)
    request.state.client = c
    return c


async def rate_limit(request: Request) -> Client:
    return await limited(request)


# ---------------------------------------------------------------- модели запросов


class TranslateIn(BaseModel):
    text: str | None = Field(None, description="Один текст")
    texts: list[str] | None = Field(None, description="Несколько текстов (пакет)")
    source: str = Field("auto", description="Код языка (ISO 639-1) или auto")
    target: str = Field("ru", description="Код языка перевода (ISO 639-1)")
    hints: list[str] = Field(default_factory=list, description="Вероятные языки текста — помогают автоопределению")


class DetectIn(BaseModel):
    text: str
    hints: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- перевод


async def translate_one(text: str, source: str, target: str, hints: list[str]) -> dict:
    item: dict = {"original_length": len(text)}
    det = None
    if source == "auto":
        det = S.detector.detect(text, hints)
        item["detected"] = {
            "lang": det.lang, "confidence": det.confidence, "method": det.method,
            "candidates": [{"lang": l, "p": p} for l, p in det.candidates[:3]],
        }
        src = det.lang
    else:
        src = source
    item["source"] = src
    if not src or src == target or not text.strip():
        return {**item, "text": text, "translated": False}
    try:
        steps = S.router.plan(src, target)
    except UnsupportedPair:
        return {**item, "text": text, "translated": False, "error": "unsupported_pair"}
    model = ">".join(st.model for st in steps)
    item["model"] = model

    cached = await S.store.cached(model, src, target, text)
    if cached is not None:
        return {**item, "text": cached, "translated": True, "cached": True}

    if S.waiting >= S.settings.max_queue:
        raise ApiError(503, "overloaded", headers={"Retry-After": "5"})
    S.waiting += 1
    try:
        await asyncio.wait_for(S.slots.acquire(), timeout=S.settings.queue_timeout)
    except asyncio.TimeoutError:
        raise ApiError(503, "overloaded", headers={"Retry-After": "5"}) from None
    finally:
        S.waiting -= 1
    try:
        translated, _, restored = await run_in_threadpool(S.router.translate, text, src, target)
    finally:
        S.slots.release()
    if restored is not None:
        item["source_restored"] = restored
    await S.store.remember(model, src, target, text, translated)
    return {**item, "text": translated, "translated": True, "cached": False}


def check_lang(code: str, auto_ok: bool) -> str:
    code = code.strip().lower()
    if auto_ok and code == "auto":
        return code
    if not i18n.known(code):
        raise ApiError(422, "unknown_language", code=code)
    return code


async def do_translate(request: Request, body: TranslateIn) -> JSONResponse:
    texts = body.texts if body.texts is not None else ([body.text] if body.text is not None else None)
    if not texts:
        raise ApiError(422, "text_required")
    if len(texts) > S.settings.max_texts:
        raise ApiError(422, "too_many_texts", max=S.settings.max_texts)
    if any(len(t) > S.settings.max_chars for t in texts):
        raise ApiError(413, "text_too_long", max=S.settings.max_chars)
    source, target = check_lang(body.source, True), check_lang(body.target, False)
    hints = [h.strip().lower() for h in body.hints if h.strip()][:5]
    c = await limited(request, cost=len(texts))

    started = time.perf_counter()
    results = [await translate_one(t, source, target, hints) for t in texts]
    took = round((time.perf_counter() - started) * 1000)
    log.info("translate who=%s n=%d chars=%d target=%s %dms", c.who, len(texts), sum(map(len, texts)), target, took)
    if body.texts is None and results[0].get("error") == "unsupported_pair":
        raise ApiError(422, "unsupported_pair", pair=f"{results[0]['source']}-{target}")
    return JSONResponse({"target": target, "results": results, "took_ms": took}, headers=c.headers())


@app.post("/v1/translate", tags=["translate"], summary="Перевести текст или пакет текстов")
async def translate_post(request: Request, body: TranslateIn):
    return await do_translate(request, body)


@app.get("/v1/translate", tags=["translate"], summary="Перевести текст (GET, для простых вызовов)")
async def translate_get(
    request: Request,
    q: str = Query(..., description="Текст"),
    source: str = Query("auto"),
    target: str = Query("ru"),
    hints: str = Query("", description="Вероятные языки через запятую: vi,ru"),
):
    return await do_translate(request, TranslateIn(text=q, source=source, target=target, hints=hints.split(",") if hints else []))


# ---------------------------------------------------------------- определение языка


def detect_payload(text: str, hints: list[str], ui: str) -> dict:
    if len(text) > S.settings.max_chars:
        raise ApiError(413, "text_too_long", max=S.settings.max_chars)
    d = S.detector.detect(text, [h.lower() for h in hints][:5])
    return {
        "lang": d.lang,
        "name": i18n.language_name(d.lang, ui) if d.lang else None,
        "confidence": d.confidence,
        "method": d.method,
        "candidates": [{"lang": l, "name": i18n.language_name(l, ui), "p": p} for l, p in d.candidates],
    }


@app.post("/v1/detect", tags=["detect"], summary="Определить язык текста")
async def detect_post(body: DetectIn, c: Client = Depends(rate_limit)):
    return JSONResponse(detect_payload(body.text, body.hints, c.lang), headers=c.headers())


@app.get("/v1/detect", tags=["detect"], summary="Определить язык текста (GET)")
async def detect_get(q: str = Query(...), hints: str = Query(""), c: Client = Depends(rate_limit)):
    return JSONResponse(detect_payload(q, hints.split(",") if hints else [], c.lang), headers=c.headers())


# ---------------------------------------------------------------- справка


@app.get("/v1/languages", tags=["info"], summary="Поддерживаемые языки")
async def languages(request: Request, ui: str | None = Query(None, description="Язык названий: en, ru, vi")):
    lang = i18n.ui_lang(request.headers.get("accept-language"), ui)
    sources, targets = S.router.languages()
    fmt = lambda codes: [{"code": c, "name": i18n.language_name(c, lang)} for c in sorted(codes)]  # noqa: E731
    return {"ui": lang, "sources": fmt(sources), "targets": fmt(targets), "auto_detect": True}


@app.get("/v1/health", tags=["info"], summary="Состояние сервиса")
async def health():
    return {
        "status": "ok",
        "version": VERSION,
        "models_loaded": list(S.router.loaded),
        "queue": S.waiting,
        "redis": await S.store.ping(),
    }


# ---------------------------------------------------------------- документация

OPENAPI_URL = "/v1/openapi.json"
SWAGGER_UI = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14"
REDOC_JS = "https://cdn.jsdelivr.net/npm/redoc@2.1.5/bundles/redoc.standalone.js"


@app.get("/v1/docs", include_in_schema=False)
async def swagger_ui():
    return get_swagger_ui_html(
        openapi_url=OPENAPI_URL, title="TLM API — Swagger",
        swagger_js_url=f"{SWAGGER_UI}/swagger-ui-bundle.js", swagger_css_url=f"{SWAGGER_UI}/swagger-ui.css",
        swagger_ui_parameters={"defaultModelsExpandDepth": 0, "tryItOutEnabled": True, "displayRequestDuration": True},
    )


@app.get("/v1/redoc", include_in_schema=False)
async def redoc():
    return get_redoc_html(openapi_url=OPENAPI_URL, title="TLM API — ReDoc", redoc_js_url=REDOC_JS)


@app.get("/docs", include_in_schema=False)
@app.get("/swagger", include_in_schema=False)
async def docs_redirect():
    return RedirectResponse("/v1/docs", status_code=308)


@app.get("/redoc", include_in_schema=False)
async def redoc_redirect():
    return RedirectResponse("/v1/redoc", status_code=308)


@app.get("/openapi.json", include_in_schema=False)
async def openapi_redirect():
    return RedirectResponse(OPENAPI_URL, status_code=308)


@app.get("/", include_in_schema=False)
async def root():
    return {
        "name": "TLM API",
        "version": VERSION,
        "docs": "/v1/docs",
        "redoc": "/v1/redoc",
        "openapi": OPENAPI_URL,
        "endpoints": ["/v1/translate", "/v1/detect", "/v1/languages", "/v1/health"],
    }
