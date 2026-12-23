"""Implementations of the ``agent-fabric`` subcommands (testable: backend injectable)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import build_registry, domain_loader
from ..agents import AgentFabric, AgentsConfig
from ..errors import DependencyError, ErrorDetail
from ..report import render_markdown

if TYPE_CHECKING:  # pragma: no cover
    from rich.console import Console


def _registry(a: Any) -> Any:
    reg = build_registry([domain_loader(d) for d in a.domains], discover=not getattr(a, "no_discover", False))
    for d in a.skills:
        reg.load_domain(d)
    return reg


def _fabric(a: Any, backend: Any = None) -> AgentFabric:
    from ..lint import _load_callable

    fabric = AgentFabric(_registry(a), AgentsConfig.load(a.config), backend=backend)
    for ref in a.schemas:
        for name, model in _load_callable(ref).items():
            fabric.register_schema(name, model)
    return fabric


def _load_input(spec: str) -> tuple[str, Any]:
    """'name=path' -> typed artifact by suffix."""
    name, _, raw = spec.partition("=")
    p = Path(raw)
    if not name or not p.is_file():
        raise DependencyError(
            f"invalid --input '{spec}'", [ErrorDetail(type="bad_input", msg="expected NAME=PATH of an existing file")]
        )
    suf = p.suffix.lower()
    if suf in (".csv", ".parquet", ".xlsx"):
        try:
            import pandas as pd
        except ImportError as exc:
            raise DependencyError(
                f"pandas is required for '{suf}' inputs",
                [
                    ErrorDetail(
                        type="missing_dependency",
                        msg="import pandas failed",
                        hint="pip install 'spec-agents-core[tabular]'",
                    )
                ],
            ) from exc
        return name, {".csv": pd.read_csv, ".parquet": pd.read_parquet, ".xlsx": pd.read_excel}[suf](p)
    if suf == ".json":
        return name, json.loads(p.read_text(encoding="utf-8"))
    if suf == ".jsonl":
        return name, [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return name, p.read_text(encoding="utf-8")


def _close_router(fabric: Any) -> None:
    """Terminate shim-owned host instances at the end of a CLI run (no orphaned models in RAM)."""
    try:
        backend = fabric._backend
        router = getattr(backend, "router", None) if backend is not None else None
        if router is not None:
            router.close()
    except AttributeError:
        pass


# ============================================================================ commands
def cmd_run(a: Any, console: Console, backend: Any = None) -> int:
    from rich.live import Live

    from ..trace import JsonlTraceSink, OtelTraceSink
    from .live import RunView
    from .render import report_group

    inputs = dict(_load_input(s) for s in a.input)
    fabric = _fabric(a, backend)
    plain = a.plain or not console.is_terminal
    sinks = []
    if a.trace_out:
        sinks.append(JsonlTraceSink(a.trace_out))
    if a.otel:
        sinks.append(OtelTraceSink())
    try:
        if plain:
            report = fabric.run(
                a.instruction,
                inputs,
                session_id=a.session,
                on_event=(lambda e: [s(e) for s in sinks]) if sinks else None,
            )
            console.print(render_markdown(report), markup=False)
        else:
            view = RunView(a.instruction)
            with Live(view.renderable(), console=console, refresh_per_second=10, transient=True) as live:

                def on_event(e: Any) -> None:
                    for s in sinks:
                        s(e)
                    live.update(view.on_event(e))

                report = fabric.run(
                    a.instruction,
                    inputs,
                    session_id=a.session,
                    on_event=on_event,
                    on_step=lambda o: live.update(view.on_step(o)),
                    on_delta=lambda p, t: live.update(view.on_delta(p, t)),
                )
            console.print(report_group(report))
    finally:
        for s in sinks:
            s.close()
        _close_router(fabric)
    if a.out:
        Path(a.out).write_text(render_markdown(report), encoding="utf-8")
        console.print(f"[dim]report written to {a.out}[/]")
    if a.trace_out:
        console.print(f"[dim]trace written to {a.trace_out}[/]")
    return 0 if report.ok else 1


def cmd_lint(a: Any, console: Console) -> int:
    from ..lint import collect_issues
    from .render import issues_table

    issues = collect_issues(a.domains, a.agents, a.schemas, discover=not getattr(a, "no_discover", False))
    if issues:
        console.print(issues_table(issues))
    else:
        console.print("[green]no issues[/]")
    errors = sum(i.severity == "error" for i in issues)
    warnings = len(issues) - errors
    style = "red" if errors else "yellow" if warnings else "green"
    console.print(f"[{style}]{errors} error(s), {warnings} warning(s)[/]")
    return 1 if errors or (a.strict and warnings) else 0


def cmd_catalog(a: Any, console: Console) -> int:
    from .render import catalog_table

    console.print(catalog_table(_registry(a)))
    return 0


def cmd_export_skills(a: Any, console: Console) -> int:
    from ..skills_export import export_registry, validate_tree

    written = export_registry(_registry(a), a.out)
    problems = validate_tree(a.out)
    for p in problems:
        console.print(f"[red]ERROR[/] {p}", highlight=False)
    console.print(f"{len(written)} skill(s) exported to {a.out}, {len(problems)} problem(s)")
    return 1 if problems else 0


def cmd_agents(a: Any, console: Console) -> int:
    from .render import agent_tree, issues_table

    fabric = _fabric(a)
    console.print(agent_tree(fabric.config))
    issues = fabric.validate()
    if issues:
        from ..lint import LintIssue

        console.print(
            issues_table(
                LintIssue(severity="error", code=d.type, where=".".join(map(str, d.loc)), msg=d.msg, hint=d.hint)
                for d in issues
            )
        )
        return 1
    console.print("[green]agent tree is valid[/]")
    return 0


def cmd_host(a: Any, console: Console) -> int:
    """Inspect or launch the vendored model-host fleet for a config dir."""
    from ..llm.router import ModelRouter, probe_health

    config = AgentsConfig.load(a.config)
    router = ModelRouter(config.models, config_dir=config.config_dir or Path(a.config).resolve())
    action = getattr(a, "host_action", "status")
    if action == "launch":
        console.print("[dim]launching host fleet in the foreground — Ctrl-C stops it[/]")
        try:
            aliases = list(config.models.aliases) or ["local-planner"]
            for alias in aliases:
                ep = router.endpoint(alias)
                console.print(f"[green]ready[/] {alias}: {ep.base_url}")
            console.print("serving — Ctrl-C to stop")
            import time

            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            console.print("[yellow]stopping[/]")
            return 0
        finally:
            router.close()
    aliases = list(config.models.aliases)
    if not aliases:
        console.print("[dim]no models: aliases in fabric.md — all aliases share the largest GGUF in ./models/[/]")
        aliases = ["local-planner"]
    rows = []
    for alias in aliases:
        try:
            ep = router.endpoint(alias)
            health = probe_health(ep.base_url, ep.api_key)
            rows.append((alias, ep.base_url, "healthy" if health else "unreachable"))
        except DependencyError as exc:
            rows.append((alias, "-", f"error: {exc.details[0].type}"))
    router.close()
    for alias, url, state in rows:
        console.print(f"{alias}\t{url}\t{state}")
    return 0 if all("healthy" in r[2] for r in rows) else 1


def main(argv: list[str]) -> int:  # pragma: no cover - entry via cli.main
    from . import main as _main

    return _main(argv)
