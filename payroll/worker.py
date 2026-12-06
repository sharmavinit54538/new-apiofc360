"""Internal trusted queue only. No payments or live approval tasks exist."""
import os, asyncio
from celery import Celery
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from payroll.config import database_url
from payroll.repository import Repository
from payroll.service import transition
broker=os.environ['P2_CELERY_BROKER_URL']
app=Celery('ofc360_phase2',broker=broker)
app.conf.update(task_default_queue='p2.preview',task_serializer='json',accept_content=['json'],task_ignore_result=True,task_acks_late=True,task_reject_on_worker_lost=True,worker_prefetch_multiplier=1,task_soft_time_limit=60,task_time_limit=75,broker_transport_options={'global_keyprefix':'ofc360:p2:'})
async def _calculate(tenant_id,run_id):
    e=create_async_engine(database_url(),pool_pre_ping=True)
    try:
        async with async_sessionmaker(e,expire_on_commit=False)() as s, s.begin():
            repo=Repository(s,tenant_id); run=await repo.run(run_id,True)
            if not run: raise ValueError('unknown preview run')
            if transition(run,'calculate'): repo.audit(run,'internal:p2-worker','CALCULATE')
    finally: await e.dispose()
@app.task(name='p2.calculate_preview')
def calculate_preview(tenant_id,run_id): asyncio.run(_calculate(tenant_id,run_id))
