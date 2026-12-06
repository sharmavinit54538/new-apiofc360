from datetime import date
from decimal import Decimal as D
import pytest
from payroll.calendar_engine import CalendarRequest,periods
from payroll.loans import LoanRequest,schedule

def test_leap_month():
    p=periods(CalendarRequest(start='2024-02-01',end='2024-03-31',frequency='monthly'))['periods']
    assert p[0]['end']==date(2024,2,29);assert p[1]['pay_date']==date(2024,4,1)

def test_semimonthly():
    p=periods(CalendarRequest(start='2026-02-10',end='2026-03-15',frequency='semimonthly',banking_holidays=['2026-02-16']))['periods']
    assert len(p)==3 and p[0]['pay_date']==date(2026,2,17) and p[-1]['end']==date(2026,3,15)

@pytest.mark.parametrize('frequency,custom',[('daily',None),('weekly',None),('biweekly',None),('custom',10)])
def test_contiguous(frequency,custom):
    p=periods(CalendarRequest(start='2026-01-01',end='2026-03-10',frequency=frequency,custom_days=custom))['periods']
    assert p[0]['start']==date(2026,1,1) and p[-1]['end']==date(2026,3,10)
    assert all((b['start']-a['end']).days==1 for a,b in zip(p,p[1:]))

def test_loan():
    r=schedule(LoanRequest(principal='1000',annual_rate='0.12',installment='400',max_months=12,currency='USD'))
    assert r['fully_repaid'] and r['rows'][0]['interest']==D('10.00') and sum(x['principal'] for x in r['rows'])==D('1000')
    assert all(x['payment']==x['principal']+x['interest'] for x in r['rows'])

def test_negative_amortization():
    with pytest.raises(ValueError): schedule(LoanRequest(principal='1000',annual_rate='0.12',installment='10',max_months=12,currency='USD'))
