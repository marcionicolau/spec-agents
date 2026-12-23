# Gap analysis — llm-host-only endgame (per clarify session 2026-12-23)

Endgame: no LiteLLM, no Ollama — an extracted/forked copy of `causerie-code/engine/llm-host` inside spec-agents
is the single model-serving layer. Per-alias routing is a requirement. Gaps sized as extraction work.

## G1 — Per-alias model routing (REQUIRED, blocking)

As built, the HTTP surface serves one shared model for all aliases (`cachedAliasSlot`, `generateForAlias`).
The IPC layer underneath already has multi-slot machinery (`ModelSlots`, roles chat/packs, on-demand load into
free slots, per-slot queues). Extraction work: bind aliases → slots through a config table (the
`local-llm/1` contract already describes role-based binding and fallback chains — causerie specced it but the
HTTP path never grew it), including load-on-demand and queueing. Estimate basis: the machinery exists; the work
is the binding table + HTTP routing + tests. **Evidence: research.md R3, this evaluation's arm-B runs.**

## G2 — GPU backend story for NVIDIA (deployment-quality blocking on this hardware class)

Vulkan-only GPU support + no Resizable BAR = 3/49 layers offloaded, and the split hybrid path makes prompt
processing glacial (planner prompts exceed a 180 s client timeout at 7B). Ollama-side CUDA does not have this
constraint. Extraction options: (a) ship/build a CUDA ggml backend for the linux-x64 target, (b) detect broken
partial offload and fall back to pure CPU — measured in this evaluation, see hardware.md and the pure-CPU experiment,
(c) document ReBAR as a requirement. **Evidence: hardware.md Vulkan section, probe/run wall times.**

## G3 — Streaming error surface (correctness, small)

Mid-generation failure = bare `res.end()`: no error chunk, no `[DONE]`; combined with spec-agents' client accepting
EOF as completion, answers truncate silently. Extraction work: emit an error event chunk or terminate the chunk
stream with a non-`stop` finish_reason; spec-agents side: treat EOF-without-`[DONE]` as an error (one-line client
fix, independent of the host). **Evidence: probe-stream-truncation-*, research.md R5.**

## G4 — Truthful finish_reason / truncation detection (correctness, small)

`finish_reason` is hardcoded `"stop"`; hitting the 4096-token default cap is indistinguishable from a clean stop.
Extraction work: report length-stop truthfully (llama.cpp knows when generation hits the cap). **Evidence:
probe-output-limit-*, research.md R6.**

## G5 — Reliability ownership: retries, fallbacks, per-alias defaults (operational, medium)

Proxy-owned today: `num_retries: 2`, planner→fallback chain, per-alias temperature defaults. In the endgame either
the extracted host grows fallback chains (the `local-llm/1` contract already specifies them, max 3) or the
spec-agents backend client grows retries. Per-alias temperature: spec-agents already sends explicit temperatures —
no gap. **Evidence: research.md R3/R6, questions.md Q3.**

## G6 — Standalone packaging (operational, medium)

Extraction must cover: the node entrypoint without causerie's fabric-service supervision child (it auto-spawns one —
harmless but alien), the native addon build for linux-x64 (present) + whatever platform matrix is chosen, GGUF model
provisioning (download/mount story — this evaluation used bartowski HF files with verified sha256), and a launcher
that reads/writes the `model.json` handshake. Node floor: works on v22 despite `engines: >=24` — decide and document.
**Evidence: research.md R1/R8, smoke.md.**

## G7 — Memory footprint discipline (deployment, small-medium)

16k context KV for a 14B is ~3 GiB anonymous memory; `contextSize: 16384` is hardcoded in the alias path. Extraction
work: make context size configurable per alias/model — planner prompts fit in much less, and memory pressure was the
binding constraint in this very evaluation. **Evidence: hardware.md deviation note.**

## Non-gaps confirmed by the evaluation

- OpenAI-compatible surface, aliases, bearer auth, SSE shape with `[DONE]`, usage stats: conformant — smoke.md.
- JSON grammar enforcement exists and is structurally stronger than ollama's hint — see comparison for effect sizes.
- Licensing: no obstacle (same owner, llama.cpp/ggml MIT) — questions.md Q10.
