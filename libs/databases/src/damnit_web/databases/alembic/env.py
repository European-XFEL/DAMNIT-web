from alembic import context

# The runner opened this connection inside its own transaction, so Alembic
# begins and commits nothing itself.
connection = context.config.attributes["connection"]
context.configure(connection=connection, render_as_batch=True)

with context.begin_transaction():
    context.run_migrations()
