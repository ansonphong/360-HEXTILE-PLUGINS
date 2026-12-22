"""The five Convert tools through the real client and MCP dispatch (fixture HTTP)."""
import json
import urllib.error

import pytest

from test_app_settings_storage_mcp import _native, _payload, _server, _tool

SEQ = "seq_abc123"
RID = "convert_ab-123"
RID2 = "convert_cd-456"
RID3 = "convert_ef-789"
BASE = "/api/convert"
JPEG = b"\xff\xd8convert\xff\xd9"
NEW = ("inspect_sequence_convert", "preview_sequence_convert", "convert_sequence",
       "get_sequence_convert_requests", "stop_sequence_convert")


class _JpegResponse:
    def __init__(self, raw, content_type="image/jpeg", status=200):
        self.raw = raw
        self.status = status
        self.headers = {"Content-Type": content_type}

    def read(self, amt=-1):
        if amt is None or amt < 0:
            return self.raw
        return self.raw[:amt]

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None


def _json(value):
    return (200, json.dumps(value).encode())


def test_schemas_are_closed_and_annotated():
    for name in NEW:
        schema = _tool(name)["inputSchema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False
    for name in ("inspect_sequence_convert", "preview_sequence_convert", "get_sequence_convert_requests"):
        assert _tool(name)["annotations"]["readOnlyHint"] is True
    for name in ("convert_sequence", "stop_sequence_convert"):
        assert _tool(name)["annotations"]["readOnlyHint"] is False
    assert _tool("stop_sequence_convert")["annotations"]["destructiveHint"] is True
    assert _tool("convert_sequence")["annotations"]["destructiveHint"] is False
    assert _tool("convert_sequence")["annotations"]["idempotentHint"] is True
    pattern = _tool("convert_sequence")["inputSchema"]["properties"]["request_id"]["pattern"]
    import re
    assert re.fullmatch(pattern, "convert_ab-123") and not re.fullmatch(pattern, "short")


def test_inspect_route_and_body():
    reply = {"ready": True, "targets": ["equirectangular", "fulldome"], "settings": {"yaw": 0}}
    server, _, calls = _server({("POST", f"{BASE}/inspect"): _json(reply)})
    got = _payload(server.call_tool("inspect_sequence_convert", {
        "sequence_id": SEQ, "source_format": "equirectangular", "target": "fulldome",
        "frame_rate": {"num": 30, "den": 1}, "settings": {"yaw": 0}, "exact": True}))
    assert got == reply
    sent = _native(calls)
    assert [(c["method"], c["path"]) for c in sent] == [("POST", f"{BASE}/inspect")]
    assert sent[0]["body"] == {"sequence_id": SEQ, "source_format": "equirectangular", "target": "fulldome",
                               "frame_rate": {"num": 30, "den": 1}, "settings": {"yaw": 0}, "exact": True}


def _with_jpeg(server, client, calls, show_route=None):
    original = client._opener

    def opener(req, timeout=None):
        if req.get_method() == "POST" and req.full_url.endswith(f"{BASE}/picture"):
            body = json.loads(req.data)
            calls.append({"method": "POST", "path": f"{BASE}/picture", "query": "", "body": body})
            assert req.get_header("X-hextile-agent") == "mcp"
            return _JpegResponse(JPEG)
        if show_route is not None and req.get_method() == "POST" and req.full_url.endswith(f"{BASE}/show"):
            body = json.loads(req.data)
            calls.append({"method": "POST", "path": f"{BASE}/show", "query": "", "body": body})
            status, raw = show_route
            if status >= 400:
                raise urllib.error.HTTPError(req.full_url, status, "native", {}, __import__("io").BytesIO(raw))
            return _JpegResponse(raw, "application/json")
        return original(req, timeout)

    client._opener = opener


def test_preview_returns_image_and_show_posts_without_preview_keys():
    server, client, calls = _server({("POST", f"{BASE}/show"): _json({"shown": True})})
    _with_jpeg(server, client, calls, show_route=_json({"shown": True}))
    result = server.call_tool("preview_sequence_convert", {
        "sequence_id": SEQ, "target": "fulldome", "at_s": 1.5, "width": 512, "show": True})
    assert result["content"][0] == {"type": "image", "data": __import__("base64").b64encode(JPEG).decode(),
                                     "mimeType": "image/jpeg"}
    assert any(part.get("text") == "Shown in the app." for part in result["content"])
    sent = _native(calls)
    assert [(c["method"], c["path"]) for c in sent] == [("POST", f"{BASE}/picture"), ("POST", f"{BASE}/show")]
    assert sent[0]["body"] == {"sequence_id": SEQ, "target": "fulldome", "at_s": 1.5, "width": 512}
    assert sent[1]["body"] == {"sequence_id": SEQ, "target": "fulldome"}


def test_preview_show_refused_still_returns_picture_and_words():
    refusal = json.dumps({"detail": {"code": "watch_off", "message": "Watch is off.",
                                     "next": "Turn Watch on in the app."}}).encode()
    server, client, calls = _server({})
    _with_jpeg(server, client, calls, show_route=(409, refusal))
    result = server.call_tool("preview_sequence_convert", {
        "sequence_id": SEQ, "target": "fulldome", "show": True})
    assert result["content"][0]["type"] == "image"
    text = " ".join(part.get("text", "") for part in result["content"] if part.get("type") == "text")
    assert "Watch is off." in text and "Turn Watch on in the app." in text


def test_convert_route_and_same_request_id_twice():
    accepted = {"request_id": RID, "state": "queued"}
    server, _, calls = _server({("POST", f"{BASE}/requests"): _json(accepted)})
    args = {"sequence_id": SEQ, "target": "fulldome", "request_id": RID, "source_format": "equirectangular"}
    first = _payload(server.call_tool("convert_sequence", args))
    again = _payload(server.call_tool("convert_sequence", args))
    assert first == again == accepted
    sent = _native(calls)
    assert [(c["method"], c["path"]) for c in sent] == [("POST", f"{BASE}/requests"),
                                                         ("POST", f"{BASE}/requests")]
    assert sent[0]["body"] == sent[1]["body"] == {
        "sequence_id": SEQ, "target": "fulldome", "request_id": RID, "source_format": "equirectangular"}


def test_get_requests_three_ids_middle_unknown_and_short_rows():
    rows = [
        {"request_id": RID, "state": "running", "frames_done": 2, "frame_count": 10, "seconds_left": 4,
         "result_sequence_id": None, "code": None, "reason": None, "settings": {"yaw": 1}, "output": {}},
        {"request_id": RID2, "state": "unknown"},
        {"request_id": RID3, "state": "finished", "frames_done": 10, "frame_count": 10,
         "result_sequence_id": "seq_out", "settings": {}},
    ]
    server, _, calls = _server({("POST", f"{BASE}/requests/read"): _json({"project": "p1", "requests": rows})})
    got = _payload(server.call_tool("get_sequence_convert_requests", {"request_ids": [RID, RID2, RID3]}))
    assert got["project"] == "p1"
    assert [row["request_id"] for row in got["requests"]] == [RID, RID2, RID3]
    assert got["requests"][1] == {"request_id": RID2, "state": "unknown"}
    assert "settings" not in got["requests"][0] and "output" not in got["requests"][0]
    assert got["requests"][0]["frames_done"] == 2 and got["requests"][2]["result_sequence_id"] == "seq_out"
    assert _native(calls)[0]["body"] == {"request_ids": [RID, RID2, RID3]}

    full = _payload(server.call_tool("get_sequence_convert_requests",
                                     {"request_ids": [RID], "detail": True}))
    assert full["requests"][0]["settings"] == {"yaw": 1}
    assert _native(calls)[1]["body"] == {"request_ids": [RID], "detail": True}


def test_stop_route_and_body():
    server, _, calls = _server({("POST", f"{BASE}/requests/stop"): _json({"stopped": [RID]})})
    got = _payload(server.call_tool("stop_sequence_convert", {"request_ids": [RID]}))
    assert got == {"stopped": [RID]}
    sent = _native(calls)
    assert [(c["method"], c["path"]) for c in sent] == [("POST", f"{BASE}/requests/stop")]
    assert sent[0]["body"] == {"request_ids": [RID]}


def test_bad_request_id_refused_before_any_request():
    server, _, calls = _server({})
    response = server.call_tool("convert_sequence", {
        "sequence_id": SEQ, "target": "fulldome", "request_id": "short"})
    assert response["isError"] is True
    assert _payload(response)["code"] == "invalid_arguments"
    assert _native(calls) == []
    # The schema itself also refuses it.
    import jsonschema
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"sequence_id": SEQ, "target": "fulldome", "request_id": "short"},
                            _tool("convert_sequence")["inputSchema"])


def test_unknown_arguments_rejected_before_native_call():
    server, _, calls = _server({})
    assert server.call_tool("inspect_sequence_convert", {"sequence_id": SEQ, "bogus": 1})["isError"] is True
    assert _native(calls) == []
