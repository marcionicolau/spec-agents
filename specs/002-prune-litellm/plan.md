# Implementation Plan: Prune LiteLLM — llm-host-only serving

**Branch**: `002-prune-litellm` | **Spec**: specs/002-prune-litellm/spec.md | **Research**: specs/002-prune-litellm/research.md

## Summary

Replace the LiteLLM+Ollama serving stack with the vendored llm-host: (1) vendor the TypeScript host + prebuilt native addon into `host/`; (2) add a Python shim router (`agent_fabric/llm/router.py`) owning alias→model mapping, host lifecycle, discovery, and resilience; (3) harden the existing urllib client (strict `[DONE]`, per-alias timeouts/retries); (4) remove the litellm dependency, proxy config, and all docs references; (5) validate with the offline suite plus a live eval at arm-B parity.

## Technical Context

**Language/Version**: Python ≥3.12 (workspace), TypeScript/node ≥22 for the vendored host build (runtime: end users need node OR a prebuilt dist — decided: ship prebuilt `dist/main.js` in-repo so end users need only node, not the TS toolchain)
**Primary Dependencies**: no new Python deps — shim uses `urllib`/`subprocess`/`asyncio` stdlib; host is vendored
**Storage**: GGUF files in user-supplied `models/` dir; host runtime metadata in a per-run runtime dir
**Testing**: offline pytest suite unchanged (ScriptedBackend); shim unit-tested with a fake host process; live validation via examples/run_evals.py + eval harness arms
**Target Platform**: Linux x64 first (native addon constraint); macOS/Windows documented as follow-up
**Constraints**: golden rules preserved — aliases only in declarative config; core stays domain-agnostic; offline tests; typed errors; `packages/` changes are IN SCOPE for this feature (unlike the evaluation)

## Constitution Check

No `.specify/memory/constitution.md` exists; CLAUDE.md golden rules apply:

- **Rule 6 (aliases only)**: preserved — aliases remain the sole reference; the mapping moves from litellm_config.yaml to fabric.md `models:` section. Rule text must be updated (it currently says "LiteLLM alias"/"concrete Ollama models live only in config/litellm_config.yaml") — required doc surgery, not a violation.
- **Rule 8 (offline tests)**: preserved — shim tests use a fake host process; no test requires GGUFs or node.
- **Rule 3 (core domain-agnostic)**: preserved — the router is generic model-serving infrastructure, no domain knowledge.
- No violations requiring justification.

## Phase 0 output

`research.md` — all decisions resolved (no NEEDS CLARIFICATION outstanding).

## Phase 1 design

### Architecture

```
config/fabric.md  models: {alias -> gguf, defaults}
        |
        v
agent_fabric.llm.router  (shim)
  - ModelMapping (validated pydantic, extra=forbid)
  - HostManager: launch/discover/health-check one llm-host per unique gguf
  - resolve(alias) -> Endpoint(url, token, model_alias)
  - resilience policy: timeout_s, retries, fallbacks per alias
        |
        v
agent_fabric.llm.backends  (existing client, hardened)
  - strict [DONE] enforcement; truncation detection
  - per-endpoint base_url/token from router instead of static settings
        |
        v
host/  vendored llm-host (node dist/main.js + native addon)
  - one process per unique model; free port; model.json discovery
```

### File-level change map

| Area | Change |
|---|---|
| `host/` | NEW: vendored llm-host TS sources, esbuild config, prebuilt dist/main.js + native addon (linux-x64), README with provenance/license |
| `packages/agent-fabric/src/agent_fabric/llm/router.py` | NEW: shim (mapping validation, host lifecycle, discovery, resolution, resilience) |
| `packages/agent-fabric/src/agent_fabric/llm/backends.py` | HARDEN: strict `[DONE]`, truncation typed error, endpoint resolution via router, remove litellm references in docs/errors |
| `packages/agent-fabric/src/agent_fabric/config*.py` (AgentsConfig) | EXTEND: parse `models:` section from fabric.md frontmatter |
| `packages/agent-fabric/pyproject.toml` | REMOVE `proxy` extra; REMOVE litellm from any extra |
| `config/litellm_config.yaml` | DELETE |
| CLI (`agent-fabric host`?) | NEW command: launch/inspect host fleet manually (also serves US1 quickstart) |
| `examples/run_evals.py`, `examples/run_demo.py`, eval harness | UPDATE: live modes target the shim; remove proxy-launch instructions; the 001 harness becomes the regression comparison (kept under specs/001 evidence, harness may be adapted) |
| Integrations (pydantic-ai/dspy/crewai adapters) | VERIFY: they already consume base_url/token — point them at shim-resolved endpoints |
| docs/, website/, README, CLAUDE.md, CONTRIBUTING | SURGERY: new serving architecture + migration guide |
| `.github/workflows/ci.yml` | REMOVE litellm/proxy steps if any; add host build check (node) optionally |

### Data model

See `data-model.md`: ModelMapping, HostInstance, Endpoint, ResiliencePolicy.

### Contracts

See `contracts/shim.md` (Python API + fabric.md schema + model.json discovery contract + error taxonomy).

### Quickstart validation

See `quickstart.md` — the SC-001 clean-machine scenario plus offline test gates.

## Post-design constitution re-check

Design introduces no mutable global state beyond the router singleton scoped per-run (same pattern as existing backend factory); no domain knowledge in core; aliases remain declarative. PASS.
