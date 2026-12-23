# Research: Prune LiteLLM — llm-host-only serving

## Decision 1: litellm removal is dependency-only, not client surgery

**Finding**: `litellm` is never imported in production Python code. `agent_fabric/llm/backends.py` already speaks raw OpenAI-compatible HTTP via `urllib`. The only dependency is the optional `proxy = ["litellm[proxy]>=1.60"]` extra in `packages/agent-fabric/pyproject.toml`, a user convenience for launching the proxy. 13 files reference litellm (docs, config, comments, examples).

**Decision**: Remove the `proxy` extra; rewrite docs/config/examples references; the HTTP client needs no transport rewrite — only endpoint discovery, resilience ownership, and alias routing.

**Alternatives considered**: rewriting the client transport — unnecessary, rejected.

## Decision 2: what gets vendored

**Finding** (from causerie-code inspection + eval harness): llm-host is TypeScript bundled by esbuild into a single `dist/main.js` (ESM, node>=24 declared but runs on node 22), plus a prebuilt N-API native addon (`engine/native/out/linux-x64/`, ggml libs per-CPU + Vulkan GPU). Runtime contract: env vars `CZ_NATIVE_DIR`, `CAUSERIE_RUNTIME_DIR`, `APP_DATA_DIR`; writes `model.json` (url/token/pid); serves OpenAI-compatible `/v1/chat/completions`; picks a free port per start; loads ONE model shared across aliases.

**Decision**: Vendor (a) the TypeScript sources of `engine/llm-host/src` + build config, (b) the prebuilt linux-x64 native addon binaries as release artifacts or git-lfs-style vendored binaries, into `host/` at repo root. Provide a `just host-build` / `just host` workflow. License note: upstream is marked UNLICENSED/private in causerie-code but both repos are the owner's — re-license as MIT on import, documented in the vendored README.

**Alternatives considered**: (a) llama-cpp-python rewrite — rejected (largest effort, loses the evaluated grammar-enforcement behavior and the contract we validated); (b) external git dependency — rejected by user decision; (c) vendoring only compiled dist/main.js without sources — rejected (unmaintainable, violates "verified against code" spirit).

## Decision 3: per-alias routing = shim launches one host instance per unique model

**Finding**: llm-host picks a free port per start and writes its own `model.json` — multi-instance is naturally supported. Patching llm-host for multi-model in one process is deep surgery in causerie's design (one loaded model is architectural). RAM is the binding constraint: shim must refuse impossible configurations fast.

**Decision**: the Python shim (`agent_fabric/llm/router.py`) reads the alias→model mapping from project config, groups aliases by model, launches one host process per unique model, discovers each via its `model.json`, and routes client calls by alias. Single-model deployments degenerate to one instance (the common case, and what eval arm B validated).

**Alternatives considered**: patch host for in-process multi-model — rejected (large effort, architectural deviation); fixed port assignment — rejected (collisions; dynamic ports + discovery file is the proven contract).

## Decision 4: resilience ownership moves client-side

**Finding** (eval probes): the host errors correctly on mid-stream kill (IncompleteRead propagates); the silent-truncation hole is client-side: stream ending cleanly without `[DONE]` is accepted as complete today. Host hardcodes `finish_reason: stop` even at the token cap — length-based truncation detection is impossible via finish_reason; must compare against requested budget or detect missing `[DONE]`.

**Decision**: `backends.py` gains: (1) strict `[DONE]` enforcement — clean close without `[DONE]` raises `DependencyError` (typed, recoverable); (2) per-alias timeout/retries from config, replacing proxy-owned `num_retries`/`fallbacks`; (3) fallback chains become alias lists in config (`fallbacks: [local-planner-7b]` style), implemented in the shim by re-routing.

## Decision 5: alias configuration schema

**Decision**: `config/fabric.md` frontmatter gains a `models:` section:

```yaml
models:
  local-planner: { gguf: models/Qwen2.5-14B-Instruct-Q4_K_M.gguf, ctx: 16384 }
  local-writer:  { gguf: models/Llama-3.1-8B-Instruct-Q5_K_M.gguf }
  local-fast:    { gguf: models/Qwen2.5-7B-Instruct-Q4_K_M.gguf }
  defaults:      { timeout_s: 300, retries: 2 }
```

fabric.md settings take precedence over env (issue #212 question 1 answer). Absent `models:` → single shared model discovered in `models/` dir (largest GGUF), all aliases route to it — matching llm-host's eval behavior.

## Decision 6: grammar enforcement preserved

**Finding**: the measured correctness advantage (arm B 3/4 vs C 1/4) comes from llm-host applying GBNF grammar constraints when `response_format: json_object` is requested. The vendored host inherits this unchanged; the client already passes `response_format` — no work needed beyond not regressing it.

## Open risks carried into planning

- Node.js runtime requirement for end users (mitigate: document; optional future pkg/binary distribution).
- Native addon is linux-x64 only — macOS/Windows users need a build path or CPU fallback documented as limitation.
- Memory discipline on 16GB machines: shim must estimate model size vs. RAM before launching multiple instances.
