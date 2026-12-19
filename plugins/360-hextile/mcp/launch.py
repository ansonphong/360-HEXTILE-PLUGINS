#!/usr/bin/env python3
"""Start the MCP server that matches the installed 360 Hextile.

360 Hextile 1.4.0 and later is its own MCP server: the built app writes
``agent-launch.json`` beside ``local-endpoint.json``, naming its
``360Hextile-backend.exe``. This launcher runs that exe with ``--mcp-stdio``.
With no usable record (an app older than 1.4.0, or one that has not run yet)
it runs the frozen 0.6.31 server in ``legacy/``.

Stdlib only. The record can only ever select ``360Hextile-backend.exe``.
"""

from __future__ import annotations

import json
import ntpath
import os
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Callable, Mapping

_HERE = Path(__file__).resolve().parent
_LEGACY_SCRIPT = _HERE / "legacy" / "mcp" / "hextile_mcp.py"
_RECORD_NAME = "agent-launch.json"
_RECORD_MAX_BYTES = 64 * 1024
_APP_SERVER_NAME = "360Hextile-backend.exe"
_STDIO_FLAG = "--mcp-stdio"


def resolve_app_server(
    environ: Mapping[str, str] | None = None,
    *,
    query_appdata: Callable[[], str] | None = None,
    translate_windows_path: Callable[[str], str] | None = None,
) -> list[str] | None:
    """The installed app's own MCP command, or None to use the frozen copy."""
    try:
        if str(_HERE) not in sys.path:
            sys.path.insert(0, str(_HERE))
        import hextile_client as client

        env = os.environ if environ is None else environ
        folder = client._discover_endpoint_directory(
            env, query_appdata=query_appdata, translate_windows_path=translate_windows_path,
        )
        if not folder:
            return None
        record = Path(folder) / _RECORD_NAME
        if not record.is_file() or record.stat().st_size > _RECORD_MAX_BYTES:
            return None
        data = json.loads(record.read_text(encoding="utf-8"))
        if type(data) is not dict or type(data.get("schema")) is not int or data["schema"] != 1:
            return None
        command = data.get("command")
        if type(command) is not str or ntpath.basename(command) != _APP_SERVER_NAME:
            return None
        if os.name != "nt" and client._absolute_windows_path(command):
            translated = client._one_line((translate_windows_path or client._wslpath_command)(command))
            if translated is None:
                return None
            command = translated
        if not Path(command).is_file():
            return None
        return [command, _STDIO_FLAG]
    except Exception:  # noqa: BLE001 - any doubt means the frozen copy
        return None


def _child_env(environ: Mapping[str, str]) -> dict[str, str]:
    """Under WSL, HEXTILE_* variables reach the Windows child only when WSLENV names them (folders as paths)."""
    env = dict(environ)
    if os.name == "nt":
        return env
    names = [name for name in env if name.startswith("HEXTILE_")]
    listed = [part for part in env.get("WSLENV", "").split(":") if part]
    known = {part.split("/")[0] for part in listed}
    listed += [name + ("/p" if name.endswith("_DIR") else "") for name in names if name not in known]
    if listed:
        env["WSLENV"] = ":".join(listed)
    return env


def _run_legacy() -> int:
    """The frozen 0.6.31 server, with its own client module."""
    folder = str(_LEGACY_SCRIPT.parent)
    sys.modules.pop("hextile_client", None)
    sys.path[:] = [folder] + [entry for entry in sys.path if entry not in (folder, str(_HERE))]
    sys.argv = [str(_LEGACY_SCRIPT)]
    try:
        runpy.run_path(str(_LEGACY_SCRIPT), run_name="__main__")
    except SystemExit as exc:
        return exc.code if type(exc.code) is int else (0 if exc.code is None else 1)
    return 0


def main() -> int:
    command = resolve_app_server()
    if command is None:
        return _run_legacy()
    try:
        return subprocess.call(command, env=_child_env(os.environ))
    except OSError:
        return _run_legacy()


if __name__ == "__main__":
    raise SystemExit(main())
