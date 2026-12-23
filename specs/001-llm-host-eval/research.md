# Research: llm-host evaluation (Phase 0)

**Date**: 2026-12-23 · **Branch**: `001-llm-host-eval`

## R1 — Can llm-host run standalone, outside causerie supervision?

**Decision**: Yes, verified by smoke test on the evaluation machine.
**Evidence**: launched with plain `node` v22.23.4 (`engines` says >=24, but dist/main.js runs on 22) with
`CZ_NATIVE_DIR=<causerie-code>/engine/native/out/linux-x64 CAUSERIE_RUNTIME_DIR=<tmp>/rt APP_DATA_DIR=<tmp>/data CAUSERIE_LLM_HOST_SOCK=<tmp>/host.sock`.
The prebuilt native addon exists at `engine/native/out/linux-x64/llama_addon.node` (Vulkan backend loaded, RTX 3060 detected,
CPU icelake backend as fallback). The process wrote `<rt>/model.json` = `{url, token, pid, version, device, contextTokens: 16384}`
and served `GET /v1/models` listing exactly the spec-agents aliases: `local-planner`, `local-planner-fallback`, `local-writer`,
`local-fast` (plus `local-extract`). It also auto-spawns a fabric-service child — harmless for the evaluation, noted as noise.
**Alternatives considered**: running through the Electron shell binary in `ELECTRON_RUN_AS_NODE=1` mode (works per causerie's
G1 gate harness `run-g1.sh`, unnecessary since plain node works); rebuilding the addon (unnecessary, prebuilt artifact present).

## R2 — Connection discovery (issue Q1)

**Decision**: read `<runtimeDir>/model.json` after launch; export `LITELLM_BASE_URL=<url>` and `LITELLM_API_KEY=<token>`
for the eval process (or write them into fabric.md — file takes precedence over env, so env only works if fabric.md
has no explicit values; the harness must cope with both).
**Evidence**: `LLMSettings` in `agent_fabric/llm/backends.py` defaults to env vars; `examples/research_team/fabric.md`
hardcodes `base_url: http://localhost:4000/v1` + `api_key: sk-local-dev`, so per-run env override requires the harness
to render a temporary agents config copy with the discovered url/token. Port and token change per launch (random) — static
config cannot work; discovery through `model.json` is mandatory.

## R3 — Model per alias (issue Q2) — KEY FINDING

**Decision**: the host as built serves **one shared model for all aliases**; the evaluation must measure the effect, per the issue.
**Evidence**: `generateForAlias()` in `main.ts` ignores alias identity for model selection: one `cachedAliasSlot` loaded from
`findModelPath()` (`modelpick.ts`): precedence `CAUSERIE_TEST_MODEL` env → `activeModelPath` in settings.json → largest `.gguf`
in `MODELS_DIR`/seed dirs. No per-alias binding exists on the HTTP path (the IPC layer has slots and roles, but nothing
reaches them from `local-llm/1`). Implication: `local-planner` (qwen2.5:14b on the proxy) and `local-fast` (qwen2.5:7b on the
proxy) will be the **same weights** on the host arm. This is the single biggest functional gap vs the proxy and the central
evaluation question.

## R4 — Weights parity strategy

**Decision**: serve the host arm with `Qwen2.5-14B-Instruct` Q4_K_M GGUF downloaded from bartowski/HuggingFace
(~9 GB, one file); the proxy arm already serves `ollama qwen2.5:14b-instruct` (Q4_K_M, 9.0 GB — same base weights,
packaging differences documented). For the controlled arm, point all litellm aliases at the same 14b so both sides run
one shared model; the as-deployed arm keeps the proxy's per-alias routing. Ollama's blobs are not reusable (system-user
permissions, no sudo); downloading the GGUF once is required and is a user-visible network action.
**Alternatives considered**: `ollama create` from the downloaded GGUF for byte-identical weights on both sides — kept as a
refinement, not required, since quantization template differences are documented either way. Smaller models — rejected for the
primary arms, evals are calibrated on 7B–14B instruct models.

## R5 — Streaming truncation (issue Q6) — CONFIRMED RISK

**Decision**: the risk is real on both ends; must be measured, not just inspected.
**Evidence (inspection)**: `http.ts` streaming path ends with `data: [DONE]` on success but a bare `res.end()` on generation
error — a client reading SSE sees a stream that simply stops without `[DONE]` and without error. `LiteLLMProxyBackend.stream()`
accepts a stream ending without `[DONE]` as complete. Net effect: a mid-generation host failure yields silently truncated text
with no error. On the proxy arm, LiteLLM/Ollama behaviour differs (Ollama streams ndjson through the proxy; proxy error behaviour
is its own question). FR-005 measurement: kill/invalidate generation mid-stream and observe what the backend surfaces.

## R6 — JSON mode, timeouts, output limits (issue Q4, Q5, Q7) — inspection facts to verify by test

- `http.ts` accepts `response_format` and passes it into generation; the contract claims grammar-constrained `json_object`/
  `json_schema` (GBNF via `grammarFromJsonSchema` in the addon). Verify enforcement strength vs Ollama's `format=json` by
  counting self-correction attempts in evals (FR-006).
- Non-streaming requests have a per-request timeout default 900 s (`CAUSERIE_LOCAL_LLM_TIMEOUT_MS`), returning `504` with
  partial text discarded. `LLMSettings.timeout_s` is 180 s client-side — the client times out first; verify interaction.
- `max_tokens` is accepted (`maxTokens`); default when absent is the engine default — verify empirically; `finish_reason` is
  hardcoded `"stop"` in non-stream responses (inspection), so length-truncation detection is likely absent — verify.
- Concurrency: requests are serialized per slot through `enqueue()`; `budget.max_parallel > 1` means parallel requests queue
  host-side. Verify no deadlock/timeout under parallel load.

## R7 — Integrations (issue Q8)

**Decision**: smoke-test the OpenAI-compatible surface each integration uses (PydanticAI/DSPy/CrewAI all consume OpenAI-compatible
endpoints); `capabilities.tools: false` is honestly reported — tool-mode integrations must fall back to prompted output
(`pydantic_ai_output_mode: prompted` is already the fabric.md default). Verify with one scripted run per integration path,
live-model smoke only if time permits.

## R8 — Deployment (issue Q9)

**Facts**: needs Node (22 verified working despite engines >=24), the prebuilt `llama_addon.node` + ggml backend shared
libraries (`CZ_NATIVE_DIR` layout), ~10–20 GB disk per GGUF, loopback-only by design, headless-friendly (no desktop needed —
it is a plain CLI process). GPU: Vulkan backend present; `gpuLayers: "auto"` default in alias loading path. Linux x64 verified;
other platforms untested — out of scope for this evaluation beyond documenting the requirement matrix.

## R9 — Licensing (issue Q10)

**Facts**: `engine/llm-host/package.json` says `"license": "UNLICENSED"`, `"private": true` — but both repositories have the
same author/owner (marcionicolau), so re-licensing or extracting is a unilateral decision, not a legal blocker. llama.cpp is MIT;
ggml backends MIT. The evaluation records: usable for evaluation as-is; distribution inside MIT spec-agents requires the owner
to relicense/copy the needed subset — a follow-up decision, not blocking the go/no-go itself.

## Open verification items (moved to tasks)

- Does generation enforce grammar strictly enough that self-correction attempts drop vs the proxy arm?
- finish_reason/truncation behaviour when `max_tokens` hit.
- Behaviour under `max_parallel > 1` queueing.
- Mid-stream failure surface (R5 measurement).
- Node version floor — works on 22, but is it supported? (evaluation-only concern, documented).
