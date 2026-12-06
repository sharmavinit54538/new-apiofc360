"""Deterministic calendar previews. No inferred national holidays or statutory deadlines."""
from calendar import monthrange
from datetime import date,timedelta
from typing import Literal
from pydantic import Field,model_validator
from payroll.domain import Strict

class CalendarRequest(Strict):
    start:date
    end:date
    frequency:Literal['daily','weekly','biweekly','semimonthly','monthly','custom']
    custom_days:int|None=Field(default=None,ge=1,le=366)
    pay_lag_days:int=Field(default=0,ge=0,le=60)
    banking_holidays:tuple[date,...]=Field(default=(),max_length=1000)
    @model_validator(mode='after')
    def check(self):
        if self.end<self.start or (self.end-self.start).days>366*5 or self.end.year>=9999: raise ValueError('invalid calendar span')
        if (self.frequency=='custom')!=(self.custom_days is not None): raise ValueError('custom_days required only for custom frequency')
        return self

def periods(data:CalendarRequest):
    current=data.start; rows=[]; holidays=set(data.banking_holidays)
    while current<=data.end:
        if data.frequency in ('monthly','semimonthly'):
            day=15 if data.frequency=='semimonthly' and current.day<=15 else monthrange(current.year,current.month)[1]
            end=current.replace(day=day)
        else:
            days={'daily':1,'weekly':7,'biweekly':14,'custom':data.custom_days}[data.frequency]
            end=current+timedelta(days=days-1)
        end=min(end,data.end); nominal=end+timedelta(days=data.pay_lag_days); pay=nominal
        while pay.weekday()>=5 or pay in holidays: pay+=timedelta(days=1)
        rows.append({'start':current,'end':end,'nominal_pay_date':nominal,'pay_date':pay})
        current=end+timedelta(days=1)
    return {'periods':rows,'policy':'forward to Monday-Friday non-holiday; caller-supplied holidays only','live_enabled':False}
