from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import (
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
    TimeoutError,
)

from app.api.management import router as management_router
from app.api.routes import DB, router
from app.auth import router as auth_router

app = FastAPI(
    title="SubLedger",
    version="0.2.0",
    description="Local directory. Exchange a one-time code for a bearer session.",
)
app.include_router(router)
app.include_router(auth_router)
app.include_router(management_router)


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
            "SELECT 1 FROM organizations, departments, vendors, memberships, users, credentials, invitations, audit_events LIMIT 0"
        )
    )
    return {"status": "ready"}
