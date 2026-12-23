# Smoke test (T008) — 2026-12-23

Harness: `launch_host()` with SmolLM2-360M-Instruct-Q4_K_M.gguf on plain node v22.23.4.

- readiness via `<rt>/model.json` + `GET /v1/models` 200: PASS (≈3 s cold start, model loads lazily on first request)
- non-streaming chat completion: PASS — `finish_reason: "stop"`, `usage` present `{prompt_tokens, completion_tokens, total_tokens}`
- streaming: PASS — SSE chunks then terminal `data: [DONE]` (7 chunks for a 4-token answer)
- teardown: PASS — SIGTERM to process group, exit rc 0, no stray processes

Note: `finish_reason` is hardcoded `"stop"` in the non-streaming path (http.ts inspection, R6) — the `output-limit` probe verifies what that means for truncation detection.
