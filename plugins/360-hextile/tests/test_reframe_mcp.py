"""Reframe schemas and canonical client dispatch against native HTTP fixtures."""
import base64
import json

import pytest

from test_app_settings_storage_mcp import _native, _payload, _preferences, _server, _tool

RENDER = "render-123"
SHOT = "012345abcdef"
BASE = f"/api/renders/{RENDER}/reframes"
KEYED = f"{BASE}/{SHOT}"
POSE = {
    "source_node_id": "source123", "projection": "gnomonic", "width": 640, "height": 480,
    "fov": 90, "pan": 20, "tilt": -4, "roll": 0, "encoding": "jpg", "jpeg_quality": 85,
}
RECORD = {"id": SHOT, "file": f"{SHOT}.jpg", "created_at": "2026-11-27T10:00:00Z", **POSE}


def test_reframe_schemas_and_native_routes():
    capture = _tool("capture_reframe_shot")
    assert set(capture["inputSchema"]["required"]) == {"render_id", *POSE} - {"jpeg_quality"}
    assert capture["inputSchema"]["additionalProperties"] is False
    assert capture["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    assert _tool("delete_reframe_shot")["annotations"]["destructiveHint"] is True
    for name in ("list_reframe_shots", "read_reframe_shot"):
        assert _tool(name)["annotations"]["readOnlyHint"] is True
    page = {"version": 1, "shots": [RECORD], "next_after_shot_id": None}
    deleted = {"success": True, "data": {"render_id": RENDER, "shot_id": SHOT}}
    server, _, calls = _server({
        ("POST", BASE): (201, json.dumps(RECORD).encode()),
        ("GET", BASE, "limit=50"): (200, json.dumps(page).encode()),
        ("GET", BASE, f"limit=1&after_shot_id={SHOT}"): (200, json.dumps(page).encode()),
        ("GET", KEYED): (200, json.dumps(RECORD).encode()),
        ("DELETE", KEYED): (200, json.dumps(deleted).encode()),
    })

    assert _payload(server.call_tool("capture_reframe_shot", {"render_id": RENDER, **POSE})) == RECORD
    assert _payload(server.call_tool("list_reframe_shots", {"render_id": RENDER})) == page
    assert _payload(server.call_tool(
        "list_reframe_shots", {"render_id": RENDER, "limit": 1, "after_shot_id": SHOT},
    )) == page
    assert _payload(server.call_tool("read_reframe_shot", {"render_id": RENDER, "shot_id": SHOT})) == RECORD
    assert _payload(server.call_tool("delete_reframe_shot", {"render_id": RENDER, "shot_id": SHOT})) == deleted
    assert [call["method"] for call in _native(calls)] == ["POST", "GET", "GET", "GET", "DELETE"]
    assert _native(calls)[0]["body"] == POSE


def test_reframe_preview_and_preference():
    jpeg = b"\xff\xd8shot-preview\xff\xd9"
    settings = _preferences(edit_reframe_enabled=False)
    server, client, calls = _server({
        ("GET", f"{KEYED}/image", "variant=preview"): (200, jpeg),
        ("GET", "/api/settings"): (200, json.dumps(settings).encode()),
        ("PATCH", "/api/settings"): (200, json.dumps({**settings, "edit_reframe_enabled": True}).encode()),
    })
    opener = client._opener

    def with_content_type(request, timeout=None):
        response = opener(request, timeout=timeout)
        if "/image?" in request.full_url:
            response.headers["Content-Type"] = "image/jpeg"
        return response

    client._opener = with_content_type
    result = server.call_tool("read_reframe_shot", {"render_id": RENDER, "shot_id": SHOT, "variant": "preview"})
    assert result["isError"] is False
    assert result["content"][0] == {
        "type": "image", "data": base64.b64encode(jpeg).decode(), "mimeType": "image/jpeg",
    }
    assert _payload(server.call_tool("get_app_preferences", {}))["edit_reframe_enabled"] is False
    assert _payload(server.call_tool("update_app_preferences", {
        "changes": {"edit_reframe_enabled": True},
    }))["edit_reframe_enabled"] is True
    assert _native(calls)[-1]["body"] == {"edit_reframe_enabled": True}


@pytest.mark.parametrize("status,detail", [
    (409, {"code": "plugin_operation_unavailable", "reason": "disabled"}),
    (402, {"code": "license_required"}),
    (404, "Source node source123 is no longer available"),
])
def test_capture_preserves_native_refusal(status, detail):
    server, _, calls = _server({("POST", BASE): (status, json.dumps({"detail": detail}).encode())})
    response = server.call_tool("capture_reframe_shot", {"render_id": RENDER, **POSE})
    assert response["isError"] is True
    error = _payload(response)
    assert error["status_code"] == status
    assert error["receipt"]["detail"] == detail
    assert len(_native(calls)) == 1


def test_stale_cursor_and_closed_arguments():
    stale = {"code": "stale_cursor"}
    server, _, calls = _server({
        ("GET", BASE, f"limit=50&after_shot_id={SHOT}"): (409, json.dumps({"detail": stale}).encode()),
    })
    error = _payload(server.call_tool("list_reframe_shots", {"render_id": RENDER, "after_shot_id": SHOT}))
    assert error["code"] == "stale_cursor"
    for name, args in (
        ("list_reframe_shots", {"render_id": RENDER, "limit": 101}),
        ("read_reframe_shot", {"render_id": RENDER, "shot_id": SHOT, "variant": "full"}),
        ("delete_reframe_shot", {"render_id": RENDER, "shot_id": "../shots"}),
        ("capture_reframe_shot", {"render_id": RENDER, **POSE, "width": True}),
        ("capture_reframe_shot", {"render_id": RENDER, **POSE, "fov": float("nan")}),
        ("capture_reframe_shot", {"render_id": RENDER, **POSE, "destination": "elsewhere"}),
    ):
        result = server.call_tool(name, args)
        assert result["isError"] is True
        assert _payload(result)["status_code"] == 422
    assert len(_native(calls)) == 1


@pytest.mark.parametrize("reply", ["down", (201, b"bad json"), (201, b'{"ok":true}')])
def test_lost_capture_acknowledgement_is_never_replayed(reply):
    server, _, calls = _server({("POST", BASE): reply})
    error = _payload(server.call_tool("capture_reframe_shot", {"render_id": RENDER, **POSE}))
    assert error["kind"] == "reframe_shot_outcome_unknown"
    assert "list_reframe_shots" in error["next_step"]
    assert len(_native(calls)) == 1


def test_legacy_unpaged_list_is_never_returned():
    native = {"version": 1, "shots": [RECORD]}
    server, _, calls = _server({("GET", BASE, "limit=50"): (200, json.dumps(native).encode())})
    error = _payload(server.call_tool("list_reframe_shots", {"render_id": RENDER}))
    assert error["code"] == "reframe_update_required"
    assert "Update the APP" in error["message"]
    assert len(_native(calls)) == 1


def test_older_preference_response_preserves_reads_and_refuses_reframe_update():
    old = _preferences()
    del old["edit_reframe_enabled"]
    reply = (200, json.dumps(old).encode())
    server, _, calls = _server({("GET", "/api/settings"): reply, ("PATCH", "/api/settings"): reply})
    preferences = _payload(server.call_tool("get_app_preferences", {}))
    assert "edit_reframe_enabled" not in preferences and preferences["default_pipeline"] == "sdxl"
    error = _payload(server.call_tool("update_app_preferences", {"changes": {"edit_reframe_enabled": True}}))
    assert "unavailable on this APP peer" in json.dumps(error)
    assert [call["method"] for call in _native(calls)].count("PATCH") == 0
