"""Alembic environment configuration.

Reads DATABASE_URL from app.config.settings and targets
app.models.Base.metadata for autogenerate support.

To generate a new migration after changing models:
    docker compose exec api alembic revision --autogenerate -m "description"

To apply all pending migrations:
    docker compose exec api alembic upgrade head
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# ── Import app config and models ────────────────────────────────────────
from app.config import settings
from app.models import Base

# Alembic Config object
config = context.config

# Override sqlalchemy.url with the real DATABASE_URL from app settings.
# Convert the async URL to a sync one for Alembic (which runs synchronously).
sync_url = settings.database_url.replace("+asyncpg", "+psycopg2").replace(
    "postgresql+psycopg2", "postgresql"
)
config.set_main_option("sqlalchemy.url", sync_url)

# Set up Python logging from the alembic.ini [loggers] section.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# The MetaData object for 'autogenerate' support.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — emit SQL to stdout."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode — connect to the database."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
