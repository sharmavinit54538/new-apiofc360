"""Explicit fixed-payment reducing-balance loan schedule preview; no payroll deduction authorization."""
from decimal import Decimal as D,localcontext
from pydantic import Field,model_validator
from payroll.domain import Strict,Positive,Money,PRECISION,quant

class LoanRequest(Strict):
    principal:Positive
    annual_rate:Money=Field(le=1)
    installment:Positive
    max_months:int=Field(ge=1,le=600)
    currency:str
    @model_validator(mode='after')
    def check(self):
        if self.currency not in PRECISION or any(quant(x,self.currency)!=x for x in (self.principal,self.installment)): raise ValueError('invalid currency precision')
        return self

def schedule(data:LoanRequest):
    with localcontext() as ctx:
        ctx.prec=50; balance=data.principal; rows=[]; q=lambda x:quant(x,data.currency)
        for n in range(1,data.max_months+1):
            interest=q(balance*data.annual_rate/D(12)); payment=min(data.installment,balance+interest)
            if payment<=interest: raise ValueError('installment does not reduce principal')
            principal=payment-interest; balance-=principal
            rows.append({'month':n,'payment':payment,'principal':principal,'interest':interest,'balance':balance})
            if balance==0: break
        return {'currency':data.currency,'rows':rows,'remaining_balance':balance,'total_interest':sum((r['interest'] for r in rows),D(0)),'fully_repaid':balance==0,'status':'PREVIEW_NOT_AUTHORIZED_FOR_DEDUCTION'}
