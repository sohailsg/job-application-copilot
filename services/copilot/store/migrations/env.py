from alembic import context
from sqlalchemy import create_engine, text

engine = create_engine(context.config.get_main_option("sqlalchemy.url"))
with engine.connect() as connection:
    # Two API processes may start together; the lock makes the second wait and then find nothing to do.
    connection.execute(text("SELECT pg_advisory_lock(742100116)"))
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()
    connection.commit()
