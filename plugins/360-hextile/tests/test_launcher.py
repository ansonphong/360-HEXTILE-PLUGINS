"""The MCP launcher: the app's own server when its record is trustworthy, else the frozen 0.6.31 copy."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent.parent
LAUNCH = ROOT / "mcp" / "launch.py"
LEGACY = ROOT / "mcp" / "legacy"
PUBLISHED = "fee2375"

_spec = importlib.util.spec_from_file_location("hextile_launch", LAUNCH)
launch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(launch)


def _record(folder: Path, data: object) -> None:
    (folder / "agent-launch.json").write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def _exe(folder: Path, name: str = "360Hextile-backend.exe") -> Path:
    path = folder / name
    path.write_bytes(b"")
    return path


def _resolve(folder: Path, **seams):
    return launch.resolve_app_server({"HEXTILE_BOOTSTRAP_DIR": str(folder)}, **seams)


def test_valid_record_resolves_to_the_app_exe(tmp_path: Path) -> None:
    exe = _exe(tmp_path)
    _record(tmp_path, {"schema": 1, "command": str(exe)})
    assert _resolve(tmp_path) == [str(exe), "--mcp-stdio"]


@pytest.mark.parametrize("make", [
    lambda folder: None,
    lambda folder: _record(folder, "{not json"),
    lambda folder: _record(folder, [1, str(_exe(folder))]),
    lambda folder: _record(folder, {"schema": 2, "command": str(_exe(folder))}),
    lambda folder: _record(folder, {"schema": "1", "command": str(_exe(folder))}),
    lambda folder: _record(folder, {"schema": True, "command": str(_exe(folder))}),
    lambda folder: _record(folder, {"schema": 1, "command": [str(_exe(folder))]}),
    lambda folder: _record(folder, {"schema": 1, "command": str(_exe(folder, "python.exe"))}),
    lambda folder: _record(folder, {"schema": 1, "command": str(folder / "360Hextile-backend.exe")}),
])
def test_anything_else_resolves_to_none(tmp_path: Path, make) -> None:
    make(tmp_path)
    assert _resolve(tmp_path) is None


@pytest.mark.skipif(os.name == "nt", reason="Windows paths need no translation on Windows")
def test_windows_command_is_translated_under_wsl(tmp_path: Path) -> None:
    exe = _exe(tmp_path)
    windows = r"C:\Program Files\360 Hextile\360Hextile-backend.exe"
    _record(tmp_path, {"schema": 1, "command": windows})
    seen: list[str] = []

    def translate(path: str) -> str:
        seen.append(path)
        return str(exe)

    assert _resolve(tmp_path, translate_windows_path=translate) == [str(exe), "--mcp-stdio"]
    assert seen == [windows]


def test_main_runs_exactly_the_resolved_command(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(launch, "resolve_app_server", lambda: ["X:/360Hextile-backend.exe", "--mcp-stdio"])
    monkeypatch.setattr(launch.subprocess, "call", lambda command, env=None: calls.append(command) or 7)
    assert launch.main() == 7
    assert calls == [["X:/360Hextile-backend.exe", "--mcp-stdio"]]


def test_main_falls_back_when_the_exe_cannot_start(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(command, env=None):
        raise OSError("cannot start")

    monkeypatch.setattr(launch, "resolve_app_server", lambda: ["X:/360Hextile-backend.exe", "--mcp-stdio"])
    monkeypatch.setattr(launch.subprocess, "call", refuse)
    monkeypatch.setattr(launch, "_run_legacy", lambda: 0)
    assert launch.main() == 0


def test_wsl_child_env_names_hextile_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launch.os, "name", "posix")
    env = launch._child_env({"HEXTILE_PLUGIN_ID": "a", "HEXTILE_BOOTSTRAP_DIR": "/mnt/c/x", "WSLENV": "FOO/p", "PATH": "x"})
    assert env["WSLENV"].split(":") == ["FOO/p", "HEXTILE_PLUGIN_ID", "HEXTILE_BOOTSTRAP_DIR/p"]


def test_no_record_starts_the_frozen_server(tmp_path: Path) -> None:
    env = {**os.environ, "HEXTILE_BOOTSTRAP_DIR": str(tmp_path)}
    proc = subprocess.Popen([sys.executable, str(LAUNCH)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, env=env, text=True, encoding="utf-8")
    try:
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}) + "\n")
        proc.stdin.flush()
        reply = json.loads(proc.stdout.readline())
        assert reply["result"]["serverInfo"]["version"] == "0.6.31"
        proc.stdin.close()
        assert proc.wait(timeout=30) == 0
    finally:
        if proc.poll() is None:
            proc.kill()


def test_frozen_copy_is_the_published_server() -> None:
    def published(path: str) -> bytes | None:
        try:
            return subprocess.run(["git", "-C", str(REPO), "show", f"{PUBLISHED}:{path}"],
                                  check=True, capture_output=True).stdout
        except (OSError, subprocess.CalledProcessError):
            return None

    pairs = [(LEGACY / "mcp" / name, f"plugins/360-hextile/mcp/{name}") for name in ("hextile_mcp.py", "hextile_client.py")]
    pairs += [(path, f"plugins/360-hextile/skills/360-hextile/references/{path.name}")
              for path in sorted((LEGACY / "skills" / "360-hextile" / "references").iterdir())]
    assert len(pairs) == 9
    for local, source in pairs:
        expected = published(source)
        if expected is None:
            pytest.skip("git or the published commit is unavailable")
        assert local.read_bytes() == expected, source
