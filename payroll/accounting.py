from decimal import Decimal
from payroll.domain import Result, digest

def journal_preview(result: Result):
    rows=[{'account':'WAGE_EXPENSE','debit':result.gross,'credit':Decimal(0)}, {'account':'EMPLOYER_CONTRIBUTION_EXPENSE','debit':result.employer_contributions,'credit':Decimal(0)}, {'account':'DEDUCTION_PAYABLE_UNCLASSIFIED','debit':Decimal(0),'credit':result.deductions}, {'account':'EMPLOYER_CONTRIBUTION_PAYABLE','debit':Decimal(0),'credit':result.employer_contributions}, {'account':'NET_WAGE_PAYABLE','debit':Decimal(0),'credit':result.net}]
    if sum(r['debit'] for r in rows)!=sum(r['credit'] for r in rows): raise ValueError('unbalanced journal')
    return {'currency':result.currency,'lines':rows,'source_hash':digest(result),'status':'PREVIEW_NOT_POSTED'}
