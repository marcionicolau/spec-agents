# Issue #212 question dossier — llm-host evaluation

Status legend: **verified-by-test** (measured in this evaluation) · **verified-by-inspection** (code/contract reading) · **unresolved** (with reason + follow-up). Probe/eval evidence in sibling files.

## Q1 — Connection: how do we get base URL and API key if the host picks a port and token at each start?

**Answer**: the host writes `<CAUSERIE_RUNTIME_DIR>/model.json` (mode 0600) after the HTTP server listens:
`{url, token, pid, version, device, contextTokens}`. A supervising harness reads that file and injects
`base_url`/`api_key` into the run — for spec-agents that means fabric.md values (they win over the env, since
`LLMSettings` file values take precedence), or deleting them so `LITELLM_BASE_URL`/`LITELLM_API_KEY` env wins.
Random port + random token per launch means **static configuration is impossible; the handshake file is mandatory**,
so whatever runs the host must also configure the fabric — same operational shape as the proxy today (someone must
start it and wire env), different mechanism.
**Status**: verified-by-test (smoke.md — handshake read, endpoint contacted, teardown clean)

## Q2 — Model per alias: can each alias use a different model? If all share one, what is the effect on evals?

**Answer**: **No — not as built.** The HTTP alias path (`generateForAlias` in main.ts) loads exactly one model
into one cached slot and serves every alias from it; alias identity is ignored for model selection. The choice of
which model: `CAUSERIE_TEST_MODEL` env → `activeModelPath` in settings.json → largest `.gguf` in the model library.
The IPC layer underneath has multi-slot/role machinery, but nothing on the `local-llm/1` HTTP surface reaches it.
The effect on evals is measured in this evaluation (arm B = one shared 14B vs arm A = per-alias routing) — see comparison.md.
**Status**: verified-by-inspection (mechanism), verified-by-test (effect size — see evidence/comparison.md)

## Q3 — Fallbacks and retries: the proxy owns `fallbacks`, `num_retries` and timeouts today. Who owns them afterwards?

**Answer**: the host has **no** fallback chains, no retry logic, no per-alias tuning. Its only reliability
behaviours: per-request timeout (default 900 s, `CAUSERIE_LOCAL_LLM_TIMEOUT_MS`) → 504, and typed errors.
If the proxy goes away, retries/fallbacks either (a) move into the spec-agents backend client (a new owned concern —
the backend currently has no retry logic either, `num_retries: 2` is proxy-side), or (b) are dropped, exposing every
transient as a run failure. Timeouts already exist client-side (`timeout_s: 180`). Per-alias temperature defaults
(planner 0.1, writer 0.2) also live in the proxy config today; the host uses the client-sent temperature or 0 —
spec-agents does send explicit temperatures from fabric.md, so this part is neutral.
**Status**: verified-by-inspection

## Q4 — JSON mode: is `response_format` `json_object` enforced, and does self-correction need fewer or more attempts?

**Answer**: the host translates `response_format` into a llama.cpp grammar constraint (`constraint` param → GBNF via
the addon), which is *hard* enforcement at the sampler level — structurally stronger than Ollama's `format=json`
hint. Effect on self-correction attempts measured per-case in the eval runs (`correction_attempts` in run-*.json)
and first-try-valid rate in probe-json-mode-*.json.
**Status**: verified-by-test (see comparison.md + probe-json-mode files)

## Q5 — Output limit: we send no `max_tokens`. What is the host default, and can truncation be detected?

**Answer**: host default for the alias path is **4096 tokens** (`DEFAULT_ALIAS_MAX_TOKENS`, overridable via
`CAUSERIE_ALIAS_MAX_TOKENS`) — causerie already hit the truncation version of this problem in their parity pass
(a 512 ceiling cut JSON mid-string). When the cap is hit, the response still says `finish_reason: "stop"` —
the field is hardcoded in the HTTP layer — so **truncation cannot be detected** by the client. Ollama/OpenAI-side
behaviour on the proxy arm is compared in probe-output-limit-*.json.
**Status**: verified-by-inspection (mechanism), verified-by-test (probe-output-limit files)

## Q6 — Streaming errors: a host that closes the connection mid-generation would produce silently truncated text

**Answer**: **confirmed, on both ends.** The host's streaming error path is a bare `res.end()` — no error chunk,
no `[DONE]`. And spec-agents' `LiteLLMProxyBackend.stream()` accepts a stream ending without `[DONE]` as a complete
answer. A mid-stream host failure therefore yields silently truncated text consumed as final. Measured behaviour in
probe-stream-truncation-*.json (backend killed mid-stream). Note this is a *spec-agents client* robustness gap as
much as a host gap — the proxy arm's behaviour in the same probe is the control.
**Status**: verified-by-test + inspection nuance — probe-stream-truncation-A: killing the *proxy* mid-stream DOES surface
a client error (`IncompleteRead`), because process death resets the TCP connection; the same is expected for host death.
The dangerous path is NOT process death but an *engine-level* generation error with the process alive: the host then does a
clean `res.end()` (inspection, http.ts) which spec-agents' `stream()` accepts as a complete answer — verified by code reading
(`for raw in resp` simply ends; no error). So: crashes are loud, generation errors are silent. Gap G3 covers both sides.

## Q7 — Timeouts and concurrency: behaviour with `timeout_s` (180 s) and `budget.max_parallel > 1`

**Answer**: the host serialises generation per slot through an internal queue — parallel requests wait, they do not
fail (measured in probe-concurrency). Consequence: parallel fabric branches queue host-side, so wall time scales
linearly and the client-side 180 s timeout can fire for *queued* requests under load even though nothing is wrong —
see probe-timeout for whose timeout wins and what surface results.
**Status**: verified-by-test (probe-concurrency, probe-timeout files)

## Q8 — Integrations: PydanticAI, DSPy and CrewAI paths still work

**Answer**: measured in probe-integrations-*.json (OpenAI SDK + litellm SDK surface both frameworks build on).
Caveat already visible by inspection: `capabilities.tools: false` is honestly reported and `tools`/`tool_choice`
are unimplemented on the host — integrations configured for tool-mode output would break; spec-agents defaults to
`pydantic_ai_output_mode: prompted`, which needs no tool support.
**Status**: verified-by-test (probe-integrations files)

## Q9 — Deployment: install steps, supported platforms, CPU/GPU, running without a desktop application

**Answer**: needs: Node (verified working on v22.23.4 despite `engines: >=24`), the prebuilt `llama_addon.node` +
ggml backend shared libraries in the `CZ_NATIVE_DIR` layout, one env-var triple (`CZ_NATIVE_DIR`,
`CAUSERIE_RUNTIME_DIR`, `APP_DATA_DIR`), GGUF files on disk. Entirely headless — plain CLI process, no desktop,
loopback-only. GPU optional: Vulkan backend used on RTX 3060 (verified), CPU backend present as fallback.
Platforms: only linux-x64 verified here; the addon is a native build artifact per-platform (causerie builds it in
their CI). The host also auto-spawns causerie's fabric-service child — harmless noise for spec-agents but it is
extra machinery that would need stripping for a clean standalone distribution.
**Status**: verified-by-test (linux x64, this machine), unresolved for other platforms (out of evaluation scope; follow-up: matrix build)

## Q10 — Licensing: can the host be used and distributed with these MIT packages?

**Answer**: `engine/llm-host` is marked `UNLICENSED`/`private` in its package.json, but copyright in both repos
belongs to the same owner, so re-licensing or extracting the needed subset is the owner's unilateral act, not a
legal blocker. Underneath: llama.cpp and ggml are MIT. Node itself is MIT. Conclusion: no licensing obstacle to a
"go" decision; the mechanical act of re-licensing/copying is follow-up work.
**Status**: verified-by-inspection
