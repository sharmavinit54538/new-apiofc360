"""Persistent, non-payable batch rehearsal. Never creates a live financial obligation."""
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import Field, model_validator
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from payroll.domain import Strict, PayrollInput, Result, calculate, digest
from payroll.models import Simulation
from payroll.accounting import journal_preview
from payroll.payments import Batch, Instruction, Reconciliation, Evidence, reconcile_preview

class SimulationCreate(Strict):
    entity_id: UUID
    inputs: tuple[PayrollInput,...] = Field(min_length=1,max_length=1000)
    @model_validator(mode='after')
    def same_period(self):
        first=self.inputs[0]
        if len({i.employment_ref for i in self.inputs})!=len(self.inputs):
            raise ValueError('duplicate employment')
        if any((i.currency,i.period_start,i.period_end,i.pay_date)!=(first.currency,first.period_start,first.period_end,first.pay_date) for i in self.inputs):
            raise ValueError('one currency and period per simulation')
        return self

class SimulationAction(Strict):
    action: Literal['validate','calculate','submit_review','approve','lock','simulate_payment','reconcile','close','cancel','reject']
    expected_version: int = Field(ge=1)
    evidence: tuple[Evidence,...] = Field(default=(),max_length=1000)
    @model_validator(mode='after')
    def evidence_only(self):
        if self.evidence and self.action!='reconcile': raise ValueError('unexpected evidence')
        return self

def json_safe(value):
    if isinstance(value,Decimal): return str(value)
    if isinstance(value,dict): return {k:json_safe(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)): return [json_safe(v) for v in value]
    return value

def calculate_batch(data):
    results=[{'employment_ref':i.employment_ref,'result':calculate(i).model_dump(mode='json')} for i in data.inputs]
    totals={k:str(sum((Decimal(r['result'][k]) for r in results),Decimal(0))) for k in ('gross','deductions','net','employer_contributions','employer_cost')}
    return {'currency':data.inputs[0].currency,'employees':results,'totals':totals,'statutory_complete':False,'live_enabled':False}

def payment_batch(row):
    return Batch(currency=row.result['currency'],instructions=tuple(Instruction(obligation_ref=f'{row.id}:{n}',beneficiary_ref=r['employment_ref'],amount=r['result']['net']) for n,r in enumerate(row.result['employees']) if Decimal(r['result']['net'])>0)) if Decimal(row.result['totals']['net'])>0 else None

def transition(row, action, actor):
    if row.version!=action.expected_version: raise ValueError('stale version')
    data=SimulationCreate.model_validate(row.snapshot)
    if digest(data)!=row.input_hash: raise ValueError('snapshot integrity mismatch')
    if row.result is not None and digest(row.result)!=row.result_hash: raise ValueError('result integrity mismatch')
    state=row.status; step=action.action
    if step=='validate' and state=='DRAFT':
        calculate_batch(data); new='VALIDATED'
    elif step=='calculate' and state=='VALIDATED':
        row.result=calculate_batch(data); row.result_hash=digest(row.result); new='CALCULATED'
    elif step=='submit_review' and state=='CALCULATED': new='REVIEW_PENDING'
    elif step in ('approve','reject') and state=='REVIEW_PENDING':
        if actor==row.created_by: raise ValueError('maker cannot review own simulation')
        row.reviewed_by=actor; new='SIM_APPROVED' if step=='approve' else 'REJECTED'
    elif step=='lock' and state=='SIM_APPROVED': new='SIM_LOCKED'
    elif step=='simulate_payment' and state=='SIM_LOCKED':
        batch=payment_batch(row); row.payment=batch.model_dump(mode='json') if batch else None; new='SIM_PAYMENT_PENDING'
    elif step=='reconcile' and state=='SIM_PAYMENT_PENDING':
        batch=payment_batch(row)
        if batch and row.payment!=batch.model_dump(mode='json'): raise ValueError('payment snapshot mismatch')
        if not batch and (action.evidence or row.payment): raise ValueError('unexpected payment evidence')
        report=reconcile_preview(Reconciliation(batch=batch,evidence=action.evidence)) if batch else {'matched':True,'exceptions':[]}
        row.reconciliation=json_safe(report)
        new='SIM_RECONCILED' if report['matched'] else 'SIM_PAYMENT_PENDING'
    elif step=='close' and state=='SIM_RECONCILED': new='SIM_CLOSED'
    elif step=='cancel' and state in ('DRAFT','VALIDATED','CALCULATED','REVIEW_PENDING'): new='CANCELLED'
    else: raise ValueError('invalid simulation transition')
    row.status=new; row.version+=1
    event={'actor':actor,'action':step,'status':new,'version':row.version,'result_hash':row.result_hash,'payment_hash':digest(row.payment),'reconciliation_hash':digest(row.reconciliation),'previous':row.events[-1]['hash'] if row.events else None}
    row.events=[*row.events,{**event,'hash':digest(event)}]
    return row

def authorize(p,row,scope):
    p.require(scope,row.entity_id)
    for i in row.snapshot['inputs']: p.require_employment(i['employment_ref'])

async def create(repo,p,data,key):
    entity_id=str(data.entity_id); p.require('simulation:write',entity_id)
    for i in data.inputs: p.require_employment(i.employment_ref)
    entity=await repo.entity(entity_id)
    if not entity: raise HTTPException(404,'entity not found')
    if entity.currency!=data.inputs[0].currency: raise HTTPException(422,'currency mismatch')
    h=digest(data)
    async def existing():
        return await repo.s.scalar(select(Simulation).where(Simulation.tenant_id==p.tenant,Simulation.request_key==key))
    def verify(row):
        if row.input_hash!=h or row.created_by!=p.sub: raise HTTPException(409,'idempotency conflict')
        return row
    row=await existing()
    if row: return verify(row)
    try:
        async with repo.s.begin_nested():
            return await repo.add(Simulation(tenant_id=p.tenant,entity_id=entity_id,created_by=p.sub,request_key=key,input_hash=h,snapshot=data.model_dump(mode='json'),status='DRAFT',version=1,events=[]))
    except IntegrityError:
        row=await existing()
        if not row: raise
        return verify(row)

async def get(repo,p,id,scope,lock=False):
    q=select(Simulation).where(Simulation.tenant_id==p.tenant,Simulation.id==id)
    row=await repo.s.scalar(q.with_for_update() if lock else q)
    if not row: raise HTTPException(404,'simulation not found')
    authorize(p,row,scope); return row

def view(row):
    return {k:getattr(row,k) for k in ('id','entity_id','status','version','input_hash','result_hash','result','payment','reconciliation','events')}|{'live_enabled':False,'simulation_only':True}

def journal(row):
    if row.result is None or digest(row.result)!=row.result_hash: raise ValueError('no intact calculation')
    totals={}
    for r in row.result['employees']:
        for line in journal_preview(Result.model_validate(r['result']))['lines']:
            t=totals.setdefault(line['account'],{'account':line['account'],'debit':Decimal(0),'credit':Decimal(0)})
            t['debit']+=line['debit']; t['credit']+=line['credit']
    return json_safe({'currency':row.result['currency'],'lines':list(totals.values()),'status':'SIMULATION_NOT_POSTED'})
