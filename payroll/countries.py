from datetime import date
from decimal import Decimal as D
from functools import lru_cache
import pycountry
from payroll.domain import Rule, Band, evaluate_rules, PRECISION

@lru_cache(maxsize=1)
def registry():
    return tuple({'code':c.alpha_2,'name':c.name,'readiness':'PARTIALLY_SUPPORTED' if c.alpha_2 in {'GB','US'} else 'RULES_MISSING','live_enabled':False} for c in sorted(pycountry.countries,key=lambda c:c.alpha_2))

def country(code):
    return next((c.copy() for c in registry() if c['code']==code),None)

def currencies():
    return [{'code':c.alpha_3,'name':c.name,'preview_minor_units':PRECISION.get(c.alpha_3),'preview_enabled':c.alpha_3 in PRECISION} for c in sorted(pycountry.currencies,key=lambda c:c.alpha_3)]

GB_NI_METADATA={'country':'GB','version':'2026-27-ni-a-weekly-draft.1','authority':'HMRC','source':'https://www.gov.uk/guidance/rates-and-thresholds-for-employers-2026-to-2027','effective_start':'2026-04-06','effective_end':'2027-04-05','classification':'ordinary weekly category A, non-director','review_status':'VALIDATION_PENDING','live_enabled':False,'rounding':'preview half-up; exact statutory rounding not certified','validation_tests':['test_ni_thresholds']}
GB_RULES=(Rule(code='EE_NI',base='gross',bands=(Band(upper=D('242'),rate=D('0')),Band(upper=D('967'),rate=D('.08')),Band(rate=D('.02')))),Rule(code='ER_NI',base='gross',bands=(Band(upper=D('96'),rate=D('0')),Band(rate=D('.15')))))

def gb_ni_preview(niable_earnings:D, pay_date:date, category:str, frequency:str, director:bool):
    if category!='A' or frequency!='weekly' or director or not date(2026,4,6)<=pay_date<=date(2027,4,5): raise ValueError('outside supported NI preview scope')
    return {'metadata':GB_NI_METADATA.copy(),'contributions':evaluate_rules(GB_RULES,{'gross':niable_earnings},'GBP'),'warning':'NI only; not full payroll; no live processing'}
