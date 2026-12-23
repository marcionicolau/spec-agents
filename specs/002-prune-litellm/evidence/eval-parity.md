# Eval parity gate (T024) — statistics live eval on the vendored host

2026-12-23, reference machine. Run: `examples/run_evals.py --mode live` through the shim-launched host
(7B Q4_K_M shared across aliases — the auto-discovery default path).

## Result: 2/4 passed, mean 0.450

| case | score | note |
|---|---|---|
| treatment_effect | 0.90 ✔ | 2 attempts |
| plot_types | 0.90 ✔ | 3 attempts |
| yield_drivers | 0.00 ✘ | no valid output in 3 attempts |
| seasonal_trend | 0.00 ✘ | no valid output in 3 attempts |

## Interpretation vs SC-002 (≥3/4 arm-B parity)

**Strictly: not met (2/4 < 3/4). Within measured noise: plausibly yes.**

- The 001 noise floor (arm A repeats) showed max per-case |Δ| = 0.90 — and `yield_drivers` is *exactly* the case
  that flapped 0.0 ↔ 0.9 between identical arm-A repeats. It failing here is consistent with run-to-run variance,
  not necessarily regression.
- `seasonal_trend` failed on BOTH 7B arms in 001 (B and C) while passing on the 14B arm A — a model-size
  capability effect, expected here with the 7B.
- Blocking practical issue discovered and fixed during attempts: machine baseline memory load (k3s/prometheus/desktop
  on 16GB) starved the host; the memory guard correctly failed fast 3× before memory freed. This is the guard
  working as designed — but it documents that 16GB shared-workstation deployments are marginal for 7B+ models.
- Grammar enforcement works: both passing cases needed only correction-loop retries, no transport errors.

## Follow-up

Re-run the gate when the machine is quieter (and ideally twice, given the noise floor). If yield_drivers
flaps consistently negative vs arm B, investigate sampling temperature/seed differences between the host's
default params and the eval harness arm-B configuration.
