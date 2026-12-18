"""Agent preferences and focus view through the real client and MCP dispatch.

Fixture HTTP only. No app launch, no real routes.
"""

from __future__ import annotations

import io
import json
import re
import sys
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

from hextile_client import Client, HextileClientError  # noqa: E402
from hextile_mcp import (  # noqa: E402
    SERVER_VERSION,
    TOOLS,
    HextileMcpServer,
    _MUTATING,
    _READ_ONLY,
)

_SECRET_PATH = r"C:\Users\person\AppData\Roaming\360-hextile\agent-preferences.json"


class _Response:
    def __init__(self, raw: bytes, status: int = 200) -> None:
        self.raw = raw
        self.status = status
        self.headers = {}

    def read(self, amt: int = -1) -> bytes:
        if amt is None or amt < 0:
            return self.raw
        return self.raw[:amt]

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


def _server(payloads: dict) -> tuple[HextileMcpServer, Client, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []

    def opener(req: Any, timeout: Any = None) -> _Response:
        target = urllib.parse.urlsplit(req.full_url)
        method = req.get_method()
        headers = {key.lower(): value for key, value in req.header_items()}
        assert headers["x-hextile-agent"] == "mcp"
        body = req.data
        calls.append({
            "method": method,
            "path": target.path,
            "query": target.query,
            "body": None if body is None else json.loads(body.decode("utf-8")),
        })
        if target.path == "/api/agent/events":
            return _Response(b"{}")
        if target.path == "/api/workflows/capabilities" and (method, target.path) not in payloads:
            return _Response(json.dumps({"agent_plugin_version": SERVER_VERSION}).encode())
        spec = payloads.get((method, target.path, target.query))
        if spec is None:
            spec = payloads.get((method, target.path))
        if spec is None:
            raise AssertionError(f"unexpected {method} {target.path}?{target.query}")
        status, raw = spec
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "native", {}, io.BytesIO(raw))
        return _Response(raw, status)

    client = Client(opener=opener)
    return HextileMcpServer(client=client), client, calls


def _native(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in calls if item["path"] != "/api/agent/events"]


def _tool(name: str) -> dict[str, Any]:
    return next(row for row in TOOLS if row["name"] == name)


def _payload(result: dict[str, Any]) -> Any:
    return json.loads(result["content"][0]["text"])


def _doc(**overrides: Any) -> dict[str, Any]:
    doc = {
        "_about": "What agents know about this user of 360 Hextile.",
        "preferences": {"default_still_export": {"value": "8K equirect PNG", "note": "said 2026-12-14"}},
        "dont_ask": ["making Built-in Shaders the default library"],
    }
    doc.update(overrides)
    return doc


def _preferences_body(**overrides: Any) -> dict[str, Any]:
    body = {"content": _doc(), "revision": "a" * 64, "path": _SECRET_PATH}
    body.update(overrides)
    return body


def test_descriptors_schemas_and_annotations() -> None:
    read = _tool("get_agent_preferences")
    save = _tool("save_agent_preferences")
    assert read["description"].startswith(
        "What agents have learned about this user (the agent-preferences file), not app settings."
    )
    assert read["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    assert read["inputSchema"] == {
        "type": "object", "properties": {}, "additionalProperties": False,
    }
    assert save["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    schema = save["inputSchema"]
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"content", "base_revision"}
    assert schema["required"] == ["content", "base_revision"]
    assert schema["properties"]["content"]["type"] == "object"
    assert schema["properties"]["base_revision"]["type"] == "string"
    assert "get_agent_preferences" in _READ_ONLY and "get_agent_preferences" not in _MUTATING
    assert "save_agent_preferences" in _MUTATING and "save_agent_preferences" not in _READ_ONLY
    for phrase in ("preferences_changed", "get_agent_preferences", "whole", "409"):
        assert phrase in save["description"]
    assert any(
        "focus" in row for row in _tool("get_live_context")["inputSchema"]["properties"]["view"]["enum"]
    )
    server = HextileMcpServer(client=Client(opener=lambda *_a, **_k: None))
    assert "get_agent_preferences" in server._handlers and "save_agent_preferences" in server._handlers


def test_get_preferences_drops_path_and_keeps_file_invalid() -> None:
    valid = _preferences_body()
    invalid = _preferences_body(file_invalid=True)
    server, client, calls = _server({
        ("GET", "/api/agent/preferences"): (200, json.dumps(valid).encode()),
    })
    result = server.call_tool("get_agent_preferences", {})
    assert result["isError"] is False
    payload = _payload(result)
    assert payload == {"content": valid["content"], "revision": "a" * 64}
    assert "path" not in payload
    assert _SECRET_PATH not in result["content"][0]["text"]
    assert _native(calls) == [{"method": "GET", "path": "/api/agent/preferences", "query": "", "body": None}]

    direct = client.get_agent_preferences()
    assert direct == {"content": valid["content"], "revision": "a" * 64}
    assert "path" not in direct

    server, _client, _calls = _server({
        ("GET", "/api/agent/preferences"): (200, json.dumps(invalid).encode()),
    })
    payload = _payload(server.call_tool("get_agent_preferences", {}))
    assert payload["file_invalid"] is True and "path" not in payload


def test_get_preferences_rejects_extra_arguments_before_any_request() -> None:
    server, _client, calls = _server({})
    result = server.call_tool("get_agent_preferences", {"path": _SECRET_PATH})
    assert result["isError"] is True and _native(calls) == []


def test_save_sends_content_and_base_revision_without_request_id() -> None:
    content = _doc(preferences={"default_still_export": {"value": "4K PNG", "note": "said 2026-12-18"}})
    saved = _preferences_body(content=content, revision="b" * 64)
    server, _client, calls = _server({
        ("POST", "/api/agent/preferences"): (200, json.dumps(saved).encode()),
    })
    result = server.call_tool("save_agent_preferences", {"content": content, "base_revision": "a" * 64})
    assert result["isError"] is False
    assert _payload(result) == {"content": content, "revision": "b" * 64}
    assert _native(calls) == [{
        "method": "POST", "path": "/api/agent/preferences", "query": "",
        "body": {"content": content, "base_revision": "a" * 64},
    }]
    assert "request_id" not in _native(calls)[0]["body"]


def test_save_rejects_missing_or_bad_arguments_locally() -> None:
    server, _client, calls = _server({})
    for args in ({"content": _doc()}, {"content": _doc(), "base_revision": ""},
                 {"content": "not an object", "base_revision": "a"},
                 {"content": [], "base_revision": "a"}, {"content": _doc(), "base_revision": 3},
                 {"content": _doc(), "base_revision": "a", "request_id": "r"}):
        result = server.call_tool("save_agent_preferences", args)
        assert result["isError"] is True, args
    assert _native(calls) == []


def test_save_409_preferences_changed_is_a_typed_error_carrying_current_state() -> None:
    current = _doc(preferences={"default_still_export": {"value": "8K PNG"}},
                   dont_ask=["making Built-in Shaders the default library", "repeating"])
    detail = {"code": "preferences_changed", "message": "Preferences changed since you read them.",
              "content": current, "revision": "c" * 64,
              "next_step": "Merge your change into this content and save once more."}
    server, _client, _calls = _server({
        ("POST", "/api/agent/preferences"): (409, json.dumps({"detail": detail}).encode()),
    })
    result = server.call_tool("save_agent_preferences", {"content": _doc(), "base_revision": "a" * 64})
    assert result["isError"] is True
    payload = _payload(result)
    assert payload["status_code"] == 409 and payload["code"] == "preferences_changed"
    assert payload["content"] == current and payload["revision"] == "c" * 64
    assert payload["receipt"]["content"] == current and payload["receipt"]["revision"] == "c" * 64
    assert "Preferences changed" in payload["error"]


def test_save_422_preferences_invalid_surfaces_its_message_not_update_error() -> None:
    detail = {"code": "preferences_invalid",
              "message": "Preferences are over the 4 KB limit: prune or merge entries."}
    server, _client, _calls = _server({
        ("POST", "/api/agent/preferences"): (422, json.dumps({"detail": detail}).encode()),
    })
    result = server.call_tool("save_agent_preferences", {"content": _doc(), "base_revision": "a" * 64})
    assert result["isError"] is True
    payload = _payload(result)
    assert payload["code"] == "preferences_invalid" and payload["status_code"] == 422
    assert "prune or merge" in payload["error"]
    assert payload["kind"] == "http"
    assert "Update 360 Hextile" not in payload["error"]


def test_save_409_file_busy_is_typed() -> None:
    detail = {"code": "preferences_file_busy", "message": "Close the preferences file and try again."}
    server, _client, _calls = _server({
        ("POST", "/api/agent/preferences"): (409, json.dumps({"detail": detail}).encode()),
    })
    payload = _payload(server.call_tool("save_agent_preferences", {"content": _doc(), "base_revision": "a" * 64}))
    assert payload["code"] == "preferences_file_busy" and payload["status_code"] == 409
    assert "Close" in payload["error"]


@pytest.mark.parametrize("method, tool, args", [
    ("GET", "get_agent_preferences", {}),
    ("POST", "save_agent_preferences", {"content": _doc(), "base_revision": "a" * 64}),
])
def test_older_app_404_maps_to_update_the_app_error(method: str, tool: str, args: dict[str, Any]) -> None:
    server, client, _calls = _server({
        (method, "/api/agent/preferences"): (404, b'{"detail":"Not Found"}'),
    })
    result = server.call_tool(tool, args)
    assert result["isError"] is True
    payload = _payload(result)
    assert payload["kind"] == "unsupported" and payload["status_code"] == 404
    assert "Update 360 Hextile" in payload["error"]
    with pytest.raises(HextileClientError) as caught:
        client.get_agent_preferences() if tool == "get_agent_preferences" else client.save_agent_preferences(
            args["content"], args["base_revision"])
    assert caught.value.kind == "unsupported" and "Update 360 Hextile" in str(caught.value)


def test_focus_view_sends_view_focus_and_returns_preferences_without_path() -> None:
    focus = {
        "focus": {"workspace": "shader_workshop",
                  "target": {"kind": "shader", "id": "my-library/nebula", "title": "Nebula"},
                  "document": {"open": True, "pipeline": "flux2"}},
        "agent_preferences": {"content": _doc(), "revision": "a" * 64, "path": _SECRET_PATH},
    }
    query = "include_nav=0&include_active_tool=0&view=focus"
    server, _client, calls = _server({
        ("GET", "/api/agent/live-context", query): (200, json.dumps(focus).encode()),
    })
    result = server.call_tool("get_live_context", {"view": "focus"})
    assert result["isError"] is False
    payload = _payload(result)
    assert payload["focus"] == focus["focus"]
    assert payload["agent_preferences"] == {"content": focus["agent_preferences"]["content"], "revision": "a" * 64}
    assert "path" not in payload["agent_preferences"]
    assert _SECRET_PATH not in result["content"][0]["text"]
    assert _native(calls)[0]["query"] == "include_nav=0&include_active_tool=0&view=focus"


def test_focus_view_422_on_older_app_maps_to_update_error() -> None:
    server, _client, _calls = _server({
        ("GET", "/api/agent/live-context"): (422, b'{"detail":[{"loc":["query","view"],"msg":"invalid"}]}'),
    })
    payload = _payload(server.call_tool("get_live_context", {"view": "focus"}))
    assert payload["kind"] == "unsupported" and payload["status_code"] == 422
    assert "Update 360 Hextile" in payload["error"]


def test_plain_422_on_other_views_is_not_remapped() -> None:
    server, _client, _calls = _server({
        ("GET", "/api/agent/live-context"): (422, b'{"detail":"bad view"}'),
    })
    payload = _payload(server.call_tool("get_live_context", {"view": "full"}))
    assert payload["kind"] == "http" and payload["status_code"] == 422


def test_instructions_length_phrase_rules_and_no_initialize_preferences_fetch() -> None:
    server, _client, calls = _server({})
    resp = server.handle_rpc({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "0"}},
    })
    assert resp is not None
    instructions = resp["result"]["instructions"]
    assert len(instructions) <= max(2000, 1779)
    for phrase in (
        "get_live_context(view=\"focus\")", "focus.target", "saved agent preferences",
        "always, never or from now on", "dont_ask", "save_agent_preferences",
        "shader_edit", "lease", "request_id", "No document is open",
        'get_live_context(view="shader")', "lost_to_human", "workflow-schema",
    ):
        assert phrase in instructions, phrase
    assert _native(calls) == []  # initialize never fetches preferences


def test_guide_index_and_skill_mention_focus_preferences() -> None:
    from hextile_mcp import _GUIDE_INDEX, load_guide

    assert 'get_live_context(view="focus")' in _GUIDE_INDEX
    recipes = load_guide("recipes")["markdown"]
    for phrase in (
        "What's open?", 'get_live_context {"view":"focus"}', "Remember a preference",
        "Forget a preference", "get_agent_preferences", "save_agent_preferences",
        "base_revision", "preferences_changed", "dont_ask",
    ):
        assert phrase in recipes, phrase
    skill = (ROOT / "skills" / "360-hextile" / "SKILL.md").read_text(encoding="utf-8")
    assert 'get_live_context(view="focus")' in skill
    assert "agent preferences" in skill.lower() and "get_agent_preferences" in skill
    for name in ("get_agent_preferences", "save_agent_preferences"):
        assert re.search(rf"^\|\s*`{name}`\s*\|", skill, re.M), name
