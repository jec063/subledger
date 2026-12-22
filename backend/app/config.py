import os

from sqlalchemy import URL
from sqlalchemy.engine import make_url


def database_url() -> URL:
    if url := os.getenv("DATABASE_URL"):
        return make_url(url)
    return URL.create(
        "postgresql+psycopg",
        username="subledger",
        password=os.environ["POSTGRES_PASSWORD"],
        host="db",
        database="subledger",
    )
