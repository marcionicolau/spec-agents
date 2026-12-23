"""Agents-config overlay: copy a config tree, rewrite only llm.base_url/api_key (contract harness.md)."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path


def overlay_config(
    config_dir: Path | str, base_url: str, api_key: str, dest: Path | None = None, *, extra_llm: dict[str, str] | None = None
) -> Path:
    """Copy `config_dir` into a temp dir with llm endpoint coordinates rewritten.

    Aliases, budgets and prompts are untouched; only the transport coordinates change.
    """
    config_dir = Path(config_dir)
    if dest is None:
        dest = Path(tempfile.mkdtemp(prefix="agents-overlay-"))
    shutil.copytree(config_dir, dest, dirs_exist_ok=True)
    fabric = dest / "fabric.md"
    text = fabric.read_text()
    text, n_url = re.subn(r"^(\s*base_url:).*$", rf"\g<1> {base_url}", text, count=1, flags=re.M)
    text, n_key = re.subn(r"^(\s*api_key:).*$", rf"\g<1> {api_key}", text, count=1, flags=re.M)
    if n_url == 0 or n_key == 0:
        raise ValueError(f"fabric.md in {config_dir} lacks base_url/api_key lines")
    if extra_llm:
        for key, value in extra_llm.items():
            pattern = rf"^(\s*{key}:).*$"
            text, n = re.subn(pattern, rf"\g<1> {value}", text, count=1, flags=re.M)
            if n == 0:
                # insert under the llm: block
                text = re.sub(r"^llm:\n", f"llm:\n  {key}: {value}\n", text, count=1, flags=re.M)
        fabric.write_text(text)
    else:
        fabric.write_text(text)
    return dest
