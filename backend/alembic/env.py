from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import escape_alembic_url, get_settings
from app.models import Base  # noqa: F401 - ensures all 15 models are registered

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
database_url = settings.sqlalchemy_database_url

# Escape '%' so configparser-backed Alembic options handle percent-encoded passwords safely.
config.set_main_option("sqlalchemy.url", escape_alembic_url(database_url))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Build engine directly from raw database_url to avoid any configparser interpolation edge cases.
    connectable = create_engine(
        database_url,
        poolclass=pool.NullPool,
        connect_args={"connect_timeout": settings.db_connect_timeout_seconds},
        future=True,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
