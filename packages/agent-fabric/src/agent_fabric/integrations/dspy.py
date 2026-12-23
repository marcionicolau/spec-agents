"""DSPy integration: generic pipeline-planning program + optimisation.

The runtime validators (``parse_scoped``) are also the optimisation metric, so
``BootstrapFewShot`` selects demonstrations that make *your* local model emit valid plans.
Registers planner backend ``dspy`` (``kind: planner, backend: dspy``).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from ..errors import MissingOptionalDependency, PlanValidationError
from ..evals import score_plan
from ..llm.backends import LLMSettings
from ..llm.planner import PlanningOutcome, parse_scoped
from ..pipeline import PipelineInputs, PipelinePlan

try:
    import dspy
except ImportError:  # pragma: no cover
    dspy = None


def _require() -> None:
    if dspy is None:
        raise MissingOptionalDependency("dspy", "dspy")


def configure_dspy(settings: LLMSettings | None = None, model: str | None = None, router: object | None = None) -> Any:
    """Point DSPy at the vendored host using the planner model of ``settings`` (or ``model``); returns the ``dspy.LM``.

    With a ``router`` (ModelRouter), the endpoint is resolved per alias exactly like the fabric's own calls.
    """
    _require()
    s = settings or LLMSettings()
    alias = model or s.planner_model
    if router is not None:
        ep = router.endpoint(alias)
        base_url, api_key = ep.base_url, ep.api_key
    else:
        base_url, api_key = s.base_url, s.api_key
    lm = dspy.LM(
        f"openai/{alias}",
        api_base=base_url,
        api_key=api_key,
        temperature=s.temperature,
        cache=False,
    )
    dspy.configure(lm=lm)
    return lm


if dspy is not None:

    class PlanPipeline(dspy.Signature):
        """Design a pipeline from the catalogue.

        Use only listed components, parameters, ports and columns. Reference data as "$inputs.<name>" or
        "<step_id>.<output>". If validator_feedback is not 'none', fix exactly those errors.
        """

        objective: str = dspy.InputField()
        pipeline_inputs: str = dspy.InputField()
        catalog: str = dspy.InputField(desc="JSON list of components with params, inputs and outputs")
        validator_feedback: str = dspy.InputField(desc="JSON error report from the previous attempt, or 'none'")
        plan: PipelinePlan = dspy.OutputField()

    class DSPyPlanProgram(dspy.Module):
        def __init__(
            self, registry: Any, domains: Iterable[str] | None = None, max_attempts: int = 3, reasoning: bool = True
        ) -> None:
            super().__init__()
            self.registry, self.domains, self.max_attempts = registry, list(domains) if domains else None, max_attempts
            self.predict = dspy.ChainOfThought(PlanPipeline) if reasoning else dspy.Predict(PlanPipeline)

        def forward(self, objective: str, inputs: PipelineInputs) -> Any:
            catalog = json.dumps(self.registry.catalog(self.domains), ensure_ascii=False)
            feedback, rejected = "none", []
            for _ in range(self.max_attempts):
                pred = self.predict(
                    objective=objective,
                    pipeline_inputs=inputs.to_prompt(),
                    catalog=catalog,
                    validator_feedback=feedback,
                )
                try:
                    return dspy.Prediction(
                        plan=parse_scoped(pred.plan, self.registry, inputs, self.domains), rejected=rejected, valid=True
                    )
                except PlanValidationError as exc:
                    rejected.append(exc.report)
                    feedback = exc.report.to_llm_feedback()
            return dspy.Prediction(plan=None, rejected=rejected, valid=False)

else:  # pragma: no cover
    PlanPipeline = DSPyPlanProgram = None  # type: ignore[assignment,misc]


def plan_metric(example: Any, pred: Any, trace: Any = None) -> float:
    """Same score as the regression evals (``agent_fabric.evals.score_plan``)."""
    comps = [s.component for s in pred.plan.steps] if getattr(pred, "valid", False) and pred.plan is not None else None
    score = score_plan(
        comps,
        len(getattr(pred, "rejected", []) or []),
        getattr(example, "expected_components", None) or [],
        getattr(example, "forbidden_components", None) or [],
    )
    return score if trace is None else float(score >= 0.9)


def optimize_planner(program: Any, trainset: list[Any], max_demos: int = 3) -> Any:
    """Optimise a DSPy planning program with ``BootstrapFewShot``.

    The plan validators are the metric (`plan_metric`), so the selected demonstrations are the ones that make the local model emit valid
    plans. ``trainset`` is a list of DSPy examples; returns the compiled program.
    """
    _require()
    return dspy.BootstrapFewShot(
        metric=plan_metric, max_bootstrapped_demos=max_demos, max_labeled_demos=max_demos
    ).compile(program, trainset=trainset)


class DSPyPlanner:
    """Planner backed by a DSPy program (planner backend ``dspy``).

    Validates every proposed plan with the same validators as the other planners, retrying up to ``max_attempts``. Requires the ``dspy``
    extra.
    """

    name = "dspy"

    def __init__(
        self,
        registry: Any,
        program: Any = None,
        domains: Iterable[str] | None = None,
        max_attempts: int = 3,
        guidance: str = "",
    ) -> None:
        _require()
        self.program = program or DSPyPlanProgram(registry, domains, max_attempts)
        self.guidance = guidance.strip()

    def plan(self, objective: str, inputs: PipelineInputs, memory_context: str = "") -> PlanningOutcome:
        """Plan with the DSPy program; the proposal is validated by the same validators as the other planners.

        Raises a non-recoverable `PlanValidationError` with the last rejection when the program produced no valid plan.
        """
        guidance = f"\nInstructions for this planner:\n{self.guidance}" if self.guidance else ""
        memory = f"\nPrevious runs:\n{memory_context}" if memory_context else ""
        pred = self.program(objective=objective + guidance + memory, inputs=inputs)
        if not pred.valid:
            raise PlanValidationError(
                "DSPy planner could not produce a valid plan",
                pred.rejected[-1].details if pred.rejected else [],
                recoverable=False,
            )
        return PlanningOutcome(plan=pred.plan, planner="dspy", attempts=len(pred.rejected) + 1, rejected=pred.rejected)


def _register() -> None:
    from ..agents.fabric import planner_builder

    def make(f: Any, spec: Any, backend: Any) -> DSPyPlanner:
        if spec.options.get("configure", True) and "lm" not in spec.options:
            configure_dspy(f.settings_for(spec))
        program = DSPyPlanProgram(f.registry, spec.domains or None, f.settings_for(spec).max_correction_attempts)
        if spec.options.get("compiled_path"):
            program.load(spec.options["compiled_path"])
        return DSPyPlanner(f.registry, program=program, guidance=spec.instructions)

    planner_builder("dspy", make)


if dspy is not None:
    _register()


__all__ = [
    "DSPyPlanner",
    "configure_dspy",
    "optimize_planner",
    "plan_metric",
]
