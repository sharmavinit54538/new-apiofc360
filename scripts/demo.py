"""Synthetic local demonstration; does not touch database, provider, or production resources."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from uuid import uuid4
from payroll.domain import PayrollInput,digest
from payroll.models import Simulation
from payroll.simulation import SimulationCreate,SimulationAction,transition,journal,view

def main():
    items=tuple(PayrollInput(employment_ref=f'SYNTHETIC-{n}',currency='INR',period_start='2026-11-01',period_end='2026-11-30',pay_date='2026-12-01',salary='30000',input_source_ref='demo',scheduled_units='30',paid_units='25') for n in range(1,4))
    data=SimulationCreate(entity_id=uuid4(),inputs=items)
    row=Simulation(id=str(uuid4()),entity_id=str(data.entity_id),created_by='synthetic-maker',snapshot=data.model_dump(mode='json'),input_hash=digest(data),version=1,status='DRAFT',events=[])
    for action in ('validate','calculate','submit_review','approve','lock','simulate_payment','reconcile','close'):
        evidence=[{'obligation_ref':i['obligation_ref'],'external_ref':f'SYNTHETIC-{n}','amount':i['amount'],'currency':'INR'} for n,i in enumerate(row.payment['instructions'])] if action=='reconcile' else []
        transition(row,SimulationAction(action=action,expected_version=row.version,evidence=evidence),'synthetic-checker' if action=='approve' else 'synthetic-maker')
    print(json.dumps({'status':row.status,'totals':row.result['totals'],'journal':journal(row),'live_enabled':False},indent=2))
if __name__=='__main__':main()
