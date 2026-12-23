# Data Model: prune-litellm

## ModelMapping (validated, extra="forbid")

Per-alias binding from fabric.md frontmatter `models:` section.

| field | type | notes |
|---|---|---|
| alias | str (key) | `local-planner` / `local-writer` / `local-fast` / custom |
| gguf | path | model file; relative paths resolve from project root |
| ctx | int, default 16384 | context size passed to host env |
| timeout_s | int, default from defaults (300) | per-alias override |
| retries | int, default from defaults (2) | transient-error retries |
| fallbacks | list[str], default [] | aliases tried in order after retries exhausted |

Validation rules: gguf must exist at launch time (fail fast, typed error); duplicate gguf paths across aliases share one host instance; unknown alias referenced in fallbacks → config error at load.

## HostInstance

Runtime state of one launched/discovered host process.

| field | type | notes |
|---|---|---|
| pid | int | from model.json |
| url | str | `http://127.0.0.1:<free-port>` from model.json |
| token | str | bearer token from model.json |
| gguf | path | the model this instance loaded |
| runtime_dir | path | where model.json lives |
| owned | bool | true if the shim launched it (shim kills it at exit); false if adopted (pre-existing instance discovered) |

Lifecycle states: LAUNCHING → READY (model.json valid + healthz responds) → DEAD/UNREACHABLE. Fail-fast if READY not reached within model-load timeout (load can take ~70s cold for 14B — timeout must scale with file size, floor 180s).

## Endpoint

Resolution result consumed by backends.py.

| field | type |
|---|---|
| base_url | str |
| api_key | str (token) |
| model_alias | str (passed as `model` in the OpenAI request — host ignores it, but keeps payloads truthful) |
| timeout_s | int |

## ResiliencePolicy

Merged per-alias effective policy: defaults section overridden by per-alias keys. Pure data; enforcement lives in backends/router.
