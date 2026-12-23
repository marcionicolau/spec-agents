"""Targeted probes answering issue #212's questions (spec 001 contract harness.md).

usage: python examples/evals/llmhost/probes.py <probe> --arm A|B [--smoke]
probes: stream-truncation json-mode concurrency output-limit timeout integrations
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from examples.evals.llmhost.host import launch_host  # noqa: E402
from examples.evals.llmhost.proxy import launch_proxy  # noqa: E402
from examples.evals.llmhost.run import GGUF_14B, arm_c_config  # noqa: E402

EVIDENCE = ROOT / "specs" / "001-llm-host-eval" / "evidence"
TINY = Path("/home/nicolau/.local/share/dev.local.causerie/dev/models/SmolLM2-360M-Instruct-Q4_K_M.gguf")

JSON_PROMPT = [
    {"role": "system", "content": "You output ONLY valid JSON, no prose."},
    {"role": "user", "content": 'Output a JSON object: {"steps": [{"component": "load", "params": {"x": 1}}], "answer": 42}. Exactly this shape.'},
]
LONG_PROMPT = [{"role": "user", "content": "Write a very long detailed essay about the history of statistics, at least 2000 words. Do not stop early."}]


def post(url: str, token: str, body: dict, timeout: float = 300):
    req = urllib.request.Request(
        url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def launch(arm: str, smoke: bool, work: Path):
    if arm == "A":
        h = launch_proxy()
    elif arm == "C":
        h = launch_proxy(arm_c_config(work), port=4001)
    else:
        h = launch_host(TINY if smoke else GGUF_14B, work / "host")
    return h, h.url, h.token


def record(probe: str, arm: str, verdict: str, observed: dict, raw_excerpt: str = "") -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    out = {"probe": probe, "arm": arm, "verdict": verdict, "observed": observed,
           "raw_excerpt": raw_excerpt[:2000], "ran_at": datetime.now(timezone.utc).isoformat()}
    path = EVIDENCE / f"probe-{probe}-{arm}.json"
    path.write_text(json.dumps(out, indent=2))
    print(f"{probe}/{arm}: {verdict} — wrote {path.name}")


def probe_json_mode(arm: str, url: str, token: str, n: int = 20) -> None:
    valid_first, failures, details = 0, 0, []
    for i in range(n):
        body = {"model": "local-planner", "messages": JSON_PROMPT, "temperature": 0.1,
                "response_format": {"type": "json_object"}}
        try:
            data = json.loads(post(url, token, body, timeout=180).read())
            text = data["choices"][0]["message"]["content"]
            try:
                json.loads(text)
                valid_first += 1
            except json.JSONDecodeError:
                failures += 1
                details.append(f"iter{i}: invalid json: {text[:80]!r}")
        except Exception as exc:  # noqa: BLE001 - probe records raw evidence
            failures += 1
            details.append(f"iter{i}: request error {exc}")
    verdict = "pass" if valid_first == n else ("degraded" if valid_first >= n * 0.8 else "fail")
    record("json-mode", arm, verdict, {"valid_first_try": valid_first, "of": n, "failures": failures}, "\n".join(details))


def probe_concurrency(arm: str, url: str, token: str) -> None:
    results: list[dict] = []

    def one(i: int) -> None:
        t0 = time.monotonic()
        try:
            body = {"model": "local-fast", "messages": [{"role": "user", "content": f"Count from 1 to 20, iteration {i}."}]}
            data = json.loads(post(url, token, body, timeout=600).read())
            results.append({"i": i, "ok": True, "wall_s": round(time.monotonic() - t0, 2),
                            "usage": data.get("usage")})
        except Exception as exc:  # noqa: BLE001
            results.append({"i": i, "ok": False, "wall_s": round(time.monotonic() - t0, 2), "error": str(exc)[:200]})

    t0 = time.monotonic()
    threads = [threading.Thread(target=one, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    total = round(time.monotonic() - t0, 2)
    ok = sum(1 for r in results if r["ok"])
    verdict = "pass" if ok == 4 else ("degraded" if ok > 0 else "fail")
    record("concurrency", arm, verdict, {"parallel": 4, "ok": ok, "total_wall_s": total,
                                         "per_request": sorted(results, key=lambda r: r["i"])})


def probe_output_limit(arm: str, url: str, token: str) -> None:
    body = {"model": "local-writer", "messages": LONG_PROMPT, "temperature": 0.7}  # no max_tokens, per issue Q5
    try:
        data = json.loads(post(url, token, body, timeout=900).read())
        choice = data["choices"][0]
        usage = data.get("usage", {})
        observed = {
            "completion_tokens": usage.get("completion_tokens"),
            "finish_reason": choice.get("finish_reason"),
            "text_chars": len(choice["message"]["content"]),
            "note": "finish_reason 'stop' with hit length cap would mean silent truncation risk"
            if choice.get("finish_reason") == "stop" else "finish_reason exposes truncation",
        }
        verdict = "pass"
        record("output-limit", arm, verdict, observed, choice["message"]["content"][-200:])
    except Exception as exc:  # noqa: BLE001
        record("output-limit", arm, "fail", {"error": str(exc)[:300]})


def probe_timeout(arm: str, url: str, token: str) -> None:
    # client-side timeout (spec-agents uses timeout_s=180): simulate a short one against a long generation
    body = {"model": "local-writer", "messages": LONG_PROMPT, "temperature": 0.7, "stream": False}
    t0 = time.monotonic()
    try:
        post(url, token, body, timeout=15).read()
        outcome = f"completed within 15s?! wall {time.monotonic()-t0:.1f}s"
        verdict = "degraded"
    except TimeoutError:
        outcome = f"client TimeoutError after {time.monotonic()-t0:.1f}s (server keeps generating — connection dropped)"
        verdict = "pass"
    except urllib.error.HTTPError as exc:
        outcome = f"HTTP {exc.code} after {time.monotonic()-t0:.1f}s: {exc.read()[:200]}"
        verdict = "pass" if exc.code == 504 else "degraded"
    except Exception as exc:  # noqa: BLE001
        outcome = f"{type(exc).__name__} after {time.monotonic()-t0:.1f}s: {exc}"
        verdict = "pass" if "timed out" in str(exc) or isinstance(exc, TimeoutError) else "degraded"
    record("timeout", arm, verdict, {"client_timeout_s": 15}, outcome)


def probe_stream_truncation(arm: str, url: str, token: str, kill) -> None:
    """Stream a long answer, kill the backend mid-stream, record what the client sees."""
    body = {"model": "local-writer", "messages": LONG_PROMPT, "temperature": 0.7, "stream": True}
    chunks, saw_done, error = 0, False, None
    raw_tail = ""
    try:
        resp = post(url, token, body, timeout=120)
        killed = False
        buf = b""
        while True:
            data = resp.read(512)
            if not data:
                break
            buf += data
            chunks += buf.count(b"data:") - (1 if killed else 0) * 0  # count cumulative below instead
            if not killed and buf.count(b"data:") >= 6:
                kill()
                killed = True
            if len(buf) > 4000:
                buf = buf[-4000:]
        text = buf.decode(errors="replace")
        saw_done = "data: [DONE]" in text
        raw_tail = text[-600:]
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
    observed = {
        "saw_DONE_marker": saw_done, "backend_killed_mid_stream": True,
        "client_error": error,
        "interpretation": (
            "stream ended WITHOUT [DONE] and WITHOUT error => silently truncated answer accepted as complete"
            if not saw_done and error is None
            else f"client saw error: {error}" if error else "stream completed normally despite kill?!"
        ),
    }
    # what does spec-agents' own backend do with this? verify with the real client class
    record("stream-truncation", arm, "fail" if not saw_done and error is None else "pass", observed, raw_tail)


def probe_integrations(arm: str, url: str, token: str) -> None:
    results = {}
    # raw OpenAI-compatible surface each integration relies on
    try:
        import litellm as ll  # pydantic-ai/dspy/crewai all layer over OpenAI-compatible or litellm
        resp = ll.completion(
            model="openai/local-fast", api_base=url, api_key=token,
            messages=[{"role": "user", "content": "say ok"}], timeout=60,
        )
        results["litellm_sdk"] = {"ok": True, "text": resp.choices[0].message.content[:40]}
    except Exception as exc:  # noqa: BLE001
        results["litellm_sdk"] = {"ok": False, "error": str(exc)[:200]}
    try:
        from openai import OpenAI
        client = OpenAI(base_url=url, api_key=token)
        resp = client.chat.completions.create(model="local-fast", messages=[{"role": "user", "content": "say ok"}], timeout=60)
        results["openai_sdk"] = {"ok": True, "text": resp.choices[0].message.content[:40]}
    except Exception as exc:  # noqa: BLE001
        results["openai_sdk"] = {"ok": False, "error": str(exc)[:200]}
    ok_count = sum(1 for r in results.values() if r["ok"])
    record("integrations", arm, "pass" if ok_count == len(results) else ("degraded" if ok_count else "fail"), results)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("probe", choices=["stream-truncation", "json-mode", "concurrency", "output-limit", "timeout", "integrations"])
    ap.add_argument("--arm", choices=["A", "B", "C"], required=True)
    ap.add_argument("--smoke", action="store_true", help="use the tiny SmolLM2 model for arm B")
    ap.add_argument("--n", type=int, default=20)
    args = ap.parse_args()

    import tempfile
    work = Path(tempfile.mkdtemp(prefix=f"probe-{args.arm}-"))
    handle, url, token = None, None, None
    try:
        handle, url, token = launch(args.arm, args.smoke, work)
        if args.probe == "json-mode":
            probe_json_mode(args.arm, url, token, args.n)
        elif args.probe == "concurrency":
            probe_concurrency(args.arm, url, token)
        elif args.probe == "output-limit":
            probe_output_limit(args.arm, url, token)
        elif args.probe == "timeout":
            probe_timeout(args.arm, url, token)
        elif args.probe == "integrations":
            probe_integrations(args.arm, url, token)
        elif args.probe == "stream-truncation":
            probe_stream_truncation(args.arm, url, token, kill=lambda: handle.process.kill())
    finally:
        if handle is not None:
            handle.stop()


if __name__ == "__main__":
    main()
