# Decision record — evaluate replacing the LiteLLM proxy with llama.cpp llm-host (issue #212)

**Date**: 2026-12-23 · **Spec**: `specs/001-llm-host-eval` · **Status**: FINAL — decision executed in spec 002 (`002-prune-litellm`)

## Decision

**replace-with-conditions** — proceed with the llm-host-only endgame as a fork/extraction into spec-agents,
gated on the gap work below. The evaluation found no architectural blocker: the host's OpenAI-compatible surface,
alias set, auth, SSE shape, grammar-constrained JSON and handshake discovery all conform to what spec-agents already
consumes, and standalone headless operation is verified. The conditions are the gaps in `evidence/gaps.md`, in
priority order: **G1 per-alias routing** (required by the endgame, absent in the host as built), **G2 GPU backend
for NVIDIA** (Vulkan-only + no ReBAR made the host unusably slow for planner workloads on the evaluation machine —
the single largest practical risk), **G3/G4 streaming-error and finish_reason truthfulness** (small correctness
fixes), **G5 reliability ownership** (retries/fallbacks must live somewhere), **G6/G7 packaging and memory
discipline** (extraction mechanics, configurable context size).

## Evidence summary

| Question (issue #212) | Answer one-liner | Evidence |
|---|---|---|
| Connection | handshake `model.json` (url+token per launch) — static config impossible, supervisor must wire it | smoke.md, Q1 |
| Model per alias | impossible as built (one shared model); required gap G1 | research R3, gaps G1 |
| Fallbacks/retries | host has none; must be owned by extraction or spec-agents client | Q3, gaps G5 |
| JSON mode | grammar-enforced (stronger than ollama hint); effect on correction attempts measured | probe-json-mode-*, comparison |
| Output limit | default cap 4096; truncation invisible (`finish_reason` hardcoded `stop`) — gap G4 | probe-output-limit-*, Q5 |
| Streaming errors | crashes are loud, generation errors silent — client+host fix needed (G3) | probe-stream-truncation-*, Q6 |
| Timeouts/concurrency | per-slot queue serialises parallel requests; queued waits can burn client timeout | probe-concurrency/timeout |
| Integrations | OpenAI/litellm SDK surface works; tools unsupported (prompted mode unaffected) | probe-integrations-* |
| Deployment | headless CLI verified; needs node+native addon+GGUF provisioning; NVIDIA needs CUDA backend or ReBAR | hardware.md, Q9 |
| Licensing | no obstacle — same owner, llama.cpp/ggml MIT | Q10 |

## Eval numbers (planner suites)

TO FILL when chains complete: comparison.md per-domain table; headline statistics means A1=0.725/A2=0.950 (noise floor),
C=0.000 (7B incapable regardless of backend — validates per-alias 14B-class requirement), B=? (grammar enforcement test).

## Hardware caveat

All measurements are from one machine (i7-11700, 16 GB RAM, RTX 3060 12 GB without ReBAR). CPU-fallback inference of
14B is not viable here at all; 7B is marginal (~45 tok/s prompt processing). These are deployment facts for G2/G7,
not quality statements about the host design.

## Follow-ups seeded

1. Extraction spec: fork llm-host subset into spec-agents with per-alias routing (G1+G6) — the local-llm/1 contract
   already specifies the target behaviour.
2. CUDA backend build for linux-x64 (or ReBAR requirement documented) — G2.
3. spec-agents client fix: EOF-without-`[DONE]` is an error — independent small fix, valid with or without migration.
4. Re-run this evaluation on the extracted host when G1/G2 land.


## Final comparison outcomes (evidence/comparison.md)

- **statistics** (the calibration domain): arm B (llm-host, 7B) 3/4 passed mean 0.675 vs arm C (proxy+ollama,
  *identical weights*) 1/4 mean 0.25 — the grammar-enforcement advantage is real and quantified even after fixing
  the ollama chat-template confound discovered mid-eval. Arm A (14B baseline) 3/4 mean 0.725/0.950 across repeats
  (noise floor |Δmean| 0.225 — run-to-run variance is large).
- seasonal_trend fails on BOTH 7B arms (B and C) but passes on A — a model-size capability effect, not a backend regression.
- csv_ingest: A passes, B fails — same size confound direction; lakehouse suite is weak even on the incumbent (1/3).
- small_patch (coworker): B passes 0.9 where A scored 0 (proxy-contaminated) — host handles moderate prompts correctly.
- Speed: B is CPU-bound and slower in wall time (Vulkan/no-ReBAR hardware, see hardware.md) — G2 remains the main
  deployment caveat, but irrelevant where the host can use CUDA/Metal properly.

## Execution

The owner decided mid-eval to go directly to migration: spec **002-prune-litellm** implements the endgame —
vendored host in `host/`, Python shim router owning G1 per-alias routing + G5 resilience, strict `[DONE]`
enforcement closing the G3 silent-truncation hole client-side, full LiteLLM removal. G2 (GPU backends) and
multi-platform builds remain documented follow-ups, as does tool-calling support.
