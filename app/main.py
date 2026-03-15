from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.api.web_assistant import router as web_assistant_router
from app.api.routes.analyze import router as analyze_router
from app.api.routes.blessings import router as blessings_router
from app.api.routes.devices import router as devices_router
from app.api.routes.family import router as family_router
from app.api.routes.memory import router as memory_router
from app.api.routes.mobile import router as mobile_router
from app.api.routes.profiler import router as profiler_router
from app.api.routes.tracker import router as tracker_router
from app.api.routes.users import router as users_router
from app.api.routes.verifier import router as verifier_router
from app.core.config import get_settings
from app.core.rate_limiter import FixedWindowRateLimiter
from app.core.structured_logger import log_event
from app.routers.input.browser import router as browser_input_router
from app.routers.input.line import router as line_input_router
from app.routers.input.web import router as web_input_router

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """應用程式生命週期：啟動時建立 DB 資料表 + 啟動每日祝福排程。"""
    from app.db.database import create_all_tables
    create_all_tables()
    log_event("startup", message="Database tables ensured", db_url=settings.resolved_database_url)

    # 每日安心祝福排程
    if settings.FEATURE_DAILY_BLESSING:
        from app.services.blessing_scheduler import start_blessing_scheduler
        start_blessing_scheduler(send_hour=settings.BLESSING_SEND_HOUR)

    yield

    # shutdown
    if settings.FEATURE_DAILY_BLESSING:
        from app.services.blessing_scheduler import stop_blessing_scheduler
        stop_blessing_scheduler()


app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    lifespan=lifespan,
    description=(
        "LifeShield AI 共用後端 API。\n\n"
        "Android App 與 Web 前端共用相同端點：\n"
        "- `POST /analyze/text` — 文字風險分析\n"
        "- `POST /analyze/image` — 圖片 OCR + 風險分析\n"
        "- `POST /analyze/audio` — 語音分析（開發中）\n"
        "- `POST /generate/elder-card` — 長輩圖生成（開發中）\n"
        "- `GET /health` — 健康檢查\n"
    ),
)

_rate_limiter = FixedWindowRateLimiter(
    max_requests=settings.resolved_rate_limit_per_min,
    window_sec=60,
)

# ── CORS ─────────────────────────────────────────────────────────────────────
# 設定方式（.env）：
#   CORS_ALLOW_ALL_ORIGINS=true   → 允許所有 origin，適合 tunnel / 開發測試
#   CORS_ALLOWED_ORIGINS=https://your-domain.com,...  → 正式部署白名單
#   CORS_ALLOW_ORIGIN_REGEX=^https://.*\.yourdomain\.com$  → 自訂 regex
#
# 注意：CORS_ALLOW_ALL_ORIGINS=true 時 allow_credentials 會關閉（瀏覽器限制）。
#       Android 原生 App（Retrofit / OkHttp）不帶 Origin header，CORS 不適用。
# ─────────────────────────────────────────────────────────────────────────────
if settings.CORS_ALLOW_ALL_ORIGINS:
    # 開發 / tunnel 模式：允許所有來源
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,   # allow_origins=* 時不可設 True
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    # 正式 / 限制模式：使用 CORS_ALLOWED_ORIGINS + CORS_ALLOW_ORIGIN_REGEX
    _explicit_origins = [
        o for o in settings.resolved_cors_allowed_origins
        if not o.startswith("chrome-extension")  # wildcard 形式不能放 allow_origins
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_explicit_origins,
        allow_origin_regex=settings.resolved_cors_allow_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def _rate_limit_middleware(request: Request, call_next):
    # 健康檢查直接放行
    if request.url.path == "/health":
        return await call_next(request)

    # CORS 預檢請求直接放行，不做 rate limit
    if request.method == "OPTIONS":
        return await call_next(request)

    client_ip = (request.client.host if request.client else "unknown") or "unknown"

    if not _rate_limiter.allow(client_ip):
        return JSONResponse(
            status_code=429,
            content={
                "detail": "rate_limit_exceeded",
                "max_per_minute": settings.resolved_rate_limit_per_min,
            },
        )

    start = perf_counter()
    response = await call_next(request)
    latency_ms = round((perf_counter() - start) * 1000.0, 3)

    log_event(
        "http_request",
        path=request.url.path,
        method=request.method,
        status_code=response.status_code,
        latency_ms=latency_ms,
        client_ip=client_ip,
    )
    return response


app.include_router(analyze_router)
app.include_router(memory_router)
app.include_router(profiler_router)
app.include_router(tracker_router)
app.include_router(verifier_router)
app.include_router(web_assistant_router)
app.include_router(line_input_router)
app.include_router(browser_input_router)
app.include_router(web_input_router)
# 共用 API（Android App + Web 前端）
app.include_router(mobile_router)
# 使用者與家人管理
app.include_router(users_router)
app.include_router(family_router)
# 每日安心祝福 + 裝置 Token 管理
app.include_router(blessings_router)
app.include_router(devices_router)


@app.get("/health")
def health() -> dict:
    """健康檢查（相容舊格式 + Android 統一格式）。"""
    return {
        "success": True,
        "message": "LifeShield AI backend is running",
        # 保留舊欄位，不破壞既有串接
        "status": "ok",
        "app": settings.app_name,
    }