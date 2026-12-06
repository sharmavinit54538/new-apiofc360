# Performance report

Actual measurements are in `benchmark.json` and, if present, `benchmark-large.json`. Single-process synthetic four-line arithmetic preview, no statutory rules, data fetching, DB writes, queue processing, PDF, payment, concurrency or lifecycle. No direct comparison with Phase 1 or complete statutory payroll. The script supports the requested 100 to 1,000,000 volumes; measurements reflect this runtime only. Python/platform/CPU count, worker count, p50/p95/p99, throughput, failure count and peak RSS are recorded. Hardware model, real-world workload and distributed latency not validated. Full master performance targets remain unverified.

## v0.2.0 update

Existing benchmark is inherited from v0.1.0 and not rerun for v0.2.0. It measures basic pure arithmetic only, not new batch simulation.
