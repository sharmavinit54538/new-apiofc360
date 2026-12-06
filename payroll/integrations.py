"""Ports only: no Phase 1 access or payment rail connectivity."""
from typing import Protocol
from payroll.domain import PayrollInput, Result
class PayrollInputs(Protocol):
    async def snapshot(self, tenant_id: str, employment_ref: str, period_ref: str) -> PayrollInput: ...
class CountryPayrollProvider(Protocol):
    def preview(self, inputs: PayrollInput) -> dict: ...
class PaymentProvider(Protocol):
    async def submit_authorized(self, instruction: dict) -> dict: ...
class FilingProvider(Protocol):
    async def submit_authorized(self, filing: dict) -> dict: ...
class AccountingSink(Protocol):
    async def export(self, journal: dict) -> str: ...
class DisabledPaymentProvider:
    async def submit_authorized(self, instruction):
        raise PermissionError('live payments disabled; no approved provider')
class DisabledFilingProvider:
    async def submit_authorized(self, filing):
        raise PermissionError('live filings disabled; no approved provider')
