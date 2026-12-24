from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import (
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
    TimeoutError,
)

from app.api.finance import router as finance_router
from app.api.integrations import router as integrations_router
from app.api.licences import router as licence_router
from app.api.management import router as management_router
from app.api.routes import DB, router
from app.auth import router as auth_router

app = FastAPI(
    title="SubLedger",
    version="0.3.0",
    description="Local directory. Exchange a one-time code for a bearer session.",
)
app.include_router(router)
app.include_router(auth_router)
app.include_router(management_router)
app.include_router(finance_router)
app.include_router(licence_router)
app.include_router(integrations_router)


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    if isinstance(exc, (OperationalError, InterfaceError, TimeoutError)):
        return JSONResponse({"detail": "Database unavailable"}, status_code=503)
    return JSONResponse({"detail": "Database error"}, status_code=500)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready(db: DB) -> dict[str, str]:
    db.execute(
        text(
            "SELECT 1 FROM organizations, departments, vendors, memberships, users, credentials, invitations, audit_events, plans, subscriptions, employees, assignments, usage_observations, integration_connections, external_accounts, sync_runs, identity_mappings LIMIT 0"
        )
    )
    return {"status": "ready"}


@app.exception_handler(RequestValidationError)
async def validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    if "/integrations" in request.url.path:
        return JSONResponse({"detail": "Invalid integration request"}, status_code=422)
    if request.url.path == "/api/v1/auth/login":
        return JSONResponse({"detail": "Invalid login request"}, status_code=422)
    return await request_validation_exception_handler(request, exc)
