"""Launch/stop the causerie llm-host standalone (spec 001 contract harness.md)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

CAUSERIE = Path(os.environ.get("CAUSERIE_CODE", Path(__file__).resolve().parents[3] / ".." / "causerie-code")).resolve()
LLM_HOST_DIST = CAUSERIE / "engine" / "llm-host" / "dist" / "main.js"
NATIVE_DIR = CAUSERIE / "engine" / "native" / "out" / "linux-x64"


@dataclass
class HostHandle:
    url: str
    token: str
    pid: int
    process: subprocess.Popen
    runtime_dir: Path
    work_dir: Path = field(default=None)  # type: ignore[assignment]
    stderr_path: Path = field(default=None)  # type: ignore[assignment]

    def stop(self) -> None:
        """SIGTERM the process group, SIGKILL after 10 s (contract harness.md)."""
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                return
            time.sleep(0.2)
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        self.process.wait(timeout=5)

    def stderr_tail(self, n: int = 40) -> str:
        try:
            lines = self.stderr_path.read_text(errors="replace").splitlines()
            return "\n".join(lines[-n:])
        except OSError:
            return ""


def _wait_ready(handle: HostHandle, timeout_s: float = 60.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if handle.process.poll() is not None:
            raise RuntimeError(
                f"llm-host exited early (rc={handle.process.returncode}):\n{handle.stderr_tail()}"
            )
        try:
            req = urllib.request.Request(
                handle.url.rstrip("/") + "/models",
                headers={"Authorization": f"Bearer {handle.token}"},
            )
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == 200:
                    return
        except (OSError, urllib.error.HTTPError):
            pass
        time.sleep(0.3)
    raise RuntimeError(f"llm-host not ready within {timeout_s}s:\n{handle.stderr_tail()}")


def launch_host(model_gguf: Path | str, work_dir: Path | str | None = None, *, timeout_s: float = 60.0) -> HostHandle:
    """Start llm-host serving `model_gguf` as the shared alias model; wait for readiness."""
    model_gguf = Path(model_gguf)
    if not model_gguf.is_file():
        raise FileNotFoundError(f"GGUF not found: {model_gguf}")
    if not LLM_HOST_DIST.is_file():
        raise FileNotFoundError(f"llm-host dist missing: {LLM_HOST_DIST} (npm run build in causerie-code/engine/llm-host)")
    if work_dir is None:
        work_dir = Path(tempfile.mkdtemp(prefix="llmhost-eval-"))
    work_dir = Path(work_dir)
    runtime_dir = work_dir / "rt"
    data_dir = work_dir / "data"
    models_dir = work_dir / "models"
    for d in (runtime_dir, data_dir, models_dir):
        d.mkdir(parents=True, exist_ok=True)
    stderr_path = work_dir / "host-stderr.log"
    env = {
        **os.environ,
        "CZ_NATIVE_DIR": str(NATIVE_DIR),
        "CAUSERIE_RUNTIME_DIR": str(runtime_dir),
        "APP_DATA_DIR": str(data_dir),
        "CAUSERIE_LLM_HOST_SOCK": str(work_dir / "host.sock"),
        "CAUSERIE_TEST_MODEL": str(model_gguf),
        "MODELS_DIR": str(models_dir),
    }
    proc = subprocess.Popen(
        ["node", str(LLM_HOST_DIST)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=stderr_path.open("w"),
        start_new_session=True,  # own process group: teardown kills the fabric-service child too
    )
    handshake = runtime_dir / "model.json"
    deadline = time.monotonic() + 30
    while not handshake.exists() and time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    if not handshake.exists():
        proc.kill()
        raise RuntimeError(f"llm-host wrote no model.json; stderr:\n{stderr_path.read_text(errors='replace')[-2000:]}")
    info = json.loads(handshake.read_text())
    handle = HostHandle(
        url=info["url"], token=info["token"], pid=info["pid"],
        process=proc, runtime_dir=runtime_dir, work_dir=work_dir, stderr_path=stderr_path,
    )
    _wait_ready(handle, timeout_s)
    return handle
