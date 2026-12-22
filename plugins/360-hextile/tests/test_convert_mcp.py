"""The five Convert tools through the real client and MCP dispatch (fixture HTTP)."""
import base64
import io
import json
import urllib.error
from pathlib import Path

import jsonschema
import pytest

from test_app_settings_storage_mcp import _native, _payload, _Response, _server, _tool  # also puts mcp/ on the path
import hextile_mcp
from hextile_client import Client, HextileClientError

SEQ = "seq_abc123"
RID, RID2, RID3 = "convert_ab-123", "convert_cd-456", "convert_ef-789"
BASE = "/api/convert"
JPEG = b"\xff\xd8convert\xff\xd9"
NEW = ("inspect_sequence_convert", "preview_sequence_convert", "convert_sequence",
       "get_sequence_convert_requests", "stop_sequence_convert")
RUNNING = {"request_id": RID, "state": "running", "code": None, "reason": None, "frames_done": 2, "frame_count": 10,
           "sequence_id": SEQ, "source_name": "Temple", "target": "fulldome", "settings": {"yaw": 1.0},
           "output": {"size": 2048}, "place_in_line": None, "seconds_left": 4.0,
           "result_sequence_id": "seq_later", "result_exists": False, "created_at": "2026-12-22"}


def _json(value, status=200):
    return (status, json.dumps(value).encode())


def _refusal(code, message, following, status=409):
    return _json({"detail": {"code": code, "message": message, "next": following}}, status)


def test_schemas_are_closed_and_annotated():
    for name in NEW:
        assert _tool(name)["inputSchema"]["additionalProperties"] is False
    for name in ("inspect_sequence_convert", "preview_sequence_convert", "get_sequence_convert_requests"):
        assert _tool(name)["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    assert _tool("convert_sequence")["annotations"] == {
        "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True}
    assert _tool("stop_sequence_convert")["annotations"] == {
        "readOnlyHint": False, "destructiveHint": True, "idempotentHint": True}
    assert {"get_sequence_convert_requests", "stop_sequence_convert"} <= hextile_mcp._CONTROL_TOOLS


def test_arguments_and_choices_are_the_apps_own(monkeypatch):
    """The names, choices and ranges offered are exactly those of the sibling app's models and settings."""
    app = Path(__file__).resolve().parents[4] / "360-HEXTILE-APP"
    monkeypatch.syspath_prepend(str(app))
    from plugins.convert.backend import models, settings
    from backend.core.source_formats import SOURCE_FORMATS

    def properties(name):
        return _tool(name)["inputSchema"]["properties"]

    for name, model, own in (
            ("inspect_sequence_convert", models.InspectRequest, set()),
            ("preview_sequence_convert", models.PictureRequest, {"show"}),
            ("convert_sequence", models.ConvertRequest, set()),
            ("get_sequence_convert_requests", models.ReadRequest, {"detail"}),
            ("stop_sequence_convert", models.StopRequest, set())):
        assert set(properties(name)) - own == set(model.model_fields), name
    offered = properties("inspect_sequence_convert")
    assert set(offered["output"]["properties"]) == set(models.Output.model_fields)
    assert set(offered["shown"]["properties"]) == set(models.Shown.model_fields)
    assert offered["target"]["enum"] == list(settings.TARGETS)
    assert offered["source_format"]["enum"] == list(SOURCE_FORMATS)
    controls = offered["settings"]["properties"]
    assert set(controls) == {name for pair in settings.PAIRS.values() for name in pair}
    assert {name: (row["minimum"], row["maximum"]) for name, row in controls.items() if "minimum" in row} \
        == settings.RANGES
    assert controls["dome_type"]["enum"] == list(settings.DOME_TYPES)
    assert properties("convert_sequence")["request_id"]["pattern"] == models.REQUEST_ID_PATTERN
    assert _tool("create_video_sequence")["inputSchema"]["properties"]["source_format"]["enum"] == list(SOURCE_FORMATS)


def test_inspect_passes_the_question_and_the_reason_through():
    reply = {"project": "p1", "sequence_id": SEQ, "ready": False,
             "reason": {"code": "source_transfer_unsupported", "message": "HDR video can't be converted yet.",
                        "next": "Choose a video with standard colour."}}
    server, _, calls = _server({("POST", f"{BASE}/inspect"): _json(reply)})
    args = {"sequence_id": SEQ, "target": "fulldome", "settings": {"yaw": 0}, "shown": {"coverage": 220}, "exact": True}
    assert _payload(server.call_tool("inspect_sequence_convert", args)) == reply
    assert [(c["path"], c["body"]) for c in _native(calls)] == [(f"{BASE}/inspect", args)]


def _preview(show, args):
    """The preview call, its parts and the native requests. ``show`` is the app's answer to /show."""
    server, client, calls = _server({("POST", f"{BASE}/show"): show})
    plain = client._opener

    def opener(request, timeout=None):
        if request.full_url.endswith(f"{BASE}/picture"):
            calls.append({"path": f"{BASE}/picture", "body": json.loads(request.data)})
            return _Response(JPEG)
        return plain(request, timeout)

    client._opener = opener
    result = server.call_tool("preview_sequence_convert", {"sequence_id": SEQ, "target": "fulldome", **args})
    assert result["isError"] is False
    assert result["content"][0] == {"type": "image", "data": base64.b64encode(JPEG).decode(), "mimeType": "image/jpeg"}
    return result["content"], _native(calls)


def test_preview_returns_the_picture_and_can_show():
    content, sent = _preview(None, {"at_s": 1.5, "width": 512})
    assert len(content) == 2 and [c["path"] for c in sent] == [f"{BASE}/picture"]
    content, sent = _preview(_json({"sent": True, "project": "p1"}), {"at_s": 1.5, "width": 512, "show": True})
    assert json.loads(content[-1]["text"]) == {"sent": True, "project": "p1", "message": "Sent to the page."}
    assert [(c["path"], c["body"]) for c in sent] == [
        (f"{BASE}/picture", {"sequence_id": SEQ, "target": "fulldome", "at_s": 1.5, "width": 512}),
        (f"{BASE}/show", {"sequence_id": SEQ, "target": "fulldome"})]


@pytest.mark.parametrize("show", [
    _refusal("watch_off", "Watch is off, so the page does not follow.", "Turn Watch on in the app."), "down",
    (500, b"boom")])
def test_preview_keeps_the_picture_whatever_becomes_of_show(show):
    content, _sent = _preview(show, {"show": True})
    said = json.loads(content[-1]["text"])
    assert said["sent"] is False and said["message"]
    if isinstance(show, tuple) and show[0] == 409:
        assert said == {"sent": False, "code": "watch_off", "message": "Watch is off, so the page does not follow.",
                        "next": "Turn Watch on in the app."}


def test_preview_takes_a_time_sent_as_text():
    content, _sent = _preview(None, {"at_s": "1.5"})
    assert content[-1]["text"] == "The result at 1.5 s."


def test_a_sequence_that_does_not_exist_is_said_plainly():
    def opener(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 404, "", None, io.BytesIO(b'{"detail":"Sequence not found: seq_x"}'))
    with pytest.raises(HextileClientError, match="Sequence not found in the open project") as refused:
        Client(base_url="http://127.0.0.1:8000", opener=opener).get_sequence_summary("seq_x")
    assert refused.value.status_code == 404


def test_shortest_convert_and_the_same_id_twice():
    server, _, calls = _server({("POST", f"{BASE}/requests"): _json({"project": "p1", **RUNNING})})
    args = {"sequence_id": SEQ, "target": "fulldome", "request_id": RID}
    jsonschema.validate(args, _tool("convert_sequence")["inputSchema"])
    first, again = (_payload(server.call_tool("convert_sequence", args)) for _ in range(2))
    assert first == again and first["project"] == "p1" and first["settings"] == {"yaw": 1.0}
    assert [c["body"] for c in _native(calls)] == [args, args]


@pytest.mark.parametrize("tool,path,args", [
    ("convert_sequence", "requests", {"sequence_id": SEQ, "target": "fulldome", "request_id": RID}),
    ("stop_sequence_convert", "requests/stop", {"request_ids": [RID]}),
    ("get_sequence_convert_requests", "requests/read", {}),
    ("inspect_sequence_convert", "inspect", {"sequence_id": SEQ}),
])
def test_refusals_keep_the_apps_code_message_and_next(tool, path, args):
    server, _, _ = _server({("POST", f"{BASE}/{path}"): _refusal(
        "reading_source", "The video is still being read.", "Send the same request again.")})
    result = server.call_tool(tool, args)
    said = _payload(result)
    assert result["isError"] is True
    assert (said["code"], said["message"], said["next_step"]) == (
        "reading_source", "The video is still being read.", "Send the same request again.")


def test_a_refusal_that_names_next_step_keeps_it():
    server, _, _ = _server({("POST", f"{BASE}/inspect"): _json({"detail": {
        "code": "mcp_disabled", "message": "MCP access is disabled.", "next_step": "Enable MCP access in Settings."}}, 403)})
    said = _payload(server.call_tool("inspect_sequence_convert", {"sequence_id": SEQ}))
    assert said["next_step"] == "Enable MCP access in Settings."


def test_picture_refusal_keeps_the_apps_words():
    server, _, _ = _server({("POST", f"{BASE}/picture"): _refusal(
        "gpu_busy", "The GPU is busy.", "Try again in a moment.")})
    said = _payload(server.call_tool("preview_sequence_convert", {"sequence_id": SEQ, "target": "fulldome"}))
    assert (said["code"], said["message"], said["next_step"]) == (
        "gpu_busy", "The GPU is busy.", "Try again in a moment.")


def test_a_lost_reply_says_to_send_the_same_request_again():
    server, _, calls = _server({("POST", f"{BASE}/requests"): "down"})
    said = _payload(server.call_tool("convert_sequence", {"sequence_id": SEQ, "target": "fulldome", "request_id": RID}))
    assert said["code"] == "convert_outcome_unknown" and "same request_id" in said["next_step"]
    assert len(_native(calls)) == 1


def test_many_ids_with_one_unknown_give_short_rows_in_order():
    done = {**RUNNING, "request_id": RID3, "state": "finished", "frames_done": 10, "seconds_left": None,
            "result_sequence_id": "seq_out", "result_exists": True}
    unknown = {"request_id": RID2, "state": "unknown", "frames_done": 0, "result_exists": False, "settings": None}
    reply = {"project": "p1", "requests": [RUNNING, unknown, done]}
    server, _, calls = _server({("POST", f"{BASE}/requests/read"): _json(reply)})
    ids = [RID, RID2, RID3]
    got = _payload(server.call_tool("get_sequence_convert_requests", {"request_ids": ids, "wait_s": 25}))
    about = {"sequence_id": SEQ, "source_name": "Temple", "target": "fulldome"}
    assert got == {"project": "p1", "requests": [
        {"request_id": RID, "state": "running", **about, "frames_done": 2, "frame_count": 10, "seconds_left": 4.0},
        {"request_id": RID2, "state": "unknown"},
        {"request_id": RID3, "state": "finished", **about, "frames_done": 10, "frame_count": 10,
         "result_sequence_id": "seq_out"}]}
    assert _payload(server.call_tool("get_sequence_convert_requests", {"request_ids": ids, "detail": True})) == reply
    assert _payload(server.call_tool("get_sequence_convert_requests", {}))["project"] == "p1"
    # ``detail`` is this tool's own: the app's body is closed.
    assert [c["body"] for c in _native(calls)] == [{"request_ids": ids, "wait_s": 25}, {"request_ids": ids}, {}]


def test_only_one_read_waits_so_a_stop_finds_a_free_worker():
    server, _, calls = _server({("POST", f"{BASE}/requests/read"): _json({"project": "p1", "requests": []})})
    with server._wait_lock:
        server.call_tool("get_sequence_convert_requests", {"wait_s": 25})
    server.call_tool("get_sequence_convert_requests", {"wait_s": 25})
    assert [c["body"] for c in _native(calls)] == [{}, {"wait_s": 25}]


def test_stop_returns_short_rows():
    stopped = {**RUNNING, "state": "stopped", "code": "stopped", "reason": "Stopped; nothing was kept."}
    server, _, calls = _server({("POST", f"{BASE}/requests/stop"): _json({"project": "p1", "requests": [stopped]})})
    got = _payload(server.call_tool("stop_sequence_convert", {"request_ids": [RID]}))
    row = got["requests"][0]
    assert got["project"] == "p1" and row["reason"] == "Stopped; nothing was kept."
    assert row["result_exists"] is False and "result_sequence_id" not in row and "settings" not in row
    assert _native(calls)[0]["body"] == {"request_ids": [RID]}


@pytest.mark.parametrize("tool,args", [
    ("convert_sequence", {"sequence_id": SEQ, "target": "fulldome", "request_id": "short"}),
    ("convert_sequence", {"sequence_id": SEQ, "target": "fulldome"}),
    ("get_sequence_convert_requests", {"request_ids": [RID, "no spaces"]}),
    ("stop_sequence_convert", {}),
    ("inspect_sequence_convert", {"sequence_id": SEQ, "bogus": 1}),
])
def test_bad_ids_missing_and_unknown_arguments_send_nothing(tool, args):
    server, _, calls = _server({})
    result = server.call_tool(tool, args)
    assert result["isError"] is True and _payload(result)["code"] == "invalid_arguments"
    assert _native(calls) == []


def test_activity_names_the_sequence():
    for name in ("inspect_sequence_convert", "preview_sequence_convert", "convert_sequence"):
        assert hextile_mcp._activity_subject(name, {"sequence_id": SEQ}) == {"kind": "sequence", "id": SEQ}


def test_get_sequence_returns_a_conversions_settings():
    settings = {"source_format": "equirectangular", "target": "fulldome", "coverage": 180.0, "output": {"size": 2048}}
    made_by = {"pipeline": "convert", "version": 1, "request_id": RID, "settings": settings,
               "sources": [{"role": "source", "pointer": {"sequence_id": SEQ}, "token": "t"}]}
    out = Client._sequence_public_fields({"sequence_id": "seq_out", "made_by": made_by})
    assert out["made_by"] == {"pipeline": "convert", "request_id": RID, "sources": [{"sequence_id": SEQ}],
                              "settings": settings}
