from uuid import uuid4
from decimal import Decimal as D
import pytest
from payroll.simulation import SimulationCreate,SimulationAction,transition,calculate_batch,journal
from payroll.models import Simulation
from payroll.domain import digest
from test_domain import inputs
from test_api import auth
from payroll.api import app,P
from fastapi.testclient import TestClient
from payroll.statutory_us import FICARequest,fica_preview

@pytest.fixture
def row():
    data=SimulationCreate(entity_id=uuid4(),inputs=(inputs(),inputs().model_copy(update={'employment_ref':'EMP-2'})))
    return Simulation(id=str(uuid4()),entity_id=str(data.entity_id),snapshot=data.model_dump(mode='json'),input_hash=digest(data),created_by='maker',status='DRAFT',version=1,events=[])

def step(row,action,actor='maker',**kw):
    return transition(row,SimulationAction(action=action,expected_version=row.version,**kw),actor)

def test_batch_workflow(row):
    for s in ('validate','calculate','submit_review'): step(row,s)
    assert row.result['totals']['net']=='60000.00'
    with pytest.raises(ValueError,match='maker'): step(row,'approve')
    step(row,'approve','checker'); step(row,'lock'); step(row,'simulate_payment')
    assert row.status=='SIM_PAYMENT_PENDING'
    step(row,'reconcile'); assert row.status=='SIM_PAYMENT_PENDING'
    evidence=[{'obligation_ref':i['obligation_ref'],'external_ref':str(n),'amount':i['amount'],'currency':'INR'} for n,i in enumerate(row.payment['instructions'])]
    step(row,'reconcile',evidence=evidence); step(row,'close')
    assert row.status=='SIM_CLOSED' and row.reviewed_by=='checker'
    j=journal(row); assert sum(D(l['debit']) for l in j['lines'])==sum(D(l['credit']) for l in j['lines'])
    for i,e in enumerate(row.events):
        assert e['previous']==(row.events[i-1]['hash'] if i else None)
        assert e['hash']==digest({k:v for k,v in e.items() if k!='hash'})
    with pytest.raises(ValueError): step(row,'simulate_payment')

def test_stale(row):
    step(row,'validate')
    with pytest.raises(ValueError,match='stale'): transition(row,SimulationAction(action='calculate',expected_version=1),'maker')

def test_tamper(row):
    step(row,'validate');step(row,'calculate');row.result['totals']['net']='1'
    with pytest.raises(ValueError,match='integrity'): step(row,'submit_review')

def test_duplicate():
    with pytest.raises(ValueError): SimulationCreate(entity_id=uuid4(),inputs=(inputs(),inputs()))

def test_wrong_currency():
    with pytest.raises(ValueError): SimulationCreate(entity_id=uuid4(),inputs=(inputs(),inputs().model_copy(update={'currency':'USD','employment_ref':'OTHER'})))

def test_cancel(row):
    step(row,'cancel'); assert row.status=='CANCELLED'
    with pytest.raises(ValueError): step(row,'validate')

def test_review_reject(row):
    for s in ('validate','calculate','submit_review'): step(row,s)
    step(row,'reject','checker'); assert row.status=='REJECTED'

@pytest.mark.parametrize('ssprior,medprior,ss,additional', [('0','0','62.00','0.00'),('184000','199500','31.00','4.50'),('184500','200000','0.00','9.00')])
def test_fica(ssprior,medprior,ss,additional):
    data=FICARequest(pay_date='2026-12-01',classification='ordinary_covered_employee',social_security_wages='1000',medicare_wages='1000',prior_social_security_wages=ssprior,prior_medicare_wages=medprior)
    result=fica_preview(data)['contributions']; assert result['EE_SS']==D(ss); assert result['ER_SS']==D(ss); assert result['EE_ADDITIONAL_MEDICARE']==D(additional); assert result['EE_MEDICARE']==D('14.50')

def test_us_api(auth):
    c=TestClient(app); body={'pay_date':'2026-12-01','classification':'ordinary_covered_employee','social_security_wages':'1000','medicare_wages':'1000','prior_social_security_wages':'184000','prior_medicare_wages':'199500'}
    r=c.post(P+'/statutory/us/fica-preview',headers=auth(),json=body); assert r.status_code==200 and r.json()['contributions']['EE_SS']=='31.00'
    body['pay_date']='2027-01-01'; assert c.post(P+'/statutory/us/fica-preview',headers=auth(),json=body).status_code==422
    assert c.get(P+'/countries/US/readiness').json()['live_enabled'] is False
