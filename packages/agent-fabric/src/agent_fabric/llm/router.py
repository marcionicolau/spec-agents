"""Model router (the shim): owns alias→model resolution, host lifecycle, discovery and resilience policy.

Replaces the vendored host (spec 002): one vendored llm-host process per unique GGUF, discovered through
its ``model.json`` contract; aliases resolve to endpoints at call time. Nothing here knows any domain.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import DependencyError, ErrorDetail

_REPO_ROOT = Path(__file__).resolve().parents[5]
_HOST_ROOT = Path(os.getenv("SPEC_AGENTS_HOST_DIR", _REPO_ROOT / "host"))


@dataclass
class Endpoint:
    """Resolved call target for one alias: base URL, bearer token, effective timeout in seconds."""

    base_url: str
    api_key: str
    alias: str
    timeout_s: float


@dataclass
class HostInstance:
    """One running llm-host process: pid/url/token from its ``model.json``, the GGUF it loaded, whether we own it."""

    pid: int
    url: str
    token: str
    gguf: Path
    runtime_dir: Path
    owned: bool
    process: subprocess.Popen | None = field(default=None, repr=False)


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        # os.kill(pid, 0) is not a probe on Windows: signal 0 is CTRL_C_EVENT, which interrupts the console group.
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: still running
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _mem_available_bytes() -> int:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


class ModelRouter:
    """Resolves model aliases to endpoints of vendored llm-host instances, launching them lazily.

    One host process per unique GGUF; aliases sharing a GGUF share its instance. Instances the router
    launched are terminated on `close` (or context exit); pre-existing instances are adopted, never killed.
    """

    def __init__(self, models, config_dir: str | Path | None = None, host_root: Path | None = None) -> None:
        self._models = models  # ModelsConfig
        self._config_dir = Path(config_dir) if config_dir else Path.cwd()
        self._host_root = Path(host_root) if host_root else _HOST_ROOT
        self._instances: dict[Path, HostInstance] = {}
        self._launching: dict[Path, subprocess.Popen] = {}

    @classmethod
    def from_config(cls, config_dir: str | Path) -> ModelRouter:
        """Build a router from a config directory's fabric.md ``models:`` section."""
        from ..agents.spec import AgentsConfig

        config = AgentsConfig.load(config_dir)
        return cls(config.models, config_dir=Path(config_dir))

    # ------------------------------------------------------------------ resolution
    def endpoint(self, alias: str) -> Endpoint:
        """Resolve ``alias`` to a ready host endpoint, launching its instance on first use.

        Raises `DependencyError` when the GGUF is missing, memory is insufficient, or the host
        does not become ready in time. Unknown aliases fall back to the shared default model.
        """
        entry = self._models.aliases.get(alias)
        gguf = self._gguf_for(entry)
        instance = self._instance_for(gguf, ctx=(entry.ctx if entry else 16384))
        timeout = entry.timeout_s if entry and entry.timeout_s else self._models.defaults.timeout_s
        return Endpoint(base_url=instance.url.rstrip("/"), api_key=instance.token, alias=alias, timeout_s=timeout)

    def policy(self, alias: str) -> tuple[int, list[str]]:
        """Effective (retries, fallback aliases) for an alias."""
        entry = self._models.aliases.get(alias)
        retries = entry.retries if entry and entry.retries is not None else self._models.defaults.retries
        return retries, list(entry.fallbacks) if entry else []

    def _gguf_for(self, entry) -> Path:
        if entry is not None and entry.gguf:
            gguf = Path(entry.gguf)
            if not gguf.is_file():
                raise DependencyError(
                    f"model file not found: {gguf}",
                    [
                        ErrorDetail(
                            type="missing_gguf", msg=str(gguf), hint="place the GGUF there or fix fabric.md models:"
                        )
                    ],
                )
            return gguf
        return self._discover_default_gguf()

    def _discover_default_gguf(self) -> Path:
        candidates: list[Path] = []
        for base in (self._config_dir / "models", Path.cwd() / "models"):
            if base.is_dir():
                candidates += sorted(base.glob("*.gguf"), key=lambda p: -p.stat().st_size)
        if not candidates:
            raise DependencyError(
                "no GGUF model found",
                [
                    ErrorDetail(
                        type="no_model",
                        msg="no models: mapping in fabric.md and no .gguf in models/",
                        hint="place a GGUF in ./models/ or declare models: in fabric.md",
                    )
                ],
            )
        return candidates[0]

    # ------------------------------------------------------------------ lifecycle
    def _instance_for(self, gguf: Path, ctx: int) -> HostInstance:
        gguf = gguf.resolve()
        inst = self._instances.get(gguf)
        if inst and _pid_alive(inst.pid):
            return inst
        self._check_memory(gguf)
        return self._launch(gguf, ctx)

    def _check_memory(self, gguf: Path) -> None:
        # Physics: the host mmaps GGUFs read-only — most of the file is page cache (reclaimable),
        # but inference keeps it hot so it counts partially. Cost model per instance:
        # file_size x 0.45 + ~1GB anonymous runtime (ctx KV, compute buffers). Evidence: a 7B Q4_K_M
        # (4.7GB) runs fine with ~4GB MemAvailable; a 14B (10GB) thrashed swap on 16GB — this model
        # passes the first (~3.1GB) and blocks the second (~5.5GB). SPEC_AGENTS_MEM_GUARD=off disables.
        if os.getenv("SPEC_AGENTS_MEM_GUARD", "").lower() in ("0", "off", "no"):
            return

        def cost(size: int) -> int:
            return int(size * 0.45) + 2**30

        already = sum(cost(i.gguf.stat().st_size) - 2**30 for i in self._instances.values() if _pid_alive(i.pid))
        needed = already + cost(gguf.stat().st_size)
        available = _mem_available_bytes()
        # catastrophe guard, not admission control: mmap-heavy inference can use memory beyond the
        # conservative MemAvailable estimate (reclaimable cache), so block only clear-impossible cases.
        if available and needed > int(available * 1.3):
            raise DependencyError(
                "insufficient memory for model instances",
                [
                    ErrorDetail(
                        type="oom_guard",
                        msg=f"need ~{needed / 2**30:.1f}GB, available ~{available / 2**30:.1f}GB",
                        hint="use smaller/fewer models or free memory; the host cannot offload more on this machine",
                    )
                ],
            )

    def _launch(self, gguf: Path, ctx: int) -> HostInstance:
        main_js = self._host_root / "dist" / "main.js"
        native = self._host_root / "native" / "linux-x64"
        if not main_js.is_file():
            raise DependencyError(
                "model host runtime missing",
                [
                    ErrorDetail(
                        type="host_missing",
                        msg=str(main_js),
                        hint="host/ is a git submodule: run `git submodule update --init` in the repository, "
                        "or set SPEC_AGENTS_HOST_DIR",
                    )
                ],
            )
        runtime_dir = Path(tempfile.mkdtemp(prefix="spec-agents-host-"))
        env = dict(
            os.environ,
            CZ_NATIVE_DIR=str(native),
            CAUSERIE_RUNTIME_DIR=str(runtime_dir),
            APP_DATA_DIR=str(runtime_dir),
            CAUSERIE_TEST_MODEL=str(gguf),
        )
        log = open(runtime_dir / "host.log", "w")  # noqa: SIM115 - must outlive the child; closed on process exit
        proc = subprocess.Popen(
            ["node", str(main_js)], env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
        )
        self._launching[gguf] = proc
        deadline = time.monotonic() + max(180.0, gguf.stat().st_size / 1e8)  # cold loads scale with size
        meta = runtime_dir / "model.json"
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise DependencyError(
                    "model host exited during startup",
                    [ErrorDetail(type="host_crashed", msg=f"exit {proc.returncode}, log: {runtime_dir}/host.log")],
                )
            if meta.is_file():
                try:
                    data = json.loads(meta.read_text())
                except (OSError, ValueError):
                    data = None
                if data and _pid_alive(int(data.get("pid", 0))):
                    inst = HostInstance(
                        pid=int(data["pid"]),
                        url=data["url"],
                        token=data["token"],
                        gguf=gguf,
                        runtime_dir=runtime_dir,
                        owned=True,
                        process=proc,
                    )
                    self._instances[gguf] = inst
                    return inst
            time.sleep(0.5)
        self._kill(proc)
        raise DependencyError(
            "model host did not become ready in time",
            [
                ErrorDetail(
                    type="host_launch_timeout",
                    msg=f"{gguf.name} not ready after {int(deadline)}s",
                    hint="large models load slowly on CPU; check RAM pressure and host.log",
                )
            ],
        )

    def close(self) -> None:
        """Terminate every owned instance; adopted instances are left running."""
        for inst in self._instances.values():
            if inst.owned and _pid_alive(inst.pid):
                with suppress(OSError):
                    os.kill(inst.pid, signal.SIGTERM)
        self._instances.clear()

    def __enter__(self) -> ModelRouter:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        with suppress(OSError):
            proc.terminate()


def probe_health(url: str, token: str, timeout: float = 5.0) -> bool:
    """True when a host endpoint answers ``/v1/models`` (used by CLI status and tests)."""
    req = urllib.request.Request(url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except OSError:
        return False


__all__ = ["Endpoint", "HostInstance", "ModelRouter", "probe_health"]
