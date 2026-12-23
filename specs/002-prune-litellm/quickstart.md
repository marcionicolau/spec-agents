# Quickstart validation: prune-litellm

## Scenario 1 — SC-001 clean-machine end-to-end (primary gate)

Prerequisites: linux x64 machine, node ≥22, python ≥3.12, one GGUF file (e.g. Qwen2.5-7B-Instruct-Q4_K_M.gguf from HuggingFace).

```bash
git clone <repo> && cd spec-agents
uv sync --all-packages --group dev
mkdir models && cp ~/Qwen2.5-7B-Instruct-Q4_K_M.gguf models/
uv run agent-fabric run examples/notes "Digest this" --input transcript=examples/notes/meeting.txt --plain
```

Expected: run completes; no litellm in `uv pip list`; no process listening on 4000/11434; `ps` shows a node host process launched by the framework.

## Scenario 2 — offline suite (CI gate)

```bash
uv run pytest -q          # all pass, no node/GGUF needed
uv run ruff check .
just types
```

## Scenario 3 — eval parity (SC-002)

```bash
uv run python examples/run_evals.py --mode live   # uses shim-launched host
```

Expected: statistics pass rate ≥3/4 with the 7B planner on reference hardware (arm-B parity); results written per existing eval harness format.

## Scenario 4 — per-alias routing (US2)

Configure fabric.md `models:` with two distinct GGUFs (planner + fast). Run one eval case; inspect shim logs/host runtime dirs: two host processes, planner calls hitting the planner instance.

## Scenario 5 — resilience (US3)

Start a run, kill the host process mid-stream: typed `DependencyError` (stream_truncated or unreachable), never silently truncated text accepted. Offline unit test covers the strict-`[DONE]` path with a scripted socket server.

## Migration validation (existing users)

With an old-style checkout: follow `docs/migration-litellm-removal.md` (to be written): stop proxy/ollama, move model refs into fabric.md `models:`, place GGUFs. Confirm identical agent trees run unmodified.
