"""Arm runner for the spec 001 evaluation: eval suite × backend arm → evidence JSON.

usage: python examples/evals/llmhost/run.py --arm A|B|C --domain statistics|lakehouse|coworker [--repeat N]
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from agent_fabric import build_registry  # noqa: E402
from agent_fabric.agents import AgentsConfig  # noqa: E402
from agent_fabric.evals import load_cases, score_plan  # noqa: E402
from agent_fabric.errors import FabricError  # noqa: E402
from agent_fabric.llm import LiteLLMProxyBackend, LLMPlanner  # noqa: E402
from agent_fabric.pipeline import PipelineInputs  # noqa: E402
from examples.run_demo import make_data  # noqa: E402
from examples.evals.llmhost.host import launch_host  # noqa: E402
from examples.evals.llmhost.proxy import launch_proxy  # noqa: E402
from examples.evals.llmhost.overlay import overlay_config  # noqa: E402

EVIDENCE = ROOT / "specs" / "001-llm-host-eval" / "evidence"
MODELS = ROOT / "specs" / "001-llm-host-eval" / "models"
GGUF_14B = MODELS / "Qwen2.5-14B-Instruct-Q4_K_M.gguf"
GGUF_7B = MODELS / "Qwen2.5-7B-Instruct-Q4_K_M.gguf"  # arm B/C model: byte-identical weights both sides (see evidence/hardware.md deviation note)

DOMAINS = {
    "statistics": ("stat_fabric.domain", "examples/research_team", "statistician", "planner_cases.yaml"),
    "lakehouse": ("lake_fabric.domain", "packages/lakehouse/config", "dag_engineer", "lakehouse_cases.yaml"),
    "coworker": ("coworker_fabric.domain", "packages/coworker/config", "context_scout", "coworker_cases.yaml"),
}

PROXY_MODELS_A = {"local-planner": "qwen2.5:14b-instruct", "local-writer": "llama3.1:8b-instruct-q5_K_M", "local-fast": "qwen2.5:7b-instruct"}
HOST_SHARED = {"local-planner": "Qwen2.5-7B-Instruct-Q4_K_M.gguf (shared)", "local-writer": "same", "local-fast": "same"}
PROXY_MODELS_C = {"local-planner": "qwen2.5:7b-instruct", "local-writer": "qwen2.5:7b-instruct", "local-fast": "qwen2.5:7b-instruct"}


def arm_c_config(dest: Path) -> Path:
    """Litellm config variant: every alias pinned to qwen2.5:14b-instruct (controlled arm)."""
    text = (ROOT / "config" / "litellm_config.yaml").read_text()
    text = text.replace("ollama_chat/llama3.1:8b-instruct-q5_K_M", "ollama_chat/qwen2.5:7b-instruct")
    text = text.replace("ollama_chat/qwen2.5:14b-instruct", "ollama_chat/qwen2.5:7b-instruct")
        # drop fallbacks so both controlled sides lack fallback routing equally
    text = text.replace("    - local-planner: [local-planner-fallback]\n", "")
    text = text.replace("    - local-writer: [local-fast]\n", "")
    out = dest / "litellm_arm_c.yaml"
    out.write_text(text)
    return out


def launch_arm(arm: str, work: Path):
    """Start the backend process for an arm; returns (handle, base_url, token, models, backend_meta)."""
    if arm == "A":
        h = launch_proxy()
        return h, h.url, h.token, PROXY_MODELS_A, {"kind": "litellm-proxy", "url": h.url, "version": "as-deployed"}
    if arm == "C":
        h = launch_proxy(arm_c_config(work), port=4001)
        return h, h.url, h.token, PROXY_MODELS_C, {"kind": "litellm-proxy", "url": h.url, "version": "arm-c-pinned-7b"}
    if arm == "B":
        h = launch_host(GGUF_7B, work / "host")
        meta = {"kind": "llm-host", "url": h.url, "version": "engine-services/1", "device": "see hardware.md"}
        return h, h.url, h.token, HOST_SHARED, meta
    raise ValueError(arm)


def run_domain(arm: str, domain: str, repeat_index: int) -> dict:
    module, agents_dir, agent, cases_file = DOMAINS[domain]
    registry = build_registry([importlib.import_module(module).register])
    cases = load_cases(ROOT / "examples" / "evals" / cases_file)
    for c in cases:
        c.objective = c.objective.replace("{root}", str(ROOT))
    types = registry.types
    if domain == "statistics":
        inputs = {"trial": PipelineInputs.from_values({"data": make_data()}, types)}
    else:
        inputs = {
            "none": PipelineInputs.from_values({}, types),
            "records": PipelineInputs.from_values({"sample": [{"id": i, "name": f"n{i}"} for i in range(25)]}, types),
        }
    work = Path(importlib.import_module("tempfile").mkdtemp(prefix=f"eval-{arm}-{domain}-"))
    handle, base_url, token, models, backend_meta = None, None, None, None, None
    started = datetime.now(timezone.utc).isoformat()
    out_cases, crashes = [], 0
    try:
        handle, base_url, token, models, backend_meta = launch_arm(arm, work)
        overlay = overlay_config(ROOT / agents_dir, base_url, token, extra_llm={"timeout_s": "900"} if arm == "B" else None)
        cfg = AgentsConfig.load(overlay)
        planner = LLMPlanner(LiteLLMProxyBackend(cfg.llm), registry, cfg.llm, cfg.agents[agent].domains)
        for case in cases:
            t0 = time.monotonic()
            try:
                out = planner.plan(case.objective, inputs[case.inputs])
                comps = [s.component for s in out.plan.steps]
                score = score_plan(comps, len(out.rejected), case.expected_components, case.forbidden_components)
                out_cases.append({
                    "id": case.name, "passed": score >= case.min_score, "score": score,
                    "llm_calls": None, "correction_attempts": out.attempts,
                    "wall_s": round(time.monotonic() - t0, 2), "errors": [], "components": comps,
                })
            except FabricError as exc:
                out_cases.append({
                    "id": case.name, "passed": False, "score": 0.0, "llm_calls": None,
                    "correction_attempts": None, "wall_s": round(time.monotonic() - t0, 2),
                    "errors": [f"{exc.category.value}: {exc.message}"], "components": [],
                })
                if "connect" in exc.message.lower() or "dependency" in exc.category.value.lower():
                    crashes += 1  # backend gone: remaining cases are crashed, but keep trying (each records its own error)
    finally:
        if handle is not None:
            handle.stop()
    record = {
        "arm": arm, "domain": domain, "backend": backend_meta or {"kind": "failed-launch"},
        "models": models or {}, "hardware": "see hardware.md",
        "started_at": started, "finished_at": datetime.now(timezone.utc).isoformat(),
        "cases": out_cases, "suite_passed": bool(out_cases) and all(c["passed"] for c in out_cases),
        "crashes": crashes, "repeat": repeat_index,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / f"run-{arm}-{domain}-{repeat_index}.json"
    path.write_text(json.dumps(record, indent=2))
    print(f"wrote {path.relative_to(ROOT)}  cases={len(out_cases)} passed={sum(c['passed'] for c in out_cases)}/{len(out_cases)} crashes={crashes}")
    return record


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=["A", "B", "C"], required=True)
    ap.add_argument("--domain", choices=list(DOMAINS), required=True)
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()
    for n in range(1, args.repeat + 1):
        run_domain(args.arm, args.domain, n)


if __name__ == "__main__":
    main()
