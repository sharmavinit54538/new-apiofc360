# Performance Report — OFC360 Phase 2

[← Back to README](../README.md)

> [!NOTE]
> **Scope:** Single-process, in-memory `calculate()` benchmark with synthetic 4-component payloads (`docs/benchmark.json`, `docs/benchmark-large.json`). **Excludes** database I/O, HTTP serialization, JWT verification, and statutory rule evaluation.

| Employees | Elapsed (s) | Throughput (emp/s) | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|---|
| 100 | 0.003650 | 27,395.20 | 0.028779 | 0.055367 | 0.093554 | 0 |
| 1,000 | 0.032343 | 30,918.14 | 0.027742 | 0.043705 | 0.084235 | 0 |
| 10,000 | 0.312146 | 32,036.26 | 0.027442 | 0.034502 | 0.060462 | 0 |
| 50,000 | 1.555591 | 32,142.12 | 0.027341 | 0.033532 | 0.060403 | 0 |
| 100,000 | 3.144437 | 31,802.20 | 0.027201 | 0.037857 | 0.065048 | 0 |
| 500,000 | 16.179542 | 30,903.22 | 0.027461 | 0.045529 | 0.081563 | 0 |
| 1,000,000 | 32.121603 | 31,131.70 | 0.027532 | 0.043345 | 0.074693 | 0 |
