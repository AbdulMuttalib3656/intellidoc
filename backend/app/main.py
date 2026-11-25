"""
App entrypoint.

    uvicorn app.main:app --reload
"""
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import admin, auth, chat, documents, search
from app.core.config import settings
from app.core.logging_config import configure_logging, get_logger
from app.db.session import engine

configure_logging()
logger = get_logger(__name__)

VERSION = "2.0.0"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app.services.ingestion import recover_interrupted_documents

    try:
        n = recover_interrupted_documents()
        if n:
            logger.warning("Marked %d interrupted document(s) as failed", n)
    except Exception:  # noqa: BLE001 - e.g. migrations not run yet; don't block startup
        logger.exception("Startup recovery skipped")
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Ask questions about your spreadsheets and PDFs. Answers are grounded in, and cite, your own files.",
    version=VERSION,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID", "Content-Disposition"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path != "/api/health":
        logger.info("%s %s %s -> %d (%.1fms)", request_id, request.method, request.url.path, response.status_code, ms)
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    errors = exc.errors()
    first = errors[0] if errors else {}
    field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "request"
    msg = str(first.get("msg", "Invalid value")).removeprefix("Value error, ")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": f"{field}: {msg}", "errors": [{k: e.get(k) for k in ("loc", "msg", "type")} for e in errors]},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, _exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Something went wrong on our side. Please try again."},
    )


for module in (auth, admin, documents, chat, search):
    app.include_router(module.router, prefix=settings.API_V1_PREFIX)


@app.get("/api/health", tags=["health"])
def health_check():
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={"status": "ok" if db_ok else "degraded", "database": db_ok, "llm": settings.llm_enabled, "version": VERSION},
    )


@app.get("/", tags=["health"])
def root():
    return {"name": settings.APP_NAME, "docs": "/api/docs"}
