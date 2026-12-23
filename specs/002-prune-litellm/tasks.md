# Tasks: Prune LiteLLM — llm-host-only serving

**Input**: specs/002-prune-litellm/{spec,plan,research,data-model}.md, contracts/shim.md
**Branch**: `002-prune-litellm`

## Phase 1: Setup

- [ ] T001 Create `host/` directory structure at repo root (`host/src/`, `host/native/linux-x64/`, `host/dist/`, `host/README.md`) and copy llm-host TypeScript sources from `/home/nicolau/codes/agents/causerie-code/engine/llm-host/src/` + `package.json`/`tsconfig.json`, rewriting provenance: MIT license note (owner-authorized re-license on import) in `host/README.md`
- [ ] T002 Copy prebuilt native addon binaries from `/home/nicolau/codes/agents/causerie-code/engine/native/out/linux-x64/` into `host/native/linux-x64/`; copy the bundled `dist/main.js` (or rebuild with esbuild via `cd host && npm install && npm run build`); add `host/node_modules/` to `.gitignore`; verify `node host/dist/main.js` launches with the env contract from contracts/shim.md
- [ ] T003 [P] Vendor verification: smoke-launch the vendored host with `CAUSERIE_TEST_MODEL` pointing at an existing eval GGUF, POST one chat completion with curl, record result in `specs/002-prune-litellm/evidence/vendor-smoke.md`

## Phase 2: Foundational (blocking all stories)

- [ ] T004 Extend fabric.md frontmatter parsing in `packages/agent-fabric/src/agent_fabric/config.py` (or the module owning AgentsConfig) with a `models:` section per data-model.md: `defaults: {timeout_s: 300, retries: 2}` plus per-alias `{gguf, ctx: 16384 default, timeout_s, retries, fallbacks: list[str] default []}`; pydantic `extra="forbid"`; unknown alias in `fallbacks` → config error at load with `loc` at the models key; absent `models:` → valid (single shared model auto-discovery)
- [ ] T005 Implement `packages/agent-fabric/src/agent_fabric/llm/router.py`: `ModelRouter` per contracts/shim.md — grouping aliases by unique gguf, one host instance per unique gguf, launch with env contract (`CZ_NATIVE_DIR`/`CAUSERIE_RUNTIME_DIR`/`APP_DATA_DIR`/`CAUSERIE_TEST_MODEL`, `node host/dist/main.js`), discovery via `<runtime_dir>/model.json` (stale-dead-pid files ignored), readiness wait scaling with model size (floor 180s), fail-fast RAM estimation before multi-instance launch, `endpoint(alias)`, `close()`, context manager, `__all__` export with docstrings
- [ ] T006 Offline unit tests for the shim in `packages/agent-fabric/tests/test_router.py` (or cross-package `tests/`): fake host process (python script writing model.json + serving canned SSE), assert launch/discovery/endpoint resolution/stale-pid re-launch/fail-fast missing gguf — no node, no GGUF required
- [ ] T007 Harden `packages/agent-fabric/src/agent_fabric/llm/backends.py`: strict `[DONE]` enforcement (clean close without `[DONE]` → `DependencyError` type `stream_truncated`, recoverable=True); wire endpoint resolution through `ModelRouter` instead of static base_url; per-alias timeout/retries applied; update error hints that mention litellm/ollama; keep `ScriptedBackend` untouched
- [ ] T008 Offline tests for client hardening in `packages/agent-fabric/tests/test_backends_stream.py`: scripted socket server emitting (a) complete stream, (b) close without `[DONE]`, (c) mid-stream reset — assert typed errors and success paths

## Phase 3: [US1] Zero external services (P1)

**Goal**: clone → place GGUF → one command → agent runs; no litellm anywhere.
**Independent test**: quickstart.md scenario 1 + `uv pip show litellm` fails.

- [ ] T009 [US1] Remove `proxy = ["litellm[proxy]>=1.60"]` extra from `packages/agent-fabric/pyproject.toml` and any litellm mention in other pyproject/uv.lock; `uv sync --all-packages --group dev` clean; verify `uv pip show litellm` fails in the synced env
- [ ] T010 [US1] Delete `config/litellm_config.yaml`; replace with `config/models.example.md` or fabric.md example snippet documenting the `models:` section
- [ ] T011 [US1] Add `agent-fabric host` CLI command in `packages/agent-fabric/src/agent_fabric/cli/commands.py`: launch/inspect/stop host fleet manually (status prints pid/url/model per instance); wire auto-launch-on-demand so plain `agent-fabric run` works without manual host management
- [ ] T012 [US1] Update `examples/run_demo.py` and `examples/run_evals.py` live modes: remove proxy startup instructions/checks; live mode validates shim resolution instead
- [ ] T013 [US1] Offline suite green: `uv run pytest -q` passes with zero litellm imports (grep gate in CI or test); `uv run ruff check .` clean
- [ ] T014 [US1] Live validation: quickstart scenario 1 end-to-end on the reference machine; record in `specs/002-prune-litellm/evidence/us1-validation.md`

## Phase 4: [US2] Per-alias routing (P2)

**Goal**: distinct GGUFs per alias routed correctly; fail-fast on impossible memory configs.
**Independent test**: two-GGUF config; logs show two host processes; planner/fast calls hit correct instances.

- [ ] T015 [US2] Wire resolution into run startup so planner/writer/fast calls each resolve via the router (verify integration in executor/agent-run paths, not just direct client use)
- [ ] T016 [US2] Fail-fast memory guard: before launching N instances, sum estimated resident memory per gguf (file size × ~1.2) and refuse with typed error + hint when exceeding available RAM fraction (documented heuristic)
- [ ] T017 [US2] Integration validation with 7B+7B two-instance config on reference machine (two distinct quants to distinguish); evidence in `specs/002-prune-litellm/evidence/us2-validation.md`; document RAM ceiling behavior

## Phase 5: [US3] Resilience ownership (P3)

**Goal**: retries/timeouts/fallbacks client-side; truncation never silent.
**Independent test**: kill host mid-stream → typed error; fallback alias reroutes after retries exhausted.

- [ ] T018 [US3] Implement fallback chains in the router: after per-alias retries exhausted, try each `fallbacks` alias in order; emit typed error listing attempted aliases when all fail
- [ ] T019 [US3] Offline tests: fallback ordering, retry counting, timeout enforcement with the fake host
- [ ] T020 [US3] Live stream-truncation probe re-run against the shim (adapt specs/001 probe harness); evidence `specs/002-prune-litellm/evidence/us3-validation.md`

## Phase 6: Polish & cross-cutting

- [ ] T021 [P] Verify integrations end-to-end against the vendored host: pydantic-ai, dspy, crewai adapter smoke tests pointed at shim endpoint (offline fakes where possible; live smoke optional)
- [ ] T022 [P] Documentation surgery: README.md, CLAUDE.md golden rule 6 rewrite (aliases now resolved by fabric.md `models:`/the shim — no LiteLLM, no Ollama), docs/ serving architecture, website guide setup pages, migration guide `docs/migration-litellm-removal.md` with exact before/after config
- [ ] T023 [P] CI updates: remove any litellm/proxy steps in `.github/workflows/`; ensure `uv sync` without the proxy extra passes; optionally add host build smoke (node) job
- [ ] T024 Eval parity gate: statistics live eval on vendored host ≥3/4 pass with the 7B planner (arm-B parity, SC-002); evidence committed
- [ ] T025 Cleanup: decide fate of `examples/evals/llmhost/` harness (adapt as regression harness or remove; document decision); remove `OLLAMA_API_BASE`/`LITELLM_MASTER_KEY` env references everywhere; final grep gate: zero `litellm` references outside specs/001-llm-host-eval historical evidence
- [ ] T026 Post completion summary to issue #212 closing the evaluation loop (the 001 decision record + migration pointer); final speckit commits

## Dependencies

```
Phase 1 (T001-T003) → Phase 2 (T004-T008) → US1 (T009-T014) → US2 (T015-T017) → US3 (T018-T020) → Polish (T021-T026)
US1 is the MVP: after T014 the system works end-to-end single-model.
US2/US3 are independent of each other after US1; either order valid.
```

## Parallel opportunities

- T003 can run while T004-T005 are implemented (different files)
- T006 + T008 parallel (different test files)
- T021/T022/T023 parallel (different areas)
- T016/T017 parallel with T018/T019 if two agents available

## Implementation strategy

MVP first: Phases 1-3 deliver the working single-model zero-service system. Then routing, then resilience, then docs/polish. Commit per phase with conventional messages (`feat(agent-fabric):`, `chore(host):`, `docs:` scopes).
