"""Retry/fallback chain tests for HostBackend — scripted servers and a stub router, fully offline."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from agent_fabric.errors import DependencyError
from agent_fabric.llm import HostBackend, LLMSettings
from agent_fabric.llm.router import Endpoint


class StubRouter:
    """Router test double: static endpoint table + configurable policy."""

    def __init__(self, endpoints: dict[str, str], policies: dict[str, tuple[int, list[str]]] | None = None) -> None:
        self.endpoints = endpoints
        self.policies = policies or {}
        self.resolved: list[str] = []

    def endpoint(self, alias: str) -> Endpoint:
        self.resolved.append(alias)
        url = self.endpoints[alias]
        return Endpoint(base_url=url, api_key="t", alias=alias, timeout_s=5)

    def policy(self, alias: str) -> tuple[int, list[str]]:
        return self.policies.get(alias, (0, []))


def ok_server(text: str):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(
                int(self.headers["Content-Length"])
            )  # closing with unread data resets the connection on Windows
            body = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def flaky_server(failures: int):
    state = {"n": 0}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(
                int(self.headers["Content-Length"])
            )  # closing with unread data resets the connection on Windows
            state["n"] += 1
            if state["n"] <= failures:
                self.send_response(500)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
                return
            body = json.dumps({"choices": [{"message": {"content": "recovered"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def test_retries_within_alias_then_succeeds():
    srv, state = flaky_server(failures=2)
    url = f"http://127.0.0.1:{srv.server_port}/v1"
    router = StubRouter({"local-planner": url}, {"local-planner": (2, [])})
    be = HostBackend(LLMSettings(), router=router)
    assert be.complete([{"role": "user", "content": "hi"}], model="local-planner") == "recovered"
    assert state["n"] == 3  # initial + 2 retries
    srv.shutdown()


def test_retries_exhausted_falls_back_to_next_alias():
    srv_bad, _ = flaky_server(failures=99)
    srv_good = ok_server("from-fallback")
    bad = f"http://127.0.0.1:{srv_bad.server_port}/v1"
    good = f"http://127.0.0.1:{srv_good.server_port}/v1"
    router = StubRouter(
        {"local-planner": bad, "local-fast": good},
        {"local-planner": (1, ["local-fast"]), "local-fast": (0, [])},
    )
    be = HostBackend(LLMSettings(), router=router)
    assert be.complete([{"role": "user", "content": "hi"}], model="local-planner") == "from-fallback"
    assert router.resolved[:1] == ["local-planner"]
    assert "local-fast" in router.resolved
    srv_bad.shutdown()
    srv_good.shutdown()


def test_all_aliases_fail_raises_last_error():
    srv_bad, _ = flaky_server(failures=99)
    bad = f"http://127.0.0.1:{srv_bad.server_port}/v1"
    router = StubRouter(
        {"local-planner": bad, "local-fast": bad},
        {"local-planner": (0, ["local-fast"])},
    )
    be = HostBackend(LLMSettings(), router=router)
    with pytest.raises(DependencyError):
        be.complete([{"role": "user", "content": "hi"}], model="local-planner")
    srv_bad.shutdown()


def test_bad_response_not_retried():
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(
                int(self.headers["Content-Length"])
            )  # closing with unread data resets the connection on Windows
            body = b'{"unexpected": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/v1"
    router = StubRouter({"local-planner": url}, {"local-planner": (3, [])})
    be = HostBackend(LLMSettings(), router=router)
    with pytest.raises(DependencyError) as exc:
        be.complete([{"role": "user", "content": "hi"}], model="local-planner")
    assert exc.value.details[0].type == "bad_response"
    srv.shutdown()


def test_no_router_means_no_retries():
    be = HostBackend(LLMSettings(base_url="http://127.0.0.1:1/v1", timeout_s=1))
    with pytest.raises(DependencyError):
        be.complete([{"role": "user", "content": "hi"}])
