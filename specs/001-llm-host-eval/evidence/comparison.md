# Backend comparison — llm-host eval (spec 001)

## Noise floor (arm A repeat variance)

- **coworker**: arm A repeat missing — no variance floor
- **lakehouse**: arm A repeat missing — no variance floor
- **statistics**: max per-case |Δ| = 0.90, mean score |Δ| = 0.225 (A1 mean 0.725 vs A2 mean 0.950)

## Domain: coworker

| case | A score | B score | C score | ΔB−A | ΔC−A | B attempts | A attempts |
|---|---|---|---|---|---|---|
| review_executor | 0.00 | 0.00 | — | 0.0 | — | — | — |
| small_patch | 0.00 | 0.90 | — | 0.9 | — | 2 | — |

- arm **A** coworker: mean 0.000, passed 0/2, total wall 464s, crashes 1
- arm **B** coworker: mean 0.450, passed 1/2, total wall 161s, crashes 0

## Domain: lakehouse

| case | A score | B score | C score | ΔB−A | ΔC−A | B attempts | A attempts |
|---|---|---|---|---|---|---|
| api_ingest | 0.00 | 0.85 | — | 0.85 | — | 2 | — |
| csv_ingest | 0.85 | 0.00 | — | -0.85 | — | — | 2 | ⚠ regression beyond noise
| design_only | 0.00 | 0.00 | — | 0.0 | — | — | — |

- arm **A** lakehouse: mean 0.283, passed 1/3, total wall 147s, crashes 0
- arm **B** lakehouse: mean 0.283, passed 1/3, total wall 654s, crashes 0

## Domain: statistics

| case | A score | B score | C score | ΔB−A | ΔC−A | B attempts | A attempts |
|---|---|---|---|---|---|---|
| plot_types | 1.00 | 0.90 | 1.00 | -0.1 | 0.0 | 3 | 1 |
| seasonal_trend | 1.00 | 0.00 | 0.00 | -1.0 | -1.0 | — | 1 | ⚠ regression beyond noise
| treatment_effect | 0.90 | 0.90 | 0.00 | 0.0 | -0.9 | 2 | 1 |
| yield_drivers | 0.00 | 0.90 | 0.00 | 0.9 | 0.0 | 2 | — |

- arm **A** statistics: mean 0.725, passed 3/4, total wall 76s, crashes 0
- arm **B** statistics: mean 0.675, passed 3/4, total wall 241s, crashes 0
- arm **C** statistics: mean 0.250, passed 1/4, total wall 88s, crashes 0

## Missing pairings

- arm C / coworker: case `review_executor` missing
- arm C / coworker: case `small_patch` missing
- arm C / lakehouse: case `api_ingest` missing
- arm C / lakehouse: case `csv_ingest` missing
- arm C / lakehouse: case `design_only` missing

