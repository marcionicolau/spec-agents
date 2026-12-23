"""Offline tests for the model router shim — a fake host process, never node or a real GGUF."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from agent_fabric.agents.spec import ModelsConfig
from agent_fabric.errors import DependencyError
from agent_fabric.llm.router import ModelRouter

FAKE_HOST = r"""
import json, os, socket, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

runtime = sys.argv[1]
pid = os.getpid()

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"data": []}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a): pass

srv = HTTPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
with open(os.path.join(runtime, "model.json"), "w") as f:
    json.dump({"url": f"http://127.0.0.1:{port}/v1", "token": "fake-token", "pid": pid}, f)
srv.serve_forever()
"""


@pytest.fixture
def fake_node(monkeypatch, tmp_path):
    """Intercept subprocess.Popen so 'node main.js' runs the fake python host instead."""
    launcher = tmp_path / "fake_host.py"
    runtime_holder = {}

    import subprocess

    real_popen = subprocess.Popen

    def patched(cmd, env=None, **kw):
        assert cmd[0] == "node"
        runtime = env["CAUSERIE_RUNTIME_DIR"]
        runtime_holder["dir"] = runtime
        assert env["CZ_NATIVE_DIR"].endswith("linux-x64")
        assert "CAUSERIE_TEST_MODEL" in env
        return real_popen([sys.executable, str(launcher), runtime], env=env, **kw)

    launcher.write_text(FAKE_HOST)
    monkeypatch.setattr(subprocess, "Popen", patched)
    return runtime_holder


def _gguf(tmp_path: Path, name: str, size: int = 1024) -> Path:
    g = tmp_path / name
    g.write_bytes(b"\0" * size)
    return g


def test_endpoint_launches_and_resolves(fake_node, tmp_path):
    gguf = _gguf(tmp_path, "m.gguf")
    models = ModelsConfig.model_validate({"local-planner": {"gguf": str(gguf)}})
    router = ModelRouter(models, config_dir=tmp_path, host_root=tmp_path)
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "main.js").write_text("//")
    ep = router.endpoint("local-planner")
    assert ep.base_url.startswith("http://127.0.0.1:") and ep.base_url.endswith("/v1")
    assert ep.api_key == "fake-token"
    assert ep.timeout_s == 300.0
    # second call reuses the live instance (no relaunch)
    ep2 = router.endpoint("local-planner")
    assert ep2.base_url == ep.base_url
    router.close()


def test_aliases_sharing_gguf_share_instance(fake_node, tmp_path):
    gguf = _gguf(tmp_path, "shared.gguf")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "main.js").write_text("//")
    models = ModelsConfig.model_validate(
        {"local-planner": {"gguf": str(gguf)}, "local-fast": {"gguf": str(gguf), "timeout_s": 60}}
    )
    router = ModelRouter(models, config_dir=tmp_path, host_root=tmp_path)
    a, b = router.endpoint("local-planner"), router.endpoint("local-fast")
    assert a.base_url == b.base_url
    assert a.timeout_s == 300.0 and b.timeout_s == 60.0
    router.close()


def test_distinct_ggufs_get_distinct_instances(fake_node, tmp_path):
    g1, g2 = _gguf(tmp_path, "a.gguf"), _gguf(tmp_path, "b.gguf")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "main.js").write_text("//")
    models = ModelsConfig.model_validate({"local-planner": {"gguf": str(g1)}, "local-writer": {"gguf": str(g2)}})
    router = ModelRouter(models, config_dir=tmp_path, host_root=tmp_path)
    assert router.endpoint("local-planner").base_url != router.endpoint("local-writer").base_url
    router.close()


def test_missing_gguf_is_typed_error(tmp_path):
    models = ModelsConfig.model_validate({"local-planner": {"gguf": str(tmp_path / "nope.gguf")}})
    router = ModelRouter(models, config_dir=tmp_path, host_root=tmp_path)
    with pytest.raises(DependencyError) as exc:
        router.endpoint("local-planner")
    assert exc.value.details[0].type == "missing_gguf"


def test_auto_discovery_picks_largest_gguf(fake_node, tmp_path):
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "main.js").write_text("//")
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    small = models_dir / "small.gguf"
    small.write_bytes(b"\0" * 10)
    big = models_dir / "big.gguf"
    big.write_bytes(b"\0" * 2000)
    router = ModelRouter(ModelsConfig(), config_dir=tmp_path, host_root=tmp_path)
    ep = router.endpoint("local-planner")  # unknown alias → default discovery
    assert ep.base_url.startswith("http://127.0.0.1:") and ep.base_url.endswith("/v1")
    inst = next(iter(router._instances.values()))
    assert inst.gguf == big.resolve()
    router.close()


def test_no_model_anywhere_is_actionable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # cwd also has no models/
    router = ModelRouter(ModelsConfig(), config_dir=tmp_path, host_root=tmp_path)
    with pytest.raises(DependencyError) as exc:
        router.endpoint("local-fast")
    assert exc.value.details[0].type == "no_model"


def test_policy_merges_defaults(tmp_path):
    models = ModelsConfig.model_validate(
        {
            "defaults": {"retries": 2},
            "local-planner": {"gguf": "x.gguf", "retries": 5, "fallbacks": ["local-fast"]},
            "local-fast": {"gguf": "y.gguf"},
        }
    )
    router = ModelRouter(models, config_dir=tmp_path)
    assert router.policy("local-planner") == (5, ["local-fast"])
    assert router.policy("local-fast") == (2, [])


def test_memory_guard_refuses_impossible_fleet(tmp_path, monkeypatch):
    # Shrink the reported memory, not grow the file: a 500GB file is only sparse on some filesystems,
    # and the real reading exists on Linux only.
    monkeypatch.delenv("SPEC_AGENTS_MEM_GUARD", raising=False)
    monkeypatch.setattr("agent_fabric.llm.router._mem_available_bytes", lambda: 2**28)
    big = _gguf(tmp_path, "huge.gguf")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "main.js").write_text("//")
    models = ModelsConfig.model_validate({"local-planner": {"gguf": str(big)}})
    router = ModelRouter(models, config_dir=tmp_path, host_root=tmp_path)
    with pytest.raises(DependencyError) as exc:
        router.endpoint("local-planner")
    assert exc.value.details[0].type == "oom_guard"
    assert "memory" in exc.value.details[0].hint.lower() or "models" in exc.value.details[0].hint.lower()
