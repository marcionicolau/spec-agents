"""Agent Client Protocol (ACP) server: drive an agent tree from an ACP client (Zed, JetBrains, OpenClaw, ...).

The client starts ``agent-fabric acp <config_dir>`` and talks JSON-RPC over stdio. One ACP session is one fabric memory
session and one prompt turn is one `AgentFabric.run`:

* ``on_event``: agent ``start``/``end`` become tool calls (pending work the client can show as a tree of steps);
* ``on_delta``: streamed model text becomes *thought* chunks, because planner deltas are plan JSON, not the answer;
* the report rendered by `render_markdown` is the only *message*, so the client never sees text the run did not validate;
* ``session/cancel`` sets the run's `CancelToken`.

Files attached to the prompt become input artifacts named after the file stem (``transcript.md`` -> ``transcript``).
Requires the ``acp`` extra; nothing here is imported by the core.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname
from uuid import uuid4

from ..cancel import CancelToken
from ..errors import DependencyError, ErrorDetail, FabricError, MissingOptionalDependency
from ..report import render_markdown

if TYPE_CHECKING:  # pragma: no cover
    import acp
    from acp import schema

    from ..agents import AgentFabric
    from ..agents.runtime import AgentRunReport, TraceEvent
else:
    try:
        import acp
        from acp import schema
    except ImportError:  # pragma: no cover
        acp = schema = None

log = logging.getLogger(__name__)
Loader = Callable[[str], tuple[str, Any]]


def _require_acp() -> None:
    if acp is None:
        raise MissingOptionalDependency("agent-client-protocol", "acp")


@dataclass
class _Session:
    cwd: Path
    cancel: CancelToken | None = None  # set while a turn is running


def _bad_input(msg: str, hint: str = "") -> DependencyError:
    return DependencyError("invalid prompt", [ErrorDetail(loc=("prompt",), type="bad_input", msg=msg, hint=hint)])


def _port_name(name: str) -> str:
    return re.sub(r"\W+", "_", Path(name).stem).strip("_").lower() or "input"


def _uri_name(uri: str) -> str:
    return unquote(urlparse(uri).path).rsplit("/", 1)[-1]


def _local_file(uri: str, cwd: Path) -> Path:
    """Path of a ``file://`` link; only files under the session's ``cwd`` are readable."""
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        raise _bad_input(f"cannot read '{uri}'", "attach a local file")
    path = Path(url2pathname(parsed.path)).resolve()
    if not path.is_relative_to(cwd):
        raise _bad_input(f"'{path}' is outside the session directory '{cwd}'")
    return path


def read_prompt(blocks: list[Any], cwd: Path, load: Loader) -> tuple[str, dict[str, Any]]:
    """Split ACP content blocks into the run's instruction and its input artifacts."""
    _require_acp()
    text: list[str] = []
    inputs: dict[str, Any] = {}

    def add(name: str, value: Any) -> None:
        if name in inputs:
            raise _bad_input(f"two attachments map to the input '{name}'", "rename one of the files")
        inputs[name] = value

    for b in blocks:
        if isinstance(b, schema.TextContentBlock):
            text.append(b.text)
        elif isinstance(b, schema.ResourceContentBlock):
            path = _local_file(b.uri, cwd)
            add(*load(f"{_port_name(path.name)}={path}"))
        elif isinstance(b, schema.EmbeddedResourceContentBlock) and isinstance(b.resource, schema.TextResourceContents):
            name, body = _uri_name(b.resource.uri), b.resource.text
            if name.lower().endswith(".json"):
                try:
                    add(_port_name(name), json.loads(body))
                except json.JSONDecodeError as exc:
                    raise _bad_input(f"'{name}' is not valid JSON: {exc}") from exc
            else:
                add(_port_name(name), body)
        else:
            raise _bad_input(f"unsupported content block '{b.type}'", "send text or files")
    instruction = "\n".join(text).strip()
    if not instruction:
        raise _bad_input("the prompt has no text", "say what to do with the attachments")
    return instruction, inputs


class FabricAcpAgent:
    """ACP agent backed by one `AgentFabric` (implements the ``acp.Agent`` protocol)."""

    def __init__(self, fabric: AgentFabric, load: Loader) -> None:
        _require_acp()
        self.fabric = fabric
        self.load = load
        self.sessions: dict[str, _Session] = {}
        self._client: Any = None

    def on_connect(self, conn: Any) -> None:
        """Keep the connection used to send updates to the client."""
        self._client = conn

    async def initialize(self, protocol_version: int, **_: Any) -> Any:
        """Negotiate the protocol version and advertise text and embedded-file prompts."""
        try:
            ver = version("spec-agents-core")
        except PackageNotFoundError:
            ver = "0.0.0"
        return acp.InitializeResponse(
            protocol_version=min(protocol_version, acp.PROTOCOL_VERSION),
            agent_capabilities=schema.AgentCapabilities(
                prompt_capabilities=schema.PromptCapabilities(embedded_context=True)
            ),
            agent_info=schema.Implementation(name="agent-fabric", title="agent-fabric", version=ver),
        )

    async def new_session(self, cwd: str, mcp_servers: list[Any] | None = None, **_: Any) -> Any:
        """Open a session; its id is also the fabric memory session."""
        if mcp_servers:
            log.warning("ignoring %d MCP server(s): agent-fabric does not consume MCP tools", len(mcp_servers))
        sid = f"acp-{uuid4().hex}"
        self.sessions[sid] = _Session(Path(cwd).resolve())
        return acp.NewSessionResponse(session_id=sid)

    async def cancel(self, session_id: str, **_: Any) -> None:
        """Ask the running turn to stop at its next checkpoint."""
        s = self.sessions.get(session_id)
        if s is not None and s.cancel is not None:
            s.cancel.cancel("cancelled by the ACP client")

    async def prompt(self, session_id: str, prompt: list[Any], **_: Any) -> Any:
        """Run the agent tree on one prompt, streaming progress, and answer with the report."""
        s = self.sessions.get(session_id)
        if s is None:
            raise acp.RequestError.invalid_params({"session_id": f"unknown session '{session_id}'"})
        if s.cancel is not None:
            raise acp.RequestError.invalid_request({"session_id": "a turn is already running in this session"})
        token = s.cancel = CancelToken()
        try:
            instruction, inputs = read_prompt(prompt, s.cwd, self.load)
            report = await self._run(session_id, instruction, inputs, token)
        except FabricError as exc:
            raise acp.RequestError.invalid_params(exc.report.model_dump(mode="json")) from exc
        finally:
            token.cancel("turn ended")  # also stops the worker thread when the client disconnects
            s.cancel = None
        if report.cancelled:
            return acp.PromptResponse(stop_reason="cancelled")
        await self._send(session_id, schema.AgentMessageChunk(content=_text(render_markdown(report, trace=False))))
        return acp.PromptResponse(stop_reason="end_turn")

    async def _send(self, session_id: str, update: Any) -> None:
        await self._client.session_update(session_id=session_id, update=update)

    async def _run(self, sid: str, instruction: str, inputs: dict[str, Any], token: CancelToken) -> AgentRunReport:
        """Run the (blocking) fabric in a worker thread; its callbacks reach the client in order through a queue."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Any] = asyncio.Queue()
        updates = _Updates()

        def push(update: Any) -> None:
            if update is not None:
                loop.call_soon_threadsafe(queue.put_nowait, update)

        async def pump() -> None:
            while (update := await queue.get()) is not None:
                await self._send(sid, update)

        pumping = asyncio.create_task(pump())
        try:
            return await asyncio.to_thread(
                self.fabric.run,
                instruction,
                inputs,
                session_id=sid,
                on_event=lambda e: push(updates.event(e)),
                on_delta=lambda _path, text: push(schema.AgentThoughtChunk(content=_text(text))),
                cancel=token,
            )
        finally:
            queue.put_nowait(None)
            await pumping


def _text(text: str) -> Any:
    return schema.TextContentBlock(text=text)


class _Updates:
    """Trace events -> ACP tool-call updates. An agent path can run more than once, so ids carry the event's ``seq``."""

    def __init__(self) -> None:
        self._open: dict[str, list[str]] = {}

    def event(self, e: TraceEvent) -> Any:
        if e.event == "start":
            call_id = f"{e.path}#{e.seq}"
            self._open.setdefault(e.path, []).append(call_id)
            return schema.ToolCallStart(tool_call_id=call_id, title=e.path, kind="think", status="in_progress")
        if e.event == "end" and self._open.get(e.path):
            status = "failed" if e.detail == "failed" else "completed"
            return schema.ToolCallProgress(tool_call_id=self._open[e.path].pop(), status=status)
        return None


async def serve(fabric: AgentFabric, load: Loader) -> None:
    """Serve ``fabric`` over stdio until the client disconnects.

    stdout belongs to the protocol, so it is moved to a private descriptor and anything a pack prints goes to stderr.
    """
    agent: Any = FabricAcpAgent(fabric, load)  # the SDK routes methods the agent does not define to "method not found"
    if os.name == "nt":  # the SDK writes to sys.stdout there, so it cannot be redirected
        await acp.run_agent(agent)
        return
    from acp.stdio import stdio_streams

    saved = sys.stdout
    sys.stdout = os.fdopen(os.dup(1), "w")
    os.dup2(2, 1)
    try:
        reader, writer = await stdio_streams()
    finally:
        sys.stdout = saved
    with contextlib.redirect_stdout(sys.stderr):
        await acp.run_agent(agent, writer, reader)


__all__ = ["FabricAcpAgent", "read_prompt", "serve"]
