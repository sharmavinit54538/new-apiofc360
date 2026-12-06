from functools import lru_cache
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from payroll.config import database_url

@lru_cache(maxsize=1)
def engine(): return create_async_engine(database_url(),pool_pre_ping=True,pool_size=5,max_overflow=10)
async def session():
    async with async_sessionmaker(engine(),expire_on_commit=False)() as s:
        async with s.begin():
            yield s
