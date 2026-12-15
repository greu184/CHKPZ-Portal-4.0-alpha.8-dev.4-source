from alembic import context
from app.db.runtime import engine_from_env
from app.db.schema import metadata
if context.is_offline_mode():
    raise RuntimeError("Offline migrations are not supported")
with engine_from_env().connect() as connection:
    context.configure(connection=connection,target_metadata=metadata)
    with context.begin_transaction(): context.run_migrations()
