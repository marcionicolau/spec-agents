# host/ — vendored llm-host

OpenAI-compatible local model host: direct llama.cpp inference via a prebuilt
N-API native addon, launched as a small Node.js process. Replaces the former
LiteLLM+Ollama serving stack (see `specs/002-prune-litellm/`).

## Provenance & license

Vendored from `causerie-code/engine/llm-host` (+ `engine/native` prebuilt
linux-x64 binaries) on 2026-12-23 with the owner's authorization; re-licensed
MIT as part of spec-agents on import. Upstream is private; this copy is the
canonical version for spec-agents and evolves independently.

## Layout

- `src/` — TypeScript sources (reference + for rebuilding)
- `dist/main.js` — bundled runtime (esbuild output, what actually runs)
- `native/linux-x64/` — prebuilt ggml/llama shared libraries (per-CPU variants + Vulkan)
- `package.json`, `tsconfig.json` — build toolchain (only needed to rebuild)

## Runtime contract

```
CZ_NATIVE_DIR=<repo>/host/native/linux-x64
CAUSERIE_RUNTIME_DIR=<run-scoped dir>     # model.json lands here
APP_DATA_DIR=<run-scoped dir>
CAUSERIE_TEST_MODEL=<abs path to gguf>    # optional override; else largest GGUF found
node host/dist/main.js
```

Writes `<CAUSERIE_RUNTIME_DIR>/model.json` `{url, token, pid, model}` when ready.
Serves `POST {url}/v1/chat/completions` (OpenAI-compatible, SSE streaming ending
in `data: [DONE]`, grammar-constrained decoding on `response_format: json_object`).
One process loads ONE model; run multiple processes for multiple models.

## Rebuilding (maintainers only)

```
cd host && npm install && npm run build    # needs node >= 22, esbuild
```

End users never need this — `dist/main.js` is committed.
