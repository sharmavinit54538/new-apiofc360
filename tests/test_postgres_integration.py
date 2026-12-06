"""Opt-in. Run only after migrating a disposable Phase 2 test database."""
import os
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from payroll.api import app,P
from payroll.db import engine
from test_api import auth
from test_domain import inputs

@pytest.mark.skipif(not os.getenv('P2_TEST_DATABASE_URL'),reason='disposable PostgreSQL not configured')
def test_persistent_preview_and_tenant_isolation(monkeypatch,auth):
    from sqlalchemy.engine import make_url
    url=os.environ['P2_TEST_DATABASE_URL']; assert make_url(url).database=='ofc360_payroll_p2_test'
    monkeypatch.setenv('P2_DATABASE_URL',url); engine.cache_clear()
    tenant=str(uuid4()); other=str(uuid4()); scopes=['entity:create','entity:read','preview:read','preview:write']
    with TestClient(app) as c:
        h=auth(tenant=tenant,scopes=scopes)
        e=c.post(P+'/legal-entities',json={'name':'Synthetic entity','country':'IN','currency':'INR'},headers=h); assert e.status_code==201,e.text
        eid=e.json()['id']; h=auth(tenant=tenant,scopes=scopes,entities=[eid]); h['Idempotency-Key']=str(uuid4())
        payload={'entity_id':eid,'inputs':inputs().model_dump(mode='json')}
        r=c.post(P+'/runs',json=payload,headers=h); assert r.status_code==200,r.text; rid=r.json()['id']
        assert c.post(P+'/runs',json=payload,headers=h).json()['id']==rid
        assert c.post(P+f'/runs/{rid}/calculate',headers=h).status_code==409
        assert c.post(P+f'/runs/{rid}/validate',headers=h).status_code==200
        assert c.post(P+f'/runs/{rid}/calculate',headers=h).json()['result']['net']=='30000.00'
        assert c.post(P+f'/runs/{rid}/approve',headers=h).status_code==409
        assert c.get(P+f'/runs/{rid}/payslip-preview.pdf',headers=h).content.startswith(b'%PDF')
        assert c.get(P+f'/runs/{rid}',headers=auth(tenant=other,scopes=scopes,entities=[eid])).status_code==404

@pytest.mark.skipif(not os.getenv('P2_TEST_DATABASE_URL'),reason='disposable PostgreSQL not configured')
def test_simulation_persistence(monkeypatch,auth):
    from sqlalchemy.engine import make_url
    url=os.environ['P2_TEST_DATABASE_URL']; assert make_url(url).database=='ofc360_payroll_p2_test'
    monkeypatch.setenv('P2_DATABASE_URL',url); engine.cache_clear()
    tenant=str(uuid4()); scopes=['entity:create','simulation:write','simulation:read','simulation:review']
    with TestClient(app) as c:
        h=auth(tenant=tenant,scopes=scopes)
        eid=c.post(P+'/legal-entities',json={'name':'Synthetic entity','country':'IN','currency':'INR'},headers=h).json()['id']
        h=auth(tenant=tenant,scopes=scopes,entities=[eid]);h['Idempotency-Key']=str(uuid4())
        payload={'entity_id':eid,'inputs':[inputs().model_dump(mode='json')]}
        r=c.post(P+'/simulations',json=payload,headers=h);assert r.status_code==201,r.text
        sid=r.json()['id']; assert c.post(P+'/simulations',json=payload,headers=h).json()['id']==sid
        for version,action in enumerate(('validate','calculate','submit_review'),1):
            r=c.post(P+f'/simulations/{sid}/actions',json={'expected_version':version,'action':action},headers=h);assert r.status_code==200,r.text
        assert c.post(P+f'/simulations/{sid}/actions',json={'expected_version':4,'action':'approve'},headers=h).status_code==409
        reviewer=auth(sub='checker',tenant=tenant,scopes=scopes,entities=[eid]); assert c.post(P+f'/simulations/{sid}/actions',json={'expected_version':4,'action':'approve'},headers=reviewer).status_code==200
        assert c.get(P+f'/simulations/{sid}',headers=auth(tenant=str(uuid4()),scopes=scopes,entities=[eid])).status_code==404
        assert c.get(P+f'/simulations/{sid}/payslips/0.pdf',headers=h).content.startswith(b'%PDF')
