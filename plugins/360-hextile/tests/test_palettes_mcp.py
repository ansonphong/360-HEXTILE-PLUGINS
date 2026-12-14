"""Color Library MCP wire against the native palette routes, using an in-process HTTP opener."""
from __future__ import annotations

import io
import json
import sys
import urllib.error
import urllib.parse
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))
sys.path.insert(0, str(ROOT.parents[2] / "360-HEXTILE-APP"))
from hextile_client import Client  # noqa: E402
from hextile_mcp import HextileMcpServer, TOOLS  # noqa: E402
from backend import config  # noqa: E402
from backend.api.routes.palettes import router  # noqa: E402
from backend.services import palettes_store as store  # noqa: E402


class _Response:
    status = 200

    def __init__(self, payload: bytes):
        self.raw = payload

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "USER_DATA_DIR", tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(config, "get_machinery_dir", lambda: project)
    monkeypatch.setattr(store, "get_active_project", lambda: object())
    app = FastAPI()
    app.include_router(router)
    native = TestClient(app)
    seen = []

    def opener(req, timeout=None):
        url = urllib.parse.urlsplit(req.full_url)
        body = json.loads(req.data) if req.data else None
        if url.path == "/api/agent/events":
            return _Response(b"{}")
        seen.append((req.get_method(), url.path, urllib.parse.parse_qs(url.query), body))
        response = native.request(req.get_method(), url.path + ("?" + url.query if url.query else ""), json=body)
        if response.status_code >= 400:
            raise urllib.error.HTTPError(req.full_url, response.status_code, "native refusal", {}, io.BytesIO(response.content))
        return _Response(response.content)

    return HextileMcpServer(client=Client(opener=opener)), seen


def call(server, name, args):
    result = server.call_tool(name, args)
    return result["isError"], json.loads(result["content"][0]["text"])


def test_full_palette_workflow_and_refusals(server, tmp_path, monkeypatch):
    mcp, seen = server
    schemas = {tool["name"]: tool["inputSchema"] for tool in TOOLS}
    assert "cursor" not in schemas["list_palettes"]["properties"]
    error, listed = call(mcp, "list_palettes", {"scope": "global"})
    assert not error and listed["total"] == 0 and "next_cursor" not in listed
    r0 = listed["revision"]
    assert len(r0) == 64

    error, saved = call(mcp, "save_palettes", {"scope": "global", "revision": r0,
        "palettes": [{"name": "Warm", "colors": ["#ff0000", "#ffaa00"], "group": "Warm"}]})
    assert not error
    one = saved["palettes"][0]
    r1 = saved["revision"]
    assert seen[-1][0:2] == ("PUT", "/api/palettes")
    assert seen[-1][3]["items"] == [{"name": "Warm", "colors": ["#ff0000", "#ffaa00"], "group": "Warm"}]
    assert "palettes" not in seen[-1][3]

    before = call(mcp, "list_palettes", {"scope": "global"})[1]
    for payload in ({"name": "Repeated", "colors": ["#ffffff"]},
                    {"id": one["id"], "name": "Stale edit"}):
        error, refusal = call(mcp, "save_palettes", {"scope": "global", "revision": r0, "palettes": [payload]})
        assert error and refusal["status_code"] == 409
        assert refusal["code"] == "stale_revision" and refusal["revision"] == r1
    assert call(mcp, "list_palettes", {"scope": "global"})[1] == before

    error, renamed = call(mcp, "save_palettes", {"scope": "global", "revision": r1,
        "palettes": [{"id": one["id"], "name": "Dawn"}]})
    assert not error and renamed["palettes"][0]["name"] == "Dawn"
    assert seen[-1][3]["items"] == [{"id": one["id"], "name": "Dawn"}]
    r2 = renamed["revision"]
    error, second = call(mcp, "save_palettes", {"scope": "global", "revision": r2,
        "palettes": [{"name": "Gold", "colors": ["#ffff00"], "group": "Warm"}]})
    assert not error
    two = second["palettes"][0]
    selected = call(mcp, "list_palettes", {"scope": "global", "ids": [one["id"], two["id"]], "limit": 1})[1]
    assert selected["total"] == 2 and len(selected["palettes"]) == 1
    assert seen[-1][2]["ids"] == [one["id"], two["id"]]
    error, moved = call(mcp, "move_palettes", {"scope": "global", "revision": second["revision"],
        "ids": [two["id"]], "before": one["id"]})
    assert not error and moved["order"][:2] == [two["id"], one["id"]]
    error, invalid = call(mcp, "move_palettes", {"scope": "global", "revision": moved["revision"],
        "ids": [one["id"]], "before": one["id"]})
    assert error and invalid["code"] == "invalid_move"
    assert call(mcp, "list_palettes", {"scope": "global"})[1]["revision"] == moved["revision"]

    error, group = call(mcp, "rename_palette_group", {"scope": "global", "revision": moved["revision"],
        "group": "Warm", "to": "Sunrise"})
    assert not error and group["changed"] == 2
    assert seen[-1][3]["old"] == "Warm" and seen[-1][3]["new"] == "Sunrise"
    project_revision = call(mcp, "list_palettes", {"scope": "project"})[1]["revision"]
    error, copied = call(mcp, "copy_palettes", {"from": "global", "to": "project",
        "ids": [one["id"]], "revision": project_revision})
    assert not error and copied["id_map"][one["id"]] != one["id"]
    assert seen[-1][3]["from"] == "global" and seen[-1][3]["to"] == "project"

    ase = tmp_path / "palette.ase"
    error, exported = call(mcp, "export_palettes", {"scope": "project", "format": "ase",
        "ids": [copied["id_map"][one["id"]]], "path": str(ase)})
    assert not error and exported["count"] == 1 and exported["bytes"] == ase.stat().st_size
    error, imported = call(mcp, "import_palettes", {"scope": "project", "revision": copied["revision"],
        "path": str(ase)})
    assert not error and imported["palettes"] and isinstance(imported["notices"], list)
    import_id = imported["palettes"][0]["id"]
    error, deleted = call(mcp, "delete_palettes", {"scope": "project", "revision": imported["revision"],
        "ids": [import_id]})
    assert not error and deleted["revision"] != imported["revision"]
    assert import_id not in {p["id"] for p in call(mcp, "list_palettes", {"scope": "project"})[1]["palettes"]}

    # Native refusal codes pass through, including a builtin write and absent Project.
    error, readonly = call(mcp, "save_palettes", {"scope": "builtin", "revision": r0,
        "palettes": [{"name": "No", "colors": ["#ffffff"]}]})
    assert error and readonly["code"] == "builtin_read_only"
    monkeypatch.setattr(store, "get_active_project", lambda: None)
    error, absent = call(mcp, "list_palettes", {"scope": "project"})
    assert error and absent["code"] == "no_project"


def test_generate_is_a_read_only_native_proxy(server):
    mcp, seen = server
    error, colors = call(mcp, "generate_colors", {"mode": "mix", "from": "#ff0000", "to": "#0000ff", "steps": 1})
    assert not error and len(colors["colors"]) == 1 and "base_index" not in colors
    assert seen[-1][0:2] == ("POST", "/api/palettes/generate")
    error, _ = call(mcp, "generate_colors", {"mode": "harmony", "base": "#ff0000", "rule": "triad", "count": 3})
    assert not error
    assert call(mcp, "list_palettes", {"scope": "global"})[1]["total"] == 0


def test_positions_alpha_and_group_null_reach_the_store(server):
    mcp, _ = server
    r0 = call(mcp, "list_palettes", {"scope": "global"})[1]["revision"]
    error, saved = call(mcp, "save_palettes", {"scope": "global", "revision": r0, "palettes": [
        {"name": "Fade", "colors": ["#FF000080", "#00f"], "positions": [0.2, 0.8], "group": "Warm"}]})
    assert not error
    fade = saved["palettes"][0]
    assert fade["colors"] == ["#ff000080", "#0000ff"] and fade["positions"] == [0.2, 0.8]
    error, cleared = call(mcp, "save_palettes", {"scope": "global", "revision": saved["revision"], "palettes": [
        {"id": fade["id"], "colors": ["#ff0000", "#0000ff"], "positions": None, "group": None}]})
    assert not error
    assert cleared["palettes"][0] == {"id": fade["id"], "name": "Fade", "colors": ["#ff0000", "#0000ff"]}
    error, refused = call(mcp, "generate_colors", {"mode": "harmony", "base": "#ff0000", "rule": "analogous", "spacing": 90})
    assert error and refused["code"] == "invalid_palette"
