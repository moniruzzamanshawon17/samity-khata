import httpx
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.exceptions import register_error_handlers
from app.core.logging import add_request_context, configure_logging, init_sentry
from app.core.security_headers import add_security_headers
from app.db.session import SessionDep
from app.modules.audit.controllers import router as audit_router
from app.modules.auth.controllers import router as auth_router
from app.modules.bylaws.controllers import router as bylaws_router
from app.modules.chat.controllers import router as chat_router
from app.modules.dashboard.controllers import router as dashboard_router
from app.modules.imports.controllers import router as imports_router
from app.modules.loans.controllers import router as loans_router
from app.modules.members.controllers import router as members_router
from app.modules.payments.controllers import router as payments_router
from app.modules.payments.test_checkout import router as test_checkout_router
from app.modules.reminders.controllers import router as reminders_router
from app.modules.reports.controllers import router as reports_router
from app.modules.samities.controllers import router as samities_router
from app.modules.transactions.controllers import balance_router
from app.modules.transactions.controllers import router as transactions_router
from app.modules.users.controllers import router as users_router

API_PREFIX = "/api/v1"

settings = get_settings()

configure_logging(json_logs=settings.APP_ENV != "development", level="DEBUG" if settings.DEBUG else "INFO")
init_sentry(settings.SENTRY_DSN, settings.APP_ENV)

app = FastAPI(title=settings.APP_NAME)
add_request_context(app)
# HSTS only where cookies are Secure, i.e. HTTPS deployments (not local http dev).
add_security_headers(app, hsts=settings.COOKIE_SECURE)

if settings.cors_origins:
    # Only listed origins may call the API from a browser, with the refresh cookie.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )

app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(users_router, prefix=API_PREFIX)
app.include_router(samities_router, prefix=API_PREFIX)
app.include_router(members_router, prefix=API_PREFIX)
app.include_router(balance_router, prefix=API_PREFIX)
app.include_router(transactions_router, prefix=API_PREFIX)
app.include_router(loans_router, prefix=API_PREFIX)
app.include_router(bylaws_router, prefix=API_PREFIX)
app.include_router(chat_router, prefix=API_PREFIX)
app.include_router(audit_router, prefix=API_PREFIX)
app.include_router(dashboard_router, prefix=API_PREFIX)
app.include_router(reports_router, prefix=API_PREFIX)
app.include_router(imports_router, prefix=API_PREFIX)
app.include_router(reminders_router, prefix=API_PREFIX)
app.include_router(payments_router, prefix=API_PREFIX)
app.include_router(test_checkout_router, prefix=API_PREFIX)  # 404 unless PAYMENT_PROVIDER=fake

register_error_handlers(app)


@app.get("/")
async def home(settings: Settings = Depends(get_settings)):
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "message": "Hello, Welcome to the Samity Khata",
    }


@app.get("/health")
async def get_health(settings: Settings = Depends(get_settings)):
    return {"status": "ok", "app": settings.APP_NAME}


@app.get("/health/ready", responses={503: {"description": "A dependency is down"}})
async def get_readiness(session: SessionDep, settings: Settings = Depends(get_settings)) -> JSONResponse:
    """Readiness: can this instance serve real traffic? Checks the database and
    the embedding service. /health stays a cheap liveness check."""
    checks: dict[str, str] = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "down"
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{settings.EMBEDDING_URL.rstrip('/')}/health")
        checks["embeddings"] = "ok" if r.status_code == 200 else "down"
    except httpx.HTTPError:
        checks["embeddings"] = "down"
    ready = all(v == "ok" for v in checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ok" if ready else "degraded", "checks": checks},
    )
