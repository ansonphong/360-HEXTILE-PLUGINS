"""import_image_as_render, make_depth_map and save_depth_map against fixture HTTP."""
import json

import jsonschema
import pytest

from test_app_settings_storage_mcp import _native, _payload, _server, _tool  # noqa: I001 - finds the server

import hextile_mcp
from hextile_client import Client, HextileClientError

U = "48b38aca-cd4b-44d1-9134-297034a68151"
ASK = {"path": "D:\\pictures\\dome.png", "request_id": U}
IMPORT = ("POST", "/api/renders/import-image")
NODE = "/api/renders/r1/nodes/n1"
GRAPH, JOB, DEPTH = ("GET", "/api/renders/r1/graph"), ("GET", f"{NODE}/depth/status"), ("GET", f"{NODE}/channels/resolved")
START, SAVE = ("POST", f"{NODE}/depth/generate"), ("POST", f"{NODE}/depth/save")


def _ok(payload):
    return 200, json.dumps(payload).encode()


def _refused(status, detail):
    return status, json.dumps({"detail": detail}).encode()


NONE, READY = _ok({"state": "none"}), _ok({"state": "direct", "source_node_id": "n1", "entry": {"id": "depth"}})


def _routes():
    return {GRAPH: _ok({"head": "n1", "nodes": []}), JOB: _ok({"state": "idle"}), DEPTH: NONE,
            START: _ok({"job_id": "j"})}


def _steps(server, routes, *steps):
    """Each wait moves the app one step on, without real time passing."""
    pending = list(steps)

    class Clock:
        @staticmethod
        def wait(_seconds):
            routes.update(pending.pop(0))
            return False

        @staticmethod
        def is_set():
            return False

    server._wait_shutdown = Clock


def _starts(calls):
    return sum(c["path"].endswith("/depth/generate") for c in _native(calls))


def test_import_sends_one_json_request_and_passes_the_reply_on():
    reply = {"render_id": "r1", "node_id": "n1", "already_imported": False}
    server, _, calls = _server({IMPORT: _ok(reply)})
    assert _payload(server.call_tool("import_image_as_render", ASK)) == reply
    assert [c["body"] for c in _native(calls)] == [ASK]


@pytest.mark.parametrize("answer,code", [
    ("down", "import_outcome_unknown"), ((500, b"boom"), "import_outcome_unknown"),
    ((200, b"not json"), "import_outcome_unknown"),
    (_refused(422, {"code": "file_not_found", "message": "No image file", "next_step": "Pass a path"}), "file_not_found"),
    (_refused(404, "Not Found"), "app_too_old"), (_refused(405, "Method Not Allowed"), "app_too_old"),
])
def test_import_refusals_and_lost_replies_say_what_to_do(answer, code):
    server, _, calls = _server({IMPORT: answer})
    result = server.call_tool("import_image_as_render", ASK)
    assert result["isError"] is True
    assert _payload(result)["code"] == code and _payload(result)["next_step"]
    assert sum(c["method"] == "POST" for c in _native(calls)) == 1  # never sent twice by itself


def test_depth_waits_for_a_busy_card_starts_once_and_reports_done():
    routes = _routes()
    routes[START] = _refused(409, "The GPU is busy. Wait for the current operation to finish.")
    server, _, calls = _server(routes)
    _steps(server, routes, {START: _ok({"job_id": "j"})}, {JOB: _ok({"state": "running", "stage_index": 2})},
           {JOB: _ok({"state": "done"}), DEPTH: READY})
    reply = _payload(server.call_tool("make_depth_map", {"render_id": "r1"}))
    assert (reply["state"], reply["made"], reply["node_id"], reply["depth_node_id"]) == ("done", True, "n1", "n1")
    assert _starts(calls) == 2  # the refused start and the real one


def test_depth_never_starts_a_second_job():
    server, _, calls = _server(_routes() | {DEPTH: READY})
    assert _payload(server.call_tool("make_depth_map", {"render_id": "r1"}))["made"] is False
    assert _starts(calls) == 0
    server, _, calls = _server(_routes() | {JOB: _ok({"state": "running"})})
    reply = _payload(server.call_tool("make_depth_map", {"render_id": "r1", "wait_s": 0}))
    assert reply["state"] == "running" and "again" in reply["next_step"]
    assert _starts(calls) == 0


def test_depth_tells_a_failure_now_and_tries_again_after_an_old_one():
    routes = _routes()
    server, _, _ = _server(routes)
    _steps(server, routes, {JOB: _ok({"state": "error", "error": "flat picture"})})
    failed = server.call_tool("make_depth_map", {"render_id": "r1"})
    assert failed["isError"] is True and _payload(failed)["code"] == "depth_failed"
    assert "flat picture" in _payload(failed)["error"]
    reply = _payload(server.call_tool("make_depth_map", {"render_id": "r1", "wait_s": 0}))
    assert (reply["state"], reply["previous_error"]) == ("running", "flat picture")


@pytest.mark.parametrize("answer,code", [
    (_refused(412, "DA-2 depth model is not installed."), "depth_model_missing"),
    (_refused(412, {"code": "snapshot_repair", "message": "Broken", "pipeline_id": "depth", "model_id": "da-2"}),
     "depth_model_missing"),
])
def test_depth_without_its_model_names_the_install(answer, code):
    server, _, _ = _server(_routes() | {START: answer})
    refused = _payload(server.call_tool("make_depth_map", {"render_id": "r1"}))
    assert refused["code"] == code and '"model_id":"da-2"' in refused["next_step"]


def test_depth_after_a_lost_reply_says_to_repeat_and_frees_the_wait():
    server, _, _ = _server(_routes() | {START: "down"})
    lost = _payload(server.call_tool("make_depth_map", {"render_id": "r1"}))
    assert lost["kind"] == "app_down" and "again" in lost["next_step"]
    assert server._wait_lock.acquire(blocking=False)


def test_save_uses_the_current_version_and_repeats_safely():
    server, _, calls = _server(_routes() | {SAVE: _ok({"path": "D:\\d.png", "already_saved": False})})
    server.call_tool("save_depth_map", {"render_id": "r1", "path": "D:\\d.png", "orientation": "near-bright"})
    assert _native(calls)[-1]["body"] == {"path": "D:\\d.png", "orientation": "near-bright"}
    server, _, _ = _server({SAVE: "down"})
    lost = _payload(server.call_tool("save_depth_map", {"render_id": "r1", "node_id": "n1", "path": "D:\\d.png"}))
    assert lost["code"] == "save_outcome_unknown" and "again" in lost["next_step"]


def test_a_render_node_needs_no_witness_for_a_shader_input(monkeypatch):
    digest = "sha256:" + "a" * 64
    node = {"kind": "render_node", "render_id": "r1", "node_id": "n1"}
    args = {"shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "w",
            "base": {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}}
    schema = next(row for row in hextile_mcp.SHADER_EXTENSION_TOOLS if row["name"] == "shader_stage_resource")["inputSchema"]
    client, sent = Client("http://127.0.0.1:9"), []

    def reply(_method, _path, body=None, **_kwargs):
        sent.append(body["source"])
        return {"schema": 1, "staged_token": "t", "frame_count": 1,
                "frames": [{"index": 0, "sha256": digest, "width": 2, "height": 1}]}

    monkeypatch.setattr(client, "request_json", reply)
    for source in (node, {**node, "artifact_witness": digest}):
        jsonschema.validate({**args, "source": source}, schema)
        client.stage_shader_resource({**args, "source": source})
        assert sent[-1] == source
    with pytest.raises(HextileClientError):
        client.stage_shader_resource({**args, "source": {"kind": "render_node", "render_id": "r1"}})


def test_schemas_lanes_and_closed_arguments():
    for name, args in (("import_image_as_render", ASK), ("make_depth_map", {"render_id": "r1"}),
                       ("save_depth_map", {"render_id": "r1", "path": "D:\\d.exr"})):
        tool = _tool(name)
        assert tool["annotations"] == {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True}
        jsonschema.validate(args, tool["inputSchema"])
        server, _, calls = _server({})
        assert server.call_tool(name, {**args, "extra": 1})["isError"] is True and _native(calls) == []
    assert "make_depth_map" in hextile_mcp._CONTROL_TOOLS  # its wait must not hold up other tools
    assert hextile_mcp.load_guide("import-and-depth")["kind"] == "tool"
