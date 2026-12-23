# Feature Specification: Evaluate llm-host as LiteLLM Proxy Replacement

**Feature Branch**: `001-llm-host-eval`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "Evaluate replacing the LiteLLM proxy with a direct llama.cpp model host (issue #212), using `causerie-code/engine/llm-host` as the base host, following the speckit workflow."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Head-to-head backend evaluation (Priority: P1)

A maintainer of spec-agents wants to know whether the project can drop the LiteLLM proxy service (an extra install, config file, and long-running process in front of Ollama) and instead serve local models directly from the llama.cpp-based `llm-host` process, without users of the framework noticing any regression in pipeline quality or reliability.

**Why this priority**: This is the core go/no-go question of issue #212. Everything else (integration details, licensing, deployment) only matters if the host actually delivers comparable results on the project's own evaluation suite.

**Independent Test**: Can be fully tested by running the project's evaluation suite twice — once against the current proxy backend, once against the candidate host — with the same models, and comparing the recorded scores side by side. Delivers a factual quality comparison even if no other story is completed.

**Acceptance Scenarios**:

1. **Given** the evaluation suite passes against the current proxy setup, **When** the same suite is run against the candidate host serving equivalent models, **Then** every run completes and produces scores that can be compared run-by-run.
2. **Given** both evaluation runs are finished, **When** the maintainer inspects the comparison, **Then** per-scenario scores, failure counts, and timing differences are visible for both backends in a single recorded artifact.
3. **Given** a scenario fails only on the candidate host, **When** the maintainer reads the comparison, **Then** the failure is accompanied by enough evidence (error type, output excerpt) to attribute it to a host behaviour rather than randomness.

---

### User Story 2 - Integration question dossier (Priority: P2)

A maintainer wants each of the ten open questions in issue #212 (connection discovery, model-per-alias, fallbacks/retries ownership, JSON mode enforcement, output limits, streaming truncation, timeouts/concurrency, optional-framework integrations, deployment, licensing) answered with evidence rather than speculation, so the go/no-go decision does not hide unknowns.

**Why this priority**: The issue explicitly lists these questions as the evaluation scope; a quality comparison (P1) without answers to them would leave the decision half-made. It is independent because several answers (licensing, deployment, connection discovery) can be established by inspection and small probes even without the full evaluation suite.

**Independent Test**: Can be fully tested by checking that every checkbox question in issue #212 has a corresponding written answer with supporting evidence (test output, configuration sample, or documented measurement) in the evaluation record.

**Acceptance Scenarios**:

1. **Given** the evaluation is complete, **When** the maintainer reads the record, **Then** each of the ten questions from issue #212 has an explicit answer marked as verified-by-test, verified-by-inspection, or unresolved-with-reason.
2. **Given** a question cannot be answered within the evaluation scope, **When** it is recorded, **Then** it carries a reason and a follow-up proposal instead of silence.

---

### User Story 3 - Recorded go/no-go decision (Priority: P3)

A maintainer wants the outcome of the evaluation recorded as a clear decision — replace, keep, or replace-with-conditions — posted back to issue #212, so the project does not re-litigate the question and future contributors understand why the proxy stays or goes.

**Why this priority**: It is the deliverable that closes the issue, but it depends on P1 and P2 for substance; on its own it is just paperwork.

**Independent Test**: Can be fully tested by reading the decision record: it must state the decision, the evidence summary, and the conditions or follow-ups, and it must be linked from issue #212.

**Acceptance Scenarios**:

1. **Given** the evaluation evidence exists, **When** the decision is recorded, **Then** it states one of "replace", "keep proxy", or "replace with conditions" plus the conditions or blocking reasons.
2. **Given** the decision is recorded in the repository, **When** anyone opens issue #212, **Then** a comment or reference points at the decision record.

---

### Edge Cases

- What happens when the candidate host cannot load the exact same model weights the proxy uses today (different quantization or format)? The comparison must document the exact models used on each side so quality differences can be attributed fairly.
- How does the evaluation handle a host that crashes or hangs mid-evaluation? The run must be resumable or restartable without invalidating already-collected results, and the crash itself is evidence.
- What happens when the candidate host supports only one loaded model at a time on the evaluation hardware? The evaluation must still produce a valid comparison, noting any serialisation or reloading overhead this causes.
- What if the host's machine lacks a GPU or enough memory for the planner model? The evaluation records the hardware it ran on and treats results as hardware-specific, not universal.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The evaluation MUST run the project's own evaluation suite (`examples/run_evals.py --mode live`) against both the current proxy backend and the candidate host backend, using the same scenario set and the same judge configuration.
- **FR-002**: The evaluation MUST use model weights as close as possible on both sides (same base model family; quantization differences documented), and MUST record exactly which models served which alias on each side.
- **FR-003**: The candidate host MUST be exercised through the existing `LLMBackend` interface using only the existing alias names (`local-planner`, `local-writer`, `local-fast`), with no changes to pipeline or domain-pack code.
- **FR-004**: The evaluation MUST answer, with evidence, each open question of issue #212: connection discovery, model-per-alias capability, fallback/retry ownership, JSON-mode enforcement, output-length defaults and truncation detection, streaming error behaviour, timeout and concurrency behaviour, optional-framework integration compatibility, deployment requirements, and licensing compatibility with the MIT-licensed packages.
- **FR-005**: The evaluation MUST measure and compare per-backend behaviour for streaming truncation (a stream ending without a completion marker), since silently truncated answers are a known correctness risk.
- **FR-006**: The evaluation MUST record JSON-mode reliability per backend as the number of self-correction attempts needed across evaluation scenarios, since grammar enforcement quality directly affects repair-loop cost.
- **FR-007**: The evaluation MUST produce a single comparison artifact (machine-readable or structured document) containing per-scenario scores, failure counts, timings, and self-correction statistics for both backends.
- **FR-008**: The evaluation MUST produce a written decision record stating replace / keep / replace-with-conditions, the evidence summary, and any conditions or follow-up work.
- **FR-009**: The evaluation MUST be reproducible: another maintainer with access to the same hardware class must be able to re-run it from the documented steps alone.
- **FR-010**: The evaluation MUST NOT migrate production defaults: whatever the outcome, the LiteLLM proxy path remains intact and usable throughout the evaluation.
- **FR-011**: Any adaptation needed to run the candidate host standalone (outside its original product supervision) MUST be documented as a deployment note, including required build artifacts, environment variables, and launch commands.

### Key Entities *(include if feature involves data)*

- **Evaluation run**: one execution of the evaluation suite against one backend; attributes: backend identity, model mapping per alias, hardware description, timestamp, per-scenario scores, failures, timings, self-correction attempt counts.
- **Comparison artifact**: the paired record of two or more evaluation runs; attributes: per-scenario score deltas, failure deltas, timing deltas, and the evidence links for each issue-#212 question.
- **Decision record**: the go/no-go document; attributes: decision, evidence summary, conditions, follow-ups, link back to issue #212.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of evaluation scenarios complete on both backends (completion counted even when the scenario itself fails scoring), so that every scenario has a paired result.
- **SC-002**: All ten open questions in issue #212 carry a written answer with evidence; at most two may be "unresolved with reason and follow-up proposal".
- **SC-003**: The quality comparison quantifies the score difference per scenario, such that a regression larger than the run-to-run variance observed on the proxy backend is visible as such and cannot be hidden by noise.
- **SC-004**: The decision record is written, linked from issue #212, and states a single unambiguous decision with its conditions in under one page of reading.
- **SC-005**: A maintainer following only the documented steps can reproduce the evaluation setup (host launch plus evaluation run) in under one hour on a machine with the models already downloaded.

## Clarifications

### Session 2026-12-23 (mid-implementation, invoked by user)

- **Q: Endgame framing?** → **A: The core idea is to completely remove LiteLLM and use only llm-host.**
  The evaluation is not an open-ended "proxy vs host" comparison: llm-host as the *only* serving layer is the
  target endgame, and the evaluation sizes the gaps that must close to get there. This reshapes the decision
  record: outcomes are "viable as-is" / "viable with the sized follow-up work" / "not viable because X", and
  gaps are recorded as required work with effort estimates, not as optional considerations.
- **Q: Does llm-host-only also mean dropping Ollama?** → **A: Yes, drop both.** llm-host (direct llama.cpp) is
  the single model-serving layer; any residual ollama dependency is a gap.
- **Q: Is per-alias model routing required in the endgame?** → **A: Per-alias is required.** A large planner
  model with a small fast repair model is a requirement, not a nice-to-have. The host as built serves one
  shared model for all aliases over HTTP — this is therefore a *required gap* the evaluation must size, and
  quality measurements must isolate how much of the gap is routing vs transport.
- **Q: May the endgame modify llm-host?** → **A: Fork/extract into spec-agents.** The needed subset of
  `causerie-code/engine/llm-host` will be extracted and re-licensed into spec-agents (same copyright owner);
  gaps are sized as changes to that extracted codebase. Evaluation consequences: hardware/backend findings
  (e.g. Vulkan-only GPU support) are sized as extraction work, not treated as fixed constraints.

### Requirements deltas from these clarifications

- FR-004 extended: the dossier must frame every answer as endgame-relevant — for each gap, whether it blocks
  llm-host-only operation and what closes it in the extracted codebase.
- FR-008 extended: the decision record must include a gap-closing work breakdown (extraction scope, per-alias
  routing design, backend/GPU story) sufficient to seed a follow-up implementation spec.
- New implicit requirement: the evaluation must verify that nothing in the llm-host-only path depends on
  ollama or litellm-specific behaviour (e.g. `drop_params`, ollama chat templating quirks) — recorded in the dossier.

## Assumptions

- The candidate host is `engine/llm-host` from the sibling `causerie-code` repository, used as a base: it already implements an OpenAI-compatible HTTP subset (`local-llm/1` contract) with bearer auth, aliases, grammar-constrained JSON, and SSE streaming — designed explicitly so spec-agents packs run unmodified.
- The same person maintains both repositories, so using and, if needed, relicensing or extracting the host code is a documentation/licensing question, not an access problem.
- The evaluation runs on the maintainer's local machine; results are hardware-specific and will be recorded as such.
- GGUF model files for llama.cpp serving are either already present on the evaluation machine (causerie uses them) or can be obtained; procurement of model files is part of the deployment answer, not a blocker.
- The evaluation is timeboxed to a working session scale, not a multi-week benchmark: the existing evaluation suite is the measure, not a new benchmark suite.
- No changes to causerie-code are required for the evaluation itself; if small standalone-launch adaptations are needed they are made in the evaluation harness, not by modifying the sibling repository's product code.
