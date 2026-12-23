"""Stream-hardening tests for HostBackend: strict [DONE], truncation typed errors — scripted sockets only."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from agent_fabric.errors import DependencyError
from agent_fabric.llm import HostBackend, LLMSettings


def serve(handler_cls):
    srv = HTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def sse_handler(events: list[str], close_without_done: bool = False):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(
                int(self.headers["Content-Length"])
            )  # closing with unread data resets the connection on Windows
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for ev in events:
                self.wfile.write(f"data: {ev}\n\n".encode())
                self.wfile.flush()
            if not close_without_done:
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        def log_message(self, *a):
            pass

    return H


def backend_for(srv) -> HostBackend:
    return HostBackend(LLMSettings(base_url=f"http://127.0.0.1:{srv.server_port}/v1", timeout_s=5))


def test_complete_stream_yields_all_deltas():
    evs = ['{"choices":[{"delta":{"content":"hel"}}]}', '{"choices":[{"delta":{"content":"lo"}}]}']
    srv = serve(sse_handler(evs))
    text = "".join(backend_for(srv).stream([{"role": "user", "content": "hi"}]))
    assert text == "hello"
    srv.shutdown()


def test_close_without_done_raises_stream_truncated():
    evs = ['{"choices":[{"delta":{"content":"partial"}}]}']
    srv = serve(sse_handler(evs, close_without_done=True))
    with pytest.raises(DependencyError) as exc:
        list(backend_for(srv).stream([{"role": "user", "content": "hi"}]))
    assert exc.value.details[0].type == "stream_truncated"
    srv.shutdown()


def test_empty_stream_without_done_also_raises():
    srv = serve(sse_handler([], close_without_done=True))
    with pytest.raises(DependencyError) as exc:
        list(backend_for(srv).stream([{"role": "user", "content": "hi"}]))
    assert exc.value.details[0].type == "stream_truncated"
    srv.shutdown()


def test_non_streaming_complete_unaffected():
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(
                int(self.headers["Content-Length"])
            )  # closing with unread data resets the connection on Windows
            import json

            body = json.dumps({"choices": [{"message": {"content": "fine"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = serve(H)
    assert backend_for(srv).complete([{"role": "user", "content": "hi"}]) == "fine"
    srv.shutdown()
