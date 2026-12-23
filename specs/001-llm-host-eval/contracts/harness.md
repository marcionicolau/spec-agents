# Contract: evaluation harness interface (specs/001-llm-host-eval)

Internal evaluation tooling — not a shipped API. Versioned informally as `llmhost-eval/1` for artifact compatibility.

## Process launch

`host.py` — `launch_host(model_gguf: Path, work_dir: Path) -> HostHandle`

- Env: `CZ_NATIVE_DIR` (prebuilt addon dir), fresh `CAUSERIE_RUNTIME_DIR`/`APP_DATA_DIR` under `work_dir`,
  `CAUSERIE_TEST_MODEL=<model_gguf>`, `CAUSERIE_LLM_HOST_SOCK=<work_dir>/host.sock`.
- Returns after `<runtimeDir>/model.json` exists and `GET /v1/models` answers 200 with the bearer token.
- `HostHandle`: `{url, token, pid, process, runtime_dir}`; `.stop()` sends SIGTERM to the process group, SIGKILL after 10 s.
- Failure to reach readiness in 60 s ⇒ raise, capture stderr tail into the error message.

`proxy.py` — `launch_proxy(config: Path, port: int) -> ProxyHandle` (incumbent arm; requires Ollama already running)

## Arm execution

`run.py --arm A|B|C --domain statistics|lakehouse|coworker [--repeat N]`

- Copies the domain's agents config into a per-run temp dir, rewriting only `llm.base_url`/`llm.api_key` to the arm endpoint.
- Runs the equivalent of `examples/run_evals.py --mode live --domain <domain>` in-process, capturing per-case results,
  correction attempts, wall time, backend errors.
- Writes `evidence/run-<arm>-<domain>-<n>.json` conforming to `data-model.md`. Never writes outside `evidence/` and temp dirs.
- The backend process is restarted per domain; a backend crash marks remaining cases `crashed` and is itself recorded.

## Probes

`probes.py <probe-name> --arm A|B|C` — each probe writes `evidence/probe-<name>-<arm>.json` and prints a one-line verdict.
Probes must be idempotent and safe to re-run; none may mutate the host machine beyond temp files and process launch/stop.

## Comparison and dossier

`compare.py` — reads all `run-*.json`, emits `evidence/comparison.md` + `.json`; exits non-zero if any arm×domain pair is missing.

## Non-goals

No changes to `packages/`, no new Python dependencies, no CI wiring, no persistent services left running after exit.
