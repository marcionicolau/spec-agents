# Quickstart: reproduce the llm-host evaluation

## Prerequisites

- This repo checkout, `uv sync --all-packages --group dev` done.
- `causerie-code` checkout at `../causerie-code` with `engine/native/out/linux-x64/llama_addon.node` present and
  `engine/llm-host/dist/main.js` built (`cd ../causerie-code/engine/llm-host && npm run build` if not).
- Ollama running with the baseline models pulled (`qwen2.5:14b-instruct`, `llama3.1:8b-instruct-q5_K_M`, `qwen2.5:7b-instruct`).
- ~10 GB free disk for the host-side GGUF.

## One-time setup

```bash
# 1. host-side weights (the shared single model for arm B)
mkdir -p specs/001-llm-host-eval/models
cd specs/001-llm-host-eval/models
curl -L -o Qwen2.5-14B-Instruct-Q4_K_M.gguf \
  https://huggingface.co/bartowski/Qwen2.5-14B-Instruct-GGUF/resolve/main/Qwen2.5-14B-Instruct-Q4_K_M.gguf
cd -

# 2. smoke the harness end-to-end with the tiny model first
python examples/evals/llmhost/probes.py json-mode --arm B --smoke   # uses SmolLM2-360M, minutes not hours
```

## Run the evaluation

```bash
# arm A — incumbent baseline (run twice for the variance floor)
python examples/evals/llmhost/run.py --arm A --domain statistics --repeat 2
# arm B — llm-host as it would actually be deployed
python examples/evals/llmhost/run.py --arm B --domain statistics
# arm C — controlled transport comparison (proxy, all aliases pinned to the 14b)
python examples/evals/llmhost/run.py --arm C --domain statistics
# repeat for lakehouse / coworker domains as time allows (statistics is the calibration domain)

# probes (each writes one evidence file)
for p in stream-truncation json-mode concurrency output-limit timeout; do
  python examples/evals/llmhost/probes.py "$p" --arm A
  python examples/evals/llmhost/probes.py "$p" --arm B
done

# comparison + dossier
python examples/evals/llmhost/compare.py   # writes evidence/comparison.md
```

## Expected outcome

- `evidence/run-*.json` for every arm×domain, `evidence/probe-*.json` for every probe×arm.
- `evidence/comparison.md` with paired per-scenario deltas and the arm-A variance floor.
- Fill `evidence/questions.md` and `evidence/decision.md` (templates in tasks.md step), then post the decision link to issue #212.

## Teardown check

`pgrep -af "llm-host|litellm"` should show nothing after runs; the harness kills process groups on exit.
