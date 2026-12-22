from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.config import database_url
from app.models import Base

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)


def migrate() -> None:
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=database_url(), target_metadata=Base.metadata, literal_binds=True
    )
    migrate()
else:
    with create_engine(database_url(), poolclass=pool.NullPool).connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            compare_server_default=True,
        )
        migrate()
