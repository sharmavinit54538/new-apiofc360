import pytest
from payroll.payments import Batch,Reconciliation,batch_preview,reconcile_preview
from decimal import Decimal

def batch(): return Batch(currency='USD',instructions=[{'obligation_ref':'A','beneficiary_ref':'SYNTHETIC','amount':'100.00'}])
def test_batch():
    assert batch_preview(batch())['total']==Decimal('100.00')
    with pytest.raises(ValueError): Batch(currency='USD',instructions=batch().instructions*2)
    with pytest.raises(ValueError): Batch(currency='JPY',instructions=[{'obligation_ref':'A','beneficiary_ref':'S','amount':'1.25'}])
def test_reconciliation():
    a={'obligation_ref':'A','external_ref':'TEST1','amount':'100.00','currency':'USD'}
    r=reconcile_preview(Reconciliation(batch=batch(),evidence=[a])); assert r['matched'] and not r['live_enabled']
    assert not reconcile_preview(Reconciliation(batch=batch(),evidence=[]))['matched']
    with pytest.raises(ValueError): reconcile_preview(Reconciliation(batch=batch(),evidence=[a,a]))
