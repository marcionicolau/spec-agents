# Implementation Plan: Evaluate llm-host as LiteLLM Proxy Replacement

**Branch**: `001-llm-host-eval` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-llm-host-eval/spec.md`

## Summary

Run a controlled go/no-go evaluation of the causerie `llm-host` process (direct llama.cpp, OpenAI-compatible HTTP)
as a replacement for the LiteLLM proxy in front of Ollama. The evaluation harness lives in `specs/001-llm-host-eval/`
plus a small reusable launcher under `examples/evals/llmhost/`; no production code paths are modified (FR-010).
Primary measure: `examples/run_evals.py --mode live` on all three domains, run on both backends, plus targeted probes
for the issue-#212 questions (streaming truncation, JSON-mode self-correction counts, concurrency, timeouts, integrations).
Output: comparison artifact + decision record, linked from issue #212.

## Technical Context

**Language/Version**: Python ≥3.12 (spec-agents, uv workspace) · Node 22+ for the host process (verified working on v22.23.4 despite `engines: >=24`)
**Primary Dependencies**: causerie `engine/llm-host` dist + prebuilt `llama_addon.node` (Vulkan/CPU ggml backends) · LiteLLM proxy + Ollama (incumbent arm) · no new Python dependencies for the harness (stdlib + existing workspace)
**Storage**: evaluation artifacts as files under `specs/001-llm-host-eval/evidence/` (JSON + Markdown)
**Testing**: the evaluation IS the test; harness correctness verified by smoke tests with the tiny SmolLM2-360M GGUF before burning time on 9 GB models
**Target Platform**: Linux x86_64 evaluation machine, NVIDIA RTX 3060 (Vulkan), headless
**Project Type**: evaluation/benchmark harness — no shipped component
**Performance Goals**: eval suite completion per arm; timing recorded per scenario (ttft/tok-s exposed by host stats where available)
**Constraints**: FR-010 — LiteLLM proxy path never broken; host runs loopback-only; downloads limited to the required GGUF(s)
**Scale/Scope**: 3 domains × eval cases (statistics planner_cases.yaml, lakehouse_cases.yaml, coworker_cases.yaml) × 2–3 arms; 10 issue questions

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*
*No `.specify/memory/constitution.md` exists in spec-agents yet; gates derived from CLAUDE.md golden rules (the repo's non-negotiables).*

| Gate (CLAUDE.md golden rule) | Evaluation impact | Status |
|---|---|---|
| 1 — LLMs never compute | Harness adds no model-text-to-data path; evals measure the existing pipeline | PASS |
| 2 — Markdown/YAML contracts | No SKILL.md/AGENT.md changes in scope | PASS |
| 3 — core domain-agnostic | Harness lives outside packages; no domain-pack imports added anywhere | PASS |
| 4 — typed FabricError | No production code changes; probes report raw evidence only | PASS |
| 5 — no LLM-authored code execution | Unchanged; evaluation only runs existing evals | PASS |
| 6 — models by alias only | Both arms serve the same alias names; GGUF paths never enter spec-agents code | PASS |
| 7 — optional frameworks optional | Integration probes import lazily, skipped if extra missing | PASS |
| 8 — tests offline | No changes to `tests/`; evaluation artifacts are not in the CI suite | PASS |
| 9 — bounded agent trees | Eval budgets unchanged | PASS |

No violations. Re-checked post-design: unchanged — the harness is evaluation tooling, not a shipped runtime path.

## Project Structure

### Documentation (this feature)

```text
specs/001-llm-host-eval/
├── spec.md              # feature specification
├── plan.md              # this file
├── research.md          # Phase 0 output — smoke test + inspection findings (R1–R9)
├── data-model.md        # Phase 1 output — evaluation run/comparison/decision entities
├── quickstart.md        # Phase 1 output — reproduce the evaluation
├── contracts/           # Phase 1 output — harness interface contracts
│   └── harness.md
├── checklists/          # spec quality checklist
├── evidence/            # evaluation output artifacts (gitignored large files)
└── tasks.md             # Phase 2 output (/speckit-tasks)
```

### Source Code (repository root)

```text
examples/evals/llmhost/          # NEW — evaluation harness (not a shipped package)
├── host.py                       # launch/stop llm-host standalone, read model.json handshake
├── proxy.py                      # launch/stop the LiteLLM proxy (incumbent arm)
├── probes.py                     # targeted probes: streaming truncation, json mode, concurrency, timeouts
├── run.py                        # arm runner: eval suite × backend arm, writes evidence JSON
└── compare.py                    # builds the comparison artifact + decision-record input

specs/001-llm-host-eval/evidence/ # run outputs, probe outputs, comparison.md, decision.md
```

No changes under `packages/` are planned. If the go decision later requires a shipped backend adapter,
that is a follow-up feature with its own spec — explicitly out of scope here.

## Phase 0 — research summary

See [research.md](research.md). Headline findings:

- **R1**: llm-host launches standalone with plain node + three env vars; prebuilt addon present; RTX 3060 Vulkan available. VERIFIED by smoke test.
- **R3 (key)**: the HTTP alias path serves ONE shared model for all aliases (`cachedAliasSlot` in `main.ts`); model-per-alias does not exist host-side. The eval measures the effect of this, per issue Q2.
- **R5**: mid-stream generation failure ends SSE without `[DONE]` or error; `LiteLLMProxyBackend.stream()` accepts that as complete — silently truncated answers are possible. CONFIRMED by inspection; measurement in probes.
- **R4**: weight parity via bartowski Qwen2.5-14B-Instruct Q4_K_M GGUF download (~9 GB); ollama qwen2.5:14b-instruct is the same base/quant (packaging differences documented). Minimum download: one file. Optional second arm: Llama-3.1-8B Q5_K_M GGUF (already the causerie default, sha256 known).

## Phase 1 — design

### Evaluation arms

| Arm | Backend | Alias → model mapping | Purpose |
|---|---|---|---|
| A — incumbent | LiteLLM proxy → Ollama | planner=14b, writer=8b, fast=8b(qwen2.5:7b absent locally → document substitution) | baseline, as-deployed |
| B — host as-deployed | llm-host direct | all aliases = Qwen2.5-14B Q4_K_M (single shared model, gpuLayers auto) | the replacement candidate as it would actually run |
| C — controlled | LiteLLM proxy → Ollama, all aliases pinned to qwen2.5:14b | single shared model both sides | isolates transport/host differences from model-routing differences |

Arms B and C share the one-shared-model constraint, so B-vs-C isolates the host/proxy layer itself; A-vs-B is the deployment decision comparison.

### Harness design

1. **Launcher** (`host.py`): spawn `node <llm-host>/dist/main.js` with `CZ_NATIVE_DIR`, fresh `CAUSERIE_RUNTIME_DIR`/`APP_DATA_DIR` per run, `CAUSERIE_TEST_MODEL=<gguf>` pinning the shared model, `MODELS_DIR` pointed at the eval model library. Wait for `<rt>/model.json`, yield `{url, token, pid}`. Teardown: SIGTERM, then SIGKILL after grace; the fabric-service child is reaped with it (evidence note).
2. **Config overlay**: the eval suite reads `AgentsConfig.load(examples/research_team)` whose fabric.md hardcodes the proxy url. Harness copies the agents config tree to a temp dir, rewrites `llm.base_url`/`api_key` (or deletes them so env wins) — golden rule: aliases unchanged, only the transport coordinates.
3. **Arms runner** (`run.py`): for each arm × domain: launch backend → run `evaluate(domain, "live")` equivalent with the overlay config → capture per-case pass/fail, self-correction attempts, timings, backend errors → write `evidence/<arm>-<domain>.json`. Restart backend process between domains (crash isolation).
4. **Probes** (`probes.py`), each a small script writing one evidence JSON:
   - `stream-truncation`: request a long generation, kill/cancel mid-stream (host `_testFault` hooks require IPC — simpler: SIGKILL the host mid-stream) and record what `LiteLLMProxyBackend.stream()` surfaces on each arm.
   - `json-mode`: N=20 identical planner-shaped prompts with `json_mode` per arm; count valid-JSON-first-try and correction attempts.
   - `concurrency`: 4 parallel chat requests per arm; record queueing, errors, total wall time.
   - `output-limit`: no `max_tokens` long-form prompt; record completion length + finish_reason presence.
   - `timeout`: prompt engineered for very long generation with `timeout_s` small; observe client-side vs server-side timeout behaviour.
   - `integrations`: one OpenAI-compatible call through PydanticAI/DSPy/CrewAI adapter paths per arm (skip if extra absent).
5. **Comparison** (`compare.py`): paired per-scenario table A/B/C, score deltas, failure deltas, correction-attempt deltas, timing deltas; run-to-run variance estimate from repeated proxy arm (arm A run twice — variance baseline needed for SC-003).
6. **Decision record**: `evidence/decision.md` + the ten issue questions answered in `evidence/questions.md`, each marked verified-by-test / verified-by-inspection / unresolved-with-reason; posted as a comment on issue #212.

### Risk register

- **9 GB download time** — start the GGUF download first, run harness development against SmolLM2-360M (already on disk) in parallel.
- **VRAM ceiling (12 GB RTX 3060)**: 14B Q4_K_M + 16k ctx may not fully fit; `gpuLayers: auto` degrades to partial offload — record offload level; both arms then share the same hardware reality (ollama also uses the GPU).
- **ollama qwen2.5:7b-instruct missing locally** — proxy arm's local-fast alias references it; either pull it (small, 4.7 GB) or document the substitution before baseline runs.
- **Eval runtime**: 7–14B local models, multi-domain — expect hours per full pass; mitigate with domain prioritization (statistics first, it is the calibration domain) and parallelizing only where safe (GPU is serial anyway).
- **llm-host fabric-service child**: spawns per launch; ensure teardown kills the process group.
