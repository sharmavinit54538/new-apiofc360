# OFC360 Phase 2 — Global Workforce Management Architecture

## 1. Integrated Workforce-to-Payroll Flow
```mermaid
flowchart LR
    SHIFT[Shift Management] --> ROSTER[Roster Publication]
    ROSTER --> ATT[Attendance Punches & Sessions]
    LEAVE[Leave Ledger & Approvals] --> SNAP[Payroll Snapshot Finalization]
    ATT --> SNAP
    TS[Timesheet Allocations] -.->|Cost Allocation Only| SNAP
    SNAP -->|Idempotent Delivery| PAYROLL[Phase 2 Payroll]
    SNAP -->|Post-Lock| ADJ[Linked Payroll Adjustment]
```

## 2. DST & Timezone Materialization
- All shift intervals are stored as half-open `[start_instant, end_instant)` UTC timestamps derived from local wall-clock intent and IANA timezone (`zoneinfo.ZoneInfo`).
- Ordinary 22:00–06:00 night shift = 480 elapsed minutes; spring-forward night = 420 elapsed minutes.
