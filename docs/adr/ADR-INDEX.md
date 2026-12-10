# Architecture Decision Record Index

Per DOC-000 §4, this index covers **only** decisions taken during Phase 1
implementation. The locked architecture decisions (S1-S3, MAP, A1-A4, C1-C2,
P1) live in `CLAUDE.md` "Ground Truth Constraints" and are **not** duplicated
here. ADRs cite them by ID.

| ID | Title | Status | Date | Relates to |
|---|---|---|---|---|
| [ADR-0001](ADR-0001-beaufort-as-float.md) | Beaufort number is represented as a float, not an integer | APPROVED | 2026-08-03 | `[C1]`, `[A2]`, `[A3]` |

## Pending

Decisions surfaced but not yet taken. These are open questions, not records.

| Question | Surfaced by | Blocks | Notes |
|---|---|---|---|
| Kwon sector boundary placement | Task 1, `units.py` | Task 4 (A3) | `SECTOR_UPPER_BOUNDS_DEG_UNVERIFIED` in code. The convention (0° = head, 180° = following) is certain; the partition points are not. Blocked on source acquisition — see below. |

## Blocked on external source acquisition

| Item | Needed for | Status |
|---|---|---|
| Kwon (2008), *Speed loss due to added resistance in wind and waves*, The Naval Architect (RINA), pp 14-16 — or a credible secondary source reproducing its direction-reduction coefficient table | Task 4 (A3): OI-1 sector boundaries, OI-2 resistance-ordering check, ADR-0001 verification | **NOT OBTAINED.** Paywalled RINA trade publication, no open-access full text located. Candidate substitutes identified — see MOD-001 §9. Sourcing is not a coding task; it must run in parallel with Tasks 2-3, not block them. |
