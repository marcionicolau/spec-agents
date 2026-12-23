# Migration: LiteLLM/Ollama removal → vendored llm-host

spec-agents no longer uses a LiteLLM proxy or Ollama. Models are served by the
llm-host (`host/`, a git submodule of `bavard-io/souffleur`; run `git submodule update --init`) — direct llama.cpp inference with an
OpenAI-compatible endpoint, auto-launched per model by the Python shim
(`agent_fabric.llm.router`). Golden rule 6 is preserved: agent/pipeline config
still references **aliases only** (`local-planner`, `local-writer`, `local-fast`).

## Before → after

| before | after |
|---|---|
| `ollama pull qwen2.5:14b-instruct` | download the GGUF once (e.g. bartowski/Qwen2.5-14B-Instruct-GGUF from Hugging Face) into `./models/` |
| `litellm --config config/litellm_config.yaml --port 4000` | nothing — the host auto-launches on first run |
| alias→model mapping in `config/litellm_config.yaml` | `models:` section in fabric.md frontmatter (see `config/models.example.yaml`) |
| `OLLAMA_API_BASE`, `LITELLM_MASTER_KEY`, `LITELLM_BASE_URL` env | gone — discovery is automatic; fabric.md settings win |
| proxy-owned `fallbacks`/`num_retries` | per-alias `retries:`/`fallbacks:` in the fabric.md `models:` section |
| `uv sync --all-extras` pulls `litellm[proxy]` | the `proxy` extra no longer exists |

## Steps

1. Stop your LiteLLM proxy and (optionally) Ollama — nothing depends on them anymore.
2. Download GGUFs for the models you want. One model is fine: with no `models:` section, **all aliases
   share the largest GGUF found in `./models/`**.
3. (Optional) bind aliases to distinct models in your config's `fabric.md`:

   ```yaml
   models:
     defaults: { timeout_s: 300, retries: 2 }
     local-planner: { gguf: models/Qwen2.5-14B-Instruct-Q4_K_M.gguf, timeout_s: 900 }
     local-fast:    { gguf: models/Qwen2.5-7B-Instruct-Q4_K_M.gguf }
   ```

   Paths resolve from the config root. One host process per unique file — watch RAM
   (the shim fails fast with a typed error rather than thrashing swap).
4. Run as before: `agent-fabric run …`, demos, evals. Inspect the fleet with
   `agent-fabric host status <config_dir>`.

## Behavioral changes that can bite

- **Streaming truncation is now an error.** A stream ending without `[DONE]` raises a typed
  `stream_truncated` DependencyError instead of silently accepting partial text (the old hole).
- **Correctness upside**: planner JSON is grammar-constrained by the host — evaluation showed the same
  weights producing valid plans where Ollama's `format=json` hint did not (3/4 vs 1/4 pass rate).
- **Retry ownership**: transient transport errors retry per alias, then walk its `fallbacks` chain.
  Mid-stream failures are never retried (partial output can't be un-sent).
- **Platforms**: the vendored native addon is linux-x64 (CPU variants + Vulkan). Other platforms
  currently need the upstream build — tracked as a follow-up.
- Requirements at runtime: `node` ≥ 22 on PATH. No npm install needed — the bundled runtime is committed.
