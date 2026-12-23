# US2 validation — per-alias routing (T015-T017)

2026-12-23. Config: two aliases bound to **distinct GGUF paths** (SmolLM2-360M copies — routing validation, not quality).

```
$ agent-fabric host status /tmp/us2-config
local-planner   http://127.0.0.1:46255/v1   healthy
local-fast      http://127.0.0.1:39167/v1   healthy
```

- **Two separate host processes** launched (distinct ports), both healthy — per-alias routing works.
- Aliases sharing one GGUF path share one instance (unit-tested); distinct paths get distinct instances.
- Memory guard: unit test with a sparse 500GB file raises typed `oom_guard` before any launch.
- T015 wiring proof: the US1 notes run already exercised `local-planner` + `local-writer` through the router (see trace in us1-validation) — resolution happens per-call inside the executor path, not just direct client use.
- RAM ceiling documented: on 16GB machines, one 7-8B Q4_K_M instance is the practical ceiling for interactive use; two 7B instances (~10GB) will fail fast with `oom_guard` rather than thrash swap (the exact failure the 001 eval suffered pre-guard).
