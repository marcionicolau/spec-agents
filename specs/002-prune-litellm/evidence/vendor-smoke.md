# Vendor smoke test (T003)

2026-12-23 — vendored copy launched standalone with only env vars:
`CZ_NATIVE_DIR=host/native/linux-x64`, runtime/app-data dirs in /tmp, `CAUSERIE_TEST_MODEL` = eval 7B GGUF.

- `model.json` written: url `http://127.0.0.1:39831/v1`, token, pid — discovery contract intact
- backends loaded from the **vendored** path (`host/native/linux-x64/libggml-cpu-icelake.so`, Vulkan RTX 3060 rebar:0 as in eval)
- POST `/v1/chat/completions` with `model: local-fast` → correct completion (`"vendored-ok"`), OpenAI response shape, `finish_reason: stop`, usage counters present
- benign log line: "fabric service is not installed next to llm-host" — upstream causerie integration probe, inert here
- process killed cleanly by pid

Conclusion: vendored host is self-contained; no causerie checkout needed at runtime. Phase 1 complete.
