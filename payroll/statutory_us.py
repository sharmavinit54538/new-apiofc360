"""Narrow US FICA preview; not complete US payroll or a validated country pack."""
from datetime import date
from decimal import Decimal as D
from typing import Literal
from payroll.domain import Strict, Money, quant, digest

class FICARequest(Strict):
    pay_date: date
    classification: Literal['ordinary_covered_employee']
    social_security_wages: Money
    medicare_wages: Money
    prior_social_security_wages: Money
    prior_medicare_wages: Money

METADATA={'country':'US','jurisdiction':'federal','version':'2026-fica-draft.1','authority':'IRS','source':'https://www.irs.gov/publications/p15','effective_start':'2026-01-01','effective_end':'2026-12-31','review_status':'VALIDATION_PENDING','scope':'ordinary covered wages, already classified by caller; same-employer calendar year','live_enabled':False}
def fica_preview(data:FICARequest):
    if data.pay_date.year!=2026: raise ValueError('outside 2026 rule period')
    for name in ('social_security_wages','medicare_wages','prior_social_security_wages','prior_medicare_wages'):
        if quant(getattr(data,name),'USD')!=getattr(data,name): raise ValueError('wages require cent precision')
    ss=min(data.social_security_wages,max(D(0),D('184500')-data.prior_social_security_wages))
    additional=max(D(0),data.prior_medicare_wages+data.medicare_wages-D('200000'))-max(D(0),data.prior_medicare_wages-D('200000'))
    q=lambda x:quant(x,'USD')
    return {'metadata':METADATA.copy(),'input_hash':digest(data),'currency':'USD','contributions':{'EE_SS':q(ss*D('.062')),'ER_SS':q(ss*D('.062')),'EE_MEDICARE':q(data.medicare_wages*D('.0145')),'ER_MEDICARE':q(data.medicare_wages*D('.0145')),'EE_ADDITIONAL_MEDICARE':q(additional*D('.009'))},'warning':'FICA only; no federal income withholding, FUTA, state/local taxes or special wage classification; not payable'}
