# Contract: the shim router

## Python API (agent_fabric.llm.router)

```python
class ModelRouter:
    @classmethod
    def from_config(cls, config_dir: Path) -> ModelRouter: ...
    def endpoint(self, alias: str) -> Endpoint: ...   # launches instances lazily on first use
    def close(self) -> None: ...                       # terminates owned instances
    def __enter__/__exit__                             # context manager
```

Errors: `DependencyError` (host unreachable, launch failure) and config-time `FabricError` with `loc` pointing at the fabric.md `models:` key — never bare exceptions (golden rule 4).

## fabric.md schema addition

```yaml
models:
  defaults: { timeout_s: 300, retries: 2 }
  local-planner: { gguf: models/planner.gguf, timeout_s: 900 }
  local-writer:  { gguf: models/writer.gguf }
  local-fast:    { gguf: models/fast.gguf }
```

Precedence (issue #212 Q1): fabric.md `models:` > env vars (`SPEC_AGENTS_MODELS_DIR`, endpoint overrides) > auto-discovery (largest GGUF in `models/` shared by all aliases).

## Discovery contract (inherited from llm-host, unchanged)

`<runtime_dir>/model.json`: `{ "url": str, "token": str, "pid": int, "model": str }` written atomically by the host when ready. The shim treats the file as the single source of truth; stale files (dead pid) are ignored and re-launched.

## Environment contract for launching a host instance

```
CZ_NATIVE_DIR=<repo>/host/native/linux-x64
CAUSERIE_RUNTIME_DIR=<run-scoped dir>
APP_DATA_DIR=<run-scoped dir>
CAUSERIE_TEST_MODEL=<absolute gguf path>   # model override, one per instance
node <repo>/host/dist/main.js
```

## HTTP contract consumed

`POST {url}/v1/chat/completions` with `Authorization: Bearer {token}` — OpenAI-compatible; streaming SSE ending in `data: [DONE]`; `response_format: {"type":"json_object"}` triggers grammar-constrained decoding (the correctness mechanism).

## Client error taxonomy changes

| condition | typed error |
|---|---|
| stream closes without `[DONE]` | DependencyError, recoverable=True, `type: stream_truncated` |
| host unreachable at call time | DependencyError (existing) |
| launch timeout | DependencyError, `type: host_launch_timeout`, hint includes model size/RAM guidance |
| config errors (missing gguf, bad alias) | FabricError category=config at load time |
