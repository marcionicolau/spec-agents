# US3 validation — client-owned resilience (T018-T020)

## Implemented

- `HostBackend.complete` retries transient transport failures per alias (`models: defaults.retries`, per-alias override), then walks the alias's `fallbacks` chain in order.
- `bad_response` (host answered but garbage shape) is NOT retried — identical bytes won't help.
- Streaming does not retry mid-stream (partial deltas can't be un-yielded); strict `[DONE]` enforcement raises typed `stream_truncated` — the 001-eval silent-truncation hole is closed.
- Offline proof: test_backends_resilience.py (5 tests — retry-then-succeed, fallback walk, all-fail, bad_response no-retry, no-router no-retry) + test_backends_stream.py truncation cases. All pass.

## Live probe note

The 001 stream-truncation probe (mid-stream kill) already showed the host errors hard to the client (IncompleteRead) — now surfaced as typed DependencyError. Streaming retry semantics documented in backends.py docstrings.
