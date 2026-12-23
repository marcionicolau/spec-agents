"""ACP server: a real client talks to the server over stdio pipes; the model is scripted (offline)."""

import asyncio
import sys
from pathlib import Path

import pytest

acp = pytest.importorskip("acp")
from acp import schema  # noqa: E402

from agent_fabric.cli.commands import _load_input  # noqa: E402
from agent_fabric.errors import DependencyError  # noqa: E402
from agent_fabric.integrations.acp import read_prompt  # noqa: E402

NOTES = str(Path(__file__).resolve().parents[3] / "examples" / "notes")
TRANSCRIPT = "We agreed to ship on Friday. Ana owns the release notes."

# ``print`` stands for a domain pack writing to stdout; the "slow" model call leaves time to cancel.
SERVER = """
import sys, time
from agent_fabric.cli import build_parser
from agent_fabric.cli.commands import cmd_acp
from agent_fabric.llm.backends import ScriptedBackend

PLAN = '{"objective": "digest", "steps": [{"id": "s", "component": "summarize_notes"}]}'

def plan(_):
    print("noise from a pack", flush=True)
    time.sleep(float(sys.argv[2]))
    return PLAN

be = ScriptedBackend([plan, '{"summary": "Ship Friday agreed."}'])
sys.exit(cmd_acp(build_parser().parse_args(["acp", sys.argv[1], "--no-discover"]), None, backend=be))
"""


class Client:
    def __init__(self):
        self.updates = []
        self.started = asyncio.Event()

    def on_connect(self, conn):
        pass

    async def session_update(self, session_id, update, **_):
        self.updates.append(update)
        self.started.set()

    def of(self, kind):
        return [u for u in self.updates if u.session_update == kind]


def talk(turn, delay=0.0):
    """Start the server, open a session in the test's directory and await ``turn(conn, client, session_id)``."""

    async def go(cwd):
        client = Client()
        async with acp.spawn_agent_process(client, sys.executable, "-c", SERVER, NOTES, str(delay)) as (conn, _proc):
            init = await conn.initialize(protocol_version=acp.PROTOCOL_VERSION)
            assert init.agent_info.name == "agent-fabric"
            sid = (await conn.new_session(cwd=str(cwd), mcp_servers=[])).session_id
            return client, await turn(conn, client, sid)

    return lambda cwd: asyncio.run(asyncio.wait_for(go(cwd), 30))


def link(path):
    return schema.ResourceContentBlock(name=path.name, uri=path.as_uri())


def text(t):
    return schema.TextContentBlock(text=t)


def test_prompt_with_attached_file_streams_progress_and_answers(tmp_path):
    f = tmp_path / "transcript.txt"
    f.write_text(TRANSCRIPT, encoding="utf-8")

    async def turn(conn, client, sid):
        return await conn.prompt(session_id=sid, prompt=[text("Digest this meeting"), link(f)])

    client, res = talk(turn)(tmp_path)
    assert res.stop_reason == "end_turn"
    (message,) = client.of("agent_message_chunk")
    assert "Ship Friday agreed." in message.content.text
    (start,), (end,) = client.of("tool_call"), client.of("tool_call_update")
    assert start.title == "note_taker"
    assert (end.tool_call_id, end.status) == (start.tool_call_id, "completed")
    assert client.updates[-1] is message


def test_cancel_stops_the_run(tmp_path):
    async def turn(conn, client, sid):
        block = schema.EmbeddedResourceContentBlock(
            resource=schema.TextResourceContents(uri="file:///x/transcript.txt", text=TRANSCRIPT)
        )
        running = asyncio.create_task(conn.prompt(session_id=sid, prompt=[text("Digest"), block]))
        await client.started.wait()
        with pytest.raises(acp.RequestError):  # one turn at a time
            await conn.prompt(session_id=sid, prompt=[text("Again")])
        await conn.cancel(session_id=sid)
        return await running

    client, res = talk(turn, delay=1.0)(tmp_path)
    assert res.stop_reason == "cancelled"
    assert not client.of("agent_message_chunk")


def test_unknown_session_is_a_protocol_error(tmp_path):
    async def turn(conn, client, sid):
        with pytest.raises(acp.RequestError):
            await conn.prompt(session_id="nope", prompt=[text("hi")])

    talk(turn)(tmp_path)


def test_errors_reach_the_client_as_located_reports_and_free_the_session(tmp_path):
    async def turn(conn, client, sid):
        for _ in range(2):  # the second try must fail the same way, not with "a turn is already running"
            with pytest.raises(acp.RequestError) as err:
                await conn.prompt(session_id=sid, prompt=[schema.ImageContentBlock(data="", mime_type="image/png")])
            assert err.value.data["category"] == "dependency"
            assert err.value.data["details"][0]["type"] == "bad_input"
        with pytest.raises(acp.RequestError) as err:
            await conn.list_sessions()
        assert err.value.code == -32601  # method not found

    talk(turn)(tmp_path)


def test_read_prompt_rejects_what_it_cannot_use(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("x", encoding="utf-8")
    (root / "link.txt").symlink_to(outside)
    for blocks in (
        [text("read"), link(outside)],
        [text("read"), link(root / "link.txt")],
        [text("read"), schema.ResourceContentBlock(name="a", uri="https://example.com/a.txt")],
        [text("look"), schema.ImageContentBlock(data="", mime_type="image/png")],
        [text("  ")],
    ):
        with pytest.raises(DependencyError):
            read_prompt(blocks, root, _load_input)
