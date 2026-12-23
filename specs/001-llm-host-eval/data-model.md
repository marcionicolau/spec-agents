# Data Model: evaluation artifacts (Phase 1)

All artifacts are files under `specs/001-llm-host-eval/evidence/`. JSON for machine-readable records, Markdown for narrative.

## EvaluationRun — `run-<arm>-<domain>-<n>.json`

One execution of one domain's eval suite against one backend arm.

```json
{
  "arm": "A|B|C",
  "domain": "statistics|lakehouse|coworker",
  "backend": {"kind": "litellm-proxy|llm-host", "url": "...", "version": "...", "device": "..."},
  "models": {"local-planner": "qwen2.5:14b-instruct", "local-writer": "...", "local-fast": "..."},
  "hardware": {"gpu": "RTX 3060", "gpu_layers_note": "...", "os": "..."},
  "started_at": "iso8601", "finished_at": "iso8601",
  "cases": [
    {"id": "...", "passed": true, "score": 1.0, "llm_calls": 4, "correction_attempts": 1,
     "wall_s": 32.1, "errors": [], "notes": ""}
  ],
  "suite_passed": true, "crashes": 0
}
```

Validation rules: `arm` ∈ {A,B,C}; every case id must exist in the domain's cases yaml; `correction_attempts` ≥ 0; a case may fail scoring but must still appear (SC-001).

## ProbeResult — `probe-<name>-<arm>.json`

```json
{"probe": "stream-truncation|json-mode|concurrency|output-limit|timeout|integrations",
 "arm": "A|B|C", "verdict": "pass|fail|degraded", "observed": {}, "raw_excerpt": "...", "ran_at": "iso8601"}
```

## ComparisonArtifact — `comparison.md` + `comparison.json`

Paired per-scenario rows: `(domain, case_id)` → scores/pass per arm, deltas B−A and C−A, correction-attempt deltas,
wall-time deltas, plus arm-A repeat variance (noise floor for SC-003). Machine-readable twin in JSON.

## QuestionDossier — `questions.md`

One section per issue-#212 question:

```markdown
## Q<n> <title>
**Answer**: ...
**Status**: verified-by-test | verified-by-inspection | unresolved
**Evidence**: link to probe/run artifact or code reference
**Follow-up**: (when unresolved or conditional)
```

## DecisionRecord — `decision.md`

`< 1 page`: decision ∈ {replace, keep-proxy, replace-with-conditions}; conditions/follow-ups; evidence summary table;
link posted to issue #212 (record the comment URL).

## State transitions

`EvaluationRun`: running → complete | crashed (crash itself is evidence; re-run once, then record as crash).
`QuestionDossier` item: open → answered-verified | answered-inspection | unresolved-with-reason.
`DecisionRecord`: draft → final → posted-to-issue.
