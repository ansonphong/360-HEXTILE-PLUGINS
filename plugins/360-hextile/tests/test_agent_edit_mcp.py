"""look_at_render, try_edit, finish_edit and set_render_version against fixture HTTP."""
import base64
import json

from test_app_settings_storage_mcp import _native, _payload, _server, _tool
from hextile_mcp import _CONTROL_TOOLS, _McpImage, _ok_result

R = "render-1"
JPEG = b"\xff\xd8jpeg\xff\xd9"
B64 = base64.b64encode(JPEG).decode()


def _look(node, n=1):
    return {"node_id": node, "width": 4096, "height": 2048, "images": [B64] * n,
            "versions": [{"id": "n2", "parent": "n1", "op": "spot", "status": "done", "current": True},
                         {"id": "d1", "parent": "n2", "op": "spot", "status": "draft", "current": False}]}


def _ok(payload, status=200):
    return (status, json.dumps(payload).encode())


def test_schemas_and_lanes():
    for name in ("look_at_render", "try_edit", "finish_edit", "set_render_version"):
        assert _tool(name)["inputSchema"]["additionalProperties"] is False
    assert _tool("look_at_render")["annotations"]["readOnlyHint"] is True
    assert _tool("try_edit")["annotations"]["readOnlyHint"] is False
    assert "finish_edit" in _CONTROL_TOOLS and "try_edit" not in _CONTROL_TOOLS


def test_ok_result_single_image_and_text_unchanged():
    assert _ok_result(_McpImage(b"x", "image/jpeg", "L")) == {
        "content": [{"type": "image", "data": base64.b64encode(b"x").decode(), "mimeType": "image/jpeg"},
                    {"type": "text", "text": "L"}], "isError": False}
    assert _ok_result("hi") == {"content": [{"type": "text", "text": "hi"}], "isError": False}
    assert _ok_result([1, 2]) == {"content": [{"type": "text", "text": "[\n  1,\n  2\n]"}], "isError": False}


def test_look_returns_labelled_pictures_then_text():
    server, _, calls = _server({("POST", f"/api/renders/{R}/look"): _ok(_look("n2", 2))})
    views = ["panorama", {"yaw": 40, "pitch": -5, "fov": 70}]
    result = server.call_tool("look_at_render", {"render_id": R, "views": views})
    content = result["content"]
    assert [c["type"] for c in content] == ["image", "text", "image", "text", "text"]
    assert [content[1]["text"], content[3]["text"]] == ["panorama", "yaw 40 pitch -5 fov 70"]
    assert content[0]["data"] == B64
    assert "4096 x 2048" in content[4]["text"] and "n2 from n1, spot (current)" in content[4]["text"]
    assert "d1 from n2, spot (draft)" in content[4]["text"]
    assert _native(calls)[0]["body"] == {"views": views}


def test_try_edit_ready_gives_before_and_variations():
    state = {"edit_id": "e1", "render_id": R, "status": "ready", "done": 2, "total": 2, "parent_node_id": "n2",
             "target": {"kind": "spot", "yaw": 40, "pitch": -5, "fov": 40},
             "variations": [{"n": 1, "node_id": "d1", "seed": 7}, {"n": 2, "node_id": "d2", "seed": 8}]}
    server, _, calls = _server({("POST", "/api/agent-edits"): _ok(state),
                                ("POST", f"/api/renders/{R}/look"): _ok(_look("x"))})
    target = {"kind": "spot", "yaw": 40, "pitch": -5, "fov": 40}
    result = server.call_tool("try_edit", {"render_id": R, "edit_id": "e1", "target": target,
                                            "prompt": "a face", "variations": 2})
    assert "expected_current" in result["content"][0]["text"]  # no start without the version
    assert not any(c["path"] == "/api/agent-edits" for c in calls)
    result = server.call_tool("try_edit", {"render_id": R, "edit_id": "e1", "target": target,
                                            "prompt": "a face", "variations": 2, "expected_current": "n2"})
    texts = [c["text"] for c in result["content"] if c["type"] == "text"]
    assert texts[:3] == ["before", "variation 1", "variation 2"]
    assert "variation 2: seed 8, node_id d2" in texts[3] and "finish_edit" in texts[3]
    native = _native(calls)
    assert native[0]["body"] == {"render_id": R, "edit_id": "e1", "target": target, "prompt": "a face",
                                 "variations": 2, "expected_current": "n2", "wait_s": 25}
    looks = [c["body"] for c in native[1:]]
    assert [b["node_id"] for b in looks] == ["n2", "d1", "d2"]
    assert looks[0] == {"node_id": "n2", "views": [{"yaw": 40, "pitch": -5, "fov": 50.0}], "size": 768}


def test_try_edit_expected_current_partial_pictures_and_narrow_view():
    from hextile_client import HextileClientError
    state = {"edit_id": "e1", "render_id": R, "status": "ready", "parent_node_id": "n2",
             "error": "stopped after 1: busy", "target": {"kind": "spot", "yaw": 0, "pitch": 0, "fov": 5},
             "variations": [{"n": 1, "node_id": "d1", "seed": 7}, {"n": 2, "node_id": "d2", "seed": 8}]}
    server, _, calls = _server({("POST", "/api/agent-edits"): _ok(state),
                                ("POST", f"/api/renders/{R}/look"): _ok(_look("x"))})
    look = server.client.look_at_render

    def flaky(render_id, body):
        if body["node_id"] == "d2":
            raise HextileClientError("gone", status_code=404, kind="other")
        return look(render_id, body)

    server.client.look_at_render = flaky
    result = server.call_tool("try_edit", {"render_id": R, "edit_id": "e1", "target": state["target"],
                                            "prompt": "x", "expected_current": "n2"})
    texts = [c["text"] for c in result["content"] if c["type"] == "text"]
    assert result["isError"] is False and texts[:2] == ["before", "variation 1"]
    assert texts[2] == "variation 2: picture unavailable" and "stopped after 1: busy" in texts[3]
    native = _native(calls)
    assert native[0]["body"]["expected_current"] == "n2"
    assert native[1]["body"]["views"] == [{"yaw": 0, "pitch": 0, "fov": 10.0}]
    look_fov = _tool("look_at_render")["inputSchema"]["properties"]["views"]["items"]["oneOf"][1]
    assert (look_fov["properties"]["fov"]["minimum"], look_fov["properties"]["fov"]["maximum"]) == (10, 150)
    assert "expected_current" in _tool("try_edit")["inputSchema"]["properties"]


def test_try_edit_tile_view_and_non_ready_statuses():
    tile = {"edit_id": "e2", "render_id": R, "status": "ready", "parent_node_id": "n2",
            "target": {"kind": "tile", "yaw": 10, "pitch": 0, "face_index": 3, "face_yaw": 12.5, "face_pitch": 4},
            "variations": [{"n": 1, "node_id": "d1", "seed": 1}]}
    server, _, calls = _server({("POST", "/api/agent-edits"): _ok(tile),
                                ("POST", f"/api/renders/{R}/look"): _ok(_look("x"))})
    server.call_tool("try_edit", {"render_id": R, "edit_id": "e2"})
    assert _native(calls)[1]["body"]["views"] == [{"yaw": 12.5, "pitch": 4, "fov": 100}]

    for state, expect in (({"status": "rendering", "done": 1, "total": 3}, "1 of 3"),
                          ({"status": "busy", "busy_with": "render"}, "busy with render"),
                          ({"status": "failed", "error": "boom"}, "failed. boom")):
        server, _, _ = _server({("POST", "/api/agent-edits"): _ok({"edit_id": "e3", "render_id": R, **state})})
        result = server.call_tool("try_edit", {"render_id": R, "edit_id": "e3"})
        assert result["isError"] is False and expect in result["content"][0]["text"]


def test_finish_edit_and_set_render_version():
    kept = {"edit_id": "e1", "render_id": R, "status": "kept", "kept_node_id": "d1"}
    moved = {"edit_id": "e1", "render_id": R, "status": "ready", "error": "head_moved"}
    server, _, calls = _server({("POST", "/api/agent-edits/e1/finish"): _ok(kept)})
    text = server.call_tool("finish_edit", {"render_id": R, "edit_id": "e1", "action": "keep", "variation": 1})
    assert "d1 is now current" in text["content"][0]["text"]
    assert _native(calls)[0]["body"] == {"render_id": R, "action": "keep", "variation": 1}
    server, _, _ = _server({("POST", "/api/agent-edits/e1/finish"): _ok(moved)})
    text = server.call_tool("finish_edit", {"render_id": R, "edit_id": "e1", "action": "keep", "variation": 1})
    assert "head_moved" in text["content"][0]["text"] and "look again" in text["content"][0]["text"]

    server, _, calls = _server({("PATCH", f"/api/renders/{R}/head"): _ok({"ok": True})})
    result = server.call_tool("set_render_version", {"render_id": R, "node_id": "n1", "expected_current": "n2"})
    assert "n1 is now current" in result["content"][0]["text"]
    assert _native(calls)[0]["body"] == {"node_id": "n1", "expected_head_id": "n2"}
    server, _, _ = _server({("PATCH", f"/api/renders/{R}/head"): (409, b'{"detail":"Head moved"}')})
    result = server.call_tool("set_render_version", {"render_id": R, "node_id": "n1", "expected_current": "n9"})
    assert result["isError"] is False and "Look again" in result["content"][0]["text"]


def test_unknown_argument_refused():
    server, _, calls = _server({})
    result = server.call_tool("look_at_render", {"render_id": R, "views": ["panorama"], "force": True})
    assert result["isError"] is True and not _native(calls)


def test_preview_template_masks_returns_sheet_then_numbers():
    png = b"\x89PNG\r\n\x1a\nsheet"
    reply = {"image": base64.b64encode(png).decode(), "mime": "image/png", "kind": "inpaint", "tile_size": 128,
             "columns": 2, "tiles": [{"index": 0, "edge_max": 0.0, "coverage": 0.31},
                                     {"index": 1, "edge_max": 0.4, "coverage": 0.52}],
             "touching_edge": [1], "saved": {"overlap": 0.1}, "in_effect": {"overlap": 0.3}}
    server, _, calls = _server({("POST", "/api/templates/mask-sheet"): _ok(reply)})
    assert _tool("preview_template_masks")["annotations"]["readOnlyHint"] is True
    args = {"template": "Cube", "template_overrides": {"overlap": 0.3}, "kind": "inpaint"}
    content = server.call_tool("preview_template_masks", args)["content"]
    assert [c["type"] for c in content] == ["image", "text", "text"]
    assert base64.b64decode(content[0]["data"]) == png and content[0]["mimeType"] == "image/png"
    assert "Touching the edge (edge_max > 0.05): 1." in content[2]["text"]
    assert "1: 0.4/0.52" in content[2]["text"]
    assert _native(calls)[0]["body"] == args
    assert server.call_tool("preview_template_masks", {"template": "Cube", "views": []})["isError"] is True
