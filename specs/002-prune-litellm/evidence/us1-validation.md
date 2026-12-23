# US1 validation — zero external services end-to-end (T014)

2026-12-23, reference machine (i7-11700, 16GB, RTX 3060 no-ReBAR).

## Scenario (quickstart SC-001)

```
ln -s <eval 7B gguf> models/Qwen2.5-7B-Instruct-Q4_K_M.gguf
.venv/bin/python -m agent_fabric.cli run examples/notes "Digest these notes" --input transcript=meeting.txt --plain
```

## Result: PASS

- Run completed `ok` in ~64s wall (CPU-bound 7B), 9 LLM calls, planner self-corrected 2×
- Digest content coherent: correct facts extracted from the transcript (N120 plots, lodging risk, rainfall deficit, ORS vs TBIO)
- The host **auto-launched**: no manual service management; `/tmp/spec-agents-host-*/model.json` discovery contract used
- **No litellm in the environment** (`uv pip list` clean), no process on ports 4000/11434, no ollama involvement
- Output quality notes (not serving issues): some steps echo raw JSON in the final render; extra-keys warnings — model/prompt-level matters unchanged from before

## Bugs found & fixed during validation

1. `/v1/v1` double prefix — model.json `url` already includes `/v1`; router re-appended it → HTTP 404. Fixed in router.endpoint, regression assertion added to test_router.py.
2. DevOps footgun documented: `pkill -f` with a pattern matching one's own command line kills the shell — use pid-based kills (repo rule already existed in causerie AGENTS.md).

## Environment state after run

- litellm extra removed from pyproject + lock; `config/litellm_config.yaml` deleted; `config/models.example.yaml` written
- fabric.md examples no longer carry `base_url`/`api_key` — auto-discovery is the default path
