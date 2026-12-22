from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import database_url

engine = create_engine(
    database_url(),
    pool_pre_ping=True,
    pool_timeout=3,
    connect_args={"connect_timeout": 3},
    hide_parameters=True,
)


def session() -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as db:
        yield db
