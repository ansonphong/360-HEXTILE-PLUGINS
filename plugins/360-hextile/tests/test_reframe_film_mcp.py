"""The eight Reframe tools through the real client and MCP dispatch (fixture HTTP)."""
import base64
import json
import urllib.error

import pytest

from test_app_settings_storage_mcp import _native, _payload, _server, _tool

SEQ = "seq_abc123"
RID = "11111111-1111-4111-8111-111111111111"
RID2 = "22222222-2222-4222-8222-222222222222"
BASE = "/api/reframe"
JPEG = b"\xff\xd8film\xff\xd9"
B64 = base64.b64encode(JPEG).decode()
NEW = ("create_reframe_sequence", "get_reframe_sequence", "edit_reframe_sequence", "look_at_reframe",
       "preflight_reframe_render", "render_reframe", "get_reframe_render", "cancel_reframe_render")
SOURCE = {"render_id": "render-1", "node_id": "n1"}


def _json(value):
    return (200, json.dumps(value).encode())


def test_schemas_are_closed_and_annotated():
    for name in NEW:
        schema = _tool(name)["inputSchema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False
    for name in ("get_reframe_sequence", "look_at_reframe", "preflight_reframe_render", "get_reframe_render"):
        assert _tool(name)["annotations"]["readOnlyHint"] is True
    for name in ("create_reframe_sequence", "edit_reframe_sequence", "render_reframe", "cancel_reframe_render"):
        assert _tool(name)["annotations"]["readOnlyHint"] is False
    assert _tool("cancel_reframe_render")["annotations"]["destructiveHint"] is True
    assert _tool("render_reframe")["annotations"]["destructiveHint"] is False


def test_create_get_edit_routes_and_bodies():
    server, _, calls = _server({
        ("POST", f"{BASE}/sequences"): _json({"sequence_id": SEQ, "revision": 0}),
        ("GET", f"{BASE}/sequences/{SEQ}", ""): _json({"reframe": [{"id": "cam1"}], "source": SOURCE,
                                                       "source_token": "tok"}),
        ("GET", f"{BASE}/sequences/{SEQ}", "camera_id=cam1&cursor=c1&from=0&to=3%2F2"):
            _json({"sequence_id": SEQ, "revision": 0, "complete": False, "next_cursor": "c2",
                   "source_token": "tok"}),
        ("POST", f"{BASE}/sequences/{SEQ}/edits"): _json({"revision": 1, "changed": [], "undo": []}),
    })
    created = _payload(server.call_tool("create_reframe_sequence",
                                        {"request_id": RID, "source": SOURCE, "name": "Tour", "retry": False}))
    assert created == {"sequence_id": SEQ, "revision": 0, "camera_ids": ["cam1"], "source": SOURCE,
                       "source_token": "tok"}
    read = _payload(server.call_tool("get_reframe_sequence", {
        "sequence_id": SEQ, "camera_id": "cam1", "cursor": "c1", "from": "0", "to": "3/2"}))
    assert read["next_cursor"] == "c2" and read["source_token"] == "tok"
    edit = {"op": "key", "camera": "cam1", "lane": "pan", "time": "0", "value": 10}
    assert _payload(server.call_tool("edit_reframe_sequence", {
        "sequence_id": SEQ, "base_revision": 0, "request_id": RID2, "edits": [edit]}))["revision"] == 1
    sent = _native(calls)
    assert [(c["method"], c["path"]) for c in sent] == [
        ("POST", f"{BASE}/sequences"), ("GET", f"{BASE}/sequences/{SEQ}"), ("GET", f"{BASE}/sequences/{SEQ}"),
        ("POST", f"{BASE}/sequences/{SEQ}/edits")]
    assert sent[0]["body"] == {"source": SOURCE, "name": "Tour", "request_id": RID, "retry": False}
    assert sent[3]["body"] == {"edits": [edit], "request_id": RID2, "base_revision": 0}


def test_look_moments_images_and_cursor_continuation():
    first = {"sequence_id": SEQ, "camera_id": "cam1", "revision": 2, "source_token": "tok", "view": "camera",
             "moments": [{"camera_id": "cam1", "time": "0", "pose": {"pan": 1, "tilt": 0, "roll": 0, "fov": 90},
                          "image": B64}, {"camera_id": "cam1", "time": "1", "pose": {}}],
             "moves": [{"degrees": 10, "seconds": 1}], "next_cursor": "cur1", "images_capped": True}
    last = {**first, "moments": [], "moves": [], "next_cursor": None, "images_capped": False}
    replies = iter([first, last])
    server, client, calls = _server({("POST", f"{BASE}/sequences/{SEQ}/look"): _json(first)})
    original = client._opener

    def opener(req, timeout=None):
        if req.full_url.endswith("/look"):
            body = _json(next(replies))
            calls.append({"method": "POST", "path": f"{BASE}/sequences/{SEQ}/look", "query": "",
                          "body": json.loads(req.data)})
            assert req.get_header("X-hextile-agent") == "mcp"
            from test_app_settings_storage_mcp import _Response
            return _Response(body[1])
        return original(req, timeout)

    client._opener = opener
    result = server.call_tool("look_at_reframe", {"sequence_id": SEQ, "times": ["0", "1"]})
    assert result["content"][0] == {"type": "image", "data": B64, "mimeType": "image/jpeg"}
    assert result["content"][1]["text"].startswith("t=0 pan 1")
    text = json.loads(result["content"][2]["text"])
    assert text["next_cursor"] == "cur1" and "image" not in text["moments"][0] and text["images_capped"] is True
    more = server.call_tool("look_at_reframe", {"sequence_id": SEQ, "cursor": "cur1"})
    assert json.loads(more["content"][0]["text"])["next_cursor"] is None
    bodies = [c["body"] for c in _native(calls)]
    assert bodies[0] == {"times": ["0", "1"], "view": "camera"}
    assert bodies[1] == {"cursor": "cur1", "view": "camera"}


def test_look_panorama_maps_view_and_sends_images():
    reply = {"sequence_id": SEQ, "view": "panorama", "moments": [], "moves": [], "next_cursor": None,
             "images": [B64]}
    server, _, calls = _server({("POST", f"{BASE}/sequences/{SEQ}/look"): _json(reply)})
    result = server.call_tool("look_at_reframe", {"sequence_id": SEQ, "view": "panorama", "at": "1/2"})
    assert result["content"][0]["type"] == "image"
    assert _native(calls)[0]["body"] == {"at": "1/2", "view": "panorama"}


def test_preflight_render_status_cancel_routes():
    pre = {"preflight_id": "pf1", "expires_in_s": 600, "width": 640, "height": 360, "frame_count": 48,
           "estimate_bytes": 1234, "soft": [{"time": "1"}]}
    started = {"request_id": RID, "result_sequence_id": "result1", "frame_count": 48, "state": "queued"}
    status = {"request_id": RID, "state": "running", "done": 3}
    server, _, calls = _server({
        ("POST", f"{BASE}/renders/preflight"): _json(pre),
        ("POST", f"{BASE}/renders"): _json(started),
        ("GET", f"{BASE}/renders/{RID}"): _json(status),
        ("POST", f"{BASE}/renders/{RID}/cancel"): _json({**status, "state": "cancelled"}),
    })
    got = _payload(server.call_tool("preflight_reframe_render", {
        "sequence_id": SEQ, "camera_id": "cam1", "format": "mp4", "revision": 2, "source_token": "tok",
        "width": 640}))
    assert got["frames"] == 48 and got["estimated_bytes"] == 1234 and got["can_start"] is True
    assert got["refusals"] == [] and got["soft"] == [{"time": "1"}] and "free_bytes" not in got
    assert _payload(server.call_tool("render_reframe", {"preflight_id": "pf1", "request_id": RID})) == started
    assert _payload(server.call_tool("get_reframe_render", {"request_id": RID}))["state"] == "running"
    assert _payload(server.call_tool("cancel_reframe_render", {"request_id": RID}))["state"] == "cancelled"
    sent = _native(calls)
    assert [(c["method"], c["path"]) for c in sent] == [
        ("POST", f"{BASE}/renders/preflight"), ("POST", f"{BASE}/renders"),
        ("GET", f"{BASE}/renders/{RID}"), ("POST", f"{BASE}/renders/{RID}/cancel")]
    assert sent[0]["body"] == {"sequence_id": SEQ, "camera_id": "cam1", "format": "mp4", "revision": 2,
                               "source_token": "tok", "width": 640}
    assert sent[1]["body"] == {"preflight_id": "pf1", "request_id": RID}


def test_same_request_id_retry_sends_the_same_id_and_returns_first_answer():
    started = {"request_id": RID, "result_sequence_id": "result1", "frame_count": 48, "state": "queued"}
    server, _, calls = _server({("POST", f"{BASE}/renders"): _json(started)})
    first = _payload(server.call_tool("render_reframe", {"preflight_id": "pf1", "request_id": RID}))
    again = _payload(server.call_tool("render_reframe", {"preflight_id": "pf1", "request_id": RID, "retry": True}))
    assert first == again == started
    assert [c["body"]["request_id"] for c in _native(calls)] == [RID, RID]
    assert _native(calls)[1]["body"]["retry"] is True


@pytest.mark.parametrize("status,detail", [
    (402, {"code": "license_required", "message": "Keyframes need Pro.", "next": "Upgrade."}),
    (409, {"code": "revision_moved", "message": "Moved.", "next": "Look again.", "revision": 5}),
    (409, {"code": "source_changed", "message": "Changed.", "next": "Preflight again."}),
])
def test_refusals_pass_through_unchanged(status, detail):
    server, _, calls = _server({("POST", f"{BASE}/sequences/{SEQ}/edits"):
                                (status, json.dumps({"detail": detail}).encode())})
    response = server.call_tool("edit_reframe_sequence", {
        "sequence_id": SEQ, "base_revision": 1, "request_id": RID, "edits": [{"op": "key"}]})
    assert response["isError"] is True
    error = _payload(response)
    assert error["status_code"] == status and error["code"] == detail["code"]
    assert error["receipt"]["detail"] == detail
    assert len(_native(calls)) == 1


@pytest.mark.parametrize("name,args,recovery", [
    ("create_reframe_sequence", {"request_id": RID, "source": SOURCE}, "retry true"),
    ("edit_reframe_sequence", {"sequence_id": SEQ, "base_revision": 0, "request_id": RID, "edits": [{"op": "x"}]},
     "retry true"),
    ("render_reframe", {"preflight_id": "pf1", "request_id": RID}, "get_reframe_render"),
    ("cancel_reframe_render", {"request_id": RID}, "get_reframe_render"),
])
def test_lost_reply_is_outcome_unknown_with_recovery(name, args, recovery):
    routes = {("POST", f"{BASE}/sequences"): "down", ("POST", f"{BASE}/renders"): "down",
              ("POST", f"{BASE}/sequences/{SEQ}/edits"): "down", ("POST", f"{BASE}/renders/{RID}/cancel"): "down"}
    server, _, _ = _server(routes)
    error = _payload(server.call_tool(name, args))
    assert error["kind"].endswith("_outcome_unknown") and recovery in error["next_step"]


def test_unknown_arguments_rejected_before_native_call():
    server, _, calls = _server({})
    assert server.call_tool("get_reframe_render", {"request_id": RID, "extra": 1})["isError"] is True
    assert server.call_tool("look_at_reframe", {"sequence_id": SEQ, "view": "camera", "bogus": 1})["isError"] is True
    assert _native(calls) == []


def test_create_merges_one_read_and_survives_a_failed_read():
    view = {"sequence_id": SEQ, "revision": 0, "reframe": [{"id": "cam1"}, {"id": "cam2"}],
            "source": SOURCE, "source_token": "tok", "can_key": True}
    created = {"sequence_id": SEQ, "revision": 0}
    server, _, calls = _server({("POST", f"{BASE}/sequences"): _json(created),
                                ("GET", f"{BASE}/sequences/{SEQ}"): _json(view)})
    got = _payload(server.call_tool("create_reframe_sequence", {"request_id": RID, "source": SOURCE}))
    assert got == {**created, "camera_ids": ["cam1", "cam2"], "source": SOURCE, "source_token": "tok",
                   "can_key": True}
    assert [c["method"] for c in _native(calls)] == ["POST", "GET"]
    server, _, _ = _server({("POST", f"{BASE}/sequences"): _json(created),
                            ("GET", f"{BASE}/sequences/{SEQ}"): "down"})
    result = server.call_tool("create_reframe_sequence", {"request_id": RID, "source": SOURCE})
    assert result["isError"] is False
    got = _payload(result)
    assert got["sequence_id"] == SEQ and "get_reframe_sequence" in got["note"]


def test_native_names_annotations_and_request_id_pattern():
    props = _tool("edit_reframe_sequence")["inputSchema"]["properties"]
    assert "base_revision" in props and "revision" not in props
    assert _tool("look_at_reframe")["inputSchema"]["properties"]["view"]["default"] == "camera"
    assert _tool("edit_reframe_sequence")["annotations"]["destructiveHint"] is True
    for name in ("create_reframe_sequence", "edit_reframe_sequence", "render_reframe", "cancel_reframe_render"):
        assert _tool(name)["annotations"]["idempotentHint"] is True
    import re
    for name in ("render_reframe", "get_reframe_render", "cancel_reframe_render"):
        pattern = _tool(name)["inputSchema"]["properties"]["request_id"]["pattern"]
        assert re.fullmatch(pattern, "render_ab-12") and not re.fullmatch(pattern, "short")


def test_preflight_forwards_encode_and_jpg_quality():
    server, _, calls = _server({("POST", f"{BASE}/renders/preflight"): _json({"frame_count": 2, "estimate_bytes": 5})})
    server.call_tool("preflight_reframe_render", {
        "sequence_id": SEQ, "camera_id": "cam1", "format": "jpg", "revision": 1, "source_token": "t",
        "encode": {"crf": 20}, "jpg_quality": 80})
    assert _native(calls)[0]["body"]["encode"] == {"crf": 20}
    assert _native(calls)[0]["body"]["jpg_quality"] == 80


def test_long_conflict_body_keeps_structure():
    detail = {"code": "revision_moved", "message": "Moved.", "next": "Read again.", "revision": 7,
              "changed": [{"camera_id": "cam1", "time": str(n)} for n in range(120)]}
    raw = json.dumps({"detail": detail}).encode()
    assert len(raw) > 800
    server, _, _ = _server({("POST", f"{BASE}/sequences/{SEQ}/edits"): (409, raw)})
    error = _payload(server.call_tool("edit_reframe_sequence", {
        "sequence_id": SEQ, "base_revision": 1, "request_id": RID, "edits": [{"op": "key"}]}))
    assert error["receipt"]["detail"] == detail


@pytest.mark.parametrize("body", [b"Internal Server Error", json.dumps({"detail": "boom"}).encode()])
def test_untyped_500_on_write_is_outcome_unknown(body):
    server, _, _ = _server({("POST", f"{BASE}/renders"): (500, body)})
    error = _payload(server.call_tool("render_reframe", {"preflight_id": "pf1", "request_id": RID}))
    assert error["kind"] == "reframe_render_outcome_unknown" and "retry true" in error["next_step"]
    typed = json.dumps({"detail": {"code": "disk_full", "message": "No space", "next": "Free space."}}).encode()
    server, _, _ = _server({("POST", f"{BASE}/renders"): (507, typed)})
    assert _payload(server.call_tool("render_reframe", {"preflight_id": "pf1", "request_id": RID}))["code"] == "disk_full"
