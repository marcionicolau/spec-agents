#!/bin/bash
# CPU/host-bound work: arm B lakehouse re-run (timeout fix), probes on B, e2e B
cd /home/nicolau/codes/agents/spec-agents
set -x
.venv/bin/python examples/evals/llmhost/run.py --arm B --domain lakehouse
for p in json-mode concurrency output-limit timeout; do
  .venv/bin/python examples/evals/llmhost/probes.py "$p" --arm B
done
.venv/bin/python examples/evals/llmhost/e2e.py --arm B
echo "CPU-CHAIN-DONE"
