from datetime import datetime,timezone
import jwt, pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from fastapi.testclient import TestClient
from payroll.api import app,P
from payroll.security import Principal
from payroll.service import transition
from payroll.models import Run
from payroll.domain import digest
from test_domain import inputs

@pytest.fixture
def auth(monkeypatch):
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    monkeypatch.setenv('P2_JWT_PUBLIC_KEY',key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode())
    monkeypatch.setenv('P2_JWT_ISSUER','phase2-test');monkeypatch.setenv('P2_JWT_AUDIENCE','phase2-test')
    def headers(**claims):
        now=int(datetime.now(timezone.utc).timestamp()); payload={'sub':'operator','tenant':'tenant-a','role':'payroll_operator','scopes':['preview:compute'],'entities':[],'employments':['EMP-TEST'],'iss':'phase2-test','aud':'phase2-test','iat':now,'nbf':now,'exp':now+300}|claims
        return {'Authorization':'Bearer '+jwt.encode(payload,key,algorithm='RS256')}
    return headers

def test_registry_api():
    c=TestClient(app); assert c.get(P+'/countries').status_code==200; assert len(c.get(P+'/countries').json())==249; assert c.get(P+'/countries/ZZ/readiness').status_code==404; assert not c.get(P+'/countries/GB/readiness').json()['live_enabled']
def test_preview_api(auth):
    c=TestClient(app); r=c.post(P+'/previews',json=inputs().model_dump(mode='json'),headers=auth()); assert r.status_code==200; assert r.json()['net']=='30000.00'
@pytest.mark.parametrize('claims',[{'role':'super_admin'},{'scopes':[]},{'employments':['OTHER']}])
def test_abac(auth,claims): assert TestClient(app).post(P+'/previews',json=inputs().model_dump(mode='json'),headers=auth(**claims)).status_code==403
@pytest.mark.parametrize('claims',[{'aud':'wrong'},{'iss':'wrong'},{'exp':1},{'tenant':''},{'entities':'all'}])
def test_invalid_token(auth,claims): assert TestClient(app).post(P+'/previews',json=inputs().model_dump(mode='json'),headers=auth(**claims)).status_code==401
def test_missing_token(auth): assert TestClient(app).post(P+'/previews',json=inputs().model_dump(mode='json')).status_code==401
def test_ni_api_money_string(auth):
    r=TestClient(app).post(P+'/statutory/gb/ni-preview',json={'niable_earnings':'500','pay_date':'2026-12-01','category':'A','frequency':'weekly','director':False},headers=auth()); assert r.status_code==200 and r.json()['contributions']['EE_NI']=='20.64'
def test_state_machine():
    data=inputs(); r=Run(snapshot=data.model_dump(mode='json'),input_hash=digest(data),status='DRAFT',version=1)
    with pytest.raises(ValueError): transition(r,'calculate')
    assert transition(r,'validate'); assert not transition(r,'validate'); assert transition(r,'calculate'); assert not transition(r,'calculate'); assert r.version==3
    with pytest.raises(ValueError): transition(r,'approve')
def test_snapshot_tamper():
    data=inputs(); r=Run(snapshot=data.model_dump(mode='json'),input_hash='bad',status='DRAFT',version=1)
    with pytest.raises(ValueError): transition(r,'validate')
def test_database_abac():
    p=Principal('a','tenant','payroll_operator',frozenset({'preview:read'}),frozenset({'entity-a'}),frozenset({'EMP-TEST'}))
    from fastapi import HTTPException
    p.require('preview:read','entity-a')
    with pytest.raises(HTTPException): p.require('preview:read','entity-b')
def test_openapi(): assert P+'/runs/{id}/approve' in app.openapi()['paths']
