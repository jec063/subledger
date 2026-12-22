from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import (
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
    TimeoutError,
)

from app.api.routes import DB, router

app = FastAPI(
    title="SubLedger",
    version="0.1.0",
    description="Synthetic local directory. No authentication.",
)
app.include_router(router)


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
    db.execute(text("SELECT 1 FROM organizations, departments, vendors LIMIT 0"))
    return {"status": "ready"}
