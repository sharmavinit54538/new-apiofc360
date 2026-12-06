"""Pure deterministic financial calculations. All results are previews, not payroll authorization."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from datetime import date
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, BeforeValidator, model_validator
import hashlib, json
from calendar import monthrange

ZERO = Decimal(0)
# Explicit preview currency allowlist. Registry entries outside it cannot be calculated.
PRECISION = {"INR":2,"USD":2,"GBP":2,"EUR":2,"AED":2,"SAR":2,"CAD":2,"AUD":2,"SGD":2,"JPY":0,"KRW":0,"KWD":3,"BHD":3,"OMR":3,"JOD":3,"CHF":2,"CNY":2,"BRL":2,"ZAR":2}

def exact(v):
    if isinstance(v, (float, bool)) or not isinstance(v, (str,int,Decimal)):
        raise ValueError("use a decimal string or integer, not a float")
    return v
Money = Annotated[Decimal, BeforeValidator(exact), Field(ge=0, max_digits=18, decimal_places=6, allow_inf_nan=False)]
Positive = Annotated[Decimal, BeforeValidator(exact), Field(gt=0, max_digits=18, decimal_places=8, allow_inf_nan=False)]
Code = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,39}$")]
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

def quant(amount: Decimal, currency: str) -> Decimal:
    if currency not in PRECISION: raise ValueError("currency precision not enabled")
    with localcontext() as ctx:
        ctx.prec = 50
        return amount.quantize(Decimal(1).scaleb(-PRECISION[currency]), rounding=ROUND_HALF_UP)

def canonical(model):
    return json.dumps(model.model_dump(mode="json") if isinstance(model, BaseModel) else model,sort_keys=True,separators=(",",":"),ensure_ascii=False)

def digest(model): return hashlib.sha256(canonical(model).encode()).hexdigest()

class Component(Strict):
    code: Code
    amount: Money
    kind: Literal['earning','deduction','employer']

class PayrollInput(Strict):
    employment_ref: str = Field(min_length=1,max_length=100)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    period_start: date
    period_end: date
    pay_date: date
    salary: Money
    salary_basis: Literal['period','hour','day','piece'] = 'period'
    units: Money = Decimal(1)
    scheduled_units: Positive = Decimal(1)
    paid_units: Money = Decimal(1)
    components: tuple[Component,...] = Field(default=(),max_length=200)
    input_source_ref: str = Field(min_length=1,max_length=200)
    @model_validator(mode='after')
    def check(self):
        if not self.period_start <= self.period_end <= self.pay_date: raise ValueError('invalid dates')
        if self.paid_units > self.scheduled_units: raise ValueError('paid units exceed scheduled units')
        if self.salary_basis != 'period' and (self.paid_units != 1 or self.scheduled_units != 1): raise ValueError('use units only for unit-based wages')
        if self.salary_basis == 'period' and self.units != 1: raise ValueError('period salary uses paid/scheduled units')
        codes=[c.code for c in self.components]
        if 'BASIC' in codes or len(codes)!=len(set(codes)): raise ValueError('duplicate/reserved component code')
        if self.currency not in PRECISION: raise ValueError('currency not enabled for preview')
        return self

class Result(Strict):
    currency: str
    lines: tuple[Component,...]
    gross: Decimal
    deductions: Decimal
    net: Decimal
    employer_contributions: Decimal
    employer_cost: Decimal
    input_hash: str
    engine_version: str = '0.1.0'
    statutory_complete: Literal[False] = False
    warnings: tuple[str,...] = ('NON_STATUTORY_PREVIEW_NOT_PAYABLE',)

def calculate(data: PayrollInput) -> Result:
    with localcontext() as ctx:
        ctx.prec=50
        q=lambda n: quant(n,data.currency)
        basic = data.salary * (data.paid_units / data.scheduled_units if data.salary_basis=='period' else data.units)
        lines=(Component(code='BASIC',amount=q(basic),kind='earning'),)+tuple(c.model_copy(update={'amount':q(c.amount)}) for c in data.components)
        gross=sum((c.amount for c in lines if c.kind=='earning'),ZERO)
        deductions=sum((c.amount for c in lines if c.kind=='deduction'),ZERO)
        employer=sum((c.amount for c in lines if c.kind=='employer'),ZERO)
        if deductions>gross: raise ValueError('negative net requires exception handling; preview rejected')
        return Result(currency=data.currency,lines=lines,gross=gross,deductions=deductions,net=gross-deductions,employer_contributions=employer,employer_cost=gross+employer,input_hash=digest(data))

class Band(Strict):
    upper: Money | None = None
    rate: Annotated[Decimal,BeforeValidator(exact),Field(ge=0,le=1,decimal_places=8)]
class Rule(Strict):
    code: Code
    base: Literal['gross','basic'] | Code
    bands: tuple[Band,...] = Field(min_length=1,max_length=50)
    @model_validator(mode='after')
    def check(self):
        prev=ZERO
        for i,b in enumerate(self.bands):
            if b.upper is None:
                if i!=len(self.bands)-1: raise ValueError('unbounded band must be last')
            elif b.upper<=prev: raise ValueError('non-increasing threshold')
            else: prev=b.upper
        if self.bands[-1].upper is not None: raise ValueError('final band must be unbounded')
        return self

def progressive(amount, bands):
    prev=ZERO; total=ZERO
    for b in bands:
        total+=max(ZERO,(amount if b.upper is None else min(amount,b.upper))-prev)*b.rate
        if b.upper is None or amount<=b.upper: break
        prev=b.upper
    return total

def evaluate_rules(rules: tuple[Rule,...], bases: dict[str,Decimal], currency: str):
    if len(rules)>100 or len({r.code for r in rules})!=len(rules): raise ValueError('duplicate or excessive rules')
    pending={r.code:r for r in rules}; result={}
    if set(pending)&set(bases): raise ValueError('rule shadows base')
    with localcontext() as ctx:
        ctx.prec=50
        while pending:
            ready=[k for k,r in pending.items() if r.base in bases or r.base in result]
            if not ready: raise ValueError('missing or cyclic dependency')
            for k in sorted(ready):
                r=pending.pop(k); amount=(bases|result)[r.base]
                if not amount.is_finite() or amount<0: raise ValueError('invalid statutory base')
                result[k]=quant(progressive(amount,r.bands),currency)
    return result

class FXQuote(Strict):
    source: str = Field(pattern=r'^[A-Z]{3}$')
    target: str = Field(pattern=r'^[A-Z]{3}$')
    rate: Positive
    effective_date: date
    provider_ref: str = Field(min_length=1,max_length=200)

def convert(amount: Decimal, quote: FXQuote, on: date):
    if on!=quote.effective_date or quote.source not in PRECISION or quote.target not in PRECISION: raise ValueError('invalid FX quote')
    if not amount.is_finite() or amount<0 or quant(amount,quote.source)!=amount: raise ValueError('invalid source amount')
    if quote.source==quote.target and quote.rate!=1: raise ValueError('same currency rate must be 1')
    with localcontext() as ctx:
        ctx.prec=50
        return {'amount':quant(amount*quote.rate,quote.target),'quote':quote.model_dump(mode='json'),'quote_hash':digest(quote)}

def monthly_period(year:int,month:int): return date(year,month,1),date(year,month,monthrange(year,month)[1])

class SettlementInput(Strict):
    salary_due: Money
    leave_encashment: Money = ZERO
    notice_pay: Money = ZERO
    severance: Money = ZERO
    reimbursements: Money = ZERO
    recovery: Money = ZERO
    currency: str

def settlement_preview(s: SettlementInput):
    q=lambda x:quant(x,s.currency)
    gross=sum(map(q,(s.salary_due,s.leave_encashment,s.notice_pay,s.severance,s.reimbursements)),ZERO)
    deduction=q(s.recovery)
    if deduction>gross: raise ValueError('settlement negative net')
    return {'gross':gross,'deductions':deduction,'net':gross-deduction,'currency':s.currency,'status':'UNVALIDATED_PREVIEW','input_hash':digest(s)}

class RulePackDraft(Strict):
    country: str = Field(pattern=r'^[A-Z]{2}$')
    jurisdiction: str = Field(min_length=1,max_length=100)
    version: str = Field(min_length=1,max_length=100)
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    authority: str = Field(min_length=1,max_length=200)
    source_url: str = Field(pattern=r'^https://[^\s]+$',max_length=500)
    publication_date: date
    effective_start: date
    effective_end: date
    classification: str = Field(min_length=1,max_length=100)
    rules: tuple[Rule,...] = Field(min_length=1,max_length=100)
    @model_validator(mode='after')
    def check(self):
        if self.effective_end<self.effective_start or self.currency not in PRECISION: raise ValueError('invalid draft metadata')
        evaluate_rules(self.rules,{'gross':ZERO,'basic':ZERO},self.currency)
        return self

class DraftTaxRequest(Strict):
    pack: RulePackDraft
    on: date
    gross: Money
    basic: Money
    @model_validator(mode='after')
    def check(self):
        if not self.pack.effective_start<=self.on<=self.pack.effective_end or self.basic>self.gross: raise ValueError('draft outside date or inconsistent bases')
        return self

def draft_tax_preview(data: DraftTaxRequest):
    return {'pack_hash':digest(data.pack),'input_hash':digest(data),'lines':evaluate_rules(data.pack.rules,{'gross':data.gross,'basic':data.basic},data.pack.currency),'currency':data.pack.currency,'status':'UNVERIFIED_DRAFT','live_enabled':False}
