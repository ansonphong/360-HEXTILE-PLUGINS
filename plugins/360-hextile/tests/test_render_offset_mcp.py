"""Offset native request, committed graph read, and uncertain-write contract."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from test_app_settings_storage_mcp import _native, _payload, _preferences, _server, _tool
from hextile_client import Client, HextileClientError


RENDER = "render-123"
PARENT = "source_123"
NODE = "012345abcdef"
OLDER = "012345abcdee"
GRAPH = f"/api/renders/{RENDER}/graph"
OFFSET = f"/api/renders/{RENDER}/offset"
CATALOG = "/api/plugins/catalog"
POSE = {"yaw": 45, "pitch": -3.5, "roll": 0}
REQUEST = {"render_id": RENDER, "parent_id": PARENT, **POSE}
DIMENSIONS = {"width": 2048, "height": 1024}
SECRET = "D:/private/renders/pano.png"
BAKE_ACCESS = {
    "available": True, "reason": None, "blockers": [], "inventory_state": "source",
    "policy_state": "qualified", "snapshot_digest": "a" * 64,
}
CONTRIBUTION = {
    "id": "tool", "type": "viewer.tool", "status": "supported",
    "native_adapter": "offset.viewer.v1", "contract_version": "viewer-tool/1",
    "operation_access": {"bake": BAKE_ACCESS},
}
PACKAGE = {"id": "hextile.edit.offset", "kind": "bundled", "contributions": [CONTRIBUTION]}


def _json(status, value):
    return status, json.dumps(value).encode()


def test_apply_render_offset_posts_the_exact_parent_once_and_returns_no_path():
    tool = _tool("apply_render_offset")
    assert set(tool["inputSchema"]["required"]) == {"render_id", "parent_id", "yaw", "pitch"}
    assert tool["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    server, _, calls = _server({
        ("GET", CATALOG): _json(200, {"packages": [PACKAGE]}),
        ("POST", OFFSET): _json(200, {"render_id": RENDER, "node_id": NODE, "path": SECRET, **DIMENSIONS}),
    })
    result = server.call_tool("apply_render_offset", {**REQUEST, "output_format": "jpg"})
    assert not result["isError"]
    assert _payload(result) == {"render_id": RENDER, "parent_id": PARENT, "node_id": NODE, **DIMENSIONS}
    assert _native(calls) == [{"method": "GET", "path": CATALOG, "query": "", "body": None}, {
        "method": "POST", "path": OFFSET, "query": "",
        "body": {"parent_id": PARENT, **POSE, "output_format": "jpg"},
    }]


@pytest.mark.parametrize("reply", [
    _json(404, {"detail": "Not Found"}),
    _json(200, {"packages": []}),
    _json(200, {"packages": [{**PACKAGE, "kind": "external"}]}),
    _json(200, {"packages": [{**PACKAGE, "contributions": [{**CONTRIBUTION, "native_adapter": "offset.next"}]}]}),
    _json(200, {"packages": [{**PACKAGE, "contributions": [{**CONTRIBUTION, "contract_version": "viewer-tool/2"}]}]}),
    _json(200, {"packages": [{**PACKAGE, "contributions": [{**CONTRIBUTION, "operation_access": {}}]}]}),
    _json(200, {"packages": [{**PACKAGE, "contributions": [{**CONTRIBUTION, "operation_access": {"bake": {}}}]}]}),
])
def test_legacy_or_unsupported_peer_never_receives_the_offset_post(reply):
    server, _, calls = _server({
        ("GET", CATALOG): reply,
        ("POST", OFFSET): _json(200, {"render_id": RENDER, "node_id": NODE, "path": SECRET, **DIMENSIONS}),
    })
    result = server.call_tool("apply_render_offset", REQUEST)
    assert result["isError"]
    assert _payload(result)["code"] == "offset_update_required"
    assert [call["path"] for call in _native(calls)] == [CATALOG]


@pytest.mark.parametrize("change", [
    {"yaw": float("inf")}, {"pitch": True}, {"roll": "5"}, {"roll": 10**400},
    {"parent_id": " ../source"}, {"render_id": "../test"}, {"output_format": "gif"},
    {"operation_id": "spoofed"},
])
def test_invalid_offset_input_sends_no_native_request(change):
    server, _, calls = _server({})
    result = server.call_tool("apply_render_offset", {**REQUEST, **change})
    assert result["isError"]
    assert _payload(result)["status_code"] == 422
    assert _native(calls) == []


@pytest.mark.parametrize("reply,code", [
    (_json(402, {"detail": {"code": "license_required", "message": SECRET}}), "license_required"),
    (_json(404, {"detail": f"Parent node image not found: {SECRET}"}), "offset_source_unavailable"),
    (_json(409, {"detail": SECRET}), "offset_conflict"),
    (_json(403, {"detail": {"code": "mcp_disabled", "message": SECRET}}), "mcp_disabled"),
    (_json(500, {"detail": SECRET}), "offset_outcome_unknown"),
    ((200, b"not JSON"), "offset_outcome_unknown"),
    (_json(200, {"render_id": RENDER, "node_id": NODE, "path": SECRET}), "offset_outcome_unknown"),
    ("down", "offset_outcome_unknown"),
])
def test_offset_safe_refusal_and_unknown_outcome_never_replay(reply, code):
    denied = {**BAKE_ACCESS, "available": False, "reason": "disabled"}
    contribution = {**CONTRIBUTION, "operation_access": {"bake": denied}}
    server, _, calls = _server({
        ("GET", CATALOG): _json(200, {"packages": [{**PACKAGE, "contributions": [contribution]}]}),
        ("POST", OFFSET): reply,
    })
    result = server.call_tool("apply_render_offset", REQUEST)
    assert result["isError"]
    error = _payload(result)
    assert error["code"] == code
    assert SECRET not in result["content"][0]["text"]
    if code == "offset_outcome_unknown":
        assert error["kind"] == code
        assert error["receipt"] == {
            "state": "unknown", "render_id": RENDER, "parent_id": PARENT, "reconcile": "list_render_offsets",
        }
    assert [call["path"] for call in _native(calls)] == [CATALOG, OFFSET]


@pytest.mark.parametrize("redirect_path", [CATALOG, OFFSET])
def test_offset_neither_reconnects_nor_follows_an_actual_redirect(redirect_path):
    requests = []

    class Redirect(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(("POST", self.path))
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def do_GET(self):
            requests.append(("GET", self.path))
            if self.path == redirect_path:
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            self.send_response(200 if self.path == CATALOG else 404)
            self.end_headers()
            if self.path == CATALOG:
                self.wfile.write(json.dumps({"packages": [PACKAGE]}).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Redirect) as native:
        thread = threading.Thread(target=native.serve_forever, daemon=True)
        thread.start()
        try:
            client = Client(base_url=f"http://127.0.0.1:{native.server_port}")
            client.keep_alive = True
            with pytest.raises(HextileClientError) as refused:
                client.apply_render_offset(**REQUEST)
            assert refused.value.status_code == 302
            if redirect_path == CATALOG:
                assert refused.value.kind == "http"
                assert requests == [("GET", CATALOG)]
            else:
                assert refused.value.kind == "offset_outcome_unknown"
                assert requests == [("GET", CATALOG), ("POST", OFFSET)]
        finally:
            native.shutdown()
            thread.join()


def test_list_render_offsets_pages_only_committed_nodes_and_never_returns_paths():
    assert _tool("list_render_offsets")["annotations"]["readOnlyHint"]
    stored = {
        "id": NODE, "parent": PARENT, "op": "offset", "status": "final", "path": SECRET,
        "created_at": "2026-12-02T10:07:00+00:00", "params": POSE, **DIMENSIONS,
    }
    graph = {"head": NODE, "nodes": [
        {**stored, "id": OLDER}, {**stored, "id": "012345abcdea", "parent": "other"},
        {**stored, "id": "012345abcdeb", "status": "draft"}, {**stored, "id": "abcd12abcd12", "op": "resize"},
        stored,
    ]}
    server, _, calls = _server({("GET", GRAPH): _json(200, graph)})
    query = {"render_id": RENDER, "parent_id": PARENT, "limit": 1}
    result = server.call_tool("list_render_offsets", query)
    assert not result["isError"]
    assert _payload(result) == {
        "render_id": RENDER,
        "offsets": [{
            "node_id": NODE, "parent_id": PARENT, "created_at": stored["created_at"], **POSE, **DIMENSIONS,
        }],
        "next_after_node_id": NODE,
    }
    second = _payload(server.call_tool("list_render_offsets", {**query, "after_node_id": NODE}))
    assert [row["node_id"] for row in second["offsets"]] == [OLDER]
    assert second["next_after_node_id"] is None
    exact = _payload(server.call_tool("list_render_offsets", {**query, "node_id": OLDER}))
    assert [row["node_id"] for row in exact["offsets"]] == [OLDER]
    assert all(call["path"] == GRAPH and call["query"] == "" for call in _native(calls))


def test_offset_list_rejects_an_oversized_native_graph_instead_of_returning_an_empty_page():
    oversized = b" " * (1024 * 1024) + b'{"nodes":[]}'
    server, _, _ = _server({("GET", GRAPH): (200, oversized)})
    result = server.call_tool("list_render_offsets", {"render_id": RENDER})
    assert result["isError"]
    assert _payload(result)["code"] == "offset_graph_too_large"


def test_offset_preference_supports_older_peer_and_requires_patch_acknowledgement():
    old = _preferences()
    old.pop("edit_offset_enabled", None)
    old_server, _, old_calls = _server({
        ("GET", "/api/settings"): _json(200, old),
        ("PATCH", "/api/settings"): _json(200, {**old, "show_chat_icon": True}),
    })
    assert "edit_offset_enabled" not in _payload(old_server.call_tool("get_app_preferences", {}))
    assert _payload(old_server.call_tool("update_app_preferences", {
        "changes": {"show_chat_icon": True},
    }))["show_chat_icon"]
    changes = {"changes": {"edit_offset_enabled": True}}
    unavailable = old_server.call_tool("update_app_preferences", changes)
    assert _payload(unavailable)["status_code"] == 501
    assert [call["method"] for call in _native(old_calls)] == ["GET", "PATCH", "GET"]

    for ack, expected in (
        (old, "settings_outcome_unknown"),
        ({**old, "edit_offset_enabled": False}, "settings_outcome_unknown"),
        ({**old, "edit_offset_enabled": True}, None),
    ):
        server, _, calls = _server({
            ("GET", "/api/settings"): _json(200, {**old, "edit_offset_enabled": False}),
            ("PATCH", "/api/settings"): _json(200, ack),
        })
        result = _payload(server.call_tool("update_app_preferences", changes))
        if expected:
            assert result["kind"] == expected
        else:
            assert result["edit_offset_enabled"] is True
        assert _native(calls)[-1]["body"] == changes["changes"]
