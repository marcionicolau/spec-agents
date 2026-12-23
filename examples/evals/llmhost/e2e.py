"""End-to-end probe (T032): full `agent-fabric run` on examples/notes per arm.

The planner-only eval suites never exercise writer/interpreter aliases, so the
one-shared-model question (issue Q2) only shows here: a pipeline that plans,
then writes prose through the writer alias, on a host where every alias is the
same weights.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from examples.evals.llmhost.run import launch_arm  # noqa: E402
from examples.evals.llmhost.overlay import overlay_config  # noqa: E402

EVIDENCE = ROOT / "specs" / "001-llm-host-eval" / "evidence"

TRANSCRIPT = """\
Meeting notes — crop trial planning, 2026-12-20

Ana: The nitrogen trial blocks are finally all planted. We need the yield analysis
before the co-op meeting on the 28th.
Bruno: Rain gauges in block C failed twice. We should flag that data as unreliable
instead of dropping the block entirely.
Ana: Agreed. Also, the drone imagery for the north plots is ready for whoever writes
the summary.
Carla: I can draft the summary but I need the soil nutrient table cleaned first.
Bruno: I'll own the cleaning, deadline Friday. Carla drafts over the weekend,
Ana reviews Monday, and we present Wednesday.
Carla: Someone should also warn the team about the phosphate deficit we saw in the
south plots — it changes the fertiliser plan for next season.
Ana: Good point, add it as an action item.
"""


def run_e2e(arm: str) -> None:
    work = Path(tempfile.mkdtemp(prefix=f"e2e-{arm}-"))
    transcript = work / "meeting.txt"
    transcript.write_text(TRANSCRIPT)
    handle = None
    started = datetime.now(timezone.utc).isoformat()
    try:
        handle, base_url, token, models, meta = launch_arm(arm, work)
        overlay = overlay_config(ROOT / "examples" / "notes", base_url, token)
        out_md = work / "report.md"
        trace = work / "trace.jsonl"
        t0 = time.monotonic()
        proc = subprocess.run(
            [str(ROOT / ".venv" / "bin" / "agent-fabric"), "run", str(overlay),
             "Digest this transcript: summarise and extract action items",
             "--input", f"transcript={transcript}", "--out", str(out_md),
             "--trace-out", str(trace), "--plain"],
            capture_output=True, text=True, timeout=1800, cwd=ROOT,
        )
        wall = round(time.monotonic() - t0, 2)
        report = out_md.read_text() if out_md.exists() else ""
        aliases_used = set()
        llm_calls = 0
        if trace.exists():
            for line in trace.read_text().splitlines():
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("event") == "llm_call" or ev.get("type") == "llm_call":
                    llm_calls += 1
                    model = ev.get("model") or (ev.get("data") or {}).get("model")
                    if model:
                        aliases_used.add(model)
        record = {
            "probe": "e2e-notes", "arm": arm, "wall_s": wall,
            "verdict": "pass" if proc.returncode == 0 and report else "fail",
            "observed": {
                "returncode": proc.returncode, "report_chars": len(report),
                "llm_calls": llm_calls or None, "aliases_used": sorted(aliases_used),
                "stderr_tail": proc.stderr[-500:],
            },
            "raw_excerpt": report[:1500],
            "ran_at": started,
        }
    except Exception as exc:  # noqa: BLE001
        record = {"probe": "e2e-notes", "arm": arm, "verdict": "fail",
                  "observed": {"error": str(exc)[:400]}, "raw_excerpt": "", "ran_at": started}
    finally:
        if handle is not None:
            handle.stop()
    path = EVIDENCE / f"probe-e2e-notes-{arm}.json"
    path.write_text(json.dumps(record, indent=2))
    print(f"e2e/{arm}: {record['verdict']} wall={record.get('wall_s')}s — wrote {path.name}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=["A", "B", "C"], required=True)
    args = ap.parse_args()
    run_e2e(args.arm)
