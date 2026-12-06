import os
from sqlalchemy.engine import make_url

def database_url():
    raw=os.environ.get('P2_DATABASE_URL','')
    try: url=make_url(raw)
    except Exception: raise RuntimeError('P2_DATABASE_URL must be configured') from None
    if url.drivername!='postgresql+asyncpg' or url.database not in {'ofc360_payroll_p2','ofc360_payroll_p2_test'}:
        raise RuntimeError('Only dedicated Phase 2 PostgreSQL database names are allowed')
    return raw
