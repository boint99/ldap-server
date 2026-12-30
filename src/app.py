# -*- coding: utf-8 -*-
"""FastAPI app: tạo app, middleware (session + CORS), handler lỗi, lifespan, router.

Chạy: `uvicorn src.app:app --host 0.0.0.0 --port 5000`
Docs tương tác: `/docs` (Swagger UI) và `/redoc`.
"""
import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from src.api.routers import admin, auth, password
from src.core import database as db
from src.core.config import AppConfig
from src.core.security import APIError
from src.services import ldap_service

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def _warm_user_cache() -> None:
    """Nạp cache AD lúc khởi động + ghi nhật ký kết quả (non-fatal)."""
    count = ldap_service.refresh_cache()
    if count < 0:
        db.log_event("cache.refresh", actor="system", status="fail",
                     detail="không kết nối được AD khi khởi động")
    else:
        db.log_event("cache.refresh", actor="system", status="success",
                     detail=f"nạp cache lúc khởi động: {count} user")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Khởi tạo SQLite + ghi log khởi động
    db.init_db()
    db.log_event("system.startup", actor="system", status="info",
                 detail="Khởi động backend")
    # Nạp cache user AD trong thread nền (non-fatal, không block startup/serving)
    threading.Thread(target=_warm_user_cache, name="warm-user-cache",
                     daemon=True).start()
    # Khởi động APScheduler gửi email nhắc hết hạn (non-fatal)
    scheduler = None
    try:
        from src.jobs.scheduler import start_scheduler
        scheduler = start_scheduler()
    except Exception as exc:
        logger.warning("Không thể khởi động scheduler: %s", exc)
    try:
        yield
    finally:
        if scheduler:
            try:
                scheduler.shutdown(wait=False)
            except Exception:
                pass


app = FastAPI(
    title="PROJECT ACT — AD Password Reset",
    version="2.0.0",
    description="Self-service reset mật khẩu Active Directory (LDAPS). "
                "Backend FastAPI — xem /docs để thử trực tiếp API.",
    lifespan=lifespan,
)

# --- Middleware ---
# Session ký cookie (thay flask.session). HttpOnly luôn bật ở SessionMiddleware.
app.add_middleware(
    SessionMiddleware,
    secret_key=AppConfig.SECRET_KEY,
    max_age=AppConfig.SESSION_HOURS * 3600,
    same_site="lax",
    https_only=False,   # bật True khi chạy HTTPS trực tiếp
)
# CORS thêm SAU → nằm NGOÀI cùng (xử lý preflight + gắn header kể cả khi lỗi).
app.add_middleware(
    CORSMiddleware,
    allow_origins=AppConfig.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Exception handlers: giữ đúng hợp đồng {success, message} + HTTP status ---
@app.exception_handler(APIError)
async def _api_error_handler(request: Request, exc: APIError):
    body = {"success": False, "message": exc.message}
    if exc.extra:
        body.update(exc.extra)
    return JSONResponse(body, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError):
    # FE cũ dựa vào {success, message}; tránh trả body 422 mặc định của FastAPI.
    return JSONResponse({"success": False, "message": "Dữ liệu gửi lên không hợp lệ"},
                        status_code=400)


# --- Routers ---
app.include_router(password.router)
app.include_router(auth.router)
app.include_router(admin.router)


@app.get("/api/health", tags=["public"])
def health():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}
