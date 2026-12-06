# v0.2.0 release status — BLOCKED for live payroll

This consolidated ZIP is a development release, not the completed worldwide statutory system. It retains the independent Phase 2 source and adds executable batch simulation and new calculations. Phase 1 was not accessed, modified or deployed.

| Master requirement | Status / remaining work |
|---|---|
| Country and currency registries | 249 ISO country/territory records, 181 dataset currencies, 19 enabled preview currencies; localization/subdivisions/currency verification incomplete |
| Statutory packs | GB NI and US FICA narrow drafts; 247 other entries missing; no qualified approvals; all live processing disabled |
| Salary engine | Non-statutory arithmetic/proration; advanced compensation, gross-up, protected earnings, YTD and retroactive processing incomplete |
| Multi-entity and tenancy | Basic entities and tenant filtering; live DB integration and security validation pending |
| Payroll lifecycle | Non-payable batch rehearsal with maker/checker, locking, synthetic reconciliation and close; real financial lifecycle and reversals not implemented |
| Calendars and loans | Preview algorithms; persistence, deductions, local legal calendar policies incomplete |
| Payments, filings | Offline previews only; credentials, bank formats, verified providers and acknowledgement workflows missing |
| Accounting and documents | Balanced journal and PDF previews; actual ledger posting, legal/localized payslips, secure storage pending |
| FnF | Arithmetic preview; jurisdiction-specific legal rules and persistence pending |
| Infrastructure | Docker/Celery config, two Alembic revisions; no live database, broker, worker, Docker or online migration verified |
| QA | 74 passed, 2 skipped in this environment; no production data; concurrency, disaster recovery, independent compliance testing outstanding |
| Performance | Prior synthetic arithmetic benchmark retained, no new full-workflow throughput claim |

No production-ready country, live banking, government filing, or automatic deployment is claimed. Qualified jurisdiction-specific review, approved provider test access and a disposable infrastructure environment are necessary for release. No shortcuts to bypass these gates are provided.
