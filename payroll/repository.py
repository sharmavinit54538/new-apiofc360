from sqlalchemy import select
from payroll.models import Entity,Run,Audit
from payroll.domain import digest
class Repository:
    def __init__(self,s,tenant): self.s=s; self.tenant=tenant
    async def entity(self,id):
        return await self.s.scalar(select(Entity).where(Entity.id==id,Entity.tenant_id==self.tenant))
    async def run(self,id,lock=False):
        q=select(Run).where(Run.id==id,Run.tenant_id==self.tenant)
        return await self.s.scalar(q.with_for_update() if lock else q)
    async def by_key(self,key):
        return await self.s.scalar(select(Run).where(Run.tenant_id==self.tenant,Run.request_key==key))
    async def add(self,obj): self.s.add(obj); await self.s.flush(); return obj
    def audit(self,run,actor,action):
        self.s.add(Audit(tenant_id=self.tenant,run_id=run.id,actor=actor,action=action,state_hash=digest({'input':run.input_hash,'result':run.result,'status':run.status,'version':run.version})))
