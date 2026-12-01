from logging.config import fileConfig

from alembic import context

import app.models  # noqa: F401  (register models)
from app.core.config import get_settings
from app.core.db import Base, make_engine, resolve_database_url

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
_settings = get_settings()
_sa_url, _ = resolve_database_url(_settings.database_url, _settings.turso_auth_token)
config.set_main_option("sqlalchemy.url", _sa_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=config.get_main_option("sqlalchemy.url"), target_metadata=target_metadata,
                      literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Same engine factory as the app, so Turso auth and foreign keys apply to migrations too.
    connectable = make_engine(_settings.database_url, _settings.turso_auth_token)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=connection.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
