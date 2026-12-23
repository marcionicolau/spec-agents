#!/bin/bash
# GPU/ollama-bound work: arm C stats re-run (fixed template), arm A coworker re-run, probes on A, e2e A
cd /home/nicolau/codes/agents/spec-agents
set -x
.venv/bin/python examples/evals/llmhost/run.py --arm C --domain statistics
.venv/bin/python examples/evals/llmhost/run.py --arm A --domain coworker
for p in json-mode concurrency output-limit timeout; do
  .venv/bin/python examples/evals/llmhost/probes.py "$p" --arm A
done
.venv/bin/python examples/evals/llmhost/e2e.py --arm A
echo "GPU-CHAIN-DONE"
