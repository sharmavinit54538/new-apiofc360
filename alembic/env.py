import asyncio
from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import pool
from payroll.config import database_url
from payroll.models import Base
import iam.models  # noqa: F401 - register IAM tables on Base.metadata
import workforce.models  # noqa: F401 - register Workforce tables on Base.metadata
import hros.models  # noqa: F401 - register HROS tables on Base.metadata

def run(connection):
    context.configure(connection=connection,target_metadata=Base.metadata,compare_type=True)
    with context.begin_transaction(): context.run_migrations()
async def online():
    e=create_async_engine(database_url(),poolclass=pool.NullPool)
    try:
        async with e.connect() as c: await c.run_sync(run)
    finally: await e.dispose()
if context.is_offline_mode():
    context.configure(dialect_name='postgresql',target_metadata=Base.metadata,literal_binds=True)
    with context.begin_transaction(): context.run_migrations()
else: asyncio.run(online())
