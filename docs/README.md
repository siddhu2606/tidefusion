# Documentation Process

**Document ID:** DOC-000
**Version:** 1.0
**Status:** APPROVED
**Owner:** Engineering
**Effective:** 2026-08-03
**Supersedes:** —

---

## 1. Purpose

Defines how this project documents its code and its decisions, so that a
reader six months from now can determine *what* a module guarantees, *why* it
was built that way, and *whether* those guarantees are actually verified.

This project has an unusual risk profile: its characteristic failure is a
wrong answer with no runtime signal — a route that looks plausible, reports a
fuel saving, and is silently wrong. Documentation here is therefore not
decoration. Its job is to make undocumented assumptions visible before they
become silent defects.

## 2. Scope

Applies to every module under `maritime/` and every architectural decision
made during Phase 1 implementation.

Out of scope: inline code comments (governed by ordinary code review),
and the locked architecture decisions themselves (see §4).

## 3. Document Types

| Prefix | Type | One per | Purpose |
|---|---|---|---|
| `DOC` | Process | — | How we work. This document. |
| `MOD` | Module Specification | code module | Interface contract, conventions, verification record |
| `ADR` | Architecture Decision Record | decision | A decision made during build, with alternatives and consequences |

Location:

```
docs/
  README.md                       DOC-000, this document
  templates/
    MODULE-SPEC-TEMPLATE.md
    ADR-TEMPLATE.md
  modules/
    MOD-NNN-<name>.md
  adr/
    ADR-INDEX.md
    ADR-NNNN-<slug>.md
```

## 4. Authority and the No-Duplication Rule

**`CLAUDE.md` "Ground Truth Constraints" is the single authority for the
locked architecture decisions (S1-S3, MAP, A1-A4, C1-C2, P1).**

ADRs **must not** restate those decisions. Two documents claiming to define
the same architecture will drift, and the drift is silent — a reader
consulting the stale one makes a wrong call believing they checked.

ADRs are therefore written **only** for decisions taken during implementation
that CLAUDE.md does not already settle. Where a MOD or ADR depends on a
locked decision, it **cites** the constraint ID (e.g. `[C1]`) rather than
reproducing its text.

If implementation reveals that a locked decision is wrong, the Standing Rules
in CLAUDE.md apply: stop and flag it. Do not write an ADR that quietly
overrides a locked decision.

## 5. Document Control Block

Every MOD and ADR opens with:

| Field | Meaning |
|---|---|
| Document ID | `MOD-NNN` / `ADR-NNNN`, allocated sequentially, never reused |
| Version | `MAJOR.MINOR`. MAJOR on a breaking interface change, MINOR otherwise |
| Status | `DRAFT` → `IN REVIEW` → `APPROVED` → `SUPERSEDED` |
| Owner | Person accountable for accuracy |
| Date | Last modification |
| Supersedes / Superseded by | Document ID, or `—` |
| Implements | Constraint IDs from CLAUDE.md, or `—` |

A **Revision History** table closes every document: version, date, author,
summary of change. Append-only — never edit a prior row.

## 6. Traceability Requirement

Every MOD carries a **Requirement Traceability Matrix** mapping:

```
constraint clause  →  implementing symbol  →  verifying test ID
```

A clause with no verifying test is an **open item**, listed as such in §Open
Items. It is not permitted to silently disappear.

This is the mechanism that catches the specific failure the Per-Task Loop
warns about: *"a passing test suite that never touches the wave-direction
convention proves nothing about the wave-direction bug."* The matrix makes
that gap visible on the page.

## 7. Verification Record

Every MOD carries a **Verification Record** stating, at minimum:

- the exact command used to run the tests
- pass/fail counts from a real run, not a summary from memory
- any test deliberately skipped, and why
- the result of any mutation check performed (see §8)

## 8. Mutation Check Convention

For any module whose failure mode is silent, the MOD must record at least one
**mutation check**: deliberately introduce the specific defect the tests exist
to catch, confirm the suite fails, revert.

A test that passes proves the code does something. A mutation check proves the
test would have caught the thing we are afraid of. For this codebase the
second is the one that matters.

## 9. Uncertainty Disclosure

Where a documented value is unverified against a primary source, it is marked
`UNVERIFIED` in both the code and the MOD, with a named owner task for
resolution. Confident-looking documentation of an unverified number is worse
than an explicit gap, because it stops anyone from checking.

## 10. Lifecycle

| Event | Action |
|---|---|
| New module written | Author MOD at `DRAFT`, promote to `APPROVED` when its Verification Record is populated from a real run |
| Interface changes | Bump MAJOR, append Revision History row |
| Decision taken during build | Author ADR, add to `ADR-INDEX.md` |
| Decision reversed | New ADR superseding the old; mark the old `SUPERSEDED`, never delete |

---

## Revision History

| Version | Date | Author | Change |
|---|---|---|---|
| 1.0 | 2026-08-03 | Engineering | Initial issue. Established during Task 1 (units.py). |
