"""Launch/stop the LiteLLM proxy (incumbent arm) for the spec 001 evaluation."""

from __future__ import annotations

import os
import sys
import signal
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


@dataclass
class ProxyHandle:
    url: str
    token: str
    process: subprocess.Popen
    port: int

    def stop(self) -> None:
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                return
            time.sleep(0.2)
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def launch_proxy(config: Path | str | None = None, port: int = 4000, *, timeout_s: float = 60.0,
                 master_key: str = "sk-local-dev") -> ProxyHandle:
    """Start `litellm --config <config> --port <port>`; wait for /v1/models 200."""
    config = Path(config) if config else ROOT / "config" / "litellm_config.yaml"
    if not config.is_file():
        raise FileNotFoundError(config)
    env = {
        **os.environ,
        "LITELLM_MASTER_KEY": master_key,
        "OLLAMA_API_BASE": os.environ.get("OLLAMA_API_BASE", "http://localhost:11434"),
    }
    log = tempfile.NamedTemporaryFile(prefix="litellm-eval-", suffix=".log", delete=False)
    proc = subprocess.Popen(
        [str(ROOT / ".venv" / "bin" / "litellm"), "--config", str(config), "--port", str(port)],
        env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
    )
    url = f"http://localhost:{port}/v1"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"litellm exited early (rc={proc.returncode}); log: {log.name}")
        try:
            req = urllib.request.Request(url + "/models", headers={"Authorization": f"Bearer {master_key}"})
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == 200:
                    return ProxyHandle(url=url, token=master_key, process=proc, port=port)
        except (OSError, urllib.error.HTTPError):
            pass
        time.sleep(0.5)
    proc.kill()
    raise RuntimeError(f"litellm not ready within {timeout_s}s; log: {log.name}")
