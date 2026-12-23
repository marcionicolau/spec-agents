# Feature Specification: Prune LiteLLM — llm-host as the only model-serving layer

**Feature Branch**: `002-prune-litellm`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "i only want to keep llm-host implementation, prune litellm" — informed by the evaluation in `specs/001-llm-host-eval/` (issue #212) and the clarification that the endgame is a llm-host-only deployment with per-alias model routing, vendored into spec-agents.

## Context from the evaluation (specs/001-llm-host-eval)

The completed evaluation established:

- llm-host's grammar-constrained decoding produces valid planner JSON where ollama's `format=json` hint does not (arm B 3/4 vs arm C 1/4 on identical weights) — correctness upside is real.
- llm-host as-built loads **one shared model** for all aliases; per-alias routing must be added. **Decided: a Python shim router inside agent-fabric** routes aliases to backends.
- llm-host is TypeScript/Node + a native llama.cpp addon. **Decided: vendor the host into this repository.**
- The LiteLLM proxy owns fallbacks/retries/timeouts today; those responsibilities must move into the Python client layer. **Decided: full removal of LiteLLM** — no proxy, no litellm dependency, aliases become pure configuration.
- The OpenAI-compatible HTTP surface of llm-host is sufficient for the existing `LLMBackend` client (chat completions, streaming with `[DONE]`, `response_format` accepted); gaps: no tool-calling capability (`capabilities.tools: false`), fixed context 16384, output cap defaults (4096) with hardcoded `finish_reason: stop` — silent-truncation detection must be handled client-side.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Run any agent tree with zero external model services (Priority: P1)

A user clones spec-agents, places GGUF model file(s) in a documented directory, runs one command, and executes `agent-fabric run` / demos / evals end-to-end. No LiteLLM proxy, no Ollama, no extra service to install or keep running — the model host is part of the repository and is launched (or connected to) by the framework itself.

**Why this priority**: This is the entire point of the migration — removing the operational burden of the two-service stack (LiteLLM + Ollama) that issue #212 raised. Everything else depends on it.

**Independent Test**: On a clean checkout with a GGUF present: `agent-fabric run examples/notes "Digest this" --input transcript=meeting.txt` completes using only vendored infrastructure; `pip list` shows no `litellm`; no process on port 4000 or 11434 is involved.

**Acceptance Scenarios**:

1. **Given** a fresh checkout and one GGUF model file, **When** the user follows the quickstart, **Then** an agent run completes successfully with model calls served by the vendored host.
2. **Given** the host is not yet running, **When** a run starts, **Then** the framework launches it (or clearly instructs how to) without any LiteLLM/Ollama involvement.
3. **Given** a run in progress, **When** the user inspects network traffic/processes, **Then** model calls go directly to the vendored host endpoint — no proxy intermediary.

---

### User Story 2 - Per-alias model routing via the Python shim (Priority: P2)

A user configures different GGUF models for `local-planner`, `local-writer`, and `local-fast` in project configuration (e.g., a large planner model, a smaller fast model), and the framework routes each alias to the correct model — golden rule 6's alias indirection preserved, now owned by agent-fabric's Python shim rather than a proxy config.

**Why this priority**: Per-alias routing is a required capability of the endgame (per clarification), but a single-shared-model deployment (US1) already delivers a working system; routing is the quality/cost optimization layer on top.

**Independent Test**: Configure two aliases with different models; run an eval case; observe via logs/host telemetry that planner calls and writer calls hit different loaded models.

**Acceptance Scenarios**:

1. **Given** planner and fast aliases mapped to different GGUFs, **When** a run makes planner and fast calls, **Then** each is served by its configured model.
2. **Given** an alias with no explicit mapping, **When** a call uses it, **Then** a documented default applies (e.g., shared/default model) with a clear warning or error if none exists.
3. **Given** memory constraints make loading multiple models impossible, **When** the shim starts, **Then** it fails fast with a clear message rather than thrashing.

---

### User Story 3 - Client-layer ownership of resilience (Priority: P3)

Retries, timeouts, and fallback behavior formerly owned by the LiteLLM proxy (`num_retries`, `fallbacks`, timeout settings) work equivalently through the Python client layer: transient host errors retry, configurable per-call timeouts apply, and truncation/streaming anomalies are surfaced as typed errors rather than silent text corruption.

**Why this priority**: Needed for production parity, but the eval showed the host is stable enough that basic runs succeed without elaborate fallback chains; ordering after routing because resilience policy often differs per alias.

**Independent Test**: Kill the host mid-request in a scripted test; assert the client raises the typed error (or retries per policy) — never silently accepts a truncated stream as complete.

**Acceptance Scenarios**:

1. **Given** a mid-stream host crash, **When** the client receives an incomplete stream, **Then** a typed `FabricError` is raised (the current "clean-close-without-[DONE] accepted" hole is closed).
2. **Given** a timeout configured in `fabric.md`, **When** generation exceeds it, **Then** the call fails with the existing timeout error semantics.
3. **Given** `finish_reason` is unreliable host-side, **When** output hits the token cap, **Then** the client detects truncation (e.g., length vs. requested budget heuristics) and records it.

---

### Edge Cases

- Host binary incompatible with the user's platform (no prebuilt native addon) → documented build-from-source path or clear platform-support matrix.
- Multiple GGUFs exceed RAM/VRAM → shim must fail fast with actionable message (16GB machine evidence: 14B CPU inference thrashes swap).
- User still has a LiteLLM proxy running from old habits → nothing should implicitly depend on it; docs must say it can be stopped.
- Offline/headless environments → host must run without any network access beyond localhost.
- Existing user configs referencing `litellm_config.yaml` / `OLLAMA_API_BASE` → migration guide with exact before/after.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The repository MUST vendor the llm-host implementation (TypeScript host + native llama.cpp bindings or an equivalent embeddable llama.cpp server) so that model serving requires no external repository.
- **FR-002**: `litellm` MUST be removed as a dependency from every package; `config/litellm_config.yaml` and all proxy-launch instructions MUST be removed or replaced.
- **FR-003**: Model aliases (`local-planner`, `local-writer`, `local-fast`) MUST remain the only way models are referenced in agent/pipeline configuration (golden rule 6 preserved in spirit); the alias→model mapping MUST be configurable in project configuration (fabric.md or sibling config), not in code.
- **FR-004**: A Python routing layer inside `agent-fabric` MUST map each alias to its serving endpoint/model, supporting both single-shared-model and per-alias-model deployments.
- **FR-005**: The framework MUST be able to launch the vendored host (or connect to an already-running instance) using documented discovery (e.g., the host's `model.json` url/token contract or explicit fabric.md settings taking precedence, per issue #212 question 1).
- **FR-006**: Retry, timeout, and truncation-detection responsibilities MUST live in the Python client layer; incomplete streams MUST raise typed errors.
- **FR-007**: All existing offline tests MUST pass unchanged in behavior (ScriptedBackend-based); no test may require the vendored host.
- **FR-008**: `python examples/run_evals.py --mode live` and the demo modes MUST run against the vendored host with no proxy.
- **FR-009**: Documentation (README, docs/, website guide, CLAUDE.md golden rules) MUST be updated to the new serving architecture, including a migration note for existing users.
- **FR-010**: Grammar-constrained JSON enforcement (the measured correctness advantage) MUST be preserved/used for planner calls, or an equivalent mechanism documented.
- **FR-011**: Optional framework integrations (PydanticAI, DSPy, CrewAI, LangChain) MUST continue to work against the vendored host's OpenAI-compatible endpoint.

### Key Entities

- **Model alias**: logical name (`local-planner` etc.) — the only reference allowed in declarative config; now resolved by the shim instead of proxy config.
- **Host instance**: a running vendored llm-host process serving one or more models at an OpenAI-compatible endpoint with a bearer token; discovered via its runtime metadata file.
- **Alias mapping**: configuration binding alias → model file + host endpoint; lives in project config, validated at load time.
- **Shim router**: the Python component owning resolution, health-checking, launch, and resilience policy per alias.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a clean machine with only this repo + a GGUF, a live eval (`examples/run_evals.py --mode live`) completes end-to-end with zero non-vendored services — verified by process inspection.
- **SC-002**: Statistics eval pass rate on the vendored host is at least at parity with the evaluation's arm B results (≥3/4 with the 7B planner on reference hardware), confirming no regression vs. the measured baseline.
- **SC-003**: Full offline test suite (`uv run pytest -q`) passes with no litellm import anywhere in the dependency closure (`uv pip show litellm` fails).
- **SC-004**: New-user setup steps for local models decrease from the current multi-service procedure (install Ollama + pull models + configure + launch LiteLLM proxy) to at most: place GGUF, run one command.
- **SC-005**: Planner JSON validity under grammar enforcement matches or exceeds the evaluation's arm B measurements (no silent truncation accepted: truncated streams raise typed errors 100% of the time in the stream-truncation probe).

## Assumptions

- Users can supply GGUF model files themselves (Hugging Face download or existing files); the repo does not distribute multi-GB weights.
- The vendored host initially targets Linux x64 + Vulkan/CPU (the evaluation hardware); other platforms follow the host's upstream support matrix — documented as a limitation, not a blocker.
- Tool-calling (`capabilities.tools`) is out of scope for this migration: no current spec-agents feature depends on it; noted as a follow-up.
- The Node.js runtime requirement for the vendored TypeScript host is acceptable (repo already requires Node 22+ for the website); alternatively a prebuilt standalone binary may be vendored — decided at planning.
- Existing user deployments using LiteLLM/Ollama are not migrated automatically; a migration guide is sufficient.
- The evaluation harness (`examples/evals/llmhost/`) is superseded by this migration and may be adapted or removed during implementation.

## Out of Scope

- Multi-model loading inside one host process (the shim routes to instances/endpoints; whether one process can serve several models is a host implementation detail decided at planning).
- GPU backend improvements (CUDA builds, ReBAR workarounds) — the host's existing backend matrix is taken as-is.
- Tool calling support.
- Remote/networked model serving beyond localhost.
