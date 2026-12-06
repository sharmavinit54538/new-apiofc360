from datetime import date
from decimal import Decimal as D
import random
import pytest
from payroll.domain import *
from payroll.countries import registry,currencies,gb_ni_preview
from payroll.accounting import journal_preview
from payroll.documents import payslip_preview
from payroll.integrations import DisabledPaymentProvider,DisabledFilingProvider
import asyncio

def inputs(**kwargs):
    return PayrollInput(**({'employment_ref':'EMP-TEST','currency':'INR','period_start':date(2026,11,1),'period_end':date(2026,11,30),'pay_date':date(2026,12,1),'salary':'30000','input_source_ref':'synthetic:1'}|kwargs))

def test_proration_and_components():
    r=calculate(inputs(paid_units='25',scheduled_units='30',components=[{'code':'BONUS','amount':'1000','kind':'earning'},{'code':'RECOVERY','amount':'2000','kind':'deduction'},{'code':'BENEFIT','amount':'3000','kind':'employer'}]))
    assert (r.gross,r.net,r.employer_cost)==(D(26000),D(24000),D(29000))
    assert not r.statutory_complete
    assert r==calculate(inputs(paid_units='25',scheduled_units='30',components=[{'code':'BONUS','amount':'1000','kind':'earning'},{'code':'RECOVERY','amount':'2000','kind':'deduction'},{'code':'BENEFIT','amount':'3000','kind':'employer'}]))
    j=journal_preview(r); assert sum(x['debit'] for x in j['lines'])==sum(x['credit'] for x in j['lines'])
    assert payslip_preview(r).startswith(b'%PDF')

@pytest.mark.parametrize('currency,amount,expected',[('JPY','2.5','3'),('INR','2.345','2.35'),('KWD','2.3455','2.346')])
def test_currency(currency,amount,expected): assert quant(D(amount),currency)==D(expected)
@pytest.mark.parametrize('bad',[{'salary':0.1},{'salary':True},{'salary':'NaN'},{'salary':'-1'},{'currency':'XXX'},{'paid_units':2},{'scheduled_units':0},{'period_end':date(2026,10,1)},{'components':[{'code':'BASIC','amount':'1','kind':'earning'}]}])
def test_bad_input(bad):
    with pytest.raises(ValueError): inputs(**bad)
@pytest.mark.parametrize('basis',['hour','day','piece'])
def test_unit_wage(basis): assert calculate(inputs(salary='100',salary_basis=basis,units='8.5')).net==D('850')
def test_negative_net():
    with pytest.raises(ValueError): calculate(inputs(components=[{'code':'RECOVERY','amount':'30001','kind':'deduction'}]))
@pytest.mark.parametrize('amount,ee,er',[('0','0','0'),('96','0','0'),('242','0','21.90'),('500','20.64','60.60'),('967','58','130.65'),('1000','58.66','135.60')])
def test_ni_thresholds(amount,ee,er):
    r=gb_ni_preview(D(amount),date(2026,12,1),'A','weekly',False)['contributions']
    assert r=={'EE_NI':D(ee),'ER_NI':D(er)}
@pytest.mark.parametrize('d,cat,freq,director',[(date(2026,4,5),'A','weekly',False),(date(2027,4,6),'A','weekly',False),(date(2026,12,1),'B','weekly',False),(date(2026,12,1),'A','monthly',False),(date(2026,12,1),'A','weekly',True)])
def test_ni_fail_closed(d,cat,freq,director):
    with pytest.raises(ValueError): gb_ni_preview(D(100),d,cat,freq,director)
def test_rule_dependencies():
    r1=Rule(code='FIRST',base='gross',bands=[Band(rate='0.1')]); r2=Rule(code='NEXT',base='FIRST',bands=[Band(rate='0.5')]); assert evaluate_rules((r2,r1),{'gross':D(100)},'USD')=={'FIRST':D(10),'NEXT':D(5)}
    with pytest.raises(ValueError): evaluate_rules((r2,),{'gross':D(100)},'USD')
    with pytest.raises(ValueError): evaluate_rules((r2,Rule(code='FIRST',base='NEXT',bands=[Band(rate='1')])),{},'USD')
    with pytest.raises(ValueError): evaluate_rules((r1,r1),{'gross':D(100)},'USD')
def test_rule_rejects_expression():
    with pytest.raises(ValueError): Rule(code='BAD',base='__import__("os")',bands=[Band(rate='1')])
def test_fx():
    q=FXQuote(source='USD',target='JPY',rate='150.5',effective_date=date(2026,11,1),provider_ref='synthetic:fx')
    assert convert(D('10.00'),q,q.effective_date)['amount']==D(1505)
    with pytest.raises(ValueError): convert(D(10),q,date(2026,11,2))
    with pytest.raises(ValueError): convert(D('10.001'),q,q.effective_date)
def test_leap_year(): assert monthly_period(2028,2)[1]==date(2028,2,29)
def test_settlement():
    assert settlement_preview(SettlementInput(currency='USD',salary_due='1000',leave_encashment='100',recovery='25'))['net']==D(1075)
    with pytest.raises(ValueError): settlement_preview(SettlementInput(currency='USD',salary_due='100',recovery='101'))
def test_registry():
    assert len(registry())==249 and len({c['code'] for c in registry()})==249 and all(not c['live_enabled'] for c in registry())
    assert any(c['code']=='INR' for c in currencies())
def test_invariants_randomized():
    rng=random.Random(20261206)
    for i in range(500):
        g=rng.randrange(1,100000); d=rng.randrange(g+1); er=rng.randrange(10000)
        r=calculate(inputs(salary=str(g),components=[{'code':'D','amount':str(d),'kind':'deduction'},{'code':'E','amount':str(er),'kind':'employer'}]))
        assert r.net+r.deductions==r.gross and r.employer_cost==r.gross+r.employer_contributions
        j=journal_preview(r); assert sum(x['debit'] for x in j['lines'])==sum(x['credit'] for x in j['lines'])
def test_disabled_external_services():
    for call in (DisabledPaymentProvider().submit_authorized({}),DisabledFilingProvider().submit_authorized({})):
        with pytest.raises(PermissionError): asyncio.run(call)

def test_draft_tax_preview():
    pack=RulePackDraft(country='US',jurisdiction='synthetic-test-only',version='test-1',currency='USD',authority='test fixture, not law',source_url='https://example.invalid/test',publication_date=date(2026,1,1),effective_start=date(2026,1,1),effective_end=date(2026,12,31),classification='synthetic',rules=[Rule(code='TEST',base='gross',bands=[Band(rate='0.1')])])
    data=DraftTaxRequest(pack=pack,on=date(2026,11,1),gross='1000',basic='800')
    r=draft_tax_preview(data); assert r['lines']['TEST']==D('100') and not r['live_enabled']
    with pytest.raises(ValueError): DraftTaxRequest(pack=pack,on=date(2027,1,1),gross='1000',basic='800')
