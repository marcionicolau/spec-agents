# Tasks: Evaluate llm-host as LiteLLM Proxy Replacement

**Input**: Design documents from `specs/001-llm-host-eval/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/harness.md, quickstart.md

## Format: `- [ ] [TaskID] [P?] [Story?] Description with file path`

---

## Phase 1: Setup

- [x] T001 Create harness package skeleton `examples/evals/llmhost/` with `__init__.py` and module stubs per `specs/001-llm-host-eval/contracts/harness.md`
- [x] T002 [P] Start the GGUF download in the background: `Qwen2.5-14B-Instruct-Q4_K_M.gguf` (~9 GB) from bartowski/HuggingFace into `specs/001-llm-host-eval/models/` (URL in quickstart.md); verify sha256 after completion
- [x] T003 [P] Pull the missing ollama baseline model `qwen2.5:7b-instruct` (or document the substitution in `specs/001-llm-host-eval/evidence/notes.md` if pulling is undesirable)
- [x] T004 [P] Record the evaluation machine profile (GPU/VRAM, CPU, RAM, OS, node/ollama/litellm versions) in `specs/001-llm-host-eval/evidence/hardware.md`

## Phase 2: Foundational (blocking prerequisites)

- [x] T005 Implement `launch_host(model_gguf, work_dir)` + `HostHandle.stop()` in `examples/evals/llmhost/host.py` per contract: env vars `CZ_NATIVE_DIR`, fresh runtime/data dirs, `CAUSERIE_TEST_MODEL`, `CAUSERIE_LLM_HOST_SOCK`; wait for `model.json` + `/v1/models` 200; 60 s readiness timeout with stderr tail; process-group teardown SIGTERM→SIGKILL(10 s)
- [x] T006 Implement `launch_proxy(config, port)` + health check in `examples/evals/llmhost/proxy.py` (litellm with `config/litellm_config.yaml`, master key `sk-local-dev`; readiness = `/v1/models` 200)
- [x] T007 Implement config overlay helper in `examples/evals/llmhost/run.py`: copy the domain agents tree to a temp dir rewriting only `llm.base_url`/`llm.api_key` (aliases untouched), per contract
- [x] T008 Smoke-verify the full stack with SmolLM2-360M (already at `~/.local/share/dev.local.causerie/dev/models/`): launch host, one chat completion non-streaming + one streaming, verify SSE ends with `[DONE]`; record outcome in `specs/001-llm-host-eval/evidence/smoke.md`
- [x] T009 Verify GPU offload level for the 14B Q4_K_M on the RTX 3060 (host log lines + `engine.info`/`model.load` result `gpuLayers`); record in `specs/001-llm-host-eval/evidence/hardware.md`

## Phase 3: User Story 1 — Head-to-head backend evaluation (P1)

**Goal**: paired eval-suite results per arm so quality regressions are visible against the noise floor.
**Independent test**: `evidence/run-*.json` exists for every arm×domain, every case id present in both arms, `compare.py` exits 0 and emits `comparison.md`.

- [x] T010 [US1] Implement the arm runner in `examples/evals/llmhost/run.py`: `--arm A|B|C --domain ... [--repeat N]`; in-process equivalent of `run_evals.py --mode live` using the overlay config; capture per-case passed/score/llm_calls/correction_attempts/wall_s/errors; write `evidence/run-<arm>-<domain>-<n>.json` conforming to `data-model.md` (arm ∈ {A,B,C}; correction_attempts ≥ 0; failing cases still recorded)
- [x] T011 [US1] Implement arm definitions in `examples/evals/llmhost/run.py`: A = proxy as-deployed; B = llm-host shared Qwen2.5-14B; C = proxy with all aliases pinned to `qwen2.5:14b-instruct` (generated litellm config variant); backend restarted per domain, crashes mark remaining cases `crashed` and are recorded
- [x] T012 [US1] Run arm A twice on domain statistics (`--repeat 2`) — baseline + variance floor for SC-003; evidence files `run-A-statistics-1.json`, `run-A-statistics-2.json`
- [ ] T013 [US1] Run arm B once on domain statistics — `run-B-statistics-1.json`
- [ ] T014 [US1] Run arm C once on domain statistics — `run-C-statistics-1.json`
- [ ] T015 [P] [US1] Run arms A and B on domain lakehouse — `run-{A,B}-lakehouse-1.json` (sequentially after statistics; GPU is serial)
- [ ] T016 [P] [US1] Run arms A and B on domain coworker — `run-{A,B}-coworker-1.json`
- [ ] T017 [US1] Implement `examples/evals/llmhost/compare.py`: paired per-scenario table with deltas B−A and C−A, correction-attempt deltas, wall-time deltas, arm-A repeat variance as noise floor; non-zero exit if any arm×domain pair missing; writes `evidence/comparison.md` + `comparison.json`
- [ ] T018 [US1] Run `compare.py` and verify SC-001/SC-003: every case paired, regressions larger than the noise floor flagged in `evidence/comparison.md`

## Phase 4: User Story 2 — Integration question dossier (P2)

**Goal**: every issue-#212 question answered with evidence in `evidence/questions.md`.
**Independent test**: `questions.md` has all ten questions, each `verified-by-test | verified-by-inspection | unresolved-with-reason`, at most two unresolved (SC-002).

- [ ] T019 [P] [US2] Implement `stream-truncation` probe in `examples/evals/llmhost/probes.py`: start long generation streaming, SIGKILL backend mid-stream, record what `LiteLLMProxyBackend.stream()` surfaces per arm; write `probe-stream-truncation-{A,B}.json`
- [ ] T020 [P] [US2] Implement `json-mode` probe in `examples/evals/llmhost/probes.py`: 20 identical planner-shaped prompts with `json_mode` per arm; count first-try-valid JSON; write `probe-json-mode-{A,B}.json`
- [ ] T021 [P] [US2] Implement `concurrency` probe in `examples/evals/llmhost/probes.py`: 4 parallel requests per arm, record queueing/errors/wall time; write `probe-concurrency-{A,B}.json`
- [ ] T022 [P] [US2] Implement `output-limit` probe in `examples/evals/llmhost/probes.py`: long-form prompt, no `max_tokens`; record completion length, truncation, `finish_reason` presence; write `probe-output-limit-{A,B}.json`
- [ ] T023 [P] [US2] Implement `timeout` probe in `examples/evals/llmhost/probes.py`: long generation with small client `timeout_s`; observe client vs server timeout behaviour and 504 semantics; write `probe-timeout-{A,B}.json`
- [ ] T024 [P] [US2] Implement `integrations` probe in `examples/evals/llmhost/probes.py`: one OpenAI-compatible call through each available adapter path (PydanticAI/DSPy/CrewAI, lazy — skip missing extras); write `probe-integrations-{A,B}.json`
- [ ] T025 [US2] Run all probes on arms A and B (use SmolLM2 or the 14B per probe judgment — record which); collect evidence files
- [ ] T026 [US2] Write `evidence/questions.md` answering all ten issue-#212 questions, each with status + evidence link, using probe results, run artifacts, and research.md inspection findings (R2 connection, R3 model-per-alias, R5 streaming, R6 json/timeout/output facts, R8 deployment, R9 licensing)

## Phase 5: User Story 3 — Recorded go/no-go decision (P3)

**Goal**: a one-page decision posted to issue #212.
**Independent test**: `evidence/decision.md` states replace / keep-proxy / replace-with-conditions with evidence summary; issue #212 links to it.

- [ ] T027 [US3] Write `specs/001-llm-host-eval/evidence/decision.md`: decision ∈ {replace, keep-proxy, replace-with-conditions}, evidence summary table, conditions/follow-ups, under one page
- [ ] T028 [US3] Post the decision as a comment on issue #212 with a link to the decision record (and close or update the issue checkboxes as appropriate)

## Phase 6: Polish & cross-cutting

- [ ] T029 Verify no stray processes after all runs (`pgrep -af "llm-host|litellm"` clean) and no harness writes outside `evidence/` + temp dirs
- [ ] T030 Review that `packages/` is untouched (`git diff main --stat -- packages/` empty) confirming FR-010
- [ ] T031 Update `quickstart.md` with any deviations discovered during execution so SC-005 (reproduce in under one hour) holds

## Dependencies

- Setup (T001–T004) → Foundational (T005–T009) → US1 runs (T012–T016) and US2 probes (T025) can interleave but share the GPU serially — never run two model backends concurrently
- T017–T018 depend on T012–T016; T026 depends on T019–T025 + research.md; T027–T028 depend on T018 + T026
- GGUF download (T002) blocks only arm B runs (T013, T015, T016-B) and probes on arm B — harness development uses SmolLM2 in parallel

## Parallel execution examples

- T002 + T003 + T004 in parallel (network + documentation) while T001/T005–T008 are coded
- T019–T024 probes are mutually parallel as code tasks, but their *execution* (T025) is serial on the GPU
- T015/T016 marked [P] as independent domains — still executed serially on one GPU, parallel only in the sense of independent evidence files

## Implementation strategy

MVP = US1 on statistics domain only (T001–T014, T017–T018): a valid paired comparison on the calibration domain already supports a preliminary decision. Then expand to lakehouse/coworker and the dossier (US2), then the decision record (US3).

## Added during implementation (converge)

- [ ] T032 [US2] Implement + run end-to-end notes pipeline probe `examples/evals/llmhost/e2e.py` on arms A and B: full `agent-fabric run` exercises planner + writer aliases, the only place the one-shared-model effect (Q2) is measurable; write `probe-e2e-notes-{A,B}.json`
- [ ] T033 [US2] Update `evidence/questions.md` Q2 with the e2e outcome (writer quality on shared weights vs routed models)
