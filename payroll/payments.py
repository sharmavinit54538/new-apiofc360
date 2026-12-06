"""Offline payment instruction and reconciliation previews; no bank credentials or transfers."""
from typing import Literal
from pydantic import Field, model_validator
from payroll.domain import Strict, Money, PRECISION, quant, digest

class Instruction(Strict):
    obligation_ref:str=Field(min_length=1,max_length=100)
    beneficiary_ref:str=Field(min_length=1,max_length=100)
    amount:Money

class Batch(Strict):
    currency:str=Field(pattern=r'^[A-Z]{3}$')
    instructions:tuple[Instruction,...]=Field(min_length=1,max_length=1000)
    @model_validator(mode='after')
    def validate_batch(self):
        if self.currency not in PRECISION: raise ValueError('unsupported preview currency')
        refs=[i.obligation_ref for i in self.instructions]
        if len(refs)!=len(set(refs)): raise ValueError('duplicate obligation')
        if any(i.amount<=0 or quant(i.amount,self.currency)!=i.amount for i in self.instructions): raise ValueError('invalid amount or currency precision')
        return self

def batch_preview(batch:Batch):
    return {'batch_hash':digest(batch),'currency':batch.currency,'total':sum(i.amount for i in batch.instructions),'count':len(batch.instructions),'status':'UNAUTHORIZED_PREVIEW','live_enabled':False}

class Evidence(Strict):
    obligation_ref:str=Field(min_length=1,max_length=100)
    external_ref:str=Field(min_length=1,max_length=100)
    amount:Money
    currency:str

class Reconciliation(Strict):
    batch:Batch
    evidence:tuple[Evidence,...]=Field(max_length=1000)

def reconcile_preview(request:Reconciliation):
    expected={i.obligation_ref:i.amount for i in request.batch.instructions}
    seen=set(); totals={}; exceptions=[]
    for e in request.evidence:
        if e.external_ref in seen: raise ValueError('duplicate external evidence reference')
        seen.add(e.external_ref)
        if e.currency!=request.batch.currency or e.obligation_ref not in expected or e.amount<=0 or quant(e.amount,e.currency)!=e.amount:
            exceptions.append({'obligation_ref':e.obligation_ref,'reason':'INVALID_OR_UNEXPECTED_EVIDENCE'});continue
        totals[e.obligation_ref]=totals.get(e.obligation_ref,0)+e.amount
    for ref,amt in expected.items():
        if totals.get(ref,0)!=amt: exceptions.append({'obligation_ref':ref,'reason':'AMOUNT_MISMATCH'})
    return {'batch_hash':digest(request.batch),'matched':not exceptions,'exceptions':exceptions,'status':'UNVERIFIED_EVIDENCE_PREVIEW','live_enabled':False}
