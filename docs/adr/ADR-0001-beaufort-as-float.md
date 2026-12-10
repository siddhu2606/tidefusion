# ADR-0001: Beaufort number is represented as a float, not an integer

**Document ID:** ADR-0001
**Version:** 1.0
**Status:** APPROVED
**Owner:** Engineering
**Date:** 2026-08-03
**Supersedes:** —
**Superseded by:** —
**Relates to constraints:** `[C1]` (conversion lives in `units.py`), `[A2]` (time-layered DP), `[A3]` (Kwon added resistance)

---

## 1. Context

`beaufort_from_wind_mps()` converts ERA5 wind speed in m/s into a Beaufort
number, which is the input Kwon's method uses to look up an added-resistance
coefficient.

Kwon's coefficients are tabulated at **integer** Beaufort numbers. The Beaufort
scale is itself a banded scale: every wind speed inside a band is, by
definition, the same Beaufort number.

The DP solver `[A2]` minimises fuel over a `(cell, time_bucket,
speed_on_last_leg)` state space. It selects between candidate cells by
comparing their edge costs. Whatever `beaufort_from_wind_mps()` returns
therefore does not merely describe the weather — it determines whether the
solver can *see a difference* between two neighbouring cells at all.

This forced a decision that a pure conversion module would not normally have
to make.

## 2. Decision

**`beaufort_from_wind_mps()` returns a float**, obtained by inverting the
standard relation `v = 0.836 · B^1.5`, and does **not** clamp the top of the
scale. Task 4 (A3) owns interpolation between Kwon's tabulated coefficients
and owns any clamping decision, because both are physics calls rather than
conversions.

## 3. Alternatives Considered

| Alternative | Why not |
|---|---|
| **Integer Beaufort** (banded, faithful to Kwon's table) | Makes the solver's cost surface a step function. Every cell inside one Beaufort band costs identically, so the DP cannot distinguish between them — and it cannot distinguish precisely in the marginal cases weather routing exists to find. A router that only reacts when weather crosses a band boundary is blind to the gradient it is supposed to be following. |
| **Float, clamped at Beaufort 12** | Clamping is a physics decision about where Kwon's method stops being valid. It belongs with the model, not the conversion. Clamping here would also silently flatten the cost surface in exactly the severe conditions the router most needs to avoid. |
| **Return the raw m/s and let the fuel model band it** | Violates `[C1]` — the m/s-to-Beaufort mapping is a unit conversion and must live in `units.py`. It would also push the same decision one module downstream without resolving it. |

## 4. Consequences

**Accepted costs.** The solver will interpolate between coefficients Kwon did
not validate. Kwon published values at integer Beaufort; a fractional Beaufort
of 6.4 implies a coefficient that no measurement supports directly. We are
trading a small, bounded fidelity loss against the model for a large gain in
what the optimiser can perceive.

**Benefits.** The cost surface stays smooth and monotonic in wind speed, so the
DP can rank cells that fall inside the same Beaufort band. This matters most in
moderate conditions, which is where most of a voyage is spent and where the
marginal routing decisions live.

**Reversal cost.** One line in `maritime/units.py` (wrap the return in
`round()` or `math.floor()`), plus whatever interpolation Task 4 built on top.
Explicitly cheap — this was a factor in taking the decision now rather than
deferring it.

## 5. Verification

Task 4 (A3), once Kwon's table is in hand, runs a sensitivity check: solve one
corridor twice, once with integer Beaufort and once with float, and compare the
resulting routes and fuel figures.

- If the routes differ materially, this decision is doing real work and stands.
- If the routes are identical, the smoothness argument was theoretical for this
  problem size, and integer Beaufort is preferable on fidelity grounds. Revisit
  via a superseding ADR.

---

## Revision History

| Version | Date | Author | Change |
|---|---|---|---|
| 1.0 | 2026-08-03 | Engineering | Initial issue. Promoted from ADR-INDEX "Pending" after Task 1 review; decision confirmed by product owner. |
