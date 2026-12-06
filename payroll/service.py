from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from payroll.domain import PayrollInput, calculate, digest
from payroll.models import Run
from payroll.repository import Repository

async def create_run(repo,p,entity_id,inputs,key):
    p.require('preview:write',entity_id); p.require_employment(inputs.employment_ref)
    entity=await repo.entity(entity_id)
    if not entity: raise HTTPException(404,'entity not found')
    if entity.currency!=inputs.currency: raise HTTPException(422,'entity currency mismatch')
    payload=inputs.model_dump(mode='json'); h=digest(inputs)
    def check(existing):
        if existing.entity_id!=entity_id or existing.input_hash!=h or existing.created_by!=p.sub: raise HTTPException(409,'idempotency conflict')
        return existing
    existing=await repo.by_key(key)
    if existing: return check(existing)
    try:
        async with repo.s.begin_nested():
            run=await repo.add(Run(tenant_id=p.tenant,entity_id=entity_id,created_by=p.sub,request_key=key,input_hash=h,snapshot=payload,status='DRAFT'))
            repo.audit(run,p.sub,'CREATED')
            await repo.s.flush()
    except IntegrityError:
        existing=await repo.by_key(key)
        if not existing: raise
        return check(existing)
    return run

async def authorized_run(repo,p,id,scope,lock=False):
    run=await repo.run(id,lock)
    if not run: raise HTTPException(404,'run not found')
    p.require(scope,run.entity_id); p.require_employment(run.snapshot['employment_ref'])
    return run

def transition(run,action):
    data=PayrollInput.model_validate(run.snapshot)
    if digest(data)!=run.input_hash: raise ValueError('snapshot integrity mismatch')
    if action=='validate' and run.status=='DRAFT':
        calculate(data); run.status='VALIDATED'
    elif action=='calculate' and run.status=='VALIDATED':
        r=calculate(data); run.result=r.model_dump(mode='json'); run.gross=r.gross; run.net=r.net; run.status='CALCULATED'
    elif (action,run.status) in [('validate','VALIDATED'),('calculate','CALCULATED')]: return False
    else: raise ValueError('invalid transition')
    run.version+=1; return True

async def advance(repo,p,id,action):
    run=await authorized_run(repo,p,id,'preview:write',True)
    try: changed=transition(run,action)
    except ValueError as e: raise HTTPException(409,str(e)) from None
    if changed: repo.audit(run,p.sub,action.upper()); await repo.s.flush()
    return run
