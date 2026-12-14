from datetime import date
from decimal import Decimal
from typing import Annotated
from fastapi import FastAPI, Depends, HTTPException, Header, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from iam.config import get_iam_settings
from iam.router import router as iam_router
from iam.onboarding_router import router as onboarding_router
from iam.work_policy_router import router as work_policy_router
from iam.dashboard_router import router as owner_dashboard_router
from iam.org_users_router import router as org_users_router
from workforce.router import router as workforce_router
from hros.router import router as hros_router
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import Field
from payroll.domain import Strict, PayrollInput, Result, Money, FXQuote, SettlementInput, calculate, convert, settlement_preview, PRECISION, digest
from payroll.countries import registry,country,currencies,gb_ni_preview
from payroll.security import principal,Principal
from payroll.db import session,engine
from payroll.repository import Repository
from payroll.models import Entity
from payroll.service import create_run,advance,authorized_run
from payroll.accounting import journal_preview
from payroll.documents import payslip_preview
from uuid import UUID

_iam_cfg = get_iam_settings()


class PayrollAPI(FastAPI):
    def build_middleware_stack(self):
        # ServerErrorMiddleware sits outside add_middleware, including for Exception handlers.
        return CORSMiddleware(
            super().build_middleware_stack(),
            allow_origins=_iam_cfg.cors_allowed_origins,
            allow_credentials=True,
            allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
            allow_headers=['Authorization', 'Content-Type', 'X-API-Key', 'X-CSRF-Token', 'Idempotency-Key'],
            expose_headers=['X-MFA-Required', 'Retry-After', 'X-Correlation-ID'],
        )


app = PayrollAPI(title='OFC360 Phase 2 Payroll & Enterprise IAM', version='0.2.0')
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(_iam_cfg.trusted_hosts))

@app.middleware('http')
async def security_headers_middleware(request: Request, call_next):
    # CORS alone cannot stop a simple cross-origin POST from rotating a cookie.
    origins = request.headers.getlist("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (
        (origins and (len(origins) != 1 or origins[0] not in _iam_cfg.cors_allowed_origins))
        or (not origins and request.headers.get("sec-fetch-site") == "cross-site")
    ):
        response = JSONResponse(status_code=403, content={"detail": "Untrusted request origin"})
    else:
        response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    if _iam_cfg.enforce_https:
        response.headers['Strict-Transport-Security'] = 'max-age=63072000; includeSubDomains; preload'
    return response

app.include_router(iam_router)
app.include_router(onboarding_router)
app.include_router(work_policy_router)
app.include_router(owner_dashboard_router)
app.include_router(org_users_router)
app.include_router(workforce_router)
app.include_router(hros_router)
P='/api/p2/payroll'
def financial_json(value):
    if isinstance(value,Decimal): return str(value)
    if isinstance(value,dict): return {k:financial_json(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [financial_json(v) for v in value]
    return value
Actor=Annotated[Principal,Depends(principal)]
DB=Annotated[AsyncSession,Depends(session,scope="function")]
@app.exception_handler(ValueError)
async def value_error(request,exc): return JSONResponse(status_code=422,content={'detail':'invalid calculation inputs or unsupported scope'})
@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={'detail': 'internal server error'},
                        headers={'Cache-Control': 'no-store'})
@app.get('/health/live')
def live(): return {'status':'alive','live_payroll_enabled':False}
@app.get('/health/ready')
async def ready():
    try:
        async with engine().connect() as c:
            await c.execute(text('SELECT 1 FROM p2_preview_runs LIMIT 1'))
            await c.execute(text('SELECT 1 FROM p2_legal_entities LIMIT 1'))
            await c.execute(text('SELECT 1 FROM p2_audit_events LIMIT 1'))
            await c.execute(text('SELECT 1 FROM p2_simulations LIMIT 1'))
    except Exception: raise HTTPException(503,'database unavailable or schema missing') from None
    return {'status':'preview_database_ready','live_payroll_enabled':False,'workers_checked':False}
@app.get(P+'/countries')
def countries_api(): return registry()
@app.get(P+'/countries/{code}/readiness')
def readiness(code:str):
    r=country(code.upper())
    if not r: raise HTTPException(404,'unknown country')
    return r
@app.get(P+'/currencies')
def currencies_api(): return currencies()
class NIRequest(Strict):
    niable_earnings:Money
    pay_date:date
    category:str
    frequency:str
    director:bool
@app.post(P+'/statutory/gb/ni-preview')
def ni(data:NIRequest,p:Actor):
    p.require('preview:compute'); return financial_json(gb_ni_preview(**data.model_dump()))
@app.post(P+'/previews',response_model=Result)
def preview(data:PayrollInput,p:Actor):
    p.require('preview:compute'); p.require_employment(data.employment_ref); return calculate(data)
class FXRequest(Strict):
    amount:Money
    quote:FXQuote
    on:date
@app.post(P+'/fx/preview')
def fx(data:FXRequest,p:Actor):
    p.require('preview:compute'); return financial_json(convert(data.amount,data.quote,data.on))
@app.post(P+'/settlements/preview')
def settlement(data:SettlementInput,p:Actor):
    p.require('preview:compute'); return financial_json(settlement_preview(data))
class EntityCreate(Strict):
    name:str=Field(min_length=1,max_length=200)
    country:str=Field(pattern=r'^[A-Z]{2}$')
    currency:str=Field(pattern=r'^[A-Z]{3}$')
@app.post(P+'/legal-entities',status_code=201)
async def entity_create(data:EntityCreate,p:Actor,s:DB):
    p.require('entity:create')
    if not country(data.country) or data.currency not in PRECISION: raise HTTPException(422,'unsupported entity inputs')
    e=await Repository(s,p.tenant).add(Entity(tenant_id=p.tenant,**data.model_dump()))
    return {'id':e.id,**data.model_dump(),'live_enabled':False}
@app.get(P+'/legal-entities/{id}')
async def entity_get(id:UUID,p:Actor,s:DB):
    p.require('entity:read',str(id)); e=await Repository(s,p.tenant).entity(str(id))
    if not e: raise HTTPException(404,'entity not found')
    return {'id':e.id,'name':e.name,'country':e.country,'currency':e.currency,'live_enabled':False}
class RunCreate(Strict):
    entity_id:UUID
    inputs:PayrollInput

def view(r): return {'id':r.id,'entity_id':r.entity_id,'status':r.status,'version':r.version,'input_hash':r.input_hash,'result':r.result,'live_enabled':False}
@app.post(P+'/runs')
async def run_create(data:RunCreate,p:Actor,s:DB,key:Annotated[str,Header(alias='Idempotency-Key',min_length=1,max_length=100)]):
    return view(await create_run(Repository(s,p.tenant),p,str(data.entity_id),data.inputs,key))
@app.get(P+'/runs/{id}')
async def run_get(id:UUID,p:Actor,s:DB): return view(await authorized_run(Repository(s,p.tenant),p,str(id),'preview:read'))
@app.post(P+'/runs/{id}/validate')
async def validate(id:UUID,p:Actor,s:DB): return view(await advance(Repository(s,p.tenant),p,str(id),'validate'))
@app.post(P+'/runs/{id}/calculate')
async def calc(id:UUID,p:Actor,s:DB): return view(await advance(Repository(s,p.tenant),p,str(id),'calculate'))
async def result_for(id,p,s):
    r=await authorized_run(Repository(s,p.tenant),p,str(id),'preview:read')
    if r.status!='CALCULATED': raise HTTPException(409,'not calculated')
    return Result.model_validate(r.result)
@app.get(P+'/runs/{id}/journal-preview')
async def journal(id:UUID,p:Actor,s:DB): return financial_json(journal_preview(await result_for(id,p,s)))
@app.get(P+'/runs/{id}/payslip-preview.pdf')
async def payslip(id:UUID,p:Actor,s:DB):
    return Response(payslip_preview(await result_for(id,p,s)),media_type='application/pdf',headers={'Cache-Control':'no-store','Content-Disposition':'attachment; filename="preview.pdf"'})
@app.post(P+'/runs/{id}/approve')
async def approve(id:UUID,p:Actor,s:DB):
    await authorized_run(Repository(s,p.tenant),p,str(id),'preview:write'); raise HTTPException(409,'live approval blocked: no validated country packs')

from payroll.payments import Batch,Reconciliation,batch_preview,reconcile_preview
@app.post(P+'/payments/batch-preview')
def payment_preview(data:Batch,p:Actor):
    p.require('preview:compute'); return financial_json(batch_preview(data))
@app.post(P+'/payments/reconciliation-preview')
def payment_reconciliation(data:Reconciliation,p:Actor):
    p.require('preview:compute'); return financial_json(reconcile_preview(data))

from payroll.domain import DraftTaxRequest,draft_tax_preview
@app.post(P+'/rules/draft-preview')
def rule_preview(data:DraftTaxRequest,p:Actor):
    p.require('preview:compute')
    if not country(data.pack.country): raise HTTPException(422,'unknown country')
    return financial_json(draft_tax_preview(data))

from payroll import simulation as sim
@app.post(P+'/simulations',status_code=201)
async def simulation_create(data:sim.SimulationCreate,p:Actor,s:DB,key:Annotated[str,Header(alias='Idempotency-Key',min_length=1,max_length=100)]):
    return sim.view(await sim.create(Repository(s,p.tenant),p,data,key))
@app.get(P+'/simulations/{id}')
async def simulation_get(id:UUID,p:Actor,s:DB):
    return sim.view(await sim.get(Repository(s,p.tenant),p,str(id),'simulation:read'))
@app.post(P+'/simulations/{id}/actions')
async def simulation_action(id:UUID,data:sim.SimulationAction,p:Actor,s:DB):
    scope='simulation:review' if data.action in ('approve','reject') else 'simulation:write'
    row=await sim.get(Repository(s,p.tenant),p,str(id),scope,True)
    try: sim.transition(row,data,p.sub)
    except ValueError as e: raise HTTPException(409,str(e)) from None
    await s.flush(); return sim.view(row)
@app.get(P+'/simulations/{id}/journal')
async def simulation_journal(id:UUID,p:Actor,s:DB):
    return sim.journal(await sim.get(Repository(s,p.tenant),p,str(id),'simulation:read'))
@app.get(P+'/simulations/{id}/payslips/{index}.pdf')
async def simulation_payslip(id:UUID,index:int,p:Actor,s:DB):
    row=await sim.get(Repository(s,p.tenant),p,str(id),'simulation:read')
    if row.result is None or digest(row.result)!=row.result_hash: raise HTTPException(409,'no intact calculation')
    if not 0<=index<len(row.result['employees']): raise HTTPException(404,'employee not found')
    return Response(payslip_preview(Result.model_validate(row.result['employees'][index]['result'])),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="simulation.pdf"'})

from payroll.statutory_us import FICARequest,fica_preview
@app.post(P+'/statutory/us/fica-preview')
def us_fica(data:FICARequest,p:Actor):
    p.require('preview:compute'); return financial_json(fica_preview(data))

from payroll.calendar_engine import CalendarRequest,periods
from payroll.loans import LoanRequest,schedule
@app.post(P+'/calendars/preview')
def calendar_preview(data:CalendarRequest,p:Actor):
    p.require('preview:compute'); return periods(data)
@app.post(P+'/loans/schedule-preview')
def loan_schedule(data:LoanRequest,p:Actor):
    p.require('preview:compute'); return financial_json(schedule(data))
