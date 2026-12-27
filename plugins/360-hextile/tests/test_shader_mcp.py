"""Shader MCP tools use the named v2 doors and bounded receipts."""

from __future__ import annotations

import json
import base64
import ast
import http.client
import hashlib
import importlib.util
import io
import re
import asyncio
import urllib.error
import urllib.parse
from copy import deepcopy

import jsonschema
import sys
from pathlib import Path, PurePosixPath
from typing import Any
from unittest import mock
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

from hextile_client import Client, HextileClientError, _valid_input_row  # noqa: E402
from hextile_mcp import TOOLS, HextileMcpServer  # noqa: E402


def _schema(name: str) -> dict[str, Any]:
    return next(tool for tool in TOOLS if tool["name"] == name)


def test_list_runs_pages_in_app_order_and_rejects_bad_cursors() -> None:
    rows = [{"render_id": str(index)} for index in range(43)]

    class FakeClient:
        def list_runs(self, lifecycle_status):
            assert lifecycle_status in {"active", "archived"}
            return {"success": True, "message": "OK", "data": {"renders": rows}}

    server = HextileMcpServer(client=FakeClient())
    schema = _schema("list_runs")
    assert schema["inputSchema"]["properties"]["limit"]["default"] == 20
    assert "pass next_cursor as cursor" in schema["description"]
    tool_reply = server.call_tool("list_runs", {})
    assert tool_reply["isError"] is False
    tool_data = json.loads(tool_reply["content"][0]["text"])["data"]
    assert len(tool_data["renders"]) == 20 and isinstance(tool_data["next_cursor"], str)
    pages = []
    cursor = None
    while True:
        result = server._list_runs({"cursor": cursor} if cursor else {})
        assert result["success"] is True and result["message"] == "OK"
        assert result["data"]["total"] == 43
        assert len(result["data"]["renders"]) <= 20
        pages.extend(result["data"]["renders"])
        cursor = result["data"]["next_cursor"]
        if cursor is None:
            break
    assert pages == rows
    assert len(server._list_runs({"limit": 7})["data"]["renders"]) == 7
    first_cursor = server._list_runs({})["data"]["next_cursor"]
    for arguments in ({"cursor": "bad"}, {"lifecycle_status": "archived", "cursor": first_cursor}):
        with pytest.raises(HextileClientError) as caught:
            server._list_runs(arguments)
        assert caught.value.status_code == 422
        assert caught.value.code == "invalid_cursor"
        assert caught.value.next_step == "Call list_runs without cursor."
    refused = server.call_tool("list_runs", {"cursor": "bad"})
    refusal = json.loads(refused["content"][0]["text"])
    assert refused["isError"] is True
    assert refusal["code"] == "invalid_cursor" and refusal["message"] == refusal["error"]
    assert refusal["next_step"] == "Call list_runs without cursor."
    for limit in (0, True, 101):
        with pytest.raises(HextileClientError) as caught:
            server._list_runs({"limit": limit})
        assert caught.value.code == "invalid_arguments"
    page_one = server._list_runs({})["data"]
    rows.insert(0, {"render_id": "new"})
    page_two = server._list_runs({"cursor": page_one["next_cursor"]})["data"]
    assert page_one["renders"] + page_two["renders"] == rows[1:41]
    del rows[rows.index(page_two["renders"][-1])]
    with pytest.raises(HextileClientError) as caught:
        server._list_runs({"cursor": page_two["next_cursor"]})
    assert caught.value.code == "invalid_cursor"
    assert caught.value.next_step == "Call list_runs without cursor to start again."


@pytest.mark.parametrize("tool,args,code,named,next_step", [
    ("shader_get_asset_state", {"shader_id": "x"}, "invalid_arguments",
     ("missing project_context_witness, shader", "unknown shader_id"), "shader_list_assets"),
    ("get_shader_parameters", {"shader_id": "x"}, "invalid_arguments",
     ("unknown shader_id",), "takes no shader_id"),
    ("get_shader_parameters", {"page": 1}, "invalid_arguments",
     ("unknown page",), "Pass only cursor and limit (1 to 64)."),
    ("shader_get_output_job", {"job_id": "x"}, "invalid_arguments",
     ("missing profile", "project_context_witness", "request_id", "shader", "unknown job_id"),
     "shader_export_still"),
    ("shader_export_still", {"shader_id": "x"}, "invalid_arguments",
     ("missing base, preflight_request_id, profile, project_context_witness, request_id, shader",
      "unknown shader_id"),
     "shader_preflight_still_export"),
    ("get_fractal_context", {}, "fractal_unavailable", (), "Do not poll"),
    ("get_cache_buckets", {"unexpected": 1}, "invalid_arguments", ("unknown unexpected",),
     "Remove unknown keys"),
    ("get_processor_schema", {"unexpected": 1}, "invalid_arguments",
     ("missing pipeline_id; unknown unexpected",), "Remove unknown keys"),
    ("get_cache_buckets", {**{f"k{i}": 1 for i in range(9)}, "bad-key": 1, "x" * 80: 1}, "invalid_arguments",
     ("unknown k0, k1, k2, k3, k4, k5, k6, k7, 3 more",), "Remove unknown keys"),
])
def test_a8_refusals_explain_recovery(tool, args, code, named, next_step, monkeypatch) -> None:
    client = Client(opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError("unexpected HTTP")))
    if tool == "get_fractal_context":
        monkeypatch.setattr(client, "get_json", lambda *a, **k: {})
    server = HextileMcpServer(client=client)
    result = server.call_tool(tool, args)
    assert result["isError"] is True
    payload = json.loads(result["content"][0]["text"])
    assert payload["code"] == code
    assert payload["message"] == payload["error"]
    assert next_step in payload["next_step"]
    for field in named:
        assert field in payload["message"]
    assert {"ok", "error", "kind", "status_code"} <= payload.keys()
    if tool == "get_fractal_context":
        assert payload["receipt"] == {"code": "fractal_unavailable"}


@pytest.mark.parametrize("tool", ["shader_get_asset_state", "shader_get_output_job", "shader_export_still"])
def test_shader_refusals_bound_echoed_key_names(tool) -> None:
    client = Client(opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError("unexpected HTTP")))
    payload = json.loads(HextileMcpServer(client=client).call_tool(
        tool, {"shader_id": "x", "y" * 80: 1, "bad-key": 1})["content"][0]["text"])
    assert payload["code"] == "invalid_arguments"
    assert "y" * 64 in payload["message"] and "y" * 65 not in payload["message"]
    assert "bad-key" not in payload["message"] and "1 more" in payload["message"]


def test_output_job_wait_stops_on_terminal_state_without_leaking_wait_s(monkeypatch) -> None:
    import hextile_mcp

    now = [0.0]
    notifications = []
    seen = []

    class Event:
        def is_set(self):
            return False

        def wait(self, seconds):
            now[0] += seconds
            return False

    class FakeClient:
        def get_shader_output_job(self, args, timeout=None):
            seen.append(dict(args))
            return {"state": "processing" if len(seen) == 1 else "completed",
                    "job": {"state": "processing" if len(seen) == 1 else "completed"}}

    server = HextileMcpServer(client=FakeClient(), notify=notifications.append)
    server._wait_shutdown = Event()
    server._wait_progress.token = "progress-1"
    monkeypatch.setattr(hextile_mcp, "time", SimpleNamespace(monotonic=lambda: now[0]))
    args = {"request_id": "request-1", "wait_s": 25}
    result = server._shader_get_output_job(args)
    assert result["state"] == "completed" and result["waited_s"] == 1
    assert seen == [{"request_id": "request-1"}] * 2
    assert len(notifications) == 1
    assert notifications[0]["params"]["progressToken"] == "progress-1"
    assert notifications[0]["params"]["message"] == "completed"
    assert args["wait_s"] == 25
    for unknown in (None, "future_native_state"):
        server.client.get_shader_output_job = lambda _args, timeout=None: {"state": unknown}
        result = server._shader_get_output_job(args)
        assert result["state"] == unknown and result["waited_s"] == 0
        assert len(notifications) == 1
    for bad in (-1, 26, 1.5, "1", True):
        with pytest.raises(HextileClientError) as error:
            server._shader_get_output_job({**args, "wait_s": bad})
        assert error.value.status_code == 422
    assert len(seen) == 2

    def refused(_args, timeout=None):
        raise HextileClientError("output job refused", status_code=409, kind="http")

    server.client.get_shader_output_job = refused
    with pytest.raises(HextileClientError) as error:
        server._shader_get_output_job(args)
    assert error.value.status_code == 409 and now[0] == 1


def _inspector_capabilities():
    return {"native_render": {"contract": "native-render/1", "stills": {}, "sequences": {},
                              "shader_preview": {"profile": "shader-export-preview/2"}}}


def _inspector_ready(request_id):
    digest = "sha256:" + "a" * 64
    return {"request_id": request_id, "state": "ready", "status": "completed", "progress": None, "error": None,
        "width": 2048, "height": 1024, "stride": 6144, "size": 2048 * 1024 * 3,
        "sha256": digest, "format": "rgb8-srgb-top-origin", "profile": "shader-export-preview/2",
        "mode": "still", "supersampling": 1.5, "physical_width": 3072, "physical_height": 1536,
        "index": 0, "time": "0/1", "frame_rate": {"num": 24, "den": 1}, "sample": None,
        "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
        "document_hash": digest, "source_hash": digest, "resource_manifest_hash": None}


def test_sequence_input_capture_is_typed_private_and_recovers_original_ticket(monkeypatch):
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tool = next(row for row in SHADER_EXTENSION_TOOLS if row['name'] == 'shader_capture_sequence_input')
    digest = 'sha256:' + 'a' * 64
    request_id = '7e720fa5-192b-47da-a705-ab3b5ddc979e'
    owner = {'request_id': request_id, 'shader': {'origin': 'user', 'shaderId': 'aurora'},
        'project_context_witness': 'w', 'studio_surface_id': 'surface', 'expected_edit_sequence': 1,
        'base': {'kind': 'saved', 'working_revision': 1, 'document_hash': digest, 'source_hash': digest}}
    jsonschema.validate(owner, tool['inputSchema'])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**owner, 'input_sample': {}}, tool['inputSchema'])
    calls = []
    native = {'contract': 'native-render/1', 'stills': {}, 'sequences': {'shader': {
        'input_snapshot': {'contract': 'shader-sequence-input/1'}}}}
    client = Client()
    monkeypatch.setattr(client, 'get_capabilities', lambda: {'native_render': native})
    def post(method, path, body=None, **kwargs):
        calls.append((method, path, body))
        return {'request_id': request_id, 'state': 'pending'}
    monkeypatch.setattr(client, 'request_json', post)
    assert client.capture_shader_sequence_input(owner) == {'request_id': request_id, 'state': 'pending'}
    assert calls == [('POST', '/api/shaders/agent-operations/output/sequence-input', owner)]
    for result in ({'request_id': request_id, 'state': 'pending', 'input_sample': {}},
                   {'request_id': 'different', 'state': 'pending'}):
        monkeypatch.setattr(client, 'request_json', lambda *a, row=result, **kw: row)
        with pytest.raises(HextileClientError) as unknown:
            client.capture_shader_sequence_input(owner)
        assert unknown.value.kind == 'shader_output_outcome_unknown'
        assert unknown.value.receipt['request_id'] == request_id
    for malformed in ({}, {'shader': []}, {'shader': {'input_snapshot': []}}):
        monkeypatch.setattr(client, 'get_capabilities', lambda: {'native_render': {**native, 'sequences': malformed}})
        with pytest.raises(HextileClientError) as refused:
            client.capture_shader_sequence_input(owner)
        assert refused.value.status_code == 501


def test_shader_output_extensions_use_closed_profiles_and_image_block(monkeypatch) -> None:
    # The MCP host may be Linux while the APP owns Windows-native paths.
    monkeypatch.setattr("hextile_client.Path", PurePosixPath)
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    descriptor = lambda name: next(item for item in SHADER_EXTENSION_TOOLS if item["name"] == name)
    names = {item["name"] for item in SHADER_EXTENSION_TOOLS}
    expected = {"shader_request_preview", "shader_get_preview", "shader_release_preview",
                "shader_preflight_still_export", "shader_export_still", "shader_get_output_job",
                "shader_stop_output_job", "shader_export_bundle", "shader_export_to_project"}
    assert expected <= names
    shader = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "a" * 64
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    owner = {"request_id": request_id, "shader": shader, "project_context_witness": "w",
             "base": {"kind": "saved", "working_revision": 1,
                      "document_hash": digest, "source_hash": digest},
             "studio_surface_id": "surface", "expected_edit_sequence": 1}
    preview = {**owner, "mode": "still", "width": 2048, "height": 1024,
               "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0}}
    jsonschema.validate(preview, descriptor("shader_request_preview")["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**preview, "output": {**preview["output"], "path": "C:/pixels.png"}},
                            descriptor("shader_request_preview")["inputSchema"])
    still = {**owner, "profile": "shader-linear-rgba-exr/1",
             "output": {"width": 2048, "height": 1024, "output_path": "D:/Temp/test.exr"}}
    jsonschema.validate(still, descriptor("shader_preflight_still_export")["inputSchema"])
    jsonschema.validate({key: value for key, value in still.items() if key != "output"} |
                        {"preflight_request_id": request_id},
                        descriptor("shader_export_still")["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({key: value for key, value in still.items() if key not in {"output", "profile"}} |
                            {"preflight_request_id": request_id},
                            descriptor("shader_export_still")["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**still, "destination": "C:/pixels.exr"},
                            descriptor("shader_preflight_still_export")["inputSchema"])
    calls = []
    client = Client(opener=lambda *_a, **_k: pytest.fail("request_json is injected"))
    monkeypatch.setattr(client, "get_capabilities", _inspector_capabilities)
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        return {"request_id": request_id, "state": "pending"}
    monkeypatch.setattr(client, "request_json", reply)
    assert client.request_shader_preview(preview)["state"] == "pending"
    assert calls[-1][1].endswith("/output/preview")
    assert client.preflight_shader_still(still)["state"] == "pending"
    assert calls[-1][1].endswith("/output/still/preflight")
    applied = {"schema": 1, "request_id": request_id, "operation": "shader_capture_output",
               "state": "applied", "shader": shader, "project_context_witness": "w",
               "transition": {"from_edit_sequence": 1, "to_edit_sequence": 1,
                              "from_base": {**{key: preview["base"][key] for key in
                                               ("working_revision", "document_hash", "source_hash")},
                                            "manifest_hash": digest},
                              "to_base": {**{key: preview["base"][key] for key in
                                             ("working_revision", "document_hash", "source_hash")},
                                          "manifest_hash": digest}}}
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: applied)
    assert client.request_shader_preview(preview)["state"] == "applied"
    monkeypatch.setattr(client, "request_json", reply)
    with pytest.raises(HextileClientError):
        client.preflight_shader_still({**still, "output": {**still["output"], "path": "C:/pixels.exr"}})
    with pytest.raises(HextileClientError):
        client.preflight_shader_still({**still, "profile": ["png-master/1"]})
    for destination in (r"C:\out\frame.hexshader", "C:/out/frame.hexshader",
                        r"\\server\share\frame.hexshader", "/data/frame.hexshader"):
        bundle = {**owner, "output_path": destination, "expected_presets": [], "expected_provenance_hash": digest}
        saved = {"request_id": request_id, "state": "saved", "output_name": "frame.hexshader",
                 "output_path": destination, "resource_count": 0, "resource_bytes": 0,
                 "stack": "v2", "bytes": 900, "clips": None}
        monkeypatch.setattr(client, "request_json", lambda *a, row=saved, **k: row)
        assert client.export_shader_bundle(bundle) == saved
        project = {**owner, "destination_project": destination.rsplit("/", 1)[0] if "/" in destination else destination.rsplit("\\", 1)[0]}
        copied = {"request_id": request_id, "state": "accepted", "shader_id": "copied", "target_name": "Project",
                  "destination_project": project["destination_project"], "bytes": 900, "clips": "proxy", "replaced": False}
        monkeypatch.setattr(client, "request_json", lambda *a, row=copied, **k: row)
        assert client.export_shader_to_project(project) == copied
        monkeypatch.setattr(client, "request_json", lambda *a, row={**saved, "output_path": "relative.hexshader"}, **k: row)
        with pytest.raises(HextileClientError): client.export_shader_bundle(bundle)
        monkeypatch.setattr(client, "request_json", lambda *a, row={**copied, "destination_project": "relative"}, **k: row)
        with pytest.raises(HextileClientError): client.export_shader_to_project(project)
    for relative in ("relative/file.hexshader", r"C:file.hexshader", r"\file.hexshader"):
        with pytest.raises(HextileClientError): client.export_shader_bundle({**bundle, "output_path": relative})
        with pytest.raises(HextileClientError): client.export_shader_to_project({**project, "destination_project": relative})
        with pytest.raises(HextileClientError): client.preflight_shader_still({**still, "output": {**still["output"], "output_path": relative}})
    image_args = {"shader": shader, "project_context_witness": "w", "request_id": request_id, "image": True}
    monkeypatch.setattr(client, "request_shader_preview_image", lambda *_a: b"\x89PNG\r\n\x1a\nFAKE")
    result = HextileMcpServer(client=client).call_tool("shader_get_preview", image_args)
    assert result["content"][0]["type"] == "image" and result["content"][0]["mimeType"] == "image/png"
    assert "Reduced display attachment" in result["content"][1]["text"]


def test_raster_still_and_dome_exr_preflight_use_native_contract(monkeypatch) -> None:
    digest = "sha256:" + "a" * 64
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    owner = {"request_id": request_id, "shader": {"origin": "user", "shaderId": "aurora"},
             "project_context_witness": "w", "base": {"kind": "saved", "working_revision": 1,
             "document_hash": digest, "source_hash": digest},
             "studio_surface_id": "surface", "expected_edit_sequence": 1}
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    schema = next(tool["inputSchema"] for tool in SHADER_EXTENSION_TOOLS
                  if tool["name"] == "shader_preflight_still_export")
    raster = {**owner, "profile": "shader-raster-still/1",
              "output": {"projection": "equirectangular", "encoding": "jpg",
                         "width": 2048, "height": 1024,
                         "output_path": "D:\\Stills\\Orbit.épreuve.JPEG"},
              "allow_unpreviewed_revision": True}
    dome_exr = {**owner, "profile": "shader-linear-rgba-exr/1",
                "output": {"projection": "fulldome", "width": 2048, "height": 2048,
                           "fov_deg": 180, "pan": 0, "tilt": 0, "roll": 0,
                           "output_path": "D:\\Stills\\dôme.final.EXR"}}
    jsonschema.validate(raster, schema)
    jsonschema.validate(dome_exr, schema)
    seen: list[tuple[str, Any]] = []
    client = Client(opener=lambda *_a, **_kw: pytest.fail("native request_json is injected"))
    monkeypatch.setattr(client, "get_capabilities", lambda: {"native_render": {
        "contract": "native-render/1", "sequences": {},
        "stills": {"shader-raster-still/1": {}, "shader-linear-rgba-exr/1": {}}}})
    def reply(method, path, body=None, **kwargs):
        seen.append((path, body))
        return {"request_id": request_id, "state": "pending"}
    monkeypatch.setattr(client, "request_json", reply)
    assert client.preflight_shader_still(raster)["state"] == "pending"
    assert seen[-1][1]["allow_unpreviewed_revision"] is True
    assert client.preflight_shader_still(dome_exr)["state"] == "pending"
    for output in ({**raster["output"], "quality_if_jpg": 91},
                   {**raster["output"], "width": 4096, "height": 1024},
                   {**dome_exr["output"], "width": 1024},
                   {**raster["output"], "output_path": "D:\\Stills\\CON.jpg"},
                   {**raster["output"], "output_path": "D:\\Stills\\Orbit.jpg "},
                   {**raster["output"], "output_path": "D:\\Stills\\Orbit.png"}):
        with pytest.raises(HextileClientError):
            client.preflight_shader_still({**(raster if "encoding" in output else dome_exr),
                                           "output": output})
    assert len(seen) == 2
    job = {"job_id": "b" * 32, "state": "completed", "progress": 1.0,
           "idempotency_key": request_id,
           "output": {"projection": "equirectangular", "width": 2048, "height": 1024,
                      "encoding": "jpg", "file": "Orbit.épreuve.JPEG"}}
    monkeypatch.setattr(client, "request_json", lambda *_a, **_kw: {
        "request_id": request_id, "profile": "shader-raster-still/1",
        "job": job, "state": "completed", "output_name": "Orbit.épreuve.JPEG",
        "output_path": "D:\\Stills\\Orbit.épreuve.JPEG"})
    result = client.get_shader_output_job({"shader": owner["shader"], "project_context_witness": "w",
                                           "request_id": request_id, "profile": "shader-raster-still/1"})
    assert result["job"]["output"]["file"] == "Orbit.épreuve.JPEG"
    assert result["output_name"] == "Orbit.épreuve.JPEG"
    for leaf in ("CON.jpg", "Orbit.jpg ", "Orbit.png", "nested/Orbit.jpg"):
        monkeypatch.setattr(client, "request_json", lambda *_a, value=leaf, **_kw: {
            "request_id": request_id, "profile": "shader-raster-still/1",
            "job": {**job, "output": {**job["output"], "file": value}},
            "state": "completed"})
        with pytest.raises(HextileClientError):
            client.get_shader_output_job({"shader": owner["shader"], "project_context_witness": "w",
                                          "request_id": request_id, "profile": "shader-raster-still/1"})
    legacy_job = {**job, "output": {"projection": "fulldome", "diameter": 1024,
                                    "fov_deg": 180, "pan": 0, "tilt": 0, "roll": 0,
                                    "file": "domes/job_old.png"}}
    monkeypatch.setattr(client, "request_json", lambda *_a, **_kw: {
        "request_id": request_id, "profile": "dome-png/1", "job": legacy_job,
        "state": "completed"})
    assert client.get_shader_output_job({"shader": owner["shader"], "project_context_witness": "w",
                                         "request_id": request_id, "profile": "dome-png/1"})["job"]["output"]["file"] == "domes/job_old.png"
    exr_args = {"shader": owner["shader"], "project_context_witness": "w",
                "request_id": request_id, "profile": "shader-linear-rgba-exr/1"}
    for leaf in ("dôme.final.EXR", "final.exr"):
        exr_job = {"job_id": "b" * 32, "state": "completed", "progress": 1.0,
                   "profile": "shader-linear-rgba-exr/1", "output": leaf}
        monkeypatch.setattr(client, "request_json", lambda *_a, row=exr_job, **_kw: {
            "request_id": request_id, "profile": "shader-linear-rgba-exr/1",
            "job": row, "state": "completed"})
        assert client.get_shader_output_job(exr_args)["job"]["output"] == leaf
        assert client.stop_shader_output_job(exr_args)["job"]["output"] == leaf
    for leaf in ("CON.exr", "nested/final.exr", "final.exr ", "final.png"):
        monkeypatch.setattr(client, "request_json", lambda *_a, value=leaf, **_kw: {
            "request_id": request_id, "profile": "shader-linear-rgba-exr/1",
            "job": {**exr_job, "output": value}, "state": "completed"})
        with pytest.raises(HextileClientError):
            client.get_shader_output_job(exr_args)


def test_equirect_exr_and_supersampling_follow_the_export_window(monkeypatch) -> None:
    """8K equirect EXR and 2× supersampling use the same still and sequence fields as the window."""
    digest = "sha256:" + "a" * 64
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    owner = {"request_id": request_id, "shader": {"origin": "user", "shaderId": "aurora"},
             "project_context_witness": "w", "base": {"kind": "saved", "working_revision": 1,
             "document_hash": digest, "source_hash": digest},
             "studio_surface_id": "surface", "expected_edit_sequence": 1}
    from hextile_mcp import SHADER_EXTENSION_TOOLS, TOOLS
    still_schema = next(tool["inputSchema"] for tool in SHADER_EXTENSION_TOOLS
                        if tool["name"] == "shader_preflight_still_export")
    sequence_schema = next(tool["inputSchema"] for tool in TOOLS
                           if tool["name"] == "preflight_shader_sequence")
    seen: list[tuple[str, dict]] = []
    client = Client(opener=lambda *_a, **_k: pytest.fail("request_json is injected"))
    monkeypatch.setattr(client, "get_capabilities", lambda: {"native_render": {
        "contract": "native-render/1", "sequences": {},
        "stills": {"shader-raster-still/1": {}, "shader-linear-rgba-exr/1": {}}}})

    def reply(method, path, body=None, **kwargs):
        seen.append((path, body))
        return {"request_id": request_id, "state": "pending"}

    monkeypatch.setattr(client, "request_json", reply)
    for width, height in ((6144, 3072), (8192, 4096), (12288, 6144), (16384, 8192)):
        still = {**owner, "profile": "shader-linear-rgba-exr/1",
                 "output": {"width": width, "height": height, "supersampling": 2,
                            "output_path": "D:/Temp/frame.exr"}}
        jsonschema.validate(still, still_schema)
        assert client.preflight_shader_still(still)["state"] == "pending"
        assert seen[-1][1]["output"]["width"] == width
        assert seen[-1][1]["output"]["supersampling"] == 2
        assert "projection" not in seen[-1][1]["output"]
    raster = {**owner, "profile": "shader-raster-still/1",
              "output": {"projection": "equirectangular", "encoding": "png",
                         "width": 8192, "height": 4096, "supersampling": 2,
                         "output_path": "D:/Temp/frame.png"}}
    jsonschema.validate(raster, still_schema)
    assert client.preflight_shader_still(raster)["state"] == "pending"
    assert seen[-1][1]["output"]["supersampling"] == 2
    for output in ({"width": 8192, "height": 4095, "output_path": "D:/Temp/frame.exr"},
                   {"width": 8192, "height": 4096, "supersampling": 0.5,
                    "output_path": "D:/Temp/frame.exr"},
                   {"width": 8192, "height": 4096, "fov_deg": 180, "pan": 0, "tilt": 0, "roll": 0,
                    "output_path": "D:/Temp/frame.exr"}):
        with pytest.raises(HextileClientError):
            client.preflight_shader_still({**owner, "profile": "shader-linear-rgba-exr/1", "output": output})
    wide = {**owner, "profile": "shader-linear-rgba-exr/1",
            "output": {"width": 20480, "height": 10240, "output_path": "D:/Temp/frame.exr"}}
    jsonschema.validate(wide, still_schema)
    assert client.preflight_shader_still(wide)["state"] == "pending"
    assert seen[-1][1]["output"]["width"] == 20480
    assert seen[-1][1]["output"]["height"] == 10240
    sequence = {"shader_ref": {"origin": "user", "id": "e2e_fix17"},
                "project_context_witness": "w", "working_revision": 1,
                "document_hash": digest, "source_hash": digest, "idempotency_key": "key-1",
                "name": "eight-k", "frame_rate": {"num": 30, "den": 1}, "frame_count": 3,
                "start_time": {"num": "0", "den": "1"}, "end_time": {"num": "1", "den": "10"},
                "width": 2048, "height": 1024, "seed": 0, "supersampling": 2,
                "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
                "folder_export": {"destination_folder": "D:/Temp/frames", "format": "PNG",
                                  "quality_if_jpg": None}}
    jsonschema.validate(sequence, sequence_schema)
    posted: list[dict] = []

    def post(path, body, headers=None):
        posted.append(body)
        return {"sequence_id": "seq_" + "ab" * 16, "status": "ready", "request_hash": digest}

    monkeypatch.setattr(client, "post_json", post)
    assert client.preflight_shader_sequence(sequence)["status"] == "ready"
    assert posted[-1]["supersampling"] == 2
    assert posted[-1]["folder_export"]["destination_folder"] == "D:/Temp/frames"
    with pytest.raises(HextileClientError):
        client.preflight_shader_sequence({**sequence, "supersampling": 0.5})


def test_shader_preview_binary_transport_requires_explicit_image_opt_in() -> None:
    shader = {"origin": "user", "shaderId": "aurora"}
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    args = {"shader": shader, "project_context_witness": "w", "request_id": request_id}
    seen = []
    class Reply(io.BytesIO):
        def __init__(self, data, content_type):
            super().__init__(data)
            self.headers = {"Content-Type": content_type, "X-Hextile-Preview-Request-ID": request_id,
                            "X-Hextile-Preview-Attachment": "reduced-display/1"}
            self.status = 200
        def getcode(self):
            return 200
    def opener(request, timeout=None):
        seen.append(request)
        if "image=true" in request.full_url:
            png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lL8AAAAASUVORK5CYII=")
            return Reply(png, "image/png")
        return Reply(json.dumps(_inspector_ready(request_id)).encode(), "application/json")
    client = Client(opener=opener)
    metadata = client.get_shader_preview(args)
    assert metadata["state"] == "ready" and seen[-1].headers["X-hextile-agent"] == "mcp"
    image = client.get_shader_preview({**args, "image": True})
    assert isinstance(image, bytes) and image.startswith(b"\x89PNG")
    assert "image=true" in seen[-1].full_url


@pytest.mark.parametrize("saved_recipe", [False, True])
def test_full_quality_preview_contract_binds_exact_samples_and_refuses_wrong_recipe(monkeypatch, saved_recipe):
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    descriptor = next(row for row in SHADER_EXTENSION_TOOLS if row["name"] == "shader_request_preview")
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    digest = "sha256:" + "a" * 64
    sample = {"start_time": {"num": "10", "den": "1"}, "end_time": {"num": "11", "den": "1"},
              "frame_rate": {"num": 30000, "den": 1001}, "frame_count": 30, "index": 29}
    request = {"request_id": request_id, "shader": {"origin": "user", "shaderId": "aurora"},
        "project_context_witness": "w", "base": {"kind": "saved", "working_revision": 1,
        "document_hash": digest, "source_hash": digest}, "studio_surface_id": "surface", "expected_edit_sequence": 1,
        "mode": "sequence", "width": 4096, "height": 4096, "sequence_sample": sample,
        "output": {"projection": "fulldome_angular", "diameter": 4096, "fov_deg": 180,
                   "pan": 0, "tilt": 0, "roll": 0, "supersampling": 1.5}}
    if saved_recipe:
        request['saved_sequence'] = {'sequence_id': 'seq_' + 'b' * 32, 'recipe_hash': digest}
    jsonschema.validate(request, descriptor["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({key: value for key, value in request.items() if key != "sequence_sample"}, descriptor["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**request, "mode": "still"}, descriptor["inputSchema"])
    client = Client()
    def capabilities():
        result = _inspector_capabilities()
        result['native_render']['sequences']['shader'] = {'recovery': {'profile': 'shader-sequence-recovery/1'}}
        return result
    monkeypatch.setattr(client, "get_capabilities", capabilities)
    calls = []
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body))
        return {"request_id": request_id, "state": "pending"}
    monkeypatch.setattr(client, "request_json", reply)
    assert client.request_shader_preview(request)["request_id"] == request_id
    assert calls[-1][2] == request
    for patch in ({"height": 2048}, {"sequence_sample": {**sample, "index": 30}},
                  {"sequence_sample": {**sample, "frame_count": 29}}, {"sequence_sample": None},
                  {"output": {**request["output"], "supersampling": float("inf")}}):
        with pytest.raises(HextileClientError):
            client.request_shader_preview({**request, **patch})
    assert len(calls) == 1  # Invalid settings never cross mutation admission.
    ready = {**_inspector_ready(request_id), "mode": "sequence", "width": 4096, "height": 4096,
        "stride": 4096 * 3, "size": 4096 * 4096 * 3, "physical_width": 6144, "physical_height": 6144,
        "index": 29, "time": "329029/30000", "frame_rate": sample["frame_rate"], "sample": sample,
        "output": {key: value for key, value in request["output"].items() if key != "supersampling"}}
    args = {key: request[key] for key in ("request_id", "shader", "project_context_witness")}
    monkeypatch.setattr(client, "request_json", lambda *a, **kw: ready)
    assert client.get_shader_preview(args) == ready
    for patch in ({"index": 28}, {"time": "11/1"}, {"supersampling": 1}, {"width": 512},
                  {"lease": "private"}, {"intent_sha256": "a" * 64}, {"size": 10 ** 20}):
        monkeypatch.setattr(client, "request_json", lambda *a, row={**ready, **patch}, **kw: row)
        with pytest.raises(HextileClientError):
            client.get_shader_preview(args)
    monkeypatch.setattr(client, "get_capabilities", lambda: {"native_render": {
        "contract": "native-render/1", "stills": {}, "sequences": {}}})
    with pytest.raises(HextileClientError) as unavailable:
        client.request_shader_preview(request)
    assert unavailable.value.status_code == 501
    pending_cancel = {"request_id": request_id, "released": False, "status": "cancel_pending", "cleanup": "pending"}
    monkeypatch.setattr(client, "request_json", lambda *a, **kw: pending_cancel)
    assert client.release_shader_preview(args) == pending_cancel
    monkeypatch.setattr(client, "request_json", lambda *a, **kw: {**pending_cancel, "lease": "private"})
    with pytest.raises(HextileClientError) as malformed:
        client.release_shader_preview(args)
    assert malformed.value.receipt == {"request_id": request_id}


def test_native_preview_timing_and_estimate_are_bounded_and_original_request_bound(monkeypatch):
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    sample = {"start_time": {"num": "0", "den": "1"}, "end_time": {"num": "1", "den": "1"},
              "frame_rate": {"num": 24, "den": 1}, "frame_count": 24, "index": 0}
    timing = {"profile": "shader-render-timing/1", "startup_ms": 2000,
              "frame_work_ms": 500, "history_replay_ms": 0, "history_frame_count": 0}
    estimate = {"profile": "shader-render-estimate/1", "basis": "preview", "approximate": True,
                "frame_count": 24, "remaining_frames": 24, "total_ms": 14000,
                "remaining_ms": 14000, "sample_count": 1, "includes_output": False}
    ready = {**_inspector_ready(request_id), "mode": "sequence", "sample": sample,
             "timing": timing, "estimate": estimate}
    args = {"request_id": request_id, "shader": {"origin": "user", "shaderId": "aurora"},
            "project_context_witness": "w"}
    client = Client("http://127.0.0.1:9")
    monkeypatch.setattr(client, "request_json", lambda *a, **kw: ready)
    assert client.get_shader_preview(args) == ready
    for patch in ({"timing": {**timing, "frame_work_ms": float("nan")}},
                  {"timing": {**timing, "startup_ms": True}},
                  {"timing": {**timing, "path": "private"}},
                  {"estimate": {**estimate, "total_ms": 48000, "remaining_ms": 48000}},
                  {"estimate": {**estimate, "frame_count": 25}},
                  {"estimate": {**estimate, "includes_output": True}},
                  {"estimate": {**estimate, "basis": "saved_frames"}}):
        monkeypatch.setattr(client, "request_json", lambda *a, row={**ready, **patch}, **kw: row)
        with pytest.raises(HextileClientError):
            client.get_shader_preview(args)
    old = {key: value for key, value in ready.items() if key not in {"timing", "estimate"}}
    monkeypatch.setattr(client, "request_json", lambda *a, **kw: old)
    assert "estimate" not in client.get_shader_preview(args)


def test_known_shader_output_job_recovers_through_disabled_mcp_proxy(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    calls = []
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path))
        if path == "/api/agent/mcp-status":
            return {"enabled": False}
        return {"request_id": request_id, "profile": "png-master/1", "publication": "unknown",
                "job": {"id": "a" * 32, "shader_ref": {"origin": "user", "shaderId": "aurora"},
                        "state": "completed", "progress": 1.0, "output_identity": None}}
    monkeypatch.setattr(client, "request_json", reply)
    server = HextileMcpServer(client=client)
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    args = {"request_id": request_id, "shader": {"origin": "user", "shaderId": "aurora"},
            "project_context_witness": "w", "profile": "png-master/1"}
    result = server.call_tool("shader_get_output_job", args)
    assert result["isError"] is False and calls == [("GET", "/api/shaders/agent-operations/output/jobs/" + request_id)]
    server.call_tool("shader_stop_output_job", args)
    assert calls[-1] == ("POST", "/api/shaders/agent-operations/output/jobs/" + request_id + "/stop")
    assert server.call_tool("shader_request_preview", {})["isError"] is True
    assert calls[-1] == ("GET", "/api/agent/mcp-status")


def test_shader_output_receipts_refuse_wrong_identity_and_private_fields(monkeypatch) -> None:
    client = Client(opener=lambda *_a, **_k: pytest.fail("request_json is injected"))
    monkeypatch.setattr(client, "get_capabilities", _inspector_capabilities)
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    shader = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "a" * 64
    owner = {"request_id": request_id, "shader": shader, "project_context_witness": "w",
             "base": {"kind": "saved", "working_revision": 1,
                      "document_hash": digest, "source_hash": digest},
             "studio_surface_id": "surface", "expected_edit_sequence": 1}
    preview = {**owner, "mode": "still", "width": 2048, "height": 1024,
               "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0}}
    replies = [{"request_id": "wrong-id", "state": "pending"},
               {"request_id": request_id, "state": "pending", "private_path": "D:/secret"},
               {"request_id": request_id, "state": "saved"},
               {"request_id": request_id, "state": "pending", "padding": "x" * 32768}]
    calls = []
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path))
        return replies.pop(0)
    monkeypatch.setattr(client, "request_json", reply)
    for _ in range(4):
        with pytest.raises(HextileClientError) as error:
            client.request_shader_preview(preview)
        assert error.value.kind == "shader_output_outcome_unknown"
    assert len(calls) == 4
    job = {"id": "a" * 32, "shader_ref": shader, "state": "completed",
           "progress": 1.0, "output_identity": None}
    replies[:] = [{"request_id": request_id, "profile": "dome-png/1", "job": job},
                 {"request_id": request_id, "profile": "png-master/1",
                  "job": {**job, "private_path": "D:/secret"}},
                 {"request_id": request_id, "profile": "png-master/1",
                  "job": {**job, "progress": "done"}}]
    for _ in range(3):
        with pytest.raises(HextileClientError):
            client.get_shader_output_job({"request_id": request_id, "shader": shader,
                                          "project_context_witness": "w", "profile": "png-master/1"})
    assert len(calls) == 7


def test_shader_diagnostics_strip_host_prose_and_validate_recovery_actions(monkeypatch):
    from hextile_client import error_payload
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    client = Client()
    args = {"request_id": "7e720fa5-192b-47da-a705-ab3b5ddc979e", "profile": "png-master/1",
            "shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "w"}
    digest = "sha256:" + "a" * 64
    owner = {**args, "studio_surface_id": "surface", "expected_edit_sequence": 1,
             "base": {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}}
    private = "Private shader prompt text"
    diagnostic = {"cause": "output_owner_changed", "phase": "publishing", "terminal": True,
                  "output": {"published": None, "verified": None, "basis": "unknown"},
                  "message": private, "next_action": {"kind": "refresh_context", "message": private}}
    detail = {"code": "output_owner_changed", "message": private, "next_step": private, "diagnostic": diagnostic}
    job = {"id": "a" * 32, "shader_ref": args["shader"], "state": "completed",
           "progress": 1.0, "output_identity": None}
    response = {**{k: args[k] for k in ("request_id", "profile")}, "job": job, "state": "failed",
                "publication": "failed", "diagnostic": diagnostic, "reason": {"message": private},
                "error": {key: detail[key] for key in ("code", "message", "next_step")}}
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: response)
    returned = client.get_shader_output_job(args)
    assert private not in json.dumps(returned)
    action = returned["diagnostic"]["next_action"]
    assert action["tool"] == "get_live_context" and action["arguments"] == {"view": "shader"}
    jsonschema.validate(action["arguments"], _schema(action["tool"])["inputSchema"])

    for supplied in (diagnostic, {**diagnostic, "phase": "private_marker"},
                     {**diagnostic, "cause": "source_policy", "source": {"rule": "private_marker"}}):
        def refused(*_a, **_k):
            raise HextileClientError(private, kind="http", status_code=422,
                body=json.dumps({"detail": {**detail, "diagnostic": supplied}}))
        monkeypatch.setattr(client, "request_json", refused)
        with pytest.raises(HextileClientError) as error:
            client.preflight_shader_still({**owner, "output": {"width": 16, "height": 8}})
        payload = error_payload(error.value)
        assert private not in json.dumps(payload) and "private_marker" not in json.dumps(payload)
        assert all(payload[key] == payload["receipt"][key] for key in ("code", "message", "next_step"))
        assert ("diagnostic" in payload["receipt"]) is (supplied is diagnostic)
        try:
            refused()
        except HextileClientError as exc:
            assert private not in json.dumps(error_payload(client._shader_sequence_error(exc)))

    get_job = next(row for row in SHADER_EXTENSION_TOOLS if row["name"] == "shader_get_output_job")
    malformed = [None, {**response, "request_id": "wrong"}, {**response, "padding": "x" * 32768}]
    calls = []
    for reply in malformed:
        def accepted(method, path, *_a, **_k):
            calls.append((method, path))
            return reply
        monkeypatch.setattr(client, "request_json", accepted)
        with pytest.raises(HextileClientError) as error:
            client.export_shader_still({**owner, "preflight_request_id": args["request_id"]})
        assert error.value.kind == "shader_output_outcome_unknown"
        assert error.value.receipt["next_action"] == {"tool": "shader_get_output_job", "arguments": args}
        jsonschema.validate(error.value.receipt["next_action"]["arguments"], get_job["inputSchema"])
    assert calls == [("POST", "/api/shaders/agent-operations/output/still")] * len(malformed)


@pytest.mark.parametrize("discovery", [
    {"selected": [], "routes": [{"route": "native", "available": False, "reason": "route_unqualified"}]},
    {"selected": "native", "routes": [{"route": {}, "available": False},
                                     {"route": "native", "available": True, "codec_options": [{"format": "png"}]}]},
    {"selected": "native", "routes": [
        {"route": "native", "available": True, "codec_options": [{"format": "png"}]},
        {"route": "webgl-raw-float", "available": False, "reason": "route_unqualified"},
        {"route": "webgl-display-native-encode", "available": False, "reason": "runtime_identity_mismatch"},
        {"route": "webgl-browser-encode-desktop", "available": False, "reason": "route_unqualified"},
        {"route": "webgl-browser-encode-backend", "available": False, "reason": "route_unqualified"},
    ]},
])
def test_located_http_refusals_preserve_independent_guidance(discovery):
    from hextile_client import error_payload

    digest = "sha256:" + "a" * 64
    source = {"rule": "unbounded_loop", "member": "source.glsl", "line": 25, "column": 5}
    secret = "private shader text"
    detail = {"code": "source_policy", "message": secret, "next_step": secret,
              "diagnostic": {"cause": "source_policy", "phase": "preflight", "terminal": True,
                             "id": "c" * 32,
                             "source": source, "message": secret,
                             "output": {"published": 0, "verified": 0, "basis": "not_started"},
                             "next_action": {"kind": "edit_source", "message": secret}},
              "route_discovery": discovery}
    full_discovery = len(discovery["routes"]) == 5
    wire = json.dumps({"detail": detail}, separators=(",", ":")).encode()
    if full_discovery:
        assert len(wire) > 800
    visits = []

    def refuse(request, *, timeout):
        visits.append(request.selector)
        raise urllib.error.HTTPError(request.full_url, 422, "Unprocessable Entity", {},
                                     io.BytesIO(wire))

    client = Client("http://127.0.0.1:9", opener=refuse)
    still = {"request_id": "7e720fa5-192b-47da-a705-ab3b5ddc979e", "profile": "png-master/1",
        "shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "w",
        "studio_surface_id": "surface", "expected_edit_sequence": 1,
        "base": {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest},
        "output": {"width": 16, "height": 8}}
    sequence = {"shader_ref": {"origin": "user", "id": "aurora"}, "project_context_witness": "w",
        "working_revision": 1, "document_hash": digest, "source_hash": digest, "idempotency_key": "folder-test",
        "name": "test", "frame_rate": {"num": 30, "den": 1}, "frame_count": 3, "seed": 0,
        "start_time": {"num": "0", "den": "1"}, "end_time": {"num": "1", "den": "10"},
        "width": 16, "height": 8, "publication_mode": "deferred",
        "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0}}
    for call, args in ((client.preflight_shader_still, still), (client.preflight_shader_sequence, sequence)):
        with pytest.raises(HextileClientError) as error:
            call(args)
        payload = error_payload(error.value)
        assert payload["code"] == "source_policy" and payload["status_code"] == 422
        assert "proven maximum iteration count" in payload["message"]
        assert "reported source location" in payload["next_step"]
        assert secret not in json.dumps(payload)
        receipt = payload["receipt"]
        assert receipt["diagnostic"]["source"] == source
        assert receipt["diagnostic"]["next_action"]["kind"] == "edit_source"
        if type(discovery["selected"]) is str:
            assert receipt["route_discovery"]["routes"] == [
                row for row in discovery["routes"] if type(row["route"]) is str]
        else:
            assert "route_discovery" not in receipt
    assert visits == ["/api/shaders/agent-operations/output/still/preflight", "/api/shaders/sequences/preflight"]
    if full_discovery:
        with pytest.raises(HextileClientError) as ordinary:
            client.request_json("POST", "/api/shaders/sequences", {})
        assert ordinary.value.body == wire[:800].decode()
        server = HextileMcpServer(client=client)
        server._emit_activity = lambda **_kwargs: None
        tools = (("shader_preflight_still_export", still), ("preflight_shader_sequence", sequence))
        oversized = wire.ljust(8193)
        malformed = b'{"detail":{"diagnostic":' + secret.encode()
        legacy = {"code": "authority", "message": "Current Shader writer is required",
                  "next_step": "Open the Shader first."}
        extended_legacy = b" " * 850 + json.dumps({"detail": {**legacy, "message": secret}}).encode()
        exposed = []
        for label, wire in (("oversized", oversized), ("malformed", malformed), ("legacy", extended_legacy)):
            for name, args in tools:
                result = server.call_tool(name, args)
                payload = json.loads(result["content"][0]["text"])
                assert result["isError"] and payload["status_code"] == 422
                if secret in json.dumps(payload):
                    exposed.append((label, name))
                assert "diagnostic" not in payload.get("receipt", {})
        assert exposed == []
        wire = json.dumps({"detail": legacy}).encode()
        for name, args in tools:
            result = server.call_tool(name, args)
            payload = json.loads(result["content"][0]["text"])
            assert result["isError"] and payload["status_code"] == 422
            assert {key: payload[key] for key in legacy} == legacy


def test_shader_create_paste_is_closed_and_uses_creation_status(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    descriptor = next(item for item in SHADER_EXTENSION_TOOLS if item["name"] == "shader_create_asset")
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    paste = {"request_id": request_id, "project_context_witness": "w", "action": "paste",
             "source": "// λ\r\nvoid main(){}\n"}
    schema = descriptor["inputSchema"]
    # Hosts that collapse oneOf were hiding New/Paste arguments. The named tool lists them flat.
    assert "oneOf" not in schema
    assert set(schema["properties"]) >= {
        "request_id", "project_context_witness", "action", "template_id", "space", "source", "title"}
    assert schema["properties"]["template_id"]["const"] == "hx_starter"
    jsonschema.validate(paste, schema)
    jsonschema.validate({"request_id": request_id, "project_context_witness": "w", "action": "new",
                         "template_id": "hx_starter", "space": "direction_360"}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**paste, "source": ""}, schema)
    closed = Client(opener=lambda *_a, **_k: pytest.fail("exclusive variants do not reach HTTP"))
    for wrong in ({**paste, "template_id": "hx_starter"},
                  {**paste, "action": "new"},
                  {"request_id": request_id, "project_context_witness": "w", "action": "new", "source": "void main(){}"}):
        with pytest.raises(HextileClientError):
            closed.create_shader_asset(wrong)
    client = Client(opener=lambda *_a, **_k: pytest.fail("request_json is injected"))
    calls = []
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        return {"schema": 1, "request_id": request_id, "operation": "shader_create_asset",
                "scope": "creation", "state": "saved", "project_context_witness": "w",
                "receipt": {"shader": {"origin": "user", "shaderId": "shader_created"},
                            "working_revision": 1, "document_hash": "sha256:" + "a" * 64,
                            "source_hash": "sha256:" + "b" * 64, "manifest_hash": None}}
    monkeypatch.setattr(client, "request_json", reply)
    result = client.create_shader_asset(paste)
    assert result["scope"] == "creation" and "source" not in result
    status = client.get_shader_operation({"request_id": request_id,
        "project_context_witness": "w", "scope": "creation"})
    assert status["scope"] == "creation" and calls[-1][3]["params"]["scope"] == "creation"
    assert "origin" not in calls[-1][3]["params"]


def test_workspace_refusal_and_unknown_outcome_keep_structured_fields(monkeypatch) -> None:
    from hextile_client import workspace_refusal
    secret = "C:\\Users\\secret\\shader.glsl"
    projected = workspace_refusal({
        "code": "provenance_protected",
        "message": "Protected provenance fields cannot change.",
        "recovery": "Preserve ai and adapted_source_hash.",
        "accepted": False,
        "files_preserved": True,
        "retry_unchanged": False,
        "next_action": "preserve_protected_bindings",
        "fields": ["$.provenance.ai", "$.provenance.adapted_source_hash", secret],
        "findings": [{"code": "provenance_protected", "field": "$.provenance.ai",
                      "message": "Protected provenance binding cannot change."}],
    })
    assert projected["code"] == "provenance_protected"
    assert projected["accepted"] is False and projected["retry_unchanged"] is False
    assert secret not in json.dumps(projected)
    assert projected["fields"] == ["$.provenance.ai", "$.provenance.adapted_source_hash"]
    client = Client(opener=lambda *_a, **_k: pytest.fail("transport failed before HTTP"))
    def broken(*_a, **_k):
        raise http.client.HTTPException("connection reset")
    monkeypatch.setattr(client, "request_json", broken)
    with pytest.raises(HextileClientError) as unknown:
        client._shader_workspace_request("POST", "/api/agent/shader-workspaces/open", {})
    assert unknown.value.kind == "workspace_outcome_unknown"
    assert unknown.value.receipt["code"] == "outcome_unknown"
    assert unknown.value.receipt["retry_unchanged"] is False
    assert unknown.value.receipt["recovery"] == (
        "Rediscover the current attachment before another attempt. Do not assume nothing changed.")
    secret = "C:\\Users\\secret\\shader.glsl"
    body = json.dumps({"detail": {
        "code": "provenance_protected",
        "message": "see " + secret,
        "fields": ["$.provenance.ai", "$.provenance." + secret],
        "accepted": False, "files_preserved": True, "retry_unchanged": False,
        "next_action": "preserve_protected_bindings",
    }})
    def leaked(*_a, **_k):
        raise HextileClientError(body, kind="http", status_code=409, body=body)
    monkeypatch.setattr(client, "request_json", leaked)
    with pytest.raises(HextileClientError) as refused:
        client._shader_workspace_request("POST", "/api/agent/shader-workspaces/h/updates", {})
    assert secret not in str(refused.value)
    assert secret not in json.dumps(refused.value.receipt)
    assert refused.value.receipt["code"] == "provenance_protected"
    assert refused.value.receipt["fields"] == ["$.provenance.ai"]



def test_v2_saved_output_owner_and_bundle_receipt_round_trip(monkeypatch) -> None:
    monkeypatch.setattr("hextile_client.Path", PurePosixPath)
    digest = "sha256:" + "a" * 64
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    shader = {"origin": "user", "shaderId": "aurora"}
    owner = {"request_id": request_id, "shader": shader, "project_context_witness": "w",
             "studio_surface_id": "surface", "base": {"kind": "saved", "working_revision": 1,
                 "document_hash": digest, "source_hash": digest}}
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    descriptor = lambda name: next(tool for tool in SHADER_EXTENSION_TOOLS if tool["name"] == name)
    for name, extra in (
            ("shader_request_preview", {"mode": "still", "width": 4, "height": 2,
                "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0}}),
            ("shader_preflight_still_export", {"profile": "png-master/1",
                "output": {"width": 4, "height": 2}}),
            ("shader_export_still", {"profile": "png-master/1", "preflight_request_id": request_id}),
            ("shader_capture_sequence_input", {}),
            ("shader_export_bundle", {"expected_presets": [], "expected_provenance_hash": digest})):
        jsonschema.validate({**owner, **extra}, descriptor(name)["inputSchema"])
    client = Client(opener=lambda *_a, **_k: pytest.fail("request_json is injected"))
    destination = "D:/Temp/frame.hexshader"
    bundle = {**owner, "expected_presets": [], "expected_provenance_hash": digest,
              "output_path": destination}
    receipt = {"request_id": request_id, "state": "saved", "stack": "v2",
               "output_name": "frame.hexshader", "output_path": destination,
               "resource_count": 0, "resource_bytes": 0, "bytes": 900, "clips": "originals"}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: receipt)
    assert client.export_shader_bundle(bundle) == receipt
    recovery = {"schema": 1, "request_id": request_id, "scope": "output",
                "operation": "shader_export_bundle", "project_context_witness": "w",
                "shader": shader, "state": "saved", "receipt": receipt}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: recovery)
    assert client.get_shader_operation({"request_id": request_id, "project_context_witness": "w",
                                        "shader": shader, "scope": "output"}) == recovery


def test_shader_output_original_status_refuses_private_result(monkeypatch) -> None:
    client = Client(opener=lambda *_a, **_k: pytest.fail("request_json is injected"))
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    shader = {"origin": "user", "shaderId": "aurora"}
    args = {"request_id": request_id, "project_context_witness": "w", "shader": shader,
            "scope": "output"}
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: {
        "schema": 1, "request_id": request_id, "scope": "output", "operation": "shader_export_bundle",
        "project_context_witness": "w", "shader": shader, "state": "saved",
        "receipt": {"request_id": request_id, "state": "saved", "private_path": "D:/secret"}})
    with pytest.raises(HextileClientError):
        client.get_shader_operation(args)


def test_resource_and_library_extensions_have_closed_explicit_transport(monkeypatch) -> None:
    # The MCP host may be Linux while the APP owns Windows-native paths.
    monkeypatch.setattr("hextile_client.Path", PurePosixPath)
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    names = {item["name"] for item in SHADER_EXTENSION_TOOLS}
    assert {"shader_stage_resource", "shader_set_resource", "shader_get_library_organization",
            "shader_organize_library", "shader_set_tags", "shader_set_project_conventions"} <= names
    descriptor = lambda name: next(item for item in SHADER_EXTENSION_TOOLS if item["name"] == name)
    ref = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "a" * 64
    base = {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}
    target = {"shader": ref, "project_context_witness": "w", "base": base, "expected_working_digest": digest}
    source = {"kind": "local_path", "paths": ["D:/frames/1.png", "D:/frames/2.png"], "fps_num": 24, "fps_den": 1}
    stage = {**target, "source": source}
    jsonschema.validate(stage, descriptor("shader_stage_resource")["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**stage, "path": "C:/private.png"}, descriptor("shader_stage_resource")["inputSchema"])
    client = Client("http://127.0.0.1:9")
    calls = []
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        if path.endswith("/resources/stage"):
            return {"schema": 1, "shader": ref, "project_context_witness": "w", "staged_token": "stage",
                    "frames": [{"index": 0, "sha256": digest, "width": 2, "height": 2},
                               {"index": 1, "sha256": digest, "width": 2, "height": 2}],
                    "frame_count": 2, "canonical_hash": None, "estimated_bytes": 100, "expires_in": 300}
        if method == "GET":
            return {"schema": 1, "project_context_witness": "w", "origin": "user", "status": "ready",
                    "revision": "b" * 64, "folders": [], "assigned_shader_ids": [], "next_cursor": None}
        return {"schema": 1, "request_id": body["request_id"], "operation":
                "shader_set_resource" if path.endswith("/resources/set") else "shader_organize_library",
                "state": "saved", "project_context_witness": "w"}
    monkeypatch.setattr(client, "request_json", reply)
    assert len(client.stage_shader_resource(stage)["frames"]) == 2
    assert calls[-1][1].endswith("/resources/stage")
    for native in (r"C:\frames\one.png", "C:/frames/one.png", r"\\server\share\one.png", "/frames/one.png"):
        assert client.stage_shader_resource({**stage, "source": {"kind": "local_path", "path": native}})["frame_count"] == 2
        assert calls[-1][2]["source"]["path"] == native
    for relative in ("frames/one.png", r"C:one.png", r"\one.png"):
        with pytest.raises(HextileClientError): client.stage_shader_resource({**stage, "source": {"kind": "local_path", "path": relative}})
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    mutation = {**target, "request_id": request_id, "action": "attach", "slot_id": "input1",
                "staged_token": "stage", "library_intent": "saved",
                "confirmation_scope": {"operation": "shader_set_resource", "shader": ref}}
    jsonschema.validate(mutation, descriptor("shader_set_resource")["inputSchema"])
    assert client.set_shader_resource(mutation)["state"] == "saved"
    assert calls[-1][1].endswith("/resources/set")
    assert client.get_shader_library_organization({"project_context_witness": "w", "origin": "user"})["revision"] == "b" * 64
    assert calls[-1][1].endswith("/library/organization")
    with pytest.raises(HextileClientError):
        client.set_shader_resource({**mutation, "path": "C:/private.png"})


@pytest.mark.parametrize("failure,kind", [
    (TimeoutError("timed out"), "stage_timeout"),
    (urllib.error.URLError(TimeoutError("timed out")), "stage_timeout"),
    (urllib.error.URLError(ConnectionRefusedError(111, "refused")), "app_down"),
    (ConnectionRefusedError(111, "refused"), "app_down"),
])
def test_slow_resource_stage_is_not_reported_as_a_closed_app(failure, kind) -> None:
    waits = []

    def opener(_request, timeout):
        waits.append(timeout)
        raise failure

    digest = "sha256:" + "a" * 64
    stage = {"shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "w",
             "base": {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest},
             "expected_working_digest": digest,
             "source": {"kind": "sequence_range", "sequence_id": "seq", "start_index": 0, "end_index": 59,
                        "fps_num": 60, "fps_den": 1}}
    with pytest.raises(HextileClientError) as caught:
        Client("http://127.0.0.1:9", opener=opener).stage_shader_resource(stage)
    assert caught.value.kind == kind
    assert ("isn't running" in str(caught.value)) == (kind == "app_down")
    assert waits == [300.0]


def test_organization_tags_and_conventions_forward_only_native_closed_actions(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    descriptor = lambda name: next(item for item in SHADER_EXTENSION_TOOLS if item["name"] == name)
    request_id = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
    session_id = "c63dffab-15b2-4752-9f54-729cf3922b09"
    revision = "a" * 64
    org = {"request_id": request_id, "project_context_witness": "w", "origin": "user",
           "library_session_id": session_id, "expected_revision": revision,
           "command": {"kind": "moveShaders", "shaderIds": ["aurora", "borealis"], "folderId": None}}
    jsonschema.validate(org, descriptor("shader_organize_library")["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**org, "command": {**org["command"], "shaderIds": ["aurora", "aurora"]}},
                            descriptor("shader_organize_library")["inputSchema"])
    tags = {"request_id": request_id, "project_context_witness": "w", "command": {
        "kind": "setShaderTag", "shader": {"origin": "user", "shaderId": "aurora"},
        "tagId": "favorite", "assigned": True}}
    conventions = {"request_id": request_id, "project_context_witness": "w",
                   "expected_digest": revision, "profiles": [], "default_profile_id": None}
    jsonschema.validate(tags, descriptor("shader_set_tags")["inputSchema"])
    jsonschema.validate(conventions, descriptor("shader_set_project_conventions")["inputSchema"])
    calls = []
    client = Client("http://127.0.0.1:9")
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body))
        operation = {"organize": "shader_organize_library", "tags": "shader_set_tags",
                     "project-conventions": "shader_set_project_conventions"}[path.rsplit("/", 1)[-1]]
        return {"schema": 1, "request_id": body["request_id"], "operation": operation, "state": "saved"}
    monkeypatch.setattr(client, "request_json", reply)
    assert client.organize_shader_library(org)["state"] == "saved"
    assert client.set_shader_tags(tags)["state"] == "saved"
    assert client.set_shader_project_conventions(conventions)["state"] == "saved"
    assert [path for _, path, _ in calls] == ["/api/shaders/agent-operations/library/organize",
        "/api/shaders/agent-operations/library/tags", "/api/shaders/agent-operations/project-conventions"]
    with pytest.raises(HextileClientError):
        client.organize_shader_library({**org, "path": "/private"})


def test_shader_authoring_actions_have_closed_named_transport(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    names = {tool["name"] for tool in SHADER_EXTENSION_TOOLS}
    assert {"shader_set_capture", "shader_control_clock", "shader_step_frame"} <= names
    client = Client("http://127.0.0.1:9")
    calls = []
    surface = {"current_surface": {"kind": "shader_workshop",
        "owner_id": "owner", "owner_generation": 1, "viewer_generation": 2, "source_epoch": 3,
        "shader": {"origin": "user", "shaderId": "aurora"}}}
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        if path.endswith("/live-context"):
            return surface
        if path.endswith("/playback"):
            return {"delivery": "delivered"}
        return {"schema": 1, "request_id": body["request_id"], "state": "pending",
                "operation": "shader_set_capture"}
    monkeypatch.setattr(client, "request_json", reply)
    target = {"shader": {"origin": "user", "shaderId": "aurora"},
              "project_context_witness": "witness", "studio_surface_id": "surface",
              "request_id": "7e720fa5-192b-47da-a705-ab3b5ddc979e",
              "expected_edit_sequence": 3}
    assert client.set_shader_capture({**target, "action": "live_seed", "seed": 7})["state"] == "pending"
    assert calls[-1][1].endswith("/capture")
    playback = {key: target[key] for key in ("shader", "project_context_witness", "request_id")}
    assert client.control_shader_clock({**playback, "action": "play"})["state"] == "applied"
    assert calls[-1][1:] == ("/api/shaders/aurora/playback",
                           {"origin": "user", "action": "play", "request_id": target["request_id"]}, {})
    assert client.control_shader_clock({**playback, "action": "seek", "time": 2.5})["state"] == "applied"
    assert calls[-1][2]["time"] == 2.5
    assert not any(path.endswith("/live-context") for _, path, *_ in calls)
    owner = {"owner_id": "owner", "owner_generation": 1, "viewer_generation": 2, "source_epoch": 3}
    step_schema = next(tool for tool in SHADER_EXTENSION_TOOLS if tool["name"] == "shader_step_frame")["inputSchema"]
    assert "owner" not in step_schema["required"] and step_schema["additionalProperties"] is False
    assert client.step_shader_frame({**playback, "direction": 1})["state"] == "applied"
    assert client.step_shader_frame({**playback, "direction": 1, "owner": owner})["state"] == "applied"
    assert calls[-2][0] == "GET" and calls[-2][1] == "/api/agent/live-context"
    assert "view" not in calls[-2][3]["params"]
    assert calls[-1][2] == {"origin": "user", "action": "step", "request_id": target["request_id"], "direction": 1}
    assert "owner" not in calls[-1][2]
    with pytest.raises(HextileClientError) as stale:
        client.step_shader_frame({**playback, "direction": 1, "owner": {**owner, "owner_generation": 9}})
    assert stale.value.status_code == 409 and stale.value.receipt == {
        "code": "owner_changed",
        "message": "The mounted Shader preview owner changed. Read the current surface before stepping.",
        "next_step": "get_live_context"}
    assert calls[-1][1].endswith("/live-context")
    def down(method, path, body=None, **kwargs):
        if path.endswith("/live-context"):
            raise HextileClientError("down", kind="app_down")
        return {"delivery": "delivered"}
    monkeypatch.setattr(client, "request_json", down)
    with pytest.raises(HextileClientError) as transport:
        client.step_shader_frame({**playback, "direction": 1, "owner": owner})
    assert transport.value.kind == "app_down"
    with pytest.raises(HextileClientError):
        client.control_shader_clock({**playback, "action": "reanchor", "bpm": 120})
    with pytest.raises(HextileClientError):
        client.step_shader_frame({**playback, "direction": 1})
    with pytest.raises(HextileClientError):
        client.step_shader_frame({**playback, "direction": 0, "owner": owner})
    with pytest.raises(HextileClientError):
        client.set_shader_capture({**target, "action": "live_seed", "seed": 7, "actor": "human"})


def test_credits_metadata_and_research_transport_are_closed(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    names = {tool["name"] for tool in SHADER_EXTENSION_TOOLS}
    assert {"shader_get_credits", "shader_propose_credits", "shader_research_sources"} <= names
    ref = {"origin": "user", "shaderId": "aurora"}
    target = {"shader": ref, "project_context_witness": "wit"}
    read = {**target, "section": "sources", "cursor": 0, "limit": 16}
    jsonschema.validate(read, next(tool for tool in SHADER_EXTENSION_TOOLS
                                   if tool["name"] == "shader_get_credits")["inputSchema"])
    calls = []
    client = Client("http://127.0.0.1:9")
    monkeypatch.setattr(client, "request_json", lambda method, path, body=None, **kwargs:
                        calls.append((method, path, body, kwargs)) or
                        ({"schema": 1, "target": ref, "section": "sources", "sources": [],
                          "provenance_hash": None, "base": {}, "working_digest": None}
                         if method == "GET" else {"schema": 1, "state": "pending", "request_id": body["request_id"]}
                         if path.endswith("/credits/proposals") else {"schema": 1, "pages": []}))
    assert client.get_shader_credits(read)["sources"] == []
    assert calls[-1][1].endswith("/credits")
    from uuid import uuid4
    proposal = {**target, "request_id": str(uuid4()), "base": {"kind": "saved", "working_revision": 1,
        "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64},
        "working_digest": "sha256:" + "c" * 64, "expected_provenance_hash": None,
        "changes": {"text": {"author": "Artist"}}}
    jsonschema.validate(proposal, next(tool for tool in SHADER_EXTENSION_TOOLS
                                       if tool["name"] == "shader_propose_credits")["inputSchema"])
    assert client.propose_shader_credits(proposal)["state"] == "pending"
    assert calls[-1][2] == proposal
    monkeypatch.setattr(client, "request_json", lambda method, path, body=None, **kwargs:
                        {"schema": 1, "state": "proposed", "request_id": body["request_id"],
                         "message": "A person applies this on the Credits card."}
                        if str(path).endswith("/credits/proposals") else {"schema": 1, "pages": []})
    assert client.propose_shader_credits(proposal)["message"] == "A person applies this on the Credits card."
    assert client.research_shader_sources({**target, "source_url": "https://example.com"})["pages"] == []
    with pytest.raises(HextileClientError):
        client.propose_shader_credits({**proposal, "changes": {"author": "Artist"}})
    with pytest.raises(HextileClientError):
        client.propose_shader_credits({**proposal, "changes": {"distribution": {}}})


def test_credit_changes_match_package_keys(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    schema = next(tool for tool in SHADER_EXTENSION_TOOLS if tool["name"] == "shader_propose_credits")["inputSchema"]
    changes = schema["properties"]["changes"]
    assert set(changes["properties"]) == {
        "licenses_append", "contributor", "contribution", "record", "retained", "lineage", "text"}
    assert changes["minProperties"] == 1 and changes["additionalProperties"] is False
    ref = {"origin": "user", "shaderId": "aurora"}
    proposal = {"shader": ref, "project_context_witness": "wit",
        "request_id": "7e720fa5-192b-47da-a705-ab3b5ddc979e",
        "base": {"kind": "saved", "working_revision": 1, "document_hash": "sha256:" + "a" * 64,
                 "source_hash": "sha256:" + "b" * 64},
        "working_digest": None, "expected_provenance_hash": None,
        "changes": {"text": {"author": "Artist"}}}
    jsonschema.validate(proposal, schema)
    client = Client("http://127.0.0.1:9")
    for rejected in ({"author": "Artist"}, {"distribution": {}}, {}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**proposal, "changes": rejected}, schema)
        with pytest.raises(HextileClientError):
            client.propose_shader_credits({**proposal, "changes": rejected})
    # Shapes agents guessed before the typed schema: JSON in text, a lineage "kind", a row without author/title.
    for guessed in ({"text": {"author": {"name": "A"}}},
                    {"lineage": {"kind": "append", "row": {"author": "A", "license_status": "unknown",
                                                           "evidence": {"basis": "observed", "note": "n"}}}},
                    {"lineage": {"row": {"url": "https://x.test", "license_status": "unknown",
                                         "evidence": {"basis": "observed", "note": "n"}}}}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**proposal, "changes": guessed}, schema)
    jsonschema.validate({**proposal, "apply": True, "changes": {
        "text": {"author": "Shane", "attribution": "Desert Sand by Shane"},
        "lineage": {"row": {"author": "Shane", "title": "Desert Sand", "relationship": "original",
                            "license_status": "unknown", "evidence": {"basis": "user_declared", "note": "URL"}}}}}, schema)
    with pytest.raises(HextileClientError):
        client.propose_shader_credits({**proposal, "apply": "yes"})
    applied = {"schema": 1, "proposal_id": "scp_1", "request_id": proposal["request_id"], "state": "applied",
               "shader": ref, "applied": True, "commit": "c1", "revision": 3, "message": "Credits saved."}
    monkeypatch.setattr(client, "_shader_request", lambda *_a, **_k: applied)
    assert client.propose_shader_credits({**proposal, "apply": True}) == applied
    monkeypatch.setattr(client, "_shader_request", lambda *_a, **_k: {**applied, "applied": "yes"})
    with pytest.raises(HextileClientError):
        client.propose_shader_credits({**proposal, "apply": True})


def test_credits_text_chunk_transport_is_closed_and_forwards_utf8_offset(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    descriptor = next(tool for tool in SHADER_EXTENSION_TOOLS if tool["name"] == "shader_get_credits")
    ref = {"origin": "user", "shaderId": "aurora"}
    text_ref = "ct1:sha256:" + "a" * 64 + ":notices:0:license_text"
    args = {"shader": ref, "project_context_witness": "witness", "section": "text", "text_ref": text_ref, "offset_utf8": 4096}
    jsonschema.validate(args, descriptor["inputSchema"])
    client = Client("http://127.0.0.1:9")
    seen = {}
    def reply(method, path, body=None, **kwargs):
        seen.update(method=method, path=path, params=kwargs["params"])
        return {"schema": 1, "target": ref, "provenance_hash": "sha256:" + "a" * 64,
                "section": "text", "text_ref": text_ref, "offset_utf8": 4096,
                "text": "é", "total_bytes": 4098, "next_offset_utf8": None,
                "base": {"kind": "saved", "working_revision": 1,
                         "document_hash": "sha256:" + "b" * 64, "source_hash": "sha256:" + "c" * 64},
                "working_digest": "sha256:" + "d" * 64}
    monkeypatch.setattr(client, "request_json", reply)
    assert client.get_shader_credits(args)["text"] == "é"
    assert seen["params"]["text_ref"] == text_ref and seen["params"]["offset_utf8"] == 4096
    with pytest.raises(HextileClientError):
        client.get_shader_credits({**args, "path": "/tmp/private"})
    monkeypatch.setattr(client, "request_json", lambda *a, **k: {**reply("GET", "", params={}), "raw_provenance": {}})
    with pytest.raises(HextileClientError):
        client.get_shader_credits(args)


def test_credits_distribution_summary_is_closed_without_raw_rights(monkeypatch) -> None:
    ref = {"origin": "builtin", "shaderId": "hx_starter"}
    args = {"shader": ref, "project_context_witness": "wit"}
    page = {"schema": 1, "target": ref, "section": "sources", "sources": [],
            "provenance_hash": "sha256:" + "a" * 64,
            "original_source_hash": "sha256:" + "b" * 64,
            "distribution": {"schema": 1, "rights": "declared", "source_hash": "sha256:" + "c" * 64,
                             "original_sha256": None, "licenses_total": 2, "has_opaque_fields": True}}
    client = Client("http://127.0.0.1:9")
    monkeypatch.setattr(client, "request_json", lambda *a, **k: page)
    assert client.get_shader_credits(args)["distribution"]["licenses_total"] == 2
    monkeypatch.setattr(client, "request_json", lambda *a, **k: {**page,
        "distribution": {**page["distribution"], "raw_licenses": ["private"]}})
    with pytest.raises(HextileClientError):
        client.get_shader_credits(args)


def test_register_forwards_digest_lease_and_seen(monkeypatch) -> None:
    digest = "sha256:" + "ab" * 32
    seen = [{"address": ["parameters", "fog"], "human": 1}]
    args = {"shader_id": "aurora", "request_id": "req-register", "schema": 2, "digest": digest,
            "lease": {"holder": "agent", "generation": 0}, "seen": seen}
    jsonschema.validate(args, _schema("register_shader_update")["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**args, "handle": "workspace_1"}, _schema("register_shader_update")["inputSchema"])
    saved = {"schema": 2, "save": "saved", "merge": [{"op": "set", "address": ["parameters", "fog"],
                                         "outcome": "kept", "value": 0.2}],
             "lease": {"holder": "agent", "generation": 0}, "commit": 3, "revision": 4}
    sent = {}
    client = Client("http://127.0.0.1:9")

    def request_json(method, path, body=None, **kwargs):
        sent["method"] = method
        sent["path"] = path
        sent["body"] = body
        return saved

    monkeypatch.setattr(client, "request_json", request_json)
    registered = client.register_shader_update(args)
    assert registered["merge"] == [{"op": "set", "address": ["parameters", "fog"],
                                    "outcome": "kept", "value": 0.2}]
    assert "kept_count" not in registered
    assert sent == {"method": "POST", "path": "/api/shaders/aurora/register",
                    "body": {"request_id": "req-register", "schema": 2, "digest": digest,
                             "lease": args["lease"], "seen": seen}}
    with pytest.raises(HextileClientError):
        client.register_shader_update({**args, "seen": [{"address": "parameters.fog", "human": 1}]})


def test_changed_kept_rows_stay_and_unchanged_kept_rows_are_omitted(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    changed = {"op": "set", "address": ["parameters", "fog"], "outcome": "kept",
               "before": 0.1, "value": 0.4, "human": 3}
    unchanged = {"op": "set", "address": ["parameters", "gain"], "outcome": "kept",
                 "before": 1, "value": 1, "human": 2}
    created = {"op": "create", "address": ["parameters", "haze"], "outcome": "kept", "value": 0.5}
    body = _saved_body()
    body["merge"] = [changed, unchanged, created]
    monkeypatch.setattr(client, "request_json", lambda *args, **kwargs: body)
    saved = client.get_shader_update(_package_args())
    assert saved["kept_count"] == 1
    assert saved["merge"] == [changed, created]
    assert saved["merge"][0]["address"] == ["parameters", "fog"]
    assert saved["merge"][0]["outcome"] == "kept"
    assert saved["merge"][0]["human"] == 3


def test_conflict_and_skipped_rows_keep_bounded_source(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    glsl = "void hxMain() {\n  gl_FragColor = vec4(1.0);\n}\n" * 8
    skipped = {"op": "set", "address": ["code"], "outcome": "skipped",
               "value": {"source.glsl": glsl}}
    conflict = {"op": "set", "address": ["code"], "outcome": "lost_to_human", "human": 4,
                "before": {"source.glsl": glsl}, "value": {"source.glsl": glsl + "\n"}}
    rewritten = {"op": "set", "address": ["code"], "outcome": "rewritten",
                 "value": {"source.glsl": glsl}}
    body = _saved_body()
    body["merge"] = [skipped, conflict, rewritten]
    monkeypatch.setattr(client, "request_json", lambda *args, **kwargs: body)
    saved = client.get_shader_update(_package_args())
    assert saved["merge"][0]["value"]["source.glsl"] == glsl
    assert saved["merge"][1]["before"]["source.glsl"] == glsl
    assert saved["merge"][1]["value"]["source.glsl"] == glsl + "\n"
    assert saved["merge"][1]["human"] == 4
    digest = saved["merge"][2]["value"]["files"][0]
    assert digest["path"] == "source.glsl" and digest["bytes"] == len(glsl.encode("utf-8"))
    assert glsl not in json.dumps(saved["merge"][2])
    huge = "void hxMain() {\n" + ("x" * 70000)
    body["merge"] = [{"op": "set", "address": ["code"], "outcome": "skipped",
                      "value": {"source.glsl": huge}}]
    with pytest.raises(HextileClientError) as caught:
        client.get_shader_update(_package_args())
    assert "Malformed Shader merge report" in str(caught.value)
    assert "xxx" not in str(caught.value)


def test_native_shader_extension_routes_are_explicit_and_closed() -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    names = {tool["name"] for tool in SHADER_EXTENSION_TOOLS}
    assert {"shader_list_assets", "shader_get_history", "shader_get_presets",
            "shader_get_project_conventions"} <= names
    assert "shader_get_proposal" not in names
    assert "shader_get_workspace" not in names
    assert "shader_stop_workspace" not in names
    assert "shader_recheck_update" not in names
    assert "shader_edit" in {tool["name"] for tool in TOOLS}
    assert "shader_edit" not in names
    assert {"shader_get_asset_state", "shader_rename_asset", "shader_delete_asset",
            "shader_open_asset", "shader_create_asset", "shader_fork_asset",
            "shader_duplicate_asset",
            "shader_save_as", "shader_import_bundle", "shader_get_operation"} <= names
    assert {"shader_save_preset", "shader_apply_preset", "shader_rename_preset", "shader_delete_preset",
            "shader_checkpoint", "shader_restore_revision", "shader_copy_revision",
            "shader_history_retention"} <= names
    assert "shader_apply_mutation" not in names
    server = HextileMcpServer(client=mock.Mock())
    listed = server.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert names <= {tool["name"] for tool in listed["result"]["tools"]}
    assert names <= set(server._handlers)
    for tool in SHADER_EXTENSION_TOOLS:
        assert tool["inputSchema"]["additionalProperties"] is False
        assert not {"actor", "mutation", "authority_ticket", "path"} & set(tool["inputSchema"]["properties"])


def test_change_shader_id_keeps_the_original_request_on_lost_reply(monkeypatch):
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    base = {"kind": "saved", "working_revision": 3, "document_hash": "sha256:" + "a" * 64,
            "source_hash": "sha256:" + "b" * 64}
    args = {"shader": {"origin": "user", "shaderId": "aurora_copy"}, "new_shader_id": "aurora",
            "request_id": "b5897a63-59a1-4d8f-aecb-36ba083fc1ea", "project_context_witness": "proof",
            "base": base}
    tool = next(row for row in SHADER_EXTENSION_TOOLS if row["name"] == "shader_change_id")
    jsonschema.validate(args, tool["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**args, "shader": {"origin": "builtin", "shaderId": "aurora"}}, tool["inputSchema"])
    receipt = {"status": "committed", "shader_id": "aurora", "previous_shader_id": "aurora_copy",
               "revision": 3, "commit": 5, "digest": base["document_hash"], "base": base}
    client = Client("http://127.0.0.1:9")
    post = mock.Mock(side_effect=[HextileClientError("lost reply", kind="app_down"), receipt])
    monkeypatch.setattr(client, "_shader_request", post)
    handler = HextileMcpServer(client=client)._handlers["shader_change_id"]
    with pytest.raises(HextileClientError) as unknown:
        handler(args)
    assert unknown.value.receipt["request_id"] == args["request_id"]
    assert handler(args) == receipt
    expected = mock.call("POST", "/api/shaders/agent-operations/change-id", {
        **args, "confirmation_scope": {"operation": "change_id", "shader": args["shader"], "new_shader_id": "aurora"},
    })
    assert post.call_args_list == [expected, expected]


def test_named_history_client_forwards_closed_intent_and_keeps_unknown_request(monkeypatch):
    from hextile_client import Client, HextileClientError
    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    shader = {"origin": "user", "shaderId": "aurora"}
    base = {"kind": "saved", "working_revision": 2,
            "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64}
    args = {"request_id": request_id, "shader": shader, "project_context_witness": "wit",
            "base": base, "expected_working_digest": "sha256:" + "c" * 64,
            "library_intent": "saved",
            "confirmation_scope": {"operation": "shader_checkpoint_save", "shader": shader},
            "action": "save", "title": "Before"}
    sent = []
    monkeypatch.setattr(client, "request_json", lambda method, path, body:
                        sent.append((method, path, body)) or {"request_id": request_id,
                            "operation": "shader_checkpoint_save", "state": "saved"})
    assert client.shader_checkpoint(args)["state"] == "saved"
    assert sent == [("POST", "/api/shaders/agent-operations/checkpoint", args)]
    with pytest.raises(HextileClientError):
        client.shader_checkpoint({**args, "confirmation_scope": {"operation": "shader_checkpoint_remove", "shader": shader}})
    with pytest.raises(HextileClientError):
        client.shader_checkpoint({**args, "mutation": {"kind": "checkpoint_save"}})


def test_checkpoint_retention_and_history_match_seal_on_demand(monkeypatch):
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tools = {tool["name"]: tool for tool in SHADER_EXTENSION_TOOLS}
    checkpoint, retention = tools["shader_checkpoint"], tools["shader_history_retention"]
    assert ("Seals the current version as a named restore point; edits otherwise autosave without new "
            "revisions.") in checkpoint["description"]
    assert "title" not in checkpoint["inputSchema"]["required"]
    assert "target" not in checkpoint["inputSchema"]["required"]
    assert "Built-ins in developer mode" in retention["description"]
    assert "not recoverable" in retention["description"]
    assert "deletes" in retention["description"]
    assert "keeps only the head" in retention["description"] and "human_only" in retention["description"]
    assert {"request_id", "studio_surface_id"} <= set(retention["inputSchema"]["properties"])
    assert "seal" in tools["shader_get_history"]["description"]
    authoring = (ROOT / "skills" / "shader" / "references" / "authoring.md").read_text(encoding="utf-8")
    assert ("`shader_edit` autosaves to the working copy. A revision is cut only by a checkpoint, an output, "
            "or your first edit after the human (saved as 'Before agent edit').") in authoring

    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    shader = {"origin": "builtin", "shaderId": "aurora"}
    sent = []
    monkeypatch.setattr(client, "request_json", lambda method, path, body=None, **kwargs: sent.append(body) or (
        {"schema": 1, "shader": shader, "project_context_witness": "wit", "kind": "revisions",
         "entries": [{"document_ref": "rev:3", "seal": {"reason": "agent_handoff", "actor": "agent",
                                                       "at": "2026-11-16T00:00:00Z"}},
                     {"document_ref": "rev:4", "seal": None, "package_missing": True}], "next_cursor": None}
        if path.endswith("/history") else
        {"preview_token": "sha256:" + "d" * 64} if body.get("action") == "preview" else
        {"request_id": request_id, "operation": body["confirmation_scope"]["operation"], "state": "saved"}))
    head = {"request_id": request_id, "shader": shader, "project_context_witness": "wit", "action": "save"}
    assert client.shader_checkpoint(head)["state"] == "saved"
    assert "title" not in sent[-1] and "target" not in sent[-1]
    preview = {"request_id": request_id, "shader": shader, "project_context_witness": "wit",
               "base": {"kind": "saved", "working_revision": 2,
                        "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64},
               "action": "preview", "mode": "checkpoints"}
    assert client.shader_history_retention(preview)["preview_token"]
    assert sent[-1]["request_id"] == request_id
    rows = client.get_shader_history({"shader": shader, "project_context_witness": "wit"})["entries"]
    assert [row["seal"] and row["seal"]["reason"] for row in rows] == ["agent_handoff", None]
    assert rows[1]["package_missing"] is True
    for bad in ({"reason": "autosave", "actor": "agent", "at": "t"}, {"reason": "output", "actor": "agent"},
                {"reason": "output", "actor": "agent", "at": "t", "extra": 1}, {"reason": "output", "actor": 1, "at": "t"},
                {"reason": "output", "actor": "a" * 65, "at": "t"}, "output"):
        monkeypatch.setattr(client, "request_json", lambda *_a, bad=bad, **_k: {
            "schema": 1, "shader": shader, "project_context_witness": "wit", "kind": "revisions",
            "entries": [{"document_ref": "rev:3", "seal": bad}], "next_cursor": None})
        with pytest.raises(HextileClientError):
            client.get_shader_history({"shader": shader, "project_context_witness": "wit"})
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: {
        "schema": 1, "shader": shader, "project_context_witness": "wit", "kind": "revisions",
        "entries": [{"document_ref": "rev:3", "package_missing": "yes"}], "next_cursor": None})
    with pytest.raises(HextileClientError):
        client.get_shader_history({"shader": shader, "project_context_witness": "wit"})


def test_library_history_compact_accepts_documented_confirmation(monkeypatch):
    """A library compact that follows the tool text and schema reaches history-retention."""
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tool = next(item for item in SHADER_EXTENSION_TOOLS if item["name"] == "shader_history_retention")
    assert 'confirmation_scope {operation:"shader_history_retention"}' in tool["description"]
    assert "ignored on compact" in tool["description"]
    assert tool["inputSchema"]["properties"]["preview_operation"]["const"] == "compact"

    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    shader = {"origin": "user", "shaderId": "aurora"}
    base = {"kind": "saved", "working_revision": 2,
            "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64}
    preview_token = "sha256:" + "d" * 64
    documented = {
        "shader": shader, "project_context_witness": "wit", "base": base,
        "action": "compact", "mode": "current", "request_id": request_id,
        "preview_token": preview_token, "preview_operation": "compact",
        "library_intent": "saved",
        "confirmation_scope": {"operation": "shader_history_retention", "shader": shader},
    }
    sent = []

    def reply(method, path, body=None, **kwargs):
        sent.append((method, path, body))
        return {"request_id": request_id, "operation": "shader_history_compact", "state": "saved"}

    monkeypatch.setattr(client, "request_json", reply)
    assert client.shader_history_retention(documented)["state"] == "saved"
    expected = {key: value for key, value in documented.items() if key != "preview_operation"}
    expected["expected_working_digest"] = base["document_hash"]
    assert sent == [("POST", "/api/shaders/agent-operations/history-retention", expected)]
    internal = {**expected, "confirmation_scope": {"operation": "shader_history_compact", "shader": shader}}
    assert client.shader_history_retention(internal)["state"] == "saved"
    assert sent[-1][2]["confirmation_scope"]["operation"] == "shader_history_compact"


def test_delete_shader_asset_forwards_exact_intent_and_recovers_unknown(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    ref = {"origin": "user", "shaderId": "aurora"}
    body = {"request_id": request_id, "shader": ref, "project_context_witness": "wit",
            "base": {"kind": "saved", "working_revision": 1,
                     "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64},
            "expected_working_digest": "sha256:" + "a" * 64,
            "library_intent": "saved", "confirmation_scope": {"operation": "delete", "shader": ref}}
    sent = []

    def reply(method, path, payload):
        sent.append((method, path, payload))
        if path.endswith("/delete"):
            return {"stack": "v2", "deleted": True, "shader_id": ref["shaderId"], "origin": ref["origin"]}
        return {"request_id": request_id,
                "operation": "shader_save_as" if path.endswith("/save-as") else "shader_open_asset",
                "state": "applied"}

    monkeypatch.setattr(client, "request_json", reply)
    assert client.delete_shader_asset(body)["deleted"] is True
    assert sent == [("POST", "/api/shaders/agent-operations/delete", body)]
    with pytest.raises(HextileClientError):
        client.delete_shader_asset({**body, "confirmation_scope": {"operation": "rename", "shader": ref}})
    mounted = {"request_id": request_id, "shader": ref, "project_context_witness": "wit",
               "studio_surface_id": "surface", "expected_edit_sequence": 2,
               "target": {"origin": "builtin", "shaderId": "hx_starter"}}
    assert client.open_shader_asset(mounted)["state"] == "applied"
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/open", mounted)
    same_target = {**mounted, "target": ref}
    assert client.open_shader_asset(same_target)["state"] == "applied"
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/open", same_target)
    save = {key: value for key, value in mounted.items() if key != "target"}
    as_copy = {**save, "title": "A copy"}
    assert client.save_shader_as(as_copy)["state"] == "applied"
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/save-as", as_copy)
    with pytest.raises(HextileClientError):
        client.save_shader_as({**as_copy, "title": ""})


def test_open_shader_asset_asks_without_requiring_the_mounted_pair(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    ref = {"origin": "user", "shaderId": "aurora"}
    target = {"origin": "builtin", "shaderId": "hx_starter"}
    bare = {"request_id": request_id, "project_context_witness": "wit", "target": target}
    sent = []
    states = iter(["requested", "dismissed", "superseded", "pending"])

    def reply(method, path, payload):
        sent.append((method, path, payload))
        state = next(states)
        receipt = {"request_id": request_id, "operation": "shader_open_asset", "state": state}
        if state == "requested":
            receipt["force_ignored"] = True
        if state == "pending":
            receipt["forced"] = True
        return receipt

    monkeypatch.setattr(client, "request_json", reply)
    asked = client.open_shader_asset(bare)
    assert asked["state"] == "requested" and asked["force_ignored"] is True
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/open", bare)
    assert client.open_shader_asset(bare)["state"] == "dismissed"
    assert client.open_shader_asset(bare)["state"] == "superseded"
    forced = {**bare, "force": True, "shader": ref, "studio_surface_id": "surface"}
    assert client.open_shader_asset(forced)["forced"] is True
    assert sent[-1][2]["force"] is True and sent[-1][2]["shader"] == ref
    with pytest.raises(HextileClientError):
        client.open_shader_asset({**bare, "shader": ref})
    with pytest.raises(HextileClientError):
        client.open_shader_asset({**forced, "force": "yes"})

    def unknown(method, path, payload):
        return {"request_id": request_id, "operation": "shader_open_asset", "state": "holding"}

    monkeypatch.setattr(client, "request_json", unknown)
    with pytest.raises(HextileClientError) as exc:
        client.open_shader_asset(bare)
    assert exc.value.kind == "shader_operation_outcome_unknown"

    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tool = next(row for row in SHADER_EXTENSION_TOOLS if row["name"] == "shader_open_asset")
    assert tool["inputSchema"]["required"] == ["request_id", "project_context_witness", "target"]
    assert tool["inputSchema"]["properties"]["force"] == {"type": "boolean", "default": False}
    assert "get_live_context(view=\"shader\").agent_open" in tool["description"]
    jsonschema.validate(bare, tool["inputSchema"])
    jsonschema.validate(forced, tool["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**bare, "shader": ref}, tool["inputSchema"])


def test_shader_refusals_keep_code_message_and_next_step(monkeypatch) -> None:
    """A {code, message, next_step} body is the refusal. Other HTTP text stays raw."""
    from hextile_client import error_payload
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    digest = "sha256:" + "a" * 64
    shader = {"origin": "user", "shaderId": "aurora"}
    base = {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}
    open_args = {"request_id": request_id, "project_context_witness": "wit",
                 "target": {"origin": "builtin", "shaderId": "hx_starter"}}
    cases = (
        ("open", open_args, 403, {
            "code": "open_blocked",
            "message": "The user does not allow agents to open Shaders.",
            "next_step": "Ask the user in chat, or keep working on the open Shader.",
        }),
        ("open", open_args, 403, {
            "code": "open_blocked_session",
            "message": "The user blocked agent opens for this session.",
            "next_step": "Ask the user in chat; they can unblock in the MCP panel.",
        }),
        ("delete", {"request_id": request_id, "shader": shader, "project_context_witness": "wit",
                    "base": base, "expected_working_digest": digest, "library_intent": "saved",
                    "confirmation_scope": {"operation": "delete", "shader": shader}}, 409, {
            "code": "request_conflict",
            "message": "This request id already has a different delete.",
            "next_step": "Replay the original delete or choose a new request id.",
        }),
        ("duplicate", {"request_id": request_id, "project_context_witness": "wit",
                       "shader": shader, "base": base}, 409, {
            "code": "shader_refused",
            "message": "Duplicate source base changed.",
            "next_step": "Reread shader_get_asset_state.",
        }),
    )

    def refuse(detail: dict, status: int):
        def fail(method, path, body=None, **kwargs):
            raw = json.dumps({"detail": detail})
            raise HextileClientError(
                f"HTTP {status} {method} {path}: {raw}",
                status_code=status, body=raw, kind="http")
        return fail

    for kind, args, status, detail in cases:
        monkeypatch.setattr(client, "request_json", refuse(detail, status))
        call = {"open": client.open_shader_asset, "delete": client.delete_shader_asset,
                "duplicate": client.duplicate_shader_asset}[kind]
        with pytest.raises(HextileClientError) as refused:
            call(args)
        assert refused.value.status_code == status
        assert str(refused.value) == detail["message"]
        assert refused.value.receipt == detail
        payload = error_payload(refused.value)
        assert payload["code"] == detail["code"]
        assert payload["message"] == detail["message"]
        assert payload["next_step"] == detail["next_step"]
        assert payload["error"] == detail["message"]
        assert "HTTP " not in payload["error"]

    raw = json.dumps({"detail": {"code": "stale_snapshot", "message": "Mounted Shader changed"}})

    def plain(method, path, body=None, **kwargs):
        raise HextileClientError(f"HTTP 409 {method} {path}: {raw}", status_code=409, body=raw, kind="http")

    monkeypatch.setattr(client, "request_json", plain)
    with pytest.raises(HextileClientError) as unchanged:
        client.open_shader_asset(open_args)
    assert unchanged.value.receipt is None
    assert str(unchanged.value).startswith("HTTP 409 POST /api/shaders/agent-operations/open:")

    def down(method, path, body=None, **kwargs):
        structured = json.dumps({"detail": cases[0][3]})
        raise HextileClientError(f"HTTP 503 {method} {path}: {structured}",
                                 status_code=503, body=structured, kind="http")

    monkeypatch.setattr(client, "request_json", down)
    with pytest.raises(HextileClientError) as unknown:
        client.open_shader_asset(open_args)
    assert unknown.value.kind == "shader_operation_outcome_unknown"

    session = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    parameters = {"code": "parameters_unavailable",
                  "message": "Open a Shader in the Workshop, then read its parameters.",
                  "next_step": "Open a Shader in the Workshop, then read its parameters."}
    monkeypatch.setattr(client, "request_json", refuse(parameters, 409))
    with pytest.raises(HextileClientError) as read:
        client.get_shader_parameters(session_id=session)
    assert read.value.receipt == parameters
    assert error_payload(read.value)["error"] == parameters["message"]


def test_delete_asset_uses_document_hash_when_the_digest_is_omitted(monkeypatch) -> None:
    from hextile_client import error_payload
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    digest = "sha256:" + "a" * 64
    other = "sha256:" + "c" * 64
    shader = {"origin": "user", "shaderId": "aurora"}
    base = {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}
    body = {"request_id": request_id, "shader": shader, "project_context_witness": "wit",
            "base": base, "library_intent": "saved",
            "confirmation_scope": {"operation": "delete", "shader": shader}}
    sent = []

    def reply(method, path, payload=None, **kwargs):
        sent.append(payload)
        return {"stack": "v2", "deleted": True, "shader_id": shader["shaderId"], "origin": "user"}

    monkeypatch.setattr(client, "request_json", reply)
    assert client.delete_shader_asset(body)["deleted"] is True
    assert "expected_working_digest" not in body
    assert sent[-1]["expected_working_digest"] == digest
    explicit = {**body, "expected_working_digest": digest}
    assert client.delete_shader_asset(explicit)["deleted"] is True
    assert sent[-1]["expected_working_digest"] == digest
    count = len(sent)
    with pytest.raises(HextileClientError) as mismatch:
        client.delete_shader_asset({**body, "expected_working_digest": other})
    assert len(sent) == count
    refusal = error_payload(mismatch.value)
    assert refusal["code"] == "invalid_arguments" and "expected_working_digest" in refusal["message"]
    assert refusal["next_step"] == "Omit expected_working_digest or set it to base.document_hash."
    assert "defaults to base.document_hash" in next(
        row for row in SHADER_EXTENSION_TOOLS if row["name"] == "shader_delete_asset")["description"]

    tool = next(row for row in SHADER_EXTENSION_TOOLS if row["name"] == "shader_delete_asset")
    phrase = "base.document_hash from shader_get_asset_state/shader_list_assets"
    assert phrase in tool["description"]
    assert tool["inputSchema"]["properties"]["expected_working_digest"]["description"] == (
        "Use base.document_hash from shader_get_asset_state/shader_list_assets.")
    assert "expected_working_digest" not in tool["inputSchema"]["required"]
    jsonschema.validate(body, tool["inputSchema"])
    jsonschema.validate(explicit, tool["inputSchema"])


def test_rename_and_delete_receipts_match_route_bodies(monkeypatch) -> None:
    """The route body is the receipt. A request id, an extra operation, or the wrong target is not success."""
    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    ref = {"origin": "user", "shaderId": "aurora"}
    project = {"origin": "project", "shaderId": "aurora"}
    digest = "sha256:" + "a" * 64
    base = {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}
    rename = {"request_id": request_id, "shader": ref, "project_context_witness": "wit",
              "base": base, "expected_working_digest": digest, "title": "Renamed",
              "library_intent": "saved", "confirmation_scope": {"operation": "rename", "shader": ref}}
    removal = {key: value for key, value in rename.items() if key != "title"}
    removal["confirmation_scope"] = {"operation": "delete", "shader": ref}
    lease = {"holder": "agent", "generation": 0}
    renamed = {"stack": "v2", "shader_id": "aurora", "title": "Renamed", "tags": ["e2e"],
               "revision": 9, "commit": 9, "digest": digest, "lease": lease}
    deleted = {"stack": "v2", "deleted": True, "shader_id": "aurora", "origin": "user"}
    replies = {"rename": renamed, "delete": deleted}

    sent = []

    def reply(method, path, payload=None, **kwargs):
        sent.append(path)
        if path.endswith("/rename"):
            return replies["rename"]
        if path.endswith("/delete"):
            return replies["delete"]
        raise AssertionError(path)

    monkeypatch.setattr(client, "request_json", reply)
    assert client.rename_shader_asset(rename)["title"] == "Renamed"
    assert client.delete_shader_asset(removal)["origin"] == "user"

    def reject(kind, body, call):
        replies[kind] = body
        with pytest.raises(HextileClientError) as caught:
            call()
        assert caught.value.kind == "shader_operation_outcome_unknown"

    reject("rename", {"request_id": request_id, "state": "saved"}, lambda: client.rename_shader_asset(rename))
    reject("rename", {**renamed, "operation": "shader_library_commit"}, lambda: client.rename_shader_asset(rename))
    reject("rename", {**renamed, "origin": "user"}, lambda: client.rename_shader_asset(rename))
    reject("rename", {**renamed, "title": "Other"}, lambda: client.rename_shader_asset(rename))
    reject("rename", {**renamed, "shader_id": "other"}, lambda: client.rename_shader_asset(rename))
    replies["rename"] = renamed
    reject("delete", {"request_id": request_id, "operation": "shader_delete_asset", "state": "saved"},
           lambda: client.delete_shader_asset(removal))
    reject("delete", {**deleted, "origin": "project"}, lambda: client.delete_shader_asset(removal))
    reject("delete", {**deleted, "shader_id": "other"}, lambda: client.delete_shader_asset(removal))
    reject("delete", {**deleted, "operation": "delete"}, lambda: client.delete_shader_asset(removal))
    def refuse_other_shelf(call):
        before = len(sent)
        with pytest.raises(HextileClientError) as caught:
            call()
        assert caught.value.status_code == 422, caught.value
        assert caught.value.kind == "other"
        assert "user" in str(caught.value)
        assert len(sent) == before

    project_rename = {**rename, "shader": project,
                      "confirmation_scope": {"operation": "rename", "shader": project}}
    replies["rename"] = renamed
    refuse_other_shelf(lambda: client.rename_shader_asset(project_rename))
    project_delete = {**removal, "shader": project,
                      "confirmation_scope": {"operation": "delete", "shader": project}}
    replies["delete"] = deleted
    refuse_other_shelf(lambda: client.delete_shader_asset(project_delete))
    replies["delete"] = {"stack": "v2", "deleted": True, "shader_id": "aurora", "origin": "project"}
    refuse_other_shelf(lambda: client.delete_shader_asset(project_delete))
    builtin = {"origin": "builtin", "shaderId": "aurora"}
    builtin_rename = {**rename, "shader": builtin,
                      "confirmation_scope": {"operation": "rename", "shader": builtin}}
    replies["rename"] = renamed
    refuse_other_shelf(lambda: client.rename_shader_asset(builtin_rename))
    builtin_delete = {**removal, "shader": builtin,
                      "confirmation_scope": {"operation": "delete", "shader": builtin}}
    refuse_other_shelf(lambda: client.delete_shader_asset(builtin_delete))


def test_native_new_and_fork_forward_only_closed_creation(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    sent = []
    digest = "sha256:" + "a" * 64
    monkeypatch.setattr(client, "request_json", lambda method, path, body:
                        sent.append((method, path, body)) or {"schema": 1, "request_id": body["request_id"],
                            "operation": "shader_create_asset" if body["action"] == "new" else "shader_fork_asset",
                            "scope": "creation", "project_context_witness": body["project_context_witness"],
                            "state": "saved", "receipt": {
                                "stack": "v2", "shader": {"origin": "user", "shaderId": "result"},
                                "working_revision": 1, "document_hash": digest, "title": "Untitled Shader",
                                "base": {"kind": "saved", "working_revision": 1, "document_hash": digest,
                                         "source_hash": digest}}})
    common = {"request_id": "b5897a63-59a1-4d8f-aecb-36ba083fc1ea",
              "project_context_witness": "wit"}
    new = {**common, "action": "new", "template_id": "hx_starter"}
    assert client.create_shader_asset(new)["state"] == "saved"
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/create", new)
    with pytest.raises(HextileClientError):
        client.create_shader_asset({**new, "template_id": "arbitrary"})
    fork = {**common, "action": "fork", "shader": {"origin": "user", "shaderId": "source"},
            "expected_document_hash": "sha256:" + "a" * 64}
    assert client.fork_shader_asset(fork)["state"] == "saved"
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/create", fork)
    with pytest.raises(HextileClientError):
        client.fork_shader_asset({**fork, "actor": "human"})


def test_duplicate_saved_shader_posts_once_and_recovers_the_source_request(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    sent = []
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    shader = {"origin": "user", "shaderId": "source"}
    base = {"kind": "saved", "working_revision": 3, "document_hash": "sha256:" + "a" * 64,
            "source_hash": "sha256:" + "b" * 64}
    body = {"request_id": request_id, "project_context_witness": "wit", "shader": shader, "base": base,
            "destination_origin": "project"}
    digest = "sha256:" + "d" * 64
    saved = {"schema": 1, "request_id": request_id, "operation": "shader_duplicate_asset", "state": "saved",
             "shader": shader, "project_context_witness": "wit", "receipt": {
                 "shader": {"origin": "project", "shaderId": "shader_copy"}, "working_revision": 1,
                 "document_hash": digest, "source_hash": digest, "manifest_hash": digest, "placement": "placed"}}
    refused = {"schema": 1, "request_id": request_id, "operation": "shader_duplicate_asset", "state": "refused",
               "shader": shader, "project_context_witness": "wit", "error": {"message": "Source Shader is not saved"}}
    unknown_created = {"schema": 1, "request_id": request_id, "operation": "shader_duplicate_asset",
                       "state": "unknown", "shader": shader, "project_context_witness": "wit",
                       "created": {"shader": {"origin": "project", "shaderId": "shader_copy"},
                                   "working_revision": 1, "document_hash": digest, "source_hash": digest,
                                   "manifest_hash": digest}, "placement": "unavailable"}
    unknown = {key: value for key, value in unknown_created.items() if key not in {"created", "placement"}}
    created_shader = {"origin": "user", "shaderId": "shader_copy"}
    creation_saved = {"schema": 1, "request_id": request_id, "operation": "shader_duplicate_asset",
                      "scope": "creation", "state": "saved", "project_context_witness": "wit",
                      "receipt": {"stack": "v2", "shader": created_shader, "working_revision": 1,
                                  "document_hash": digest, "origin": "user", "shaderId": "shader_copy",
                                  "title": "Source Copy"}}
    creation_refused = {"schema": 1, "request_id": request_id, "operation": "shader_duplicate_asset",
                        "scope": "creation", "state": "refused", "project_context_witness": "wit",
                        "error": {"code": "shader_refused", "message": "Source Shader is not saved.",
                                  "next_step": "Reread shader_get_asset_state."}}
    creation_unknown = {"schema": 1, "request_id": request_id, "operation": "shader_duplicate_asset",
                        "scope": "creation", "state": "unknown", "project_context_witness": "wit"}
    mode = {"kind": "saved"}
    asset_replies = {"saved": saved, "refused": refused, "created": unknown_created, "unknown": unknown,
                     "thin": {"request_id": request_id, "operation": "shader_duplicate_asset"},
                     "schema_bool": {**saved, "schema": True}, "schema_float": {**saved, "schema": 1.0}}
    creation_replies = {"saved": creation_saved, "refused": creation_refused, "created": creation_unknown,
                        "unknown": creation_unknown,
                        "thin": {"request_id": request_id, "operation": "shader_duplicate_asset"},
                        "schema_bool": {**creation_saved, "schema": True},
                        "schema_float": {**creation_saved, "schema": 1.0}}

    def reply(method, path, payload=None, **kwargs):
        sent.append((method, path, payload))
        if path.endswith("/duplicate") and mode["kind"] == "lost":
            raise HextileClientError("lost", kind="app_down", status_code=503)
        params = kwargs.get("params") or {}
        table = creation_replies if path.endswith("/duplicate") or params.get("scope") == "creation" else asset_replies
        return table[mode["kind"]]

    monkeypatch.setattr(client, "request_json", reply)
    mode["kind"] = "lost"
    with pytest.raises(HextileClientError) as lost:
        client.duplicate_shader_asset(body)
    mode["kind"] = "saved"
    assert lost.value.kind == "shader_operation_outcome_unknown"
    assert lost.value.receipt == {"request_id": request_id, "scope": "creation"}
    assert sent == [("POST", "/api/shaders/agent-operations/duplicate", body)]
    assert client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit",
                                        "shader": shader})["receipt"]["placement"] == "placed"
    assert client.duplicate_shader_asset(body)["receipt"]["shaderId"] == "shader_copy"
    assert client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit",
                                        "scope": "creation"})["receipt"]["title"] == "Source Copy"
    assert [item[1] for item in sent].count("/api/shaders/agent-operations/duplicate") == 2
    with pytest.raises(HextileClientError):
        client.duplicate_shader_asset({**body, "destination_origin": "builtin"})
    with pytest.raises(HextileClientError):
        client.duplicate_shader_asset({**body, "actor": "human"})
    with pytest.raises(HextileClientError) as bad_origin:
        client.duplicate_shader_asset({**body, "shader": {"origin": {"shelf": "user"}, "shaderId": "source"}})
    assert bad_origin.value.status_code == 422
    with pytest.raises(HextileClientError) as bad_destination:
        client.duplicate_shader_asset({**body, "destination_origin": ["project"]})
    assert bad_destination.value.status_code == 422
    assert [item[1] for item in sent].count("/api/shaders/agent-operations/duplicate") == 2
    mode["kind"] = "refused"
    assert client.duplicate_shader_asset(body)["state"] == "refused"
    assert client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit",
                                        "shader": shader})["state"] == "refused"
    mode["kind"] = "created"
    assert client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit",
                                        "shader": shader})["placement"] == "unavailable"
    mode["kind"] = "unknown"
    assert client.duplicate_shader_asset(body)["state"] == "unknown"
    mode["kind"] = "thin"
    with pytest.raises(HextileClientError) as thin:
        client.duplicate_shader_asset(body)
    assert thin.value.kind == "shader_operation_outcome_unknown"
    with pytest.raises(HextileClientError) as thin_status:
        client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit", "shader": shader})
    assert thin_status.value.kind == "other"
    for kind, schema in (("schema_bool", True), ("schema_float", 1.0)):
        mode["kind"] = kind
        with pytest.raises(HextileClientError) as bad_schema:
            client.duplicate_shader_asset(body)
        assert bad_schema.value.kind == "shader_operation_outcome_unknown"
        with pytest.raises(HextileClientError) as bad_status:
            client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit",
                                        "shader": shader})
        assert bad_status.value.kind == "other"


def test_malformed_2xx_on_shader_mutations_is_outcome_unknown(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    digest = "sha256:" + "a" * 64
    shader = {"origin": "user", "shaderId": "aurora"}
    delete = {"request_id": request_id, "shader": shader, "project_context_witness": "wit",
              "base": {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest},
              "library_intent": "saved", "confirmation_scope": {"operation": "delete", "shader": shader}}
    duplicate = {"request_id": request_id, "shader": shader, "project_context_witness": "wit",
                 "base": delete["base"], "destination_origin": "project"}

    def malformed(method, path, payload=None, **kwargs):
        raise HextileClientError("bad body", kind="other", status_code=200)

    monkeypatch.setattr(client, "request_json", malformed)
    with pytest.raises(HextileClientError) as odd:
        client.delete_shader_asset(delete)
    assert odd.value.kind == "shader_operation_outcome_unknown"
    assert odd.value.receipt == {"request_id": request_id}
    with pytest.raises(HextileClientError) as odd:
        client.duplicate_shader_asset(duplicate)
    assert odd.value.kind == "shader_operation_outcome_unknown"
    assert odd.value.receipt == {"request_id": request_id, "scope": "creation"}


def test_import_bundle_uses_only_selected_grant_and_closed_receipt(monkeypatch) -> None:
    # The MCP host may be Linux while the APP owns Windows-native paths.
    monkeypatch.setattr("hextile_client.Path", PurePosixPath)
    client = Client("http://127.0.0.1:9")
    digest = "sha256:" + "b" * 64
    args = {"request_id": "b5897a63-59a1-4d8f-aecb-36ba083fc1ea", "project_context_witness": "wit",
            "input_path": "D:/task/input.hexshader", "collision_intent": "fork"}
    receipt = {"schema": 1, "request_id": args["request_id"], "operation": "shader_import_bundle",
        "scope": "creation", "state": "saved", "project_context_witness": "wit", "receipt": {
            "shader": {"origin": "user", "shaderId": "imported"}, "working_revision": 1,
            "document_hash": digest, "source_hash": digest, "manifest_hash": None, "bundle_sha256": digest}}
    calls = []
    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        return receipt
    monkeypatch.setattr(client, "request_json", reply)
    assert client.import_shader_bundle(args) == receipt
    assert calls[-1][:3] == ("POST", "/api/shaders/agent-operations/import-bundle", args)
    assert client.import_shader_bundle({**args, "bundle_sha256": digest}) == receipt
    for native in (r"C:\task\input.hexshader", "C:/task/input.hexshader", r"\\server\share\input.hexshader", "/data/input.hexshader"):
        assert client.import_shader_bundle({**args, "input_path": native}) == receipt
        assert calls[-1][2]["input_path"] == native
    for relative in ("input.hexshader", r"C:input.hexshader", r"\input.hexshader"):
        with pytest.raises(HextileClientError): client.import_shader_bundle({**args, "input_path": relative})
    assert client.get_shader_operation({"request_id": args["request_id"], "scope": "creation",
        "project_context_witness": "wit"}) == receipt
    for changed in ({"input_path": "relative.hexshader"}, {"collision_intent": "replace"},
                    {"grant_id": "obsolete"}, {"shader": {"origin": "user", "shaderId": "dummy"}},
                    {"bundle_sha256": "sha256:" + "c" * 64}):
        with pytest.raises(HextileClientError): client.import_shader_bundle({**args, **changed})
    for change in ({"request_id": "another"}, {"project_context_witness": "another"},
                   {"scope": "asset"}, {"receipt": {**receipt["receipt"], "private": True}}):
        monkeypatch.setattr(client, "request_json", lambda *a, row={**receipt, **change}, **k: row)
        with pytest.raises(HextileClientError): client.import_shader_bundle(args)


def test_native_shader_extension_transport_and_unknown_outcome(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    calls = []
    rename_digest = "sha256:" + "d" * 64
    renamed = {"stack": "v2", "shader_id": "aurora", "title": "Renamed", "tags": ["night"],
               "revision": 2, "commit": 4, "digest": rename_digest,
               "lease": {"holder": "agent", "generation": 0}}

    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        if path.endswith("/rename"):
            return renamed
        if body:
            return {"request_id": body["request_id"], "state": "applied"}
        if path.endswith("/asset-state"):
            return {"schema": 2, "shader": {"origin": "user", "shaderId": "aurora"},
                    "project_context_witness": "wit", "status": "saved", "provenance": "saved",
                    "base": {}, "capability": {}, "writable": False, "save_state": "saved"}
        return {"state": "applied"}

    monkeypatch.setattr(client, "request_json", reply)
    ref = {"origin": "user", "shaderId": "aurora"}
    assert client.get_shader_asset_state({"shader": ref, "project_context_witness": "wit"})["status"] == "saved"
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    base = {"kind": "saved", "working_revision": 1, "document_hash": "sha256:" + "a" * 64,
            "source_hash": "sha256:" + "b" * 64}
    body = {"request_id": request_id, "shader": ref, "project_context_witness": "wit",
            "base": base, "expected_working_digest": "sha256:" + "c" * 64, "title": "Renamed",
            "confirmation_scope": {"operation": "rename", "shader": ref}}
    assert client.rename_shader_asset(body) == renamed
    assert calls[0][1].endswith("/asset-state")
    assert calls[1][1].endswith("/rename")
    assert calls[1][2] == {**body, "library_intent": "saved"}
    assert client.get_shader_operation({"request_id": request_id, "shader": ref,
                                        "project_context_witness": "wit"}) == {"state": "applied"}
    assert calls[2][1].endswith("/operations/" + request_id)
    with pytest.raises(HextileClientError) as error:
        client.rename_shader_asset({**body, "actor": "human"})
    assert error.value.status_code == 422
    with pytest.raises(HextileClientError) as wrong_version:
        client.rename_shader_asset({**body, "request_id": "00000000-0000-1000-8000-000000000000"})
    assert wrong_version.value.status_code == 422
    monkeypatch.setattr(client, "request_json", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        HextileClientError("connection lost", kind="app_down")))
    with pytest.raises(HextileClientError) as unknown:
        client.rename_shader_asset(body)
    assert unknown.value.kind == "shader_operation_outcome_unknown"
    assert unknown.value.receipt == {"request_id": request_id}


def test_native_shader_discovery_transport_rejects_unbounded_results(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    calls = []
    monkeypatch.setattr(client, "request_json", lambda method, path, body=None, **kwargs:
                        calls.append((method, path, kwargs)) or
                        ({"schema": 1, "project_context_witness": "wit", "digest": None,
                          "writable": False, "profiles": []} if path.endswith("/project-conventions")
                         else {"schema": 1, "shader": {"origin": "user", "shaderId": "aurora"},
                               "project_context_witness": "wit", "kind": "revisions",
                               "entries": [], "next_cursor": None} if path.endswith("/history")
                         else {"schema": 2, "shader": {"origin": "user", "shaderId": "aurora"},
                               "project_context_witness": "wit", "provenance": "saved",
                               "entries": []} if path.endswith("/presets")
                         else {"schema": 2, "project_context_witness": "wit", "project": {},
                               "entries": [], "next_cursor": None}))
    assert client.list_shader_assets({"project_context_witness": "wit", "shelf": "user"})["entries"] == []
    assert calls[0][1].endswith("/assets")
    assert calls[0][2]["params"]["shelf"] == "user"
    ref = {"shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "wit"}
    assert client.get_shader_history(ref)["entries"] == []
    assert calls[1][1].endswith("/history")
    assert client.get_shader_presets(ref)["entries"] == []
    assert calls[2][1].endswith("/presets")
    assert client.get_shader_project_conventions({"project_context_witness": "wit"})["schema"] == 1
    assert calls[3][1].endswith("/project-conventions")
    with pytest.raises(HextileClientError):
        client.list_shader_assets({"project_context_witness": "wit", "limit": 1000})
    with pytest.raises(HextileClientError):
        client.get_shader_history({**ref, "kind": "source"})
    monkeypatch.setattr(client, "request_json", lambda *_args, **_kwargs:
                        {"schema": 2, "entries": [{}] * 51})
    with pytest.raises(HextileClientError):
        client.list_shader_assets({"project_context_witness": "wit"})


def test_list_shader_assets_omits_an_absent_witness(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tool = next(item for item in SHADER_EXTENSION_TOOLS if item["name"] == "shader_list_assets")
    assert "project_context_witness" not in tool["inputSchema"].get("required", [])
    assert "Omit project_context_witness the first time: the reply returns it." in tool["description"]
    client = Client("http://127.0.0.1:9")
    calls = []
    reply = {"schema": 2, "project_context_witness": "live", "project": {},
             "entries": [], "next_cursor": None}

    def fake(method, path, body=None, **kwargs):
        calls.append((method, path, kwargs.get("params")))
        return reply

    monkeypatch.setattr(client, "request_json", fake)
    assert client.list_shader_assets({})["project_context_witness"] == "live"
    assert calls == [("GET", "/api/shaders/agent-operations/assets", {})]
    assert client.list_shader_assets({"project_context_witness": "wit", "shelf": "user"})["entries"] == []
    assert calls[1][2] == {"project_context_witness": "wit", "shelf": "user"}
    with pytest.raises(HextileClientError) as bad:
        client.list_shader_assets({"project_context_witness": ""})
    assert bad.value.status_code == 422
    with pytest.raises(HextileClientError) as missing:
        client.get_shader_project_conventions({})
    assert "project_context_witness" in str(missing.value)



def test_compile_ok_matches_status(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")

    def compile_of(profile: dict[str, Any]) -> dict[str, Any]:
        fresh = _saved_body(compile={"revision": 4, "profiles": [profile]})
        monkeypatch.setattr(client, "request_json", lambda *args, fresh=fresh, **kwargs: fresh)
        return client.get_shader_update(_package_args())

    assert compile_of({"profile": "webgl2", "status": "passed", "program_identity": "prog", "ok": True})["compile"]["profiles"][0]["ok"] is True
    assert compile_of({"profile": "webgl2", "status": "failed", "program_identity": None, "ok": False})["compile"]["profiles"][0]["ok"] is False
    pending = compile_of({"profile": "webgl2", "status": "pending", "program_identity": None, "ok": None})
    assert pending["compile_note"] == "compile pending; poll get_shader_update"
    quiet = compile_of({"profile": "dome", "status": "not_observed", "program_identity": None, "ok": None})
    assert "compile_note" not in quiet
    for bad in (
        {"profile": "webgl2", "status": "passed", "program_identity": "prog", "ok": None},
        {"profile": "webgl2", "status": "passed", "program_identity": "prog"},
        {"profile": "webgl2", "status": "failed", "program_identity": None, "ok": None},
        {"profile": "webgl2", "status": "failed", "program_identity": None, "ok": True},
        {"profile": "webgl2", "status": "passed", "program_identity": "prog", "ok": False},
    ):
        fresh = _saved_body(compile={"revision": 4, "profiles": [bad]})
        monkeypatch.setattr(client, "request_json", lambda *args, fresh=fresh, **kwargs: fresh)
        with pytest.raises(HextileClientError) as caught:
            client.get_shader_update(_package_args())
        assert "Malformed compile report" in str(caught.value)


def test_register_digest_covers_workspace_text_only() -> None:
    authoring = (ROOT / "skills" / "shader" / "references" / "authoring.md").read_text(encoding="utf-8")
    snippet, after = authoring.split("```python", 1)[1].split("```", 1)
    assert "def package_digest" in snippet
    note = after.strip().split("\n\n", 1)[0]
    for member in ("shader.json", "provenance.json", "source.glsl", "modules"):
        assert member in note
    assert "does not cover" in note and "resources" in note and "originals" in note


def test_shader_recheck_update_is_absent() -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS, TOOL_NAMES
    listed = {tool["name"] for tool in TOOLS + SHADER_EXTENSION_TOOLS}
    assert "shader_recheck_update" not in listed
    assert not hasattr(Client, "recheck_shader_update")
    assert "shader_edit" in TOOL_NAMES


# What the app answers for a file on this computer.
_FILE_SOURCE = {"kind": "file", "home": "file", "name": "sky.png", "file": {"path": "D:\\media\\sky.png"}}


def _input_row(**changes: Any) -> dict[str, Any]:
    row = {"input": "input1", "new": False, "kind": "image", "name": "sky.png", "mode": "copy",
           "automatic": False, "source": _FILE_SOURCE, "taken": {"digest": "sha256:" + "d" * 64, "at": "2026-12-20T10:00:00Z"},
           "size": {"width": 2048, "height": 1024}, "state": "current", "reads": "yes",
           "settings": {"projection": "equirectangular", "filter": "linear", "edge_u": "repeat", "edge_v": "clamp",
                        "resolution": "full", "time_mode": "hold", "end_mode": "hold", "hold_index": 0, "fps": None}}
    row.update(changes)
    return row


def test_asset_state_accepts_controlled_time_and_proxy_facts() -> None:
    from hextile_client import _valid_input_row
    base = _input_row(kind="video", mode="direct", automatic=None, reads="no",
                      actions=["use", "range", "time", "settings", "remove"],
                      clip={"frames": 330, "seconds": 11.0},
                      range={"in": {"frame": 0, "seconds": 0.0}, "out": {"frame": 300, "seconds": 10.0}})
    playing = {**base, "time": {"mode": "play", "speed": -0.5, "end": "loop", "controlled_by": "play"}}
    held = {**base, "time": {"mode": "hold", "at": {"frame": 3, "seconds": 0.1}, "controlled_by": "hold"}}
    slider = {**base, "time": {"mode": "param", "speed": 1, "end": "loop", "param": "clip_time",
                                "controlled_by": "slider", "value": {"min": 0, "max": 10.0}}}
    keys = {**base, "time": {"mode": "param", "speed": 1, "end": "hold", "param": "clip_time",
                              "controlled_by": "keys", "value": {"min": None, "max": None}}}
    driver = {**base, "time": {"mode": "param", "speed": 1, "end": "loop", "param": "clip_time",
                                "controlled_by": "driver", "value": {"min": 0, "max": 10.0}}}
    for row in (playing, held, slider, keys, driver):
        assert _valid_input_row({**row, "proxy": {"choice": "half", "state": "building", "progress": 0.25,
                                                 "width": 16, "height": 8, "bytes": None}}, state=True)
    for proxy in ({"choice": "full", "state": "not_needed", "progress": None,
                   "width": None, "height": None, "bytes": None},
                  {"choice": 1080, "state": "ready", "progress": 1.0,
                   "width": 1080, "height": 608, "bytes": 2048},
                  {"choice": "half", "state": "failed", "progress": None,
                   "width": None, "height": None, "bytes": None},
                  {"choice": "half", "state": "none", "progress": None,
                   "width": None, "height": None, "bytes": None}):
        assert _valid_input_row({**playing, "proxy": proxy}, state=True), proxy
    for bad in ({**playing, "time": {**playing["time"], "controlled_by": "slider"}},
                {**playing, "time": {**playing["time"], "controlled_by": "other"}},
                {**slider, "time": {**slider["time"], "value": {"min": 0}}},
                {**slider, "time": {**slider["time"], "param": ""}},
                {**playing, "proxy": {"choice": "half", "state": "building"}},
                {**playing, "proxy": {"choice": "half", "state": "lost", "progress": None,
                                      "width": None, "height": None, "bytes": None}},
                {**playing, "proxy": {"choice": 1, "state": "none", "progress": None,
                                      "width": None, "height": None, "bytes": None}},
                {**playing, "proxy": {"choice": "half", "state": "ready", "progress": 2.0,
                                      "width": None, "height": None, "bytes": None}}):
        assert not _valid_input_row(bad, state=True), bad


def test_asset_state_accepts_the_input_rows_with_actions() -> None:
    from hextile_client import _native_read_result, _valid_input_row
    state = {"schema": 2, "shader": {"origin": "user", "shaderId": "aurora"},
             "project_context_witness": "wit", "status": "saved", "provenance": "saved",
             "base": {}, "capability": {}, "writable": True, "save_state": "saved",
             "inputs": [_input_row(actions=["use", "mode", "settings", "remove"])]}
    assert _native_read_result(state, kind="state")["inputs"][0]["actions"][0] == "use"
    bare = {key: value for key, value in state.items() if key != "inputs"}
    assert "inputs" not in _native_read_result(bare, kind="state")
    state["inputs"] = [{"id": "input1", "member": "still", "filter": "linear"}, _input_row(automatic=None, actions=[])]
    assert len(_native_read_result(state, kind="state")["inputs"]) == 2
    offline = _input_row(state="offline", reads="no", actions=["use"], reason="The file moved or was renamed.")
    state["inputs"] = [offline]
    assert _native_read_result(state, kind="state")["inputs"][0]["reason"].startswith("The file")
    clip = _input_row(kind="video", mode="direct", automatic=None, reads="no",
                      actions=["use", "range", "time", "settings", "remove"],
                      clip={"frames": 330, "seconds": 11.0},
                      range={"in": {"frame": 0, "seconds": 0.0}, "out": {"frame": 300, "seconds": 10.0}},
                      time={"mode": "play", "speed": 1, "end": "loop"})
    assert _valid_input_row(clip, state=True)
    away = _input_row(kind="sequence", mode="linked", automatic=None, state="offline", reads="no",
                      actions=["locate", "use", "settings", "remove"], clip=None,
                      range={"in": {"frame": 30, "seconds": None}, "out": None},
                      time={"mode": "hold", "at": {"frame": 3, "seconds": None}})
    assert _valid_input_row(away, state=True)
    param = _input_row(kind="video", mode="direct", automatic=None,
                       clip=None, range={"in": None, "out": None},
                       time={"mode": "param", "speed": 1, "end": "loop", "param": "bass"})
    assert _valid_input_row(param)
    for bad_row in ({**clip, "clip": "330"}, {**clip, "clip": {"frames": -1, "seconds": 1.0}},
                    {**clip, "range": {"in": {"frame": 0}, "out": None}},
                    {**clip, "time": {"mode": "play", "speed": 0, "end": "loop"}},
                    {**clip, "time": {"mode": "hold", "at": {"frame": 1, "seconds": 1.0}, "speed": 1}}):
        assert not _valid_input_row(bad_row, state=True)
    for bad in ([{"id": "input1", "member": "still", "filter": "bilinear"}],
                [_input_row(actions="use")], [_input_row(state="lost")], [_input_row(reads="maybe")],
                [_input_row(actions=["explode"])],
                [{key: value for key, value in _input_row(actions=[]).items() if key != "actions"}]):
        state["inputs"] = bad
        with pytest.raises(HextileClientError):
            _native_read_result(state, kind="state")


def test_live_context_carries_the_inputs_that_are_away(monkeypatch) -> None:
    client, sent = Client("http://127.0.0.1:9"), {}
    away = [{"input": "input1", "name": "Copper Dunes", "state": "offline", "reason": "The Project was not found."}]
    result = {"schema": 2, "view": "shader", "stack": "v2", "connected": False, "shader": None, "lease": None,
              "commit": None, "revision": None, "mcp_enabled": True, "inputs_away": away}
    monkeypatch.setattr(client, "get_json", lambda path, **kwargs: sent.update(kwargs) or result)
    assert client.get_live_context(view="shader")["inputs_away"] == away
    assert sent["headers"] == {"X-Hextile-Shader-Inputs": "1"}


def test_shape_mismatch_names_the_side_to_update(monkeypatch) -> None:
    from hextile_mcp import SERVER_VERSION
    client = Client("http://127.0.0.1:9")
    future = {"view": "shader", "stack": "v3", "connected": True, "mcp_enabled": True}
    caps = {"agent_plugin_version": "999.0.0"}
    monkeypatch.setattr(client, "get_json", lambda path, **kwargs: caps if path.endswith("/capabilities") else future)
    monkeypatch.setattr(client, "_opener", object())
    server = HextileMcpServer(client=client)
    newer_app = json.loads(server.call_tool("get_live_context", {"view": "shader"})["content"][0]["text"])
    assert newer_app["kind"] == "version_mismatch"
    assert newer_app["error"] == (f"The 360 Hextile plugin (version {SERVER_VERSION}) is older than this APP. "
                                  "In Claude Code run /plugin, update 360-hextile and start a new session; or connect "
                                  "without the plugin using the command in the app's plug menu.")
    caps.pop("agent_plugin_version")
    older_app = json.loads(server.call_tool("get_live_context", {"view": "shader"})["content"][0]["text"])
    assert older_app["error"].endswith("Update 360 Hextile.")
    caps["agent_plugin_version"] = SERVER_VERSION
    same = json.loads(server.call_tool("get_live_context", {"view": "shader"})["content"][0]["text"])
    assert same["kind"] == "unsupported"
    caps["agent_plugin_version"] = None
    unknown = json.loads(server.call_tool("get_live_context", {"view": "shader"})["content"][0]["text"])
    assert unknown["kind"] == "unsupported"
    caps["agent_plugin_version"] = "999.0.0-rc1"
    suffixed = json.loads(server.call_tool("get_live_context", {"view": "shader"})["content"][0]["text"])
    assert suffixed["kind"] == "version_mismatch"
    local = HextileClientError("Malformed seen evidence", kind="other", status_code=422)
    assert server._version_mismatch(local) is local
    reply = HextileClientError("Malformed Shader edit result", kind="other")
    assert server._version_mismatch(reply).kind == "version_mismatch"


def test_live_shader_context_accepts_v2_and_refuses_the_old_compact_shape(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    v2 = {"schema": 2, "view": "shader", "stack": "v2", "connected": True, "mcp_enabled": True,
          "shader": {"origin": "user", "shader_id": "aurora"},
          "lease": {"holder": "agent", "generation": 0}, "commit": 1, "revision": 1}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: v2)
    assert client.get_live_context(view="shader") == v2
    compact = {**v2, "shader": {"origin": "user", "shader_id": "aurora", "shaderId": "aurora"},
               "name": "Aurora", "writable": True, "project_context_witness": "witness-desktop",
               "studio_surface_id": "ws-surface-1"}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: compact)
    assert client.get_live_context(view="shader") == compact
    with_policy = {**compact, "agent_open": {"policy": "ask", "allow_force_open": True,
                                            "blocked_for_session": False}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: with_policy)
    assert client.get_live_context(view="shader") == with_policy
    with_credits = {**compact, "agent_open": {**with_policy["agent_open"], "allow_apply_credits": True}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: with_credits)
    assert client.get_live_context(view="shader") == with_credits
    workshops = {"render": "closed", "sequence": "closed", "shader": "open", "fractal": "closed"}
    with_workshops = {**compact, "workshops": workshops}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: with_workshops)
    assert client.get_live_context(view="shader") == with_workshops
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: {**compact, "workshops": {"render": "closed"}})
    with pytest.raises(HextileClientError):
        client.get_live_context(view="shader")
    bad_credits = {**compact, "agent_open": {**with_policy["agent_open"], "allow_apply_credits": "yes"}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: bad_credits)
    with pytest.raises(HextileClientError):
        client.get_live_context(view="shader")
    bad_policy = {**compact, "agent_open": {"policy": "sometimes", "allow_force_open": True,
                                           "blocked_for_session": False}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: bad_policy)
    with pytest.raises(HextileClientError):
        client.get_live_context(view="shader")
    with_base = {**compact, "saved_base": {"kind": "saved", "working_revision": 3,
                                           "document_hash": "sha256:" + "a" * 64,
                                           "source_hash": "sha256:" + "b" * 64}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: with_base)
    assert client.get_live_context(view="shader") == with_base
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: {**compact, "saved_base": None})
    assert client.get_live_context(view="shader")["saved_base"] is None
    bad_base = {**compact, "saved_base": {"kind": "saved", "working_revision": 0,
                                          "document_hash": "x", "source_hash": "y"}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: bad_base)
    with pytest.raises(HextileClientError):
        client.get_live_context(view="shader")
    mismatched = {**compact, "shader": {"origin": "user", "shader_id": "aurora", "shaderId": "other"}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: mismatched)
    with pytest.raises(HextileClientError):
        client.get_live_context(view="shader")
    old = {"view": "shader", "schema": 1, "mcp_enabled": True, "current_surface": {},
           "shader_contract": {}, "shader_summary": {}}
    monkeypatch.setattr(client, "get_json", lambda *args, **kwargs: old)
    with pytest.raises(HextileClientError) as caught:
        client.get_live_context(view="shader")
    assert caught.value.kind == "unsupported"


def test_apply_config_delta_reports_closed_render_without_a_ticket(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    detail = {"code": "workshop_closed", "message": "Open Renders first",
              "next_step": "Open Renders, then read live context again."}
    def refused(*_args, **_kwargs):
        raise HextileClientError("HTTP 409", kind="http", status_code=409,
                                 body=json.dumps({"detail": detail}))
    monkeypatch.setattr(client, "post_json", refused)
    with pytest.raises(HextileClientError) as caught:
        client.apply_config_delta(config_partial={"prompt": {"global": "x"}}, doc_generation="old")
    assert caught.value.receipt == detail


def test_call_tool_allows_exact_shader_status_through_unavailable_preflight(monkeypatch) -> None:
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    args = {"request_id": request_id, "shader": {"origin": "user", "shaderId": "aurora"},
            "project_context_witness": "wit"}
    status = {"request_id": request_id, "state": "applied"}

    for unavailable in ("disabled", "failure"):
        client = Client("http://127.0.0.1:9")
        calls = []

        def request_json(method, path, body=None, **kwargs):
            calls.append((method, path, body, kwargs))
            if path == "/api/agent/mcp-status":
                if unavailable == "failure":
                    raise HextileClientError("offline", kind="app_down")
                return {"enabled": False}
            if path.endswith("/operations/" + request_id):
                return status
            raise AssertionError(f"unexpected request: {method} {path}")

        monkeypatch.setattr(client, "request_json", request_json)
        server = HextileMcpServer(client=client)
        recovered = server.call_tool("shader_get_operation", args)
        assert recovered.get("isError") is not True
        assert calls == [("GET", f"/api/shaders/agent-operations/operations/{request_id}", None,
                          {"params": {"origin": "user", "shader_id": "aurora", "scope": "asset",
                                       "project_context_witness": "wit"}})]

        calls.clear()
        fresh_write = {**args, "base": {}, "expected_working_digest": "sha256:" + "c" * 64,
                       "title": "Renamed"}
        refused = server.call_tool("shader_rename_asset", fresh_write)
        assert refused["isError"] is True
        assert [call[1] for call in calls] == ["/api/agent/mcp-status"]

        calls.clear()
        unknown = server.call_tool("shader_get_operation_unknown", args)
        assert unknown["isError"] is True
        assert [call[1] for call in calls] == ["/api/agent/mcp-status"]


def test_served_best_practices_preserve_shader_credit_authority() -> None:
    from hextile_mcp import load_guide

    guide = load_guide("best-practices")["markdown"]
    procedure = (ROOT / "skills" / "shader" / "references" / "authoring.md").read_text(encoding="utf-8")
    for phrase in (
        "provenance.json", "lineage", "retained_credits", "ai_assistance",
        "distribution", "permission to distribute", "human_only", "proposed",
    ):
        assert phrase in guide
        assert phrase in procedure


def test_attribution_guides_teach_limits_and_typed_proposal() -> None:
    from hextile_mcp import load_guide

    guide = load_guide("best-practices")["markdown"]
    skill = (ROOT / "skills" / "shader" / "references" / "authoring.md").read_text(encoding="utf-8")
    assert "64 KiB" in guide and "256 KiB" in guide
    assert "depth at most 2" in guide or "depth 2" in guide
    assert "30 seconds" in guide and "four" in guide
    assert "do not claim a page was read" in guide.lower() or "when it was not" in guide
    assert "proposed" in guide and "human_only" in guide
    assert "64 KiB" in skill and "256 KiB" in skill
    assert "depth at most 2" in skill
    assert "30 seconds" in skill and "four" in skill
    assert "do not claim a page was read" in skill.lower()
    assert "Register saves. Read merge to see what was kept." in skill
    assert "stale_lease" in skill
    assert "Take control" in skill and "Hand back" in skill
    assert "comes back skipped" in skill


def test_stale_lease_and_human_only_keep_next_step(monkeypatch) -> None:
    from hextile_client import validate_shader_workspace
    args = {"shader_id": "aurora", "request_id": "req-register",
            "schema": 2, "digest": "sha256:" + "ab" * 32, "lease": {"holder": "agent", "generation": 0}}
    jsonschema.validate(args, _schema("register_shader_update")["inputSchema"])
    validate_shader_workspace("register", args)
    cases = (
        (409, "stale_lease", "The human holds the code and can hand it back.",
         "Hand the code back, then register again."),
        (403, "human_only", "Credits require human review.", "Propose credits for the Credits card."),
    )
    for status, code, message, next_step in cases:
        sent = {}

        def capture(method, path, body=None, **kwargs):
            sent["body"] = body
            raw = json.dumps({"detail": {"code": code, "message": message, "next_step": next_step}})
            raise HextileClientError(message, status_code=status, body=raw, kind="http")

        client = Client("http://127.0.0.1:9")
        monkeypatch.setattr(client, "request_json", capture)
        with pytest.raises(HextileClientError) as refused:
            client.register_shader_update(args)
        assert refused.value.kind == "http"
        assert refused.value.status_code == status
        assert refused.value.receipt["code"] == code
        assert refused.value.receipt["message"] == message
        assert refused.value.receipt["next_step"] == next_step
        assert sent["body"]["digest"] == args["digest"]
        assert sent["body"]["lease"] == args["lease"]


def _parameter_witness() -> dict[str, Any]:
    return {"studio_surface_id": "surface", "project_context_witness": "wit",
            "shader": {"origin": "user", "shaderId": "aurora"},
            "base": {"working_revision": 1, "manifest_hash": None,
                     "document_hash": "sha256:" + "ab" * 32,
                     "source_hash": "sha256:" + "cd" * 32},
            "edit_sequence": 7}





_DOCTOR_ID = "123e4567-e89b-42d3-a456-426614174000"
_DOCTOR_REQUEST = {"request_id": _DOCTOR_ID, "origin": "builtin", "shader_id": "aurora",
                   "project_context_witness": "wit", "studio_surface_id": "surface"}


def test_shader_doctor_closed_tools_and_exact_poll() -> None:
    request_schema = _schema("request_shader_doctor")
    get_schema = _schema("get_shader_doctor")
    poll = {"request_id": _DOCTOR_ID, "project_context_witness": "wit"}
    jsonschema.validate(_DOCTOR_REQUEST, request_schema["inputSchema"])
    jsonschema.validate(poll, get_schema["inputSchema"])
    assert request_schema["annotations"]["readOnlyHint"] is False
    assert get_schema["annotations"]["readOnlyHint"] is True
    for schema, args in ((request_schema, _DOCTOR_REQUEST), (get_schema, poll)):
        assert schema["inputSchema"]["additionalProperties"] is False
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**args, "source": "private"}, schema["inputSchema"])

    seen: list[Any] = []

    class Response:
        status = 200

        def __init__(self, payload: dict[str, Any]) -> None:
            self.payload = payload

        def read(self) -> bytes:
            return json.dumps(self.payload).encode()

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

    def opener(req: Any, timeout: Any = None) -> Response:
        seen.append(req)
        return Response({"request_id": _DOCTOR_ID, "status": "pending", "expires_at": 100})

    server = HextileMcpServer(client=Client(opener=opener))
    assert server._request_shader_doctor(_DOCTOR_REQUEST)["status"] == "pending"
    assert server._get_shader_doctor(poll)["request_id"] == _DOCTOR_ID
    assert [req.get_method() for req in seen] == ["POST", "GET"]
    assert json.loads(seen[0].data) == _DOCTOR_REQUEST
    assert seen[0].full_url.endswith("/api/agent/shader-doctor/requests")
    assert seen[1].full_url.endswith(f"/api/agent/shader-doctor/requests/{_DOCTOR_ID}?project_context_witness=wit")
    assert all(req.get_header("X-hextile-agent") == "mcp" for req in seen)


def test_shader_doctor_uncertain_post_preserves_id_without_retry() -> None:
    for failure in (urllib.error.URLError(TimeoutError("timed out")), http.client.RemoteDisconnected("lost")):
        seen: list[Any] = []

        def opener(req: Any, timeout: Any = None) -> Any:
            seen.append(req)
            raise failure

        with pytest.raises(HextileClientError) as caught:
            Client(opener=opener).request_shader_doctor(_DOCTOR_REQUEST)
        assert caught.value.kind == "shader_doctor_outcome_unknown"
        assert caught.value.receipt == {"request_id": _DOCTOR_ID}
        assert _DOCTOR_ID in str(caught.value)
        assert len(seen) == 1




def _proposal() -> dict[str, Any]:
    return {
        "kind": "shader_document_candidate", "explanation": "Enable mouse input",
        "base": {"shader": {"origin": "user", "shaderId": "aurora"},
                 "project_context_witness": "wit", "working_revision": 1,
                 "document_hash": "sha256:" + "ab" * 32,
                 "source_hash": "sha256:" + "cd" * 32, "manifest_hash": None},
        "modulation_edits": {"schema": 1, "edits": [
            {"op": "set_mouse_input", "value": {"schema": 1, "enabled": True, "abi": "hx-mouse/1"}}]},
    }


def _operations() -> list[dict[str, Any]]:
    source = {"id": "mod_" + "a" * 24}
    binding = {"id": "binding_" + "b" * 24}
    definition = {"label": "Pulse", "alias": "MOD1", "kind": "time", "enabled": True,
                  "source": "sin(2*pi*cycle)", "period_unit": "beats",
                  "settings": {"period": 4, "speed": 1, "phase": 0,
                               "output_min": -1, "output_max": 1, "duty": .5}}
    added_binding = {"source_id": {"ref": "pulse"}, "target": "gain", "enabled": True,
                     "signature": {"kind": "float", "unit": "scalar", "min": 0, "max": 1},
                     "mode": "range", "range_min": 0, "range_max": 1}
    return [
        {"op": "add_source", "definition": definition, "ref": "pulse"},
        {"op": "remove_source", "source": source},
        {"op": "set_label", "source": source, "label": "Wave"},
        {"op": "install_wave", "source": source, "wave": "Square (50%)"},
        {"op": "set_expression", "source": source, "source_text": "cycle"},
        {"op": "set_setting", "source": source, "setting": "period", "value": 2},
        {"op": "set_period_unit", "source": source, "period_unit": "seconds"},
        {"op": "set_click", "source": source, "button": "right", "mode": "toggle"},
        {"op": "rename_alias", "source": source, "alias": "customAlias"},
        {"op": "set_source_enabled", "source": source, "enabled": False},
        {"op": "add_binding", "binding": added_binding, "ref": "gain"},
        {"op": "update_binding", "binding": binding,
         "value": {**added_binding, "id": binding["id"], "source_id": source["id"]}},
        {"op": "remove_binding", "binding": binding},
        {"op": "set_binding_enabled", "binding": binding, "enabled": False},
        _proposal()["modulation_edits"]["edits"][0],
        {"op": "set_master_clock", "value": {"schema": 1, "bpm": 120, "speed": 1,
         "anchor": {"time": {"num": "0", "den": "1"}, "seconds": 0, "beats": 0}}},
    ]






def _board_candidate(ident: str) -> dict[str, Any]:
    return {
        "candidate_id": ident,
        "complete_candidate": {"source": "x", "values": {}, "capture_defaults": {},
                               "output": {}, "space": "direction_360", "extensions": {}},
        "explanation": "One look",
    }


def _variation_board(count: int) -> dict[str, Any]:
    base = {**_proposal()["base"], "frozen_capture_hash": "sha256:" + "ef" * 32}
    return {"kind": "shader_variation_board", "board_id": "board-1", "base": base,
            "candidates": [_board_candidate(f"row-{index}") for index in range(count)]}











def _lease() -> dict[str, Any]:
    return {"holder": "agent", "generation": 0}


def _package_args(**extra: Any) -> dict[str, Any]:
    body = {"shader_id": "aurora", "request_id": "req-1"}
    if "edits" in extra or "digest" in extra:
        body["schema"] = 2
    body.update(extra)
    return body


def _merge_row(**extra: Any) -> dict[str, Any]:
    row = {"op": "set", "address": ["parameters", "fog"], "outcome": "kept", "value": 0.2}
    row.update(extra)
    return row


def _open_body(**extra: Any) -> dict[str, Any]:
    body = {"schema": 2, "lease": _lease(), "commit": 1, "revision": 2}
    body.update(extra)
    return body


def _saved_body(**extra: Any) -> dict[str, Any]:
    body = {"schema": 2, "save": "saved", "merge": [_merge_row()], "not_adopted": [],
            "lease": _lease(), "commit": 3, "revision": 4,
            "compile": {"revision": 4, "profiles": [
                {"profile": "preview", "status": "pending", "program_identity": None}]}}
    body.update(extra)
    return body


def _edit_body() -> dict[str, Any]:
    return {"schema": 2, "save": "saved", "results": [
        _merge_row(outcome="lost_to_human", human=2, before=0.1, value=0.4)],
            "commit": 5, "revision": 6}


def _sample_curve(**extra: Any) -> dict[str, Any]:
    curve = {
        "kind": "360hextile.curve", "schema": 1, "id": "pulse", "name": "Pulse",
        "keys": [
            {"time": "0", "value": 0, "ease": "ease-out"},
            {"time": "1/2", "value": 1, "ease": "ease-in"},
            {"time": "1", "value": 0, "ease": "linear"},
        ],
    }
    curve.update(extra)
    return curve


def _curve_apply_edit(**value_extra: Any) -> dict[str, Any]:
    value = {
        "channel": "param/gain", "curve": _sample_curve(), "at": "0", "length": "1/2",
        "repeats": 4, "mirror": "none", "from": 0, "to": 1, "policy": "replace_span",
    }
    value.update(value_extra)
    return {"op": "curve_apply", "address": ["timelines/tl_rise.json"], "value": value}


def test_package_tool_schemas_are_closed() -> None:
    opened = _schema("open_shader_workspace")["inputSchema"]
    registered = _schema("register_shader_update")["inputSchema"]
    got = _schema("get_shader_update")["inputSchema"]
    edited = _schema("shader_edit")["inputSchema"]
    package = _package_args()
    digest = "sha256:" + "ab" * 32
    edit = _package_args(edits=[{"op": "set", "address": ["parameters", "fog"], "value": 0.2}],
                         lease=_lease(), seen=[{"address": ["parameters", "fog"], "human": 1}])
    delete = _package_args(edits=[{"op": "delete", "address": ["parameters", "fog"]}])
    for schema, args in ((opened, package), (got, package),
                         (registered, {**package, "schema": 2, "digest": digest, "lease": _lease()}),
                         (edited, edit), (edited, delete)):
        assert schema["additionalProperties"] is False
        jsonschema.validate(args, schema)
    for schema in (opened, got, registered, edited):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**package, "handle": "workspace_1"}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_package_args(shader_id="bad id"), opened)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_package_args(edits=[]), edited)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_package_args(edits=[{"op": "set", "address": "parameters.fog", "value": 1}]), edited)
    for op in ("set", "create", "reshape"):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(_package_args(edits=[{"op": op, "address": ["parameters", "fog"]}]), edited)
        jsonschema.validate(_package_args(edits=[{"op": op, "address": ["parameters", "fog"], "value": 1}]), edited)


def _capture(monkeypatch, reply):
    sent = []
    client = Client("http://127.0.0.1:9")

    def request_json(method, path, body=None, **kwargs):
        sent.append((method, path, body))
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(client, "request_json", request_json)
    return client, sent


def test_open_posts_only_the_request_id_and_returns_the_lease(monkeypatch) -> None:
    client, sent = _capture(monkeypatch, _open_body(not_adopted=[
        {"address": ["parameters", "fog"], "outcome": "not_adopted", "value": 1}]))
    result = client.open_shader_workspace(_package_args())
    assert sent == [("POST", "/api/shaders/aurora/workspace", {"request_id": "req-1"})]
    assert result["lease"] == _lease()
    assert result["not_adopted"][0]["outcome"] == "not_adopted"
    again, second = _capture(monkeypatch, _open_body())
    again.open_shader_workspace(_package_args())
    again.open_shader_workspace(_package_args())
    assert len(second) == 2 and second[0][2] == second[1][2]


def test_shader_edit_posts_the_batch_and_keeps_lost_to_human(monkeypatch) -> None:
    args = _package_args(edits=[{"op": "delete", "address": ["parameters", "fog"]}],
                         lease=_lease(), seen=[{"address": ["parameters", "fog"], "human": 2}])
    client, sent = _capture(monkeypatch, _edit_body())
    result = client.shader_edit(args)
    assert sent[0][0] == "POST" and sent[0][1] == "/api/shaders/aurora/agent/edits"
    assert sent[0][2]["edits"] == args["edits"]
    assert sent[0][2]["seen"] == args["seen"]
    assert sent[0][2]["lease"] == _lease()
    assert result["results"][0]["outcome"] == "lost_to_human"
    assert result["results"][0]["human"] == 2
    with pytest.raises(HextileClientError):
        client.shader_edit(_package_args(edits=[{"op": "set", "address": ["parameters", "fog"]}]))


def test_shader_edit_gestures_send_timeline_key_ops_and_report(monkeypatch) -> None:
    edits = [
        {"op": "timeline_new", "address": ["timelines"], "value": {"name": "Rise"}},
        {"op": "key_add", "address": ["timelines/tl_rise.json"],
         "value": {"channel": "param/gain", "time": "1/2", "value": 0.5, "ease": "linear"}},
    ]
    args = _package_args(edits=edits)
    jsonschema.validate(args, _schema("shader_edit")["inputSchema"])
    report = [
        {"op": "timeline_new", "address": ["timelines"], "action": "created", "timeline": "tl_rise",
         "changed": True, "lines": [], "name": "Rise", "selected": "tl_rise"},
        {"op": "key_add", "address": ["timelines/tl_rise.json"], "action": "added", "timeline": "tl_rise",
         "changed": True, "lines": [], "channel": "param/gain", "key_id": "k_1", "time": "1/2", "value": 0.5},
    ]
    reply = {"schema": 2, "save": "saved", "commit": 3, "revision": 2, "results": [
        {"op": "set", "address": ["animation", "selected"], "outcome": "kept"},
        {"op": "create", "address": ["timelines/tl_rise.json"], "outcome": "kept"},
        {"op": "create", "address": ["timelines/tl_rise.json", "channels", "param/gain", "keys", "k_1"],
         "outcome": "kept"},
    ], "report": report, "edit_counts": {"kept": 2, "skipped": 0},
        "base": {"kind": "saved", "working_revision": 2, "document_hash": "sha256:" + "a" * 64,
                 "source_hash": "sha256:" + "b" * 64}}
    client, sent = _capture(monkeypatch, reply)
    result = client.shader_edit(args)
    assert sent == [("POST", "/api/shaders/aurora/agent/edits",
                     {k: v for k, v in args.items() if k != "shader_id"})]
    assert result["report"] == report
    # A recorded replay with the same request id returns the same report without a second write.
    assert client.shader_edit(args)["report"] == report
    # Mixed gesture and direct unit edits are refused locally.
    with pytest.raises(HextileClientError):
        client.shader_edit(_package_args(edits=[
            edits[0], {"op": "set", "address": ["parameters", "fog"], "value": 1}]))
    with pytest.raises(HextileClientError):
        client.shader_edit(_package_args(edits=[{"op": "key_add", "address": ["timelines/tl_rise.json"]}]))
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_package_args(edits=[{"op": "key_add", "address": ["timelines/tl_rise.json"]}]),
                            _schema("shader_edit")["inputSchema"])


def test_shader_edit_timeline_member_edits_are_sent_not_bridge_refused(monkeypatch) -> None:
    args = _package_args(edits=[{"op": "delete", "address": ["timelines/tl_rise.json"]}])
    client, sent = _capture(monkeypatch, {"schema": 2, "save": "saved", "results": [], "commit": 1,
                                          "revision": 1, "edit_counts": {"kept": 1, "skipped": 0}})
    client.shader_edit(args)
    assert sent[0][1] == "/api/shaders/aurora/agent/edits"
    assert sent[0][2]["edits"] == args["edits"]


def test_get_reads_the_recorded_save_and_prepare_failure(monkeypatch) -> None:
    client, sent = _capture(monkeypatch, _saved_body())
    saved = client.get_shader_update(_package_args())
    assert sent == [("GET", "/api/shaders/aurora/updates/req-1", None)]
    assert saved["save"] == "saved" and saved["compile"]["profiles"][0]["status"] == "pending"
    failed, _calls = _capture(monkeypatch, {"prepare": "failed", "diagnostics": [{"line": 1}]})
    assert failed.register_shader_update(_package_args(digest="sha256:" + "ab" * 32,
                                          lease=_lease()))["prepare"] == "failed"


def _timeline_delete_rows(count: int) -> list[dict]:
    """A selected timeline delete: the selection row plus key rows, ``count`` rows in all."""
    return [
        {"op": "set", "address": ["animation", "selected"], "outcome": "kept", "value": None},
        *({"op": "delete",
           "address": ["timelines/tl_rise.json", "channels", "param/gain", "keys", f"k_{index}"],
           "outcome": "removed"} for index in range(count - 1)),
    ]


def test_gesture_reply_accepts_long_and_many_report_lines(monkeypatch) -> None:
    lines = ["x" * 1000, *["left-out curve line" for _ in range(99)]]
    args = _package_args(edits=[{"op": "timeline_new", "address": ["timelines"],
                                 "value": {"name": "Rise"}}])
    reply = {"schema": 2, "save": "saved", "commit": 3, "revision": 2,
             "results": [{"op": "create", "address": ["timelines/tl_rise.json"], "outcome": "kept"}],
             "report": [{"op": "timeline_new", "address": ["timelines"], "action": "created",
                         "timeline": "tl_rise", "changed": True, "lines": lines}],
             "edit_counts": {"kept": 1, "skipped": 0}}
    client, _sent = _capture(monkeypatch, reply)
    assert client.shader_edit(args)["report"][0]["lines"] == lines
    reply["report"][0]["lines"] = ["ok", 7]
    client, _sent = _capture(monkeypatch, reply)
    with pytest.raises(HextileClientError) as caught:
        client.shader_edit(args)
    assert "Malformed Shader edit result" in str(caught.value)


def test_gesture_reply_accepts_3000_timeline_result_rows(monkeypatch) -> None:
    rows = _timeline_delete_rows(3000)
    args = _package_args(edits=[{"op": "timeline_delete", "address": ["timelines/tl_rise.json"], "value": {}}])
    reply = {"schema": 2, "save": "saved", "commit": 3, "revision": 2, "results": rows,
             "report": [{"op": "timeline_delete", "address": ["timelines/tl_rise.json"],
                         "action": "deleted", "timeline": "tl_rise", "changed": True,
                         "lines": ["The deleted timeline was selected, so the scene now plays."]}],
             "edit_counts": {"kept": 1, "skipped": 0}}
    client, _sent = _capture(monkeypatch, reply)
    assert len(client.shader_edit(args)["results"]) == 3000
    # Non-timeline edits keep the 2,048 result row cap.
    plain = {"schema": 2, "save": "saved", "commit": 3, "revision": 2,
             "results": [{"op": "set", "address": ["parameters", f"p{index}"], "outcome": "kept",
                          "value": index} for index in range(3000)]}
    client, _sent = _capture(monkeypatch, plain)
    with pytest.raises(HextileClientError) as caught:
        client.shader_edit(_package_args(edits=[{"op": "set", "address": ["parameters", "fog"], "value": 1}]))
    assert "Malformed Shader merge report" in str(caught.value)


def test_get_shader_update_recovery_accepts_gesture_report_and_timeline_rows(monkeypatch) -> None:
    lines = ["y" * 1000, *["left-out curve line" for _ in range(99)]]
    unchanged = {"schema": 2, "save": "unchanged", "results": [], "commit": 3, "revision": 2,
                 "changed": False,
                 "warning": "Nothing changed: this timeline gesture changes nothing. No revision was made.",
                 "edit_counts": {"kept": 1, "skipped": 0},
                 "report": [{"op": "timeline_delete", "address": ["timelines/tl_rise.json"],
                             "action": "deleted", "timeline": "tl_rise", "changed": False, "lines": lines}]}
    client, _sent = _capture(monkeypatch, unchanged)
    assert client.get_shader_update(_package_args())["report"][0]["lines"] == lines
    rows = _timeline_delete_rows(3000)
    saved = {"schema": 2, "save": "saved", "merge": rows, "lease": _lease(), "commit": 3, "revision": 4}
    client, sent = _capture(monkeypatch, saved)
    result = client.get_shader_update(_package_args())
    assert len(result["merge"]) == 3000
    assert sent == [("GET", "/api/shaders/aurora/updates/req-1", None)]


class _CurvesResponse:
    status = 200

    def __init__(self, payload: bytes):
        self.raw = payload

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None


def _curves_mcp(tmp_path, monkeypatch, tier: str):
    app_path = str(ROOT.parents[2] / "360-HEXTILE-APP")
    if app_path not in sys.path:
        sys.path.insert(0, app_path)
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend import config
    from backend.api.routes.curves import router
    from backend.services import curves_store as store

    monkeypatch.setattr(config, "USER_DATA_DIR", tmp_path)
    monkeypatch.setenv("DEV_LICENSE_TIER", tier)
    store._RECOVERED.clear()
    app = FastAPI()
    app.include_router(router)
    native = TestClient(app)
    seen = []

    def opener(req, timeout=None):
        url = urllib.parse.urlsplit(req.full_url)
        body = json.loads(req.data) if req.data else None
        if url.path == "/api/agent/events":
            return _CurvesResponse(b"{}")
        seen.append((req.get_method(), url.path, body))
        response = native.request(req.get_method(), url.path, json=body)
        if response.status_code >= 400:
            raise urllib.error.HTTPError(req.full_url, response.status_code, "native refusal", {},
                                         io.BytesIO(response.content))
        return _CurvesResponse(response.content)

    return HextileMcpServer(client=Client(opener=opener)), seen


def _curve_call(server, name, args):
    result = server.call_tool(name, args)
    return result["isError"], json.loads(result["content"][0]["text"])


def test_keyframe_curve_tool_discovery_and_annotations() -> None:
    schemas = {tool["name"]: tool for tool in TOOLS}
    for name in ("list_keyframe_curves", "get_keyframe_curve", "save_keyframe_curve", "delete_keyframe_curve"):
        assert schemas[name]["inputSchema"]["additionalProperties"] is False
        assert schemas[name]["inputSchema"]["type"] == "object"
    assert schemas["list_keyframe_curves"]["inputSchema"]["properties"] == {}
    assert schemas["get_keyframe_curve"]["inputSchema"]["required"] == ["curve_id"]
    assert schemas["delete_keyframe_curve"]["inputSchema"]["required"] == ["curve_id"]
    assert schemas["save_keyframe_curve"]["inputSchema"]["required"] == ["curve"]
    assert "read the curve before resending after a lost reply" in schemas["save_keyframe_curve"]["description"].lower()
    for name in ("list_keyframe_curves", "get_keyframe_curve"):
        assert schemas[name]["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    assert schemas["save_keyframe_curve"]["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    assert schemas["delete_keyframe_curve"]["annotations"] == {"readOnlyHint": False, "destructiveHint": True}
    curve = _sample_curve()
    jsonschema.validate({"curve": curve}, schemas["save_keyframe_curve"]["inputSchema"])
    for bad in ({**curve, "extra": 1}, {**curve, "keys": curve["keys"][:1]},
                {**curve, "keys": [{**key, "ease": "bounce"} for key in curve["keys"]]}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({"curve": bad}, schemas["save_keyframe_curve"]["inputSchema"])
    server = HextileMcpServer(client=Client(opener=lambda *args, **kwargs: None))
    listed = [tool["name"] for tool in server.handle_rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]]
    assert {"list_keyframe_curves", "get_keyframe_curve", "save_keyframe_curve", "delete_keyframe_curve"} <= set(listed)


def test_keyframe_curve_tools_wire_routes_and_refusals(tmp_path, monkeypatch) -> None:
    server, seen = _curves_mcp(tmp_path, monkeypatch, "PRO")
    error, listed = _curve_call(server, "list_keyframe_curves", {})
    assert not error
    assert [row["id"] for row in listed["curves"]] == ["builtin:bounce", "builtin:elastic"]
    assert listed["recovered"] is None and listed["blocked"] is False
    assert seen[-1][0:2] == ("GET", "/api/curves")

    error, bounce = _curve_call(server, "get_keyframe_curve", {"curve_id": "builtin:bounce"})
    assert not error and bounce["id"] == "builtin:bounce"
    assert seen[-1][0:2] == ("GET", "/api/curves/builtin%3Abounce")
    error, missing = _curve_call(server, "get_keyframe_curve", {"curve_id": "missing"})
    assert error and missing["status_code"] == 404 and missing["code"] == "curve_not_found"
    assert missing["message"] == "Curve 'missing' was not found."

    curve = _sample_curve()
    error, saved = _curve_call(server, "save_keyframe_curve", {"curve": curve})
    assert not error and saved == {"status": "ok"}
    assert seen[-1][0:2] == ("PUT", "/api/curves/pulse")
    assert seen[-1][2] == curve
    assert _curve_call(server, "list_keyframe_curves", {})[1]["curves"][-1] == {
        "id": "pulse", "name": "Pulse", "scope": "library", "key_count": 3, "closed": True}
    assert _curve_call(server, "get_keyframe_curve", {"curve_id": "pulse"})[1] == curve

    bad = _sample_curve(keys=[{**key, "ease": "ease-in"} for key in _sample_curve()["keys"]])
    error, invalid = _curve_call(server, "save_keyframe_curve", {"curve": bad})
    assert error and invalid["status_code"] == 400 and invalid["code"] == "invalid_curve"
    error, readonly = _curve_call(server, "save_keyframe_curve", {"curve": _sample_curve(id="builtin:bounce")})
    assert error and readonly["status_code"] == 409 and readonly["code"] == "builtin_read_only"
    error, blocked = _curve_call(server, "delete_keyframe_curve", {"curve_id": "builtin:bounce"})
    assert error and blocked["status_code"] == 409 and blocked["code"] == "builtin_read_only"

    error, deleted = _curve_call(server, "delete_keyframe_curve", {"curve_id": "pulse"})
    assert not error and deleted == {"status": "ok"}
    assert seen[-1][0:2] == ("DELETE", "/api/curves/pulse")
    assert _curve_call(server, "delete_keyframe_curve", {"curve_id": "pulse"})[1] == {"status": "ok"}
    error, gone = _curve_call(server, "get_keyframe_curve", {"curve_id": "pulse"})
    assert error and gone["code"] == "curve_not_found"

    before = len(seen)
    error, unexpected = _curve_call(server, "get_keyframe_curve", {"curve_id": "pulse", "extra": 1})
    assert error and unexpected["code"] == "invalid_arguments" and len(seen) == before
    error, empty = _curve_call(server, "get_keyframe_curve", {})
    assert error and empty["code"] == "invalid_arguments" and len(seen) == before


def test_keyframe_curve_writes_pass_through_standard_402(tmp_path, monkeypatch) -> None:
    server, seen = _curves_mcp(tmp_path, monkeypatch, "STD")
    error, refused = _curve_call(server, "save_keyframe_curve", {"curve": _sample_curve()})
    assert error and refused["status_code"] == 402 and refused["code"] == "feature_not_licensed"
    assert seen[-1][0:2] == ("PUT", "/api/curves/pulse")
    error, refused = _curve_call(server, "delete_keyframe_curve", {"curve_id": "missing"})
    assert error and refused["status_code"] == 402 and refused["code"] == "feature_not_licensed"
    assert not (tmp_path / "curves.json").exists()
    assert not _curve_call(server, "list_keyframe_curves", {})[0]
    assert not _curve_call(server, "get_keyframe_curve", {"curve_id": "builtin:bounce"})[0]


def test_keyframe_curve_list_passes_recovered_and_blocked(tmp_path, monkeypatch) -> None:
    server, _seen = _curves_mcp(tmp_path, monkeypatch, "PRO")
    target = tmp_path / "curves.json"
    target.write_text(json.dumps({
        "document_type": "hextile.curves", "format_version": 2, "created_with": "future",
        "schema_version": 1, "curves": [],
    }), encoding="utf-8")
    error, listed = _curve_call(server, "list_keyframe_curves", {})
    assert not error and listed["blocked"] is True and listed["recovered"] is None
    error, blocked = _curve_call(server, "get_keyframe_curve", {"curve_id": "mine"})
    assert error and blocked["status_code"] == 409 and blocked["code"] == "curves_blocked"
    assert [row["id"] for row in listed["curves"]] == ["builtin:bounce", "builtin:elastic"]

    target.write_text("{not json", encoding="utf-8")
    error, listed = _curve_call(server, "list_keyframe_curves", {})
    assert not error and listed["blocked"] is False and listed["recovered"]
    assert listed["recovered"].startswith("curves.json.corrupt-")


def test_saved_curve_guide_examples_match_closed_schema() -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS, load_guide

    detail = (ROOT / "skills/360-hextile/references/recipes-detail.md").read_text(encoding="utf-8")
    recipes = (ROOT / "skills/360-hextile/references/recipes.md").read_text(encoding="utf-8")
    schemas = {tool["name"]: tool["inputSchema"] for tool in (*TOOLS, *SHADER_EXTENSION_TOOLS)}
    section = detail.split("### Saved curves and Apply curve", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```json\n(.*?)```", section, re.S)
    assert len(blocks) == 4
    curves = []
    for block in blocks:
        request = json.loads(block)
        if set(request) == {"curve"}:
            jsonschema.validate(request, schemas["save_keyframe_curve"])
            curves.append(request["curve"])
        else:
            jsonschema.validate(request, schemas["shader_edit"])
            assert request["edits"][0]["op"] == "curve_apply"
            curves.append(request["edits"][0]["value"]["curve"])
    assert [curve["id"] for curve in curves] == ["pump", "pulse", "pump", "rise"]
    app_path = str(ROOT.parents[2] / "360-HEXTILE-APP")
    if app_path not in sys.path:
        sys.path.insert(0, app_path)
    from backend.modulation.keyframe_curves import validate_curve

    for curve in curves:
        validate_curve(curve)
    lines = [line for line in recipes.splitlines()
             if line.startswith(("- Apply a saved curve", "- Beats to seconds", "- Pumping loop",
                                 "- Mirrored rise and fall", "- Save and reuse"))]
    assert len(lines) == 5
    for text in [*lines, section]:
        for tool, payload in re.findall(r"`([a-z_]+) (\{[^`]*\})`", text):
            assert tool in schemas, tool
            jsonschema.validate(json.loads(payload), schemas[tool])
    combined = " ".join([section, *lines])
    for phrase in ('"1/2"', "120 BPM", "Pumping loop", "Mirrored rise and fall", "pingpong",
                   "save_keyframe_curve", "get_keyframe_curve", "delete_keyframe_curve",
                   "lost save reply"):
        assert phrase in combined, phrase
    assert "Saved curves and Apply curve" in load_guide("recipes-detail")["markdown"]


def test_curve_apply_gesture_schema_reply_and_recovery(monkeypatch) -> None:
    edit = _curve_apply_edit()
    args = _package_args(edits=[edit])
    schema = _schema("shader_edit")["inputSchema"]
    jsonschema.validate(args, schema)
    for bad_value in ({**edit["value"], "easing": "linear"},
                      {**edit["value"], "mirror": "bounce"},
                      {key: value for key, value in edit["value"].items() if key != "policy"},
                      {**edit["value"], "length": "0"},
                      {**edit["value"], "curve": {**_sample_curve(), "kind": "curve"}},
                      {**edit["value"], "curve": {**_sample_curve(), "keys": [
                          {**key, "ease": "bounce"} for key in _sample_curve()["keys"]]}}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(_package_args(edits=[{**edit, "value": bad_value}]), schema)

    report = [{"op": "curve_apply", "address": ["timelines/tl_rise.json"], "action": "applied",
               "timeline": "tl_rise", "changed": True,
               "lines": ["Applied Pulse to param/gain: 9 keys."],
               "channel": "param/gain", "policy": "replace_span", "count": 9,
               "key_ids": ["k_1"], "removed": 0}]
    reply = {"schema": 2, "save": "saved", "commit": 3, "revision": 2,
             "results": [{"op": "create",
                          "address": ["timelines/tl_rise.json", "channels", "param/gain", "keys", "k_1"],
                          "outcome": "kept"}],
             "report": report, "edit_counts": {"kept": 1, "skipped": 0}}
    client, sent = _capture(monkeypatch, reply)
    result = client.shader_edit(args)
    assert sent == [("POST", "/api/shaders/aurora/agent/edits",
                     {key: value for key, value in args.items() if key != "shader_id"})]
    assert sent[0][2]["edits"] == [edit]
    assert result["report"][0]["op"] == "curve_apply" and result["report"][0]["count"] == 9

    # A recorded save without a commit keeps its report through get_shader_update.
    unchanged = {"schema": 2, "save": "unchanged", "results": [], "commit": 3, "revision": 2,
                 "changed": False, "warning": "Nothing changed: this timeline gesture changes nothing. No revision was made.",
                 "edit_counts": {"kept": 1, "skipped": 0},
                 "report": [{**report[0], "action": "applied", "changed": False}]}
    client, sent = _capture(monkeypatch, unchanged)
    recovered = client.get_shader_update(_package_args())
    assert sent == [("GET", "/api/shaders/aurora/updates/req-1", None)]
    assert recovered["report"][0]["op"] == "curve_apply" and recovered["report"][0]["changed"] is False
    # A recorded save carries its timeline merge rows and bounds.
    saved = {"schema": 2, "save": "saved", "merge": reply["results"], "lease": _lease(),
             "commit": 3, "revision": 2, "edit_counts": {"kept": 1, "skipped": 0}}
    client, _sent = _capture(monkeypatch, saved)
    assert client.get_shader_update(_package_args())["merge"] == reply["results"]
    # An op outside the gesture set is still refused in a report.
    bad_report = {**unchanged, "report": [{**report[0], "op": "curve_apply_v2"}]}
    client, _sent = _capture(monkeypatch, bad_report)
    with pytest.raises(HextileClientError) as caught:
        client.get_shader_update(_package_args())
    assert "Malformed Shader edit result" in str(caught.value)


def test_package_results_refuse_malformed_bodies(monkeypatch) -> None:
    for reply, needle in (
        ({"commit": 1, "revision": 2}, "Malformed Shader open result"),
        ({"schema": 2, "save": "saved", "merge": [], "commit": 1, "revision": 2}, "Malformed Shader save result"),
        ({"schema": 2, "save": "saved", "results": [], "commit": 1}, "Malformed Shader edit result"),
        ({"prepare": "failed"}, "Malformed prepare failure"),
    ):
        client, _sent = _capture(monkeypatch, reply)
        with pytest.raises(HextileClientError) as caught:
            if "results" in reply or set(reply) == {"save", "results", "commit"}:
                client.shader_edit(_package_args(edits=[{"op": "delete", "address": ["modules", "fog.glsl"]}]))
            elif "prepare" in reply or "merge" in reply:
                client.register_shader_update(_package_args(digest="sha256:" + "ab" * 32, lease=_lease()))
            else:
                client.open_shader_workspace(_package_args())
        assert needle in str(caught.value)
        assert caught.value.kind == "other"


def test_package_transport_keeps_unknown_upgrade_and_typed_refusal(monkeypatch) -> None:
    down = HextileClientError("offline", kind="app_down")
    client, sent = _capture(monkeypatch, down)
    with pytest.raises(HextileClientError) as unknown:
        client.open_shader_workspace(_package_args())
    assert unknown.value.kind == "workspace_outcome_unknown"
    assert len(sent) == 1
    missing = HextileClientError("missing", status_code=404, body=json.dumps({"detail": "Not Found"}), kind="http")
    client, _sent = _capture(monkeypatch, missing)
    with pytest.raises(HextileClientError) as upgrade:
        client.open_shader_workspace(_package_args())
    assert upgrade.value.kind == "upgrade"
    client, _sent = _capture(monkeypatch, {})
    with pytest.raises(HextileClientError) as empty:
        client.register_shader_update(_package_args(digest="sha256:" + "ab" * 32, lease=_lease()))
    assert empty.value.kind == "other"
    assert "Malformed Shader save result" in str(empty.value)


_SHIPPED_HEADER = re.compile(r"/\*@hextile-shader\n.*?\*/\n", re.S)


def _playable_recipe() -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    guide = (ROOT / "skills/360-hextile/references/recipes-detail.md").read_text(encoding="utf-8")
    playable = guide.split("## Recipe I — Playable Shaders:", 1)[1]
    playable = playable.split("\n# Inspect an exact full-quality", 1)[0]
    sources = re.findall(r"```glsl\n(.*?)```", playable, re.S)
    recipe_j = playable.split("## Recipe J — Playable Shaders:", 1)[1]
    blocks = re.findall(r"```json\n(.*?)```", recipe_j, re.S)
    assert len(blocks) == 2, "Recipe J carries shader.json and scene.json"
    return sources, json.loads(blocks[0]), json.loads(blocks[1])


def test_playable_recipes_match_shipped_sources_and_bound_contracts() -> None:
    # The guide keeps the shipped GLSL bodies and a current format-2 package the schema admits.
    app = ROOT.parents[2] / "360-HEXTILE-APP"
    sys.path.insert(0, str(app))
    from plugins.shader.backend.package.animation_members import validate_current_package

    examples = json.loads((app / "plugins/shader/frontend/convention-examples.json").read_text(encoding="utf-8"))
    sources, shader, scene = _playable_recipe()
    shipped = [_SHIPPED_HEADER.sub("", row["candidate"]["source"], count=1) for row in examples]
    assert sources == shipped
    validate_current_package(shader, scene)
    assert shader["hexshader"] == 2
    assert shader["meta"]["name"] == "Enter blast"
    assert shader["controls"]["camera"] is None
    assert scene["version"] == 1 and scene["channels"]["param/glow"]["source"] == {"mapping": "m_glow"}
    assert "vec3 ro = hxCameraPosition;" in sources[0]
    assert "vec3 rd = hxCameraDirection(hx.direction);" in sources[0]
    assert "hxParam_glow" in sources[1] and "BLAST" in sources[1]


@pytest.mark.parametrize("variant", ["held", "instant", "orphan", "default_one", "bad_kind"])
def test_playable_recipe_variants_use_real_intrinsic_admission(variant: str) -> None:
    sys.path.insert(0, str(ROOT.parents[2] / "360-HEXTILE-APP"))
    from plugins.shader.backend.package.animation_members import validate_current_package
    from plugins.shader.backend.package.schema import PackageError

    _, document, scene = _playable_recipe()
    document = deepcopy(document)
    scene = deepcopy(scene)
    modulator = document["modulators"][0]
    if variant == "held":
        modulator.update(mode="held", attack=0.2, release=0.6)
    elif variant == "instant":
        modulator["attack"] = 0
    elif variant == "orphan":
        modulator["control"] = "missing_gate"
    elif variant == "default_one":
        next(row for row in document["controls"]["channels"] if row["id"] == "blast_press")["default"] = 1
    else:
        modulator["kind"] = "not-envelope"

    if variant in {"held", "instant"}:
        validate_current_package(document, scene)
    else:
        with pytest.raises(PackageError):
            validate_current_package(document, scene)


def test_playable_tool_guidance_preserves_legacy_authority_and_no_new_controls() -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    workspace = _schema("open_shader_workspace")["description"]
    assert "shader_id and request_id" in workspace
    assert "lease, commit and revision" in workspace
    assert "recorded result" in workspace
    from hextile_mcp import load_guide
    detail = load_guide("workflow-schema", detail=True)["markdown"]
    assert "conventions/1" in detail and "modulation/2" in detail
    assert "hxCameraDirection(vec3 canonicalDirection)" in detail
    assert "never arms Interact" in detail
    assert not {"propose_shader", "shader_get_proposal", "shader_save_asset"} & {tool["name"] for tool in TOOLS}
    assert not {"press_key", "set_pose", "arm_interact", "save_project_convention"} & {tool["name"] for tool in TOOLS}
    source = (ROOT / "skills/360-hextile/SKILL.md").read_text(encoding="utf-8")
    fragment = (ROOT / "codex/AGENTS-fragment.md").read_text(encoding="utf-8")
    assert fragment.split("-->\n\n", 1)[1] == source.split("\n---\n", 1)[1].lstrip("\n")
    catalog_text = json.dumps(TOOLS + SHADER_EXTENSION_TOOLS)
    for obsolete in ("source grant", "Capture and Apply consent", "Trusted Local Full Access",
                     "human Fractal grant", "session selected and follow_ready", "Follow and whole-source"):
        assert obsolete not in catalog_text
    assert all("lease_id" not in row["inputSchema"].get("properties", {}) for row in TOOLS + SHADER_EXTENSION_TOOLS)


@pytest.mark.parametrize('level,processing', [(0, 'auto'), (6, 'cpu')])
def test_raster_policy_schema_peer_gate_and_strict_effective_receipts(monkeypatch, level, processing):
    from hextile_client import _native_sequence_fields, _shader_output_receipt, _RASTER_PROFILES
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    schemas = {row['name']: row['inputSchema'] for row in SHADER_EXTENSION_TOOLS}
    key = '7e720fa5-192b-47da-a705-ab3b5ddc979e'
    digest = 'sha256:' + 'a' * 64
    policy = {'profile': 'shader-raster-policy/1', 'processing': processing, 'png_compress_level': level}
    preview_policy = {key: value for key, value in policy.items() if key != 'png_compress_level'}
    owner = {'request_id': key, 'shader': {'origin': 'user', 'shaderId': 'aurora'},
        'project_context_witness': 'w', 'base': {'kind': 'saved', 'working_revision': 1,
        'document_hash': digest, 'source_hash': digest}, 'studio_surface_id': 'surface', 'expected_edit_sequence': 1}
    output = {'projection': 'equirectangular', 'width': 2048, 'height': 1024, 'encoding': 'png',
              'output_path': 'D:/Stills/policy.png', 'raster_policy': policy}
    args = {**owner, 'profile': 'shader-raster-still/1', 'output': output}
    schema = schemas['shader_preflight_still_export']
    jsonschema.validate(args, schema)
    preview = {**owner, 'mode': 'still', 'width': 2048, 'height': 1024, 'output': {
        'projection': 'equirectangular', 'pan': 0, 'tilt': 0, 'roll': 0, 'raster_policy': preview_policy}}
    jsonschema.validate(preview, schemas['shader_request_preview'])
    for invalid in [None, {**policy, 'png_compress_level': True}, {**policy, 'extra': True}]:
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**args, 'output': {**output, 'raster_policy': invalid}}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**preview, 'output': {**preview['output'], 'raster_policy': policy}},
                            schemas['shader_request_preview'])
    client = Client()
    caps = _inspector_capabilities()
    caps['native_render']['stills'] = {'shader-raster-still/1': {}}
    monkeypatch.setattr(client, 'get_capabilities', lambda: caps)
    post = mock.Mock(return_value={'request_id': key, 'state': 'pending'})
    monkeypatch.setattr(client, 'request_json', post)
    with pytest.raises(HextileClientError) as old_peer:
        client.preflight_shader_still(args)
    assert old_peer.value.status_code == 501 and not post.called
    caps['native_render']['shader_raster_policy'] = {'profile': 'shader-raster-policy/1'}
    client.preflight_shader_still(args)
    assert post.call_args.args[2]['output']['raster_policy'] == policy
    execution = {'profile': policy['profile'], 'requested_processing': processing, 'actual_processing': 'cpu',
        'reason': 'forced_cpu' if processing == 'cpu' else 'gpu_unqualified', 'profiles': _RASTER_PROFILES}
    ready = {**_inspector_ready(key), 'raster_policy': preview_policy, 'raster_execution': execution}
    assert _shader_output_receipt('get_preview', {'request_id': key}, ready) == ready
    for changed in (None, {**execution, 'actual_processing': 'gpu'}, {**execution, 'secret': 'private'},
                    {**execution, 'profiles': {**_RASTER_PROFILES, 'area': 'unknown/1'}}):
        with pytest.raises(HextileClientError):
            _shader_output_receipt('get_preview', {'request_id': key}, {**ready, 'raster_execution': changed})
    native_execution = {'profile': policy['profile'], 'requested_processing': 'auto',
        'actual_processing': 'retained_native', 'reason': 'unreviewed', 'profiles': dict(_RASTER_PROFILES),
        'gpu_qualified': False, 'production_activated': False, 'repair_fraction': 0}
    if processing == 'auto':
        native_ready = {**ready, 'raster_execution': native_execution}
        assert _shader_output_receipt('get_preview', {'request_id': key}, native_ready) == native_ready
    else:
        with pytest.raises(HextileClientError):
            _shader_output_receipt('get_preview', {'request_id': key}, {**ready, 'raster_execution': native_execution})
    stored_native = {**native_execution, 'gpu_qualified': True, 'production_activated': True}
    if processing == 'auto':
        stored_ready = {**ready, 'raster_execution': stored_native}
        assert _shader_output_receipt('get_preview', {'request_id': key}, stored_ready) == stored_ready
    else:
        with pytest.raises(HextileClientError):
            _shader_output_receipt('get_preview', {'request_id': key}, {**ready, 'raster_execution': stored_native})
    for forged in ({**native_execution, 'actual_processing': 'cpu', 'reason': 'cpu_fallback', 'gpu_qualified': True},
                   {**native_execution, 'actual_processing': 'gpu'},
                   {**native_execution, 'gpu_qualified': 'yes'},
                   {**native_execution, 'secret': True}):
        with pytest.raises(HextileClientError):
            _shader_output_receipt('get_preview', {'request_id': key}, {**ready, 'raster_execution': forged})
    job = {'job_id': 'b' * 32, 'state': 'completed', 'progress': 1,
           'idempotency_key': key, 'output': {key: value for key, value in output.items() if key != 'output_path'}}
    job['output'].update(file='policy.png', raster_execution=execution)
    result = {'request_id': key, 'profile': args['profile'], 'job': job,
              'state': 'completed', 'output_name': 'policy.png', 'output_path': output['output_path']}
    assert _shader_output_receipt('get_job', args, result) == result
    completed_cpu = {**result, 'job': {**job, 'output': {**job['output'], 'raster_execution': None}}}
    assert _shader_output_receipt('get_job', args, completed_cpu)['job']['output']['raster_execution'] is None
    pending = {key: ready[key] for key in ('request_id', 'state', 'status', 'progress', 'error', 'raster_policy')}
    pending.update(state='pending', status='running', raster_execution=None)
    assert _shader_output_receipt('get_preview', {'request_id': key}, pending) == pending
    settings = {'raster_policy': policy, 'raster_profiles': _RASTER_PROFILES}
    projected = _native_sequence_fields({'producer': 'shader', 'accepted_settings': settings,
        'raster_execution': execution, 'storage': {'layout': 'direct', 'ownership': 'generated',
        'encoding': {'format': 'PNG', 'quality_if_jpg': None, 'png_compress_level': level}}})
    assert projected['accepted_settings']['raster_policy'] == policy
    assert projected['accepted_settings']['raster_profiles'] == _RASTER_PROFILES
    assert projected['raster_execution'] == execution
    assert projected['storage']['encoding']['png_compress_level'] == level
    assert 'destination_intent' not in projected['accepted_settings']
    for pending in [None, execution]:
        live = _native_sequence_fields({'producer': 'shader', 'accepted_settings': settings,
            'raster_execution': pending, 'folder_export': {'format': 'PNG'}})
        assert live['accepted_settings']['raster_policy'] == policy
        assert live['raster_execution'] == pending
    if processing == 'auto':
        native_projected = _native_sequence_fields({'producer': 'shader', 'accepted_settings': settings,
            'raster_execution': native_execution, 'storage': {'layout': 'direct', 'ownership': 'generated',
            'encoding': {'format': 'PNG', 'quality_if_jpg': None, 'png_compress_level': level}}})
        assert native_projected['raster_execution'] == native_execution
        stored_projected = _native_sequence_fields({'producer': 'shader', 'accepted_settings': settings,
            'raster_execution': stored_native, 'storage': {'layout': 'direct', 'ownership': 'generated',
            'encoding': {'format': 'PNG', 'quality_if_jpg': None, 'png_compress_level': level}}})
        assert stored_projected['raster_execution'] == stored_native
    else:
        dropped = _native_sequence_fields({'producer': 'shader', 'accepted_settings': settings,
            'raster_execution': native_execution, 'folder_export': {'format': 'PNG'}})
        assert 'raster_execution' not in dropped


def test_malformed_open_result_does_not_echo_paths(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")

    def request_json(method, path, body=None, **kwargs):
        return {"commit": 1, "revision": 2, "note": "D:/project/secret.glsl"}

    monkeypatch.setattr(client, "request_json", request_json)
    with pytest.raises(HextileClientError) as caught:
        client.open_shader_workspace({"shader_id": "aurora", "request_id": "req-open"})
    assert caught.value.kind == "other"
    assert "Malformed Shader open result" in str(caught.value)
    assert "D:/project" not in str(caught.value)


def test_v2_receipts_compile_credits_and_named_fields(monkeypatch) -> None:
    monkeypatch.setattr("hextile_client.Path", PurePosixPath)
    digest = "sha256:" + "b" * 64
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    ref = {"origin": "user", "shaderId": "aurora"}
    client = Client("http://127.0.0.1:9")
    imported = {"schema": 1, "request_id": request_id, "operation": "shader_import_bundle",
                "scope": "creation", "state": "saved", "project_context_witness": "wit",
                "receipt": {"stack": "v2", "shader": {"origin": "user", "shaderId": "imported"},
                            "working_revision": 3, "document_hash": digest, "bundle_sha256": digest}}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: imported)
    args = {"request_id": request_id, "project_context_witness": "wit",
            "input_path": "D:/task/input.hexshader", "collision_intent": "fork", "bundle_sha256": digest}
    assert client.import_shader_bundle(args)["receipt"]["stack"] == "v2"
    assert client.get_shader_operation({"request_id": request_id, "scope": "creation",
                                        "project_context_witness": "wit"})["state"] == "saved"

    base = {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}
    rename = {"request_id": request_id, "shader": ref, "project_context_witness": "wit", "base": base,
              "expected_working_digest": digest, "title": "Renamed",
              "confirmation_scope": {"operation": "rename", "shader": ref}, "library_intent": "saved"}
    renamed = {"stack": "v2", "shader_id": "aurora", "title": "Renamed", "tags": ["e2e"],
               "revision": 9, "commit": 9, "digest": digest, "lease": {"holder": "agent", "generation": 0}}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: renamed)
    landed = client.rename_shader_asset(rename)
    assert landed["title"] == "Renamed" and landed["shader_id"] == "aurora" and "operation" not in landed
    deleted = {"stack": "v2", "deleted": True, "shader_id": "aurora", "origin": "user"}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: deleted)
    removal = {key: value for key, value in rename.items() if key != "title"}
    removal["confirmation_scope"] = {"operation": "delete", "shader": ref}
    assert client.delete_shader_asset(removal)["deleted"] is True

    glsl = "void hxMain() {\n  gl_FragColor = vec4(1.0);\n}\n" * 8
    pending = _saved_body(compile={"revision": 4, "profiles": [
        {"profile": "webgl2", "status": "pending", "program_identity": None, "ok": None},
        {"profile": "dome", "status": "not_observed", "program_identity": None, "ok": None}]})
    pending["merge"] = [
        {"op": "set", "address": ["code"], "outcome": "lost_to_human", "human": 1,
         "value": {"source.glsl": glsl}},
        _merge_row()]
    monkeypatch.setattr(client, "request_json", lambda *a, **k: pending)
    saved = client.get_shader_update(_package_args())
    assert saved["compile_note"] == "compile pending; poll get_shader_update"
    assert "kept_count" not in saved
    assert [row["outcome"] for row in saved["merge"]] == ["lost_to_human", "kept"]
    assert saved["merge"][0]["value"]["source.glsl"] == glsl
    quiet = _saved_body(compile={"revision": 4, "profiles": [
        {"profile": "dome", "status": "not_observed", "program_identity": None, "ok": None}]})
    monkeypatch.setattr(client, "request_json", lambda *a, **k: quiet)
    assert "compile_note" not in client.get_shader_update(_package_args())

    page = {"schema": 1, "target": ref, "section": "sources", "sources": [],
            "provenance_hash": digest, "author": None, "attribution": None, "license": "MIT",
            "automatic_credit": True, "cursor": 0, "total": 0, "next_cursor": None,
            "protected_distribution_present": True, "has_opaque_fields": False,
            "original": "originals/" + "ab" * 32 + ".glsl",
            "distribution": {"rights": "declared", "code": digest, "original": None, "licenses_total": 1},
            "attribution_schema": 2,
            "host_profile": {"source": "none", "state": "missing", "automatic_credit": False,
                             "profile": None, "frozen": None},
            "base": base, "working_digest": None}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: page)
    assert client.get_shader_credits({"shader": ref, "project_context_witness": "wit"})["distribution"]["code"] == digest
    monkeypatch.setattr(client, "request_json", lambda *a, **k: {**page, "distribution": {**page["distribution"], "raw_licenses": []}})
    with pytest.raises(HextileClientError):
        client.get_shader_credits({"shader": ref, "project_context_witness": "wit"})

    opened = _open_body(workspace_path="D:/shaders/aurora/workspace")
    monkeypatch.setattr(client, "request_json", lambda *a, **k: opened)
    assert client.open_shader_workspace(_package_args())["workspace_path"].endswith("workspace")

    created = {**imported, "operation": "shader_create_asset", "receipt": {
        "stack": "v2", "shader": ref, "working_revision": 1, "document_hash": digest, "title": "New Shader"}}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: created)
    new = {"request_id": request_id, "project_context_witness": "wit",
           "action": "new", "template_id": "hx_starter", "title": "New Shader"}
    assert client.create_shader_asset(new)["receipt"]["title"] == new["title"]
    with pytest.raises(HextileClientError) as limited:
        client.list_shader_assets({"project_context_witness": "wit", "shelf": "user", "limit": 999})
    assert "limit must be an integer from 1 to 50" in str(limited.value)
    with pytest.raises(HextileClientError) as duplicated:
        client.duplicate_shader_asset({"request_id": "not-a-uuid", "project_context_witness": "wit",
                                       "shader": ref, "base": {}})
    assert "invalid request_id" in str(duplicated.value) and "base" in str(duplicated.value)
    with pytest.raises(HextileClientError) as slotted:
        client.set_shader_resource({"shader": ref, "project_context_witness": "wit", "request_id": request_id,
                                    "base": base, "expected_working_digest": digest, "action": "remove"})
    assert "missing slot_id" in str(slotted.value)

    preset = {"request_id": request_id, "shader": ref, "project_context_witness": "wit", "base": base,
            "expected_working_digest": digest, "library_intent": "saved", "preset_id": "preset_1",
            "expected_preset_hash": digest,
            "confirmation_scope": {"operation": "shader_apply_preset", "shader": ref}}
    fat = {"schema": 1, "request_id": request_id, "operation": "shader_apply_preset", "state": "saved",
           "shader": ref, "receipt": {"results": [
               _merge_row(),
               {"op": "set", "address": ["code"], "outcome": "rewritten", "value": {"source.glsl": glsl}}]}}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: fat)
    applied = client.apply_shader_preset(preset)
    assert "kept_count" not in applied["receipt"]
    assert applied["receipt"]["results"][0]["outcome"] == "kept"
    assert applied["receipt"]["results"][1]["value"]["files"][0]["bytes"] == len(glsl.encode("utf-8"))
    assert "void hxMain" not in json.dumps(applied)

    from hextile_mcp import SHADER_EXTENSION_TOOLS
    described = {tool["name"]: tool["description"] for tool in TOOLS + SHADER_EXTENSION_TOOLS}
    assert "Pass shader_id and request_id only." in described["open_shader_workspace"]
    assert "render_observation.run_id" in described["control_shader_sequence"]
    assert "filled for you" in described["shader_checkpoint"]
    assert "filled for you" in described["shader_rename_asset"]
    assert 'operation:"delete"' in described["shader_delete_asset"]
    for name in ("shader_stage_resource", "shader_set_resource"):
        assert described[name].startswith("Retired") and "shader_edit_input" in described[name]
    assert "optional title and space" in described["shader_create_asset"]
    assert "(optional title;" in described["shader_create_asset"]
    skill = (ROOT / "skills" / "shader" / "SKILL.md").read_text(encoding="utf-8")
    authoring = (ROOT / "skills" / "shader" / "references" / "authoring.md").read_text(encoding="utf-8")
    assert "connected: false" in skill and "shader: null" in skill
    assert "current_surface" not in skill
    assert "shader.shaderId" in skill and "studio_surface_id" in skill
    assert "shader_capture_sequence_input" in skill
    assert "shader-raster-still/1" in skill and "8192" in skill and "supersampling" in skill
    assert "webgl-browser-encode-desktop" in skill and "folder_export.destination_folder" in skill
    assert "8192" in described["shader_preflight_still_export"]
    assert "supersampling" in described["shader_preflight_still_export"]
    assert "destination_folder" in described["preflight_shader_sequence"]
    from hextile_mcp import _GUIDE_INDEX
    assert "8192" in _GUIDE_INDEX and "webgl-raw-float" in _GUIDE_INDEX
    assert "diameters from 2 through 8192" in authoring
    assert "Recommended native diameters are 1024, 2048" in authoring
    assert "hexshader-package-1" in authoring and "def package_digest" in authoring
    assert "render_observation.run_id" in authoring
    assert "sequence_input_unsupported" in authoring


def test_still_and_get_job_accept_only_an_explicit_failed_start_without_a_job() -> None:
    from uuid import uuid4

    from hextile_client import _shader_output_receipt

    request_id = str(uuid4())
    args = {"request_id": request_id, "profile": "png-master/1",
            "shader": {"origin": "user", "shaderId": "demo"}}
    failed = {"request_id": request_id, "profile": "png-master/1", "job": None, "state": "failed",
              "publication": "failed", "output_path": "D:/Stills/missing.png",
              "error": {"code": "destination_exists", "message": "Destination exists.",
                        "next_step": "Choose another output path."}}
    for operation in ("still", "get_job"):
        assert _shader_output_receipt(operation, args, failed) == failed
    with pytest.raises(HextileClientError):
        _shader_output_receipt("stop_job", args, failed)
    for broken in (
        {**failed, "state": "queued"},
        {**failed, "publication": "queued"},
        {key: value for key, value in failed.items() if key != "error"},
        {**failed, "output_path": "relative.png"},
        {**failed, "job": {}},
        {key: value for key, value in failed.items() if key != "job"},
    ):
        for operation in ("still", "get_job"):
            with pytest.raises(HextileClientError):
                _shader_output_receipt(operation, args, broken)


def test_open_reply_states_exact_poll_arguments_and_scope_errors_name_the_field(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    mounted = {"origin": "user", "shaderId": "aurora"}
    target = {"origin": "builtin", "shaderId": "hx_starter"}
    monkeypatch.setattr(client, "request_json", lambda m, p, b: {
        "request_id": request_id, "operation": "shader_open_asset", "state": "requested", "next_step": "shader_get_operation"})
    bare = {"request_id": request_id, "project_context_witness": "wit", "target": target}
    step = client.open_shader_asset(bare)["next_step"]
    assert 'scope "asset"' in step and '"shaderId":"hx_starter"' in step and request_id in step
    step = client.open_shader_asset({**bare, "shader": mounted, "studio_surface_id": "s"})["next_step"]
    assert '"shaderId":"aurora"' in step and "hx_starter" not in step
    with pytest.raises(HextileClientError, match="field scope must be one of asset, creation") as bad:
        client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit", "scope": "bogus"})
    assert bad.value.status_code == 422
    with pytest.raises(HextileClientError, match='scope "asset" requires the shader field'):
        client.get_shader_operation({"request_id": request_id, "project_context_witness": "wit"})


def test_working_digest_documented_and_defaulted_on_write_tools(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    names = {"shader_save_preset", "shader_apply_preset", "shader_rename_preset", "shader_delete_preset",
             "shader_checkpoint", "shader_restore_revision", "shader_copy_revision", "shader_history_retention",
             "shader_rename_asset"}
    head_base = {"shader_save_preset", "shader_apply_preset", "shader_rename_preset", "shader_delete_preset",
                 "shader_checkpoint", "shader_restore_revision"}
    for row in SHADER_EXTENSION_TOOLS:
        if row["name"] in names:
            assert ("base is optional" if row["name"] in head_base else "base.document_hash") in row["description"], row["name"]
            assert "expected_working_digest" not in row["inputSchema"]["required"], row["name"]
            assert ("base" in row["inputSchema"]["required"]) is (row["name"] not in head_base), row["name"]
    client = Client("http://127.0.0.1:9")
    digest = "sha256:" + "a" * 64
    base = {"kind": "saved", "working_revision": 1, "document_hash": digest, "source_hash": digest}
    shader = {"origin": "user", "shaderId": "aurora"}
    sent = []

    def reply(method, path, payload=None, **kwargs):
        sent.append(payload)
        return {"request_id": payload["request_id"], "operation": "shader_restore_revision", "state": "saved"}

    monkeypatch.setattr(client, "request_json", reply)
    client.restore_shader_revision({
        "shader": shader, "project_context_witness": "w", "base": base,
        "request_id": "b5897a63-59a1-4d8f-aecb-36ba083fc1ea", "library_intent": "saved",
        "checkpoint_id": "cp1",
        "confirmation_scope": {"operation": "shader_restore_revision", "shader": shader}})
    assert sent[-1]["expected_working_digest"] == digest


def test_stopped_sequence_reads_stopped_without_producer_state() -> None:
    from hextile_client import _native_sequence_fields

    assert _native_sequence_fields({"producer": "shader", "error": "stop_requested",
                                    "status": "incomplete"})["stopped_by_user"] is True
    assert _native_sequence_fields({"producer": "shader", "error": "stop_requested", "status": "incomplete",
                                    "producer_state": "stopped"})["stopped_by_user"] is True
    assert "stopped_by_user" not in _native_sequence_fields({"producer": "shader", "error": "stop_requested",
                                                             "status": "completed"})
    assert "stopped_by_user" not in _native_sequence_fields({"producer": "shader", "error": "frame_body"})


def test_writer_required_refusal_gets_a_next_step() -> None:
    from hextile_client import error_payload, _raise_plain_refusal

    exc = HextileClientError("x", status_code=403, kind="http", body=json.dumps(
        {"detail": {"code": "authority", "message": "Current Shader writer is required"}}))
    with pytest.raises(HextileClientError) as caught:
        _raise_plain_refusal(exc)
    assert "shader_open_asset" in error_payload(caught.value)["next_step"]


def test_refusal_keeps_bounded_diagnostics_and_edit_result_accepts_compile() -> None:
    from hextile_client import _edit_result, workspace_refusal
    rows = [{"code": "invalid", "key": "k", "path": "$.p", "message": f"bad {i}", "file": "source.glsl",
             "line": i + 1, "column": 2} for i in range(30)]
    rows.insert(0, {"message": "C:\\Users\\x\\a.glsl", "line": "no"})
    projected = workspace_refusal({"code": "prepare_failed", "message": "Prepare refused.",
                                   "diagnostics": rows + ["junk"]})
    assert len(projected["diagnostics"]) == 20
    assert all("C:" not in json.dumps(row) for row in projected["diagnostics"])
    assert projected["diagnostics"][0]["line"] == 1
    saved = {"schema": 2, "save": "saved", "results": [], "commit": 2, "revision": 2,
             "compile": {"revision": 2, "profiles": []}}
    assert _edit_result(dict(saved))["compile"]["revision"] == 2
    with pytest.raises(HextileClientError):
        _edit_result({**saved, "compile": {"revision": 2}})


def test_edit_result_carries_skip_reasons_and_an_unchanged_save() -> None:
    from hextile_client import _edit_result
    row = {"op": "set", "address": ["scene.json", "channels", "param/gain", "value"], "outcome": "skipped", "reason": "Not valid: min must be less than max"}
    partial = {"schema": 2, "save": "saved", "results": [row], "commit": 3, "revision": 3, "warning": "1 edit(s) were not applied"}
    assert _edit_result(partial)["results"][0]["reason"].startswith("Not valid")
    assert _edit_result({"schema": 2, "save": "unchanged", "changed": False, "results": [], "commit": 3, "revision": 3})["save"] == "unchanged"
    with pytest.raises(HextileClientError):
        _edit_result({**partial, "results": [{**row, "reason": 7}]})


def test_preset_by_name_fills_owner_and_hash_and_sequence_takes_nested_base(monkeypatch) -> None:
    from hextile_client import _flat_sequence_base

    client = Client("http://127.0.0.1:9")
    shader = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "e" * 64
    sent = []

    def reply(method, path, body=None, **kwargs):
        sent.append((method, path, body))
        if path.endswith("/presets"):
            return {"schema": 2, "shader": shader, "project_context_witness": "w", "provenance": "saved",
                    "entries": [{"id": "preset_1", "member": "presets/preset_1.json", "name": "Warm", "revision": 2, "preset_hash": digest}]}
        return {"request_id": body["request_id"], "operation": "shader_apply_preset", "state": "saved"}

    monkeypatch.setattr(client, "request_json", reply)
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    client.apply_shader_preset({"shader": shader, "project_context_witness": "w", "request_id": request_id,
                              "name": "warm"})
    assert sent[-1][2] == {"shader": shader, "project_context_witness": "w", "request_id": request_id,
                           "preset_id": "preset_1", "expected_preset_hash": digest, "library_intent": "saved",
                           "confirmation_scope": {"operation": "shader_apply_preset", "shader": shader}}
    with pytest.raises(HextileClientError, match='No Preset "Cold"'):
        client.apply_shader_preset({"shader": shader, "project_context_witness": "w", "request_id": request_id,
                                  "name": "Cold"})
    with pytest.raises(HextileClientError, match="use base from the previous write reply"):
        client.copy_shader_revision({"shader": shader, "project_context_witness": "w", "request_id": request_id,
                                     "destination_origin": "user", "checkpoint_id": "cp"})
    base = {"kind": "saved", "working_revision": 3, "document_hash": digest, "source_hash": digest}
    assert _flat_sequence_base({"name": "n", "base": base}) == {
        "name": "n", "working_revision": 3, "document_hash": digest, "source_hash": digest}
    with pytest.raises(HextileClientError, match="disagrees with base"):
        _flat_sequence_base({"base": base, "working_revision": 2})


def test_preset_resolution_refuses_a_name_and_preset_id_that_disagree(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    entries = [{"id": "preset_1", "member": "presets/preset_1.json", "name": "Dusk", "preset_hash": "sha256:" + "1" * 64},
               {"id": "preset_2", "member": "presets/preset_2.json", "name": "Dawn", "preset_hash": "sha256:" + "2" * 64},
               {"id": "preset_3", "member": "presets/preset_3.json", "name": "Dawn", "preset_hash": "sha256:" + "3" * 64}]
    monkeypatch.setattr(client, "get_shader_presets", lambda _args: {"entries": entries})
    base = {"shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "wit"}
    ok = client._resolve_preset({**base, "preset_id": "preset_1", "name": "Dusk"})
    assert ok["preset_id"] == "preset_1" and ok["expected_preset_hash"] == entries[0]["preset_hash"]
    for bad, status in (({"preset_id": "preset_1", "name": "Dawn"}, 409),
                        ({"preset_id": "preset_2", "name": "Dawn"}, 409),
                        ({"preset_id": "preset_1", "name": "Nowhere"}, 409)):
        with pytest.raises(HextileClientError) as caught:
            client._resolve_preset({**base, **bad})
        assert caught.value.status_code == status
    with pytest.raises(HextileClientError, match="send preset_id"):
        client._resolve_preset({**base, "name": "Dawn"})


def test_apply_preset_conflict_is_422_only_for_the_minted_short_form(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    entries = [{"id": "preset_1", "member": "presets/preset_1.json", "name": "Dusk", "preset_hash": "sha256:" + "1" * 64},
               {"id": "preset_2", "member": "presets/preset_2.json", "name": "Dawn", "preset_hash": "sha256:" + "2" * 64}]
    monkeypatch.setattr(client, "get_shader_presets", lambda _args: {"entries": entries})
    args = {"shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "wit",
            "request_id": "11111111-1111-4111-8111-111111111111", "preset_id": "preset_1", "name": "Dawn"}
    for minted, status in ((False, 409), (True, 422)):
        with pytest.raises(HextileClientError) as caught:
            client._shader_history_args(args, "shader_apply_preset", minted=minted)
        assert caught.value.status_code == status


def test_apply_preset_short_form_uses_the_long_form_native_body(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    tool = next(row for row in SHADER_EXTENSION_TOOLS if row["name"] == "shader_apply_preset")
    assert tool["inputSchema"]["required"] == ["shader"]
    assert "oneOf" not in tool["inputSchema"]
    shader = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "e" * 64
    calls = []
    client = Client("http://127.0.0.1:9")

    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs))
        if path.endswith("/assets"):
            return {"schema": 2, "project_context_witness": "wit", "project": {},
                    "entries": [], "next_cursor": None}
        if path.endswith("/presets"):
            return {"schema": 2, "shader": shader, "project_context_witness": "wit",
                    "provenance": "saved", "entries": [
                        {"id": "preset_1", "member": "presets/preset_1.json", "name": "Warm", "revision": 2, "preset_hash": digest}]}
        assert path.endswith("/presets/apply")
        return {"request_id": body["request_id"], "operation": "shader_apply_preset", "state": "saved"}

    monkeypatch.setattr(client, "request_json", reply)
    server = HextileMcpServer(client=client, child_token="test")
    short = server.call_tool("shader_apply_preset", {"shader": shader, "name": "Warm"})
    assert short.get("isError") is not True
    short_reply = json.loads(short["content"][0]["text"])
    import uuid
    assert str(uuid.UUID(short_reply["request_id"])) == short_reply["request_id"]
    assert uuid.UUID(short_reply["request_id"]).version == 4
    assert short_reply["project_context_witness"] == "wit"
    assert calls[0] == ("GET", "/api/shaders/agent-operations/assets", None, {"params": {}})
    short_body = calls[-1][2]
    assert short_body == {"shader": shader, "project_context_witness": "wit",
                          "request_id": short_reply["request_id"], "preset_id": "preset_1",
                          "expected_preset_hash": digest, "library_intent": "saved",
                          "confirmation_scope": {"operation": "shader_apply_preset", "shader": shader}}

    calls.clear()
    long = server.call_tool("shader_apply_preset", {
        "shader": shader, "project_context_witness": "wit", "request_id": short_reply["request_id"],
        "name": "Warm"})
    assert long.get("isError") is not True
    assert [call[1] for call in calls] == ["/api/shaders/agent-operations/presets",
                                           "/api/shaders/agent-operations/presets/apply"]
    assert calls[-1][2] == short_body
    assert "project_context_witness" not in json.loads(long["content"][0]["text"])


def test_asset_state_and_presets_fill_an_omitted_witness_like_apply_preset(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS

    for name in ("shader_get_asset_state", "shader_get_presets"):
        tool = next(row for row in SHADER_EXTENSION_TOOLS if row["name"] == name)
        assert tool["inputSchema"]["required"] == ["shader"]
    shader = {"origin": "user", "shaderId": "aurora"}
    calls = []
    client = Client("http://127.0.0.1:9")

    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, kwargs.get("params")))
        if path.endswith("/assets"):
            return {"schema": 2, "project_context_witness": "wit", "project": {},
                    "entries": [], "next_cursor": None}
        return {"schema": 2, "shader": shader, "project_context_witness": "wit", "provenance": "saved", "entries": []}

    monkeypatch.setattr(client, "request_json", reply)
    server = HextileMcpServer(client=client, child_token="test")
    for name, path in (("shader_get_asset_state", "/asset-state"), ("shader_get_presets", "/presets")):
        calls.clear()
        server.call_tool(name, {"shader": shader})
        assert calls[0] == ("GET", "/api/shaders/agent-operations/assets", {})
        assert calls[1][1].endswith(path) and calls[1][2]["project_context_witness"] == "wit"
        calls.clear()
        server.call_tool(name, {"shader": shader, "project_context_witness": "given"})
        assert calls[0][1].endswith(path) and calls[0][2]["project_context_witness"] == "given"
        assert not any(call[1].endswith("/assets") for call in calls)


def test_asset_state_reads_timeline_state_paged_content_and_lifted_unit_cap(monkeypatch) -> None:
    from copy import deepcopy
    from hextile_client import _valid_shader_connection
    shader = {"origin": "user", "shaderId": "aurora"}
    base = {"kind": "saved", "working_revision": 1, "document_hash": "sha256:" + "a" * 64,
            "source_hash": "sha256:" + "b" * 64}
    cursor = "a" * 64 + ":2"
    state = {
        "schema": 2, "shader": shader, "project_context_witness": "wit", "status": "saved",
        "provenance": "saved", "base": base, "capability": {}, "writable": True, "save_state": "saved",
        "saved_values": {}, "on": True, "selected": "late",
        "timelines": [{"id": "late", "name": "Late", "readable": True, "key_count": 2},
                      {"id": "bad", "name": None, "readable": False, "reason": "invalid_json",
                       "message": "could not read"}],
        "timeline_count": 2, "key_count": 2,
        "timeline_content": {"entries": [
            {"timeline": "late", "path": ["channels", "param/gain", "keys", 0],
             "value": {"id": "k1", "time": "0", "value": 0.5, "ease": "linear"}},
            {"timeline": "late", "path": ["channels"], "part": 0, "of": 1, "text": "{\"param/gain\":{}}"}],
            "total": 2, "next_cursor": cursor},
        "units": [{"address": [f"parameter_{index}"], "human": 1} for index in range(4100)],
    }
    calls = []
    client = Client("http://127.0.0.1:9")

    def request(method, path, body=None, *, params=None, **_kwargs):
        calls.append((method, path, params))
        return deepcopy(state)

    monkeypatch.setattr(client, "request_json", request)
    assert client.get_shader_asset_state(
        {"shader": shader, "project_context_witness": "wit"}) == state
    assert "include" not in calls[0][2] and "cursor" not in calls[0][2]
    paged = client.get_shader_asset_state({"shader": shader, "project_context_witness": "wit",
                                           "include": ["timelines"], "cursor": cursor})
    assert calls[1][2] == {"origin": "user", "shader_id": "aurora",
                           "project_context_witness": "wit", "include": "timelines", "cursor": cursor}
    assert paged["timeline_content"]["next_cursor"] == cursor
    for bad in ({"shader": shader, "project_context_witness": "wit", "cursor": cursor},
                {"shader": shader, "project_context_witness": "wit", "include": ["bogus"]}):
        with pytest.raises(HextileClientError):
            client.get_shader_asset_state(bad)
    for mutation in (
        lambda data: data.pop("key_count"),
        lambda data: data["timelines"].append({"id": "x", "name": "X", "readable": True,
                                               "key_count": 0, "extra": True}),
        lambda data: data["timeline_content"].update({"next_cursor": "short"}),
        lambda data: data["timeline_content"]["entries"].append({"timeline": "late", "path": []}),
    ):
        broken = deepcopy(state)
        mutation(broken)
        client.request_json = lambda *args, broken=broken, **kwargs: deepcopy(broken)
        with pytest.raises(HextileClientError):
            client.get_shader_asset_state({"shader": shader, "project_context_witness": "wit"})
    view = {"schema": 2, "view": "shader", "stack": "v2", "connected": True, "shader": shader,
            "lease": None, "commit": 1, "revision": 1, "mcp_enabled": True,
            "on": True, "selected": "late", "timelines": state["timelines"],
            "timeline_count": 2, "key_count": 2,
            "timeline_content_read": {"tool": "shader_get_asset_state", "include": ["timelines"],
                                      "paged": True, "over_bound": True}}
    assert _valid_shader_connection(view)
    assert not _valid_shader_connection({**view, "timeline_content_read": {
        "tool": "shader_get_asset_state", "include": [], "paged": True}})
    assert not _valid_shader_connection({**view, "timeline_count": 3})

    # A dangling selected timeline and an over-bound include both read without error.
    fallback = deepcopy(state)
    fallback.pop("timeline_content")
    fallback.update({
        "selected": "ghost",
        "timelines": [*state["timelines"],
                      {"id": "ghost", "name": None, "readable": False, "reason": "missing"}],
        "timeline_count": 3,
        "selection_fallback": {"reason": "missing_selected_timeline", "selected": "ghost",
                               "message": "Selected timeline 'ghost' is unavailable. Showing the scene.",
                               "path": "timelines/ghost.json", "member_reason": "missing"},
        "timeline_content_read": {"tool": "shader_get_asset_state", "include": ["timelines"],
                                  "paged": True, "over_bound": True},
    })
    client.request_json = lambda *args, **kwargs: deepcopy(fallback)
    assert client.get_shader_asset_state(
        {"shader": shader, "project_context_witness": "wit", "include": ["timelines"]}) == fallback
    for mutation in (
        lambda data: data["selection_fallback"].update(reason="other"),
        lambda data: data["selection_fallback"].update(path="timelines/other.json"),
        lambda data: data["selection_fallback"].update(extra=True),
        lambda data: data["timeline_content_read"].update(include=[]),
        lambda data: data["timeline_content_read"].update(over_bound=False),
    ):
        broken = deepcopy(fallback)
        mutation(broken)
        client.request_json = lambda *args, broken=broken, **kwargs: deepcopy(broken)
        with pytest.raises(HextileClientError):
            client.get_shader_asset_state(
                {"shader": shader, "project_context_witness": "wit", "include": ["timelines"]})
    for stray_key in ("selection_fallback", "timeline_content_read"):
        stray = {key: state[key] for key in ("schema", "shader", "project_context_witness", "status",
                                             "provenance", "base", "capability", "writable", "save_state")}
        stray[stray_key] = fallback[stray_key]
        client.request_json = lambda *args, stray=stray, **kwargs: deepcopy(stray)
        with pytest.raises(HextileClientError):
            client.get_shader_asset_state({"shader": shader, "project_context_witness": "wit"})

    # Timeline replies may reach the APP's 1 MiB ceiling, above the 256 KiB include bound.
    big = deepcopy(state)
    big["units"] = [{"address": ["parameters", f"p{index:05d}"], "human": 1} for index in range(6000)]
    assert 262144 < len(json.dumps(big, ensure_ascii=False).encode("utf-8")) < 1048576
    client.request_json = lambda *args, **kwargs: deepcopy(big)
    assert client.get_shader_asset_state(
        {"shader": shader, "project_context_witness": "wit"}) == big


def test_timeline_content_accepts_optional_handles_on_key_rows() -> None:
    from hextile_client import _valid_timeline_content
    page = {"entries": [
        {"timeline": "late", "path": ["channels", "param/gain", "keys", 0],
         "value": {"id": "k1", "time": "0", "value": 0.5, "ease": "linear"},
         "handles": "aligned"},
        {"timeline": "late", "path": ["channels", "param/gain", "keys", 1],
         "value": {"id": "k2", "time": "1", "value": 0.25, "ease": "linear"},
         "handles": None},
    ], "total": 2, "next_cursor": None}
    assert _valid_timeline_content(page)
    bad = deepcopy(page)
    bad["entries"][0]["handles"] = "bogus"
    assert not _valid_timeline_content(bad)


def test_apply_preset_mixed_keys_and_ambiguous_name_refuse_through_mcp(monkeypatch) -> None:
    shader = {"origin": "user", "shaderId": "aurora"}
    client = Client("http://127.0.0.1:9")
    calls = []
    digest = "sha256:" + "e" * 64

    def reply(method, path, body=None, **kwargs):
        calls.append((method, path))
        if path.endswith("/assets"):
            return {"schema": 2, "project_context_witness": "wit", "project": {},
                    "entries": [], "next_cursor": None}
        if path.endswith("/presets"):
            return {"schema": 2, "shader": shader, "project_context_witness": "wit",
                    "provenance": "saved", "entries": [
                        {"id": "preset_1", "member": "presets/preset_1.json", "name": "Warm", "revision": 2, "preset_hash": digest},
                        {"id": "preset_2", "member": "presets/preset_2.json", "name": "Cool", "revision": 3, "preset_hash": digest},
                        {"id": "preset_3", "member": "presets/preset_3.json", "name": "Cool", "revision": 4, "preset_hash": digest}]}
        raise AssertionError(f"unexpected request: {method} {path}")

    monkeypatch.setattr(client, "request_json", reply)
    server = HextileMcpServer(client=client, child_token="test")
    for preset_id in ("preset_2", "missing"):
        mixed = server.call_tool("shader_apply_preset", {
            "shader": shader, "name": "Warm", "preset_id": preset_id})
        assert mixed["isError"] is True
        mixed_error = json.loads(mixed["content"][0]["text"])
        assert mixed_error["status_code"] == 422
        assert "name" in mixed_error["error"] and "preset_id" in mixed_error["error"]
    ambiguous = server.call_tool("shader_apply_preset", {"shader": shader, "name": "Cool"})
    assert ambiguous["isError"] is True
    assert "2 Presets are named" in json.loads(ambiguous["content"][0]["text"])["error"]
    mixed_ambiguous = server.call_tool("shader_apply_preset", {
        "shader": shader, "name": "Cool", "preset_id": "preset_2"})
    mixed_ambiguous_error = json.loads(mixed_ambiguous["content"][0]["text"])
    assert mixed_ambiguous_error["status_code"] == 422
    assert "name" in mixed_ambiguous_error["error"] and "preset_id" in mixed_ambiguous_error["error"]
    assert all(path != "/api/shaders/agent-operations/presets/apply" for _, path in calls)


@pytest.mark.parametrize("failure", ["oversize", "refusal", "incomplete", "timeout"])
def test_apply_preset_short_form_error_returns_recovery_values(monkeypatch, failure) -> None:
    import uuid

    shader = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "e" * 64
    client = Client("http://127.0.0.1:9")
    posts = []

    def reply(method, path, body=None, **kwargs):
        if path.endswith("/assets"):
            return {"schema": 2, "project_context_witness": "wit", "project": {},
                    "entries": [], "next_cursor": None}
        if path.endswith("/presets"):
            return {"schema": 2, "shader": shader, "project_context_witness": "wit",
                    "provenance": "saved", "entries": [
                        {"id": "preset_1", "member": "presets/preset_1.json", "name": "Warm", "revision": 2, "preset_hash": digest}]}
        if path.endswith("/presets/apply"):
            posts.append(body)
            if failure == "oversize":
                return {"request_id": body["request_id"], "operation": "shader_apply_preset",
                        "state": "saved", "padding": "x" * 32768}
            if failure == "refusal":
                detail = {"code": "preset_stale", "message": "Preset changed",
                          "next_step": "Read the Presets and choose again."}
                raise HextileClientError("HTTP 409", status_code=409,
                                         body=json.dumps({"detail": detail}), kind="http")
            if failure == "incomplete":
                raise http.client.IncompleteRead(b"partial", 20)
            raise HextileClientError("timed out", kind="app_down")
        if "/operations/" in path:
            return {"request_id": path.rsplit("/", 1)[-1], "operation": "shader_apply_preset",
                    "state": "saved"}
        raise AssertionError(f"unexpected request: {method} {path}")

    monkeypatch.setattr(client, "request_json", reply)
    server = HextileMcpServer(client=client, child_token="test")
    result = server.call_tool("shader_apply_preset", {"shader": shader, "name": "Warm"})
    assert result["isError"] is True
    error = json.loads(result["content"][0]["text"])
    assert len(posts) == 1
    request_id = error["receipt"]["request_id"]
    assert str(uuid.UUID(request_id)) == request_id and uuid.UUID(request_id).version == 4
    assert request_id == posts[0]["request_id"]
    assert error["receipt"]["project_context_witness"] == posts[0]["project_context_witness"] == "wit"
    assert (error["request_id"], error["project_context_witness"]) == (request_id, "wit")
    if failure == "refusal":
        assert (error["code"], error["message"], error["next_step"]) == (
            "preset_stale", "Preset changed", "Read the Presets and choose again.")
    elif failure == "oversize":
        assert error["error"] == "Shader history receipt exceeds result limit"
        assert "shader_get_operation" in error["next_step"] and "never resend" in error["next_step"]
    else:
        assert error["kind"] == "shader_operation_outcome_unknown"
        assert "shader_get_operation" in error["error"] and "never resend" in error["error"]
        assert all(key in error["next_step"] for key in (
            "shader", 'scope:"asset"', "request_id", "project_context_witness"))
        recovered = server.call_tool("shader_get_operation", {
            "shader": shader, "scope": "asset", "request_id": request_id,
            "project_context_witness": error["receipt"]["project_context_witness"]})
        assert recovered["isError"] is False


def test_apply_preset_pre_send_refusals_carry_no_request_id(monkeypatch) -> None:
    shader = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "e" * 64
    client = Client("http://127.0.0.1:9")
    posts = []

    def reply(method, path, body=None, **kwargs):
        if path.endswith("/assets"):
            return {"schema": 2, "project_context_witness": "wit", "project": {},
                    "entries": [], "next_cursor": None}
        if path.endswith("/presets"):
            return {"schema": 2, "shader": shader, "project_context_witness": "wit",
                    "provenance": "saved", "entries": [
                        {"id": "preset_1", "member": "presets/preset_1.json", "name": "Warm", "revision": 2, "preset_hash": digest},
                        {"id": "preset_2", "member": "presets/preset_2.json", "name": "Cool", "revision": 3, "preset_hash": digest},
                        {"id": "preset_3", "member": "presets/preset_3.json", "name": "Cool", "revision": 4, "preset_hash": digest}]}
        posts.append(path)
        raise AssertionError(f"unexpected request: {method} {path}")

    monkeypatch.setattr(client, "request_json", reply)
    server = HextileMcpServer(client=client, child_token="test")
    for extra, status in (({"name": "Nope"}, 404), ({"name": "Warm", "bogus": 1}, 422),
                          ({"name": "Cool"}, 409), ({"name": "Warm", "preset_id": "preset_2"}, 422)):
        result = server.call_tool("shader_apply_preset", {"shader": shader, **extra})
        assert result["isError"] is True
        text = result["content"][0]["text"]
        assert json.loads(text)["status_code"] == status
        assert "request_id" not in text and "shader_get_operation" not in text
    assert posts == []


@pytest.mark.parametrize("failure", ["success", "refusal", "timeout", "incomplete", "oversize"])
def test_apply_preset_explicit_long_form_replies_are_unchanged(monkeypatch, failure) -> None:
    # Expected payloads are the replies of 5d7dfca, before the short-form recovery handling.
    shader = {"origin": "user", "shaderId": "aurora"}
    digest = "sha256:" + "e" * 64
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    client = Client("http://127.0.0.1:9")

    def reply(method, path, body=None, **kwargs):
        if path.endswith("/presets"):
            return {"schema": 2, "shader": shader, "project_context_witness": "wit",
                    "provenance": "saved", "entries": [
                        {"id": "preset_1", "member": "presets/preset_1.json", "name": "Warm", "revision": 2, "preset_hash": digest}]}
        assert path.endswith("/presets/apply"), path
        if failure == "refusal":
            detail = {"code": "preset_stale", "message": "Preset changed",
                      "next_step": "Read the Presets and choose again."}
            raise HextileClientError("HTTP 409", status_code=409, body=json.dumps({"detail": detail}), kind="http")
        if failure == "timeout":
            raise HextileClientError("timed out", kind="app_down")
        if failure == "incomplete":
            raise http.client.IncompleteRead(b"partial", 20)
        return {"request_id": request_id, "operation": "shader_apply_preset", "state": "saved",
                **({"padding": "x" * 32768} if failure == "oversize" else {})}

    monkeypatch.setattr(client, "request_json", reply)
    server = HextileMcpServer(client=client, child_token="test")
    result = server.call_tool("shader_apply_preset", {
        "shader": shader, "project_context_witness": "wit", "request_id": request_id, "name": "Warm"})
    payload = json.loads(result["content"][0]["text"])
    expected = {
        "success": {"request_id": request_id, "operation": "shader_apply_preset", "state": "saved"},
        "refusal": {"ok": False, "error": "Preset changed", "kind": "http", "status_code": 409,
                    "receipt": {"code": "preset_stale", "message": "Preset changed",
                                "next_step": "Read the Presets and choose again."},
                    "code": "preset_stale", "message": "Preset changed",
                    "next_step": "Read the Presets and choose again."},
        "timeout": {"ok": False, "error": "Shader history outcome unknown; read shader_get_operation by "
                    "original request_id. Do not submit again.", "kind": "shader_operation_outcome_unknown",
                    "status_code": None, "receipt": {"request_id": request_id}},
        "oversize": {"ok": False, "error": "Shader history receipt exceeds result limit", "kind": "other",
                     "status_code": None},
    }
    assert result["isError"] is (failure != "success")
    if failure == "incomplete":
        payload.pop("trace", None)
        assert payload == {"ok": False, "error": "IncompleteRead(7 bytes read, 20 more expected)", "kind": "other"}
    else:
        assert payload == expected[failure]


# ── Audio preparation, authoring and reads (T8g.1) ──────────────────────────────────────────

_AUDIO_ADDED = (
    "shader_get_audio", "shader_edit_audio", "audio_prepare_resource", "audio_prepare_analysis",
    "audio_prepare_signal", "audio_get_preparation", "audio_release_preparation",
    "audio_read_preview", "audio_read_signal",
)
_AUDIO_REQUEST = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
_AUDIO_DEMAND = "c5897a63-59a1-4d8f-aecb-36ba083fc1ea"
_AUDIO_DIGEST = "a" * 64


def _audio_tool(name: str) -> dict[str, Any]:
    import hextile_mcp as module
    return next(row for row in module.SHADER_EXTENSION_TOOLS if row["name"] == name)


def _audio_owner(**changes: Any) -> dict[str, Any]:
    return {"kind": "shader", "origin": "user", "shader_id": "aurora",
            "expected_working_revision": 3, "expected_document_hash": _AUDIO_DIGEST,
            "project_context_witness": "wit", "owner_generation": 0, **changes}


def _audio_base(revision: int = 3) -> dict[str, Any]:
    return {"kind": "saved", "working_revision": revision,
            "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64}


def _audio_resource(**changes: Any) -> dict[str, Any]:
    return {"id": "audio_" + "1" * 24, "kind": "audio", "display_name": "Song.wav",
            "original_sha256": _AUDIO_DIGEST, "original_ext": "wav",
            "canonical_sha256": "b" * 64, "pcm_profile": "pcm16-48k/1", "sample_rate": 48000,
            "sample_count": 480000, "channels": 2, "decoder": "ffmpeg", **changes}


def _audio_track_resource() -> dict[str, Any]:
    """Native agent_operations._RESOURCE_FIELDS projection: no id, digests or decoder."""
    return {"kind": "sound", "name": "Song.wav", "original_ext": "wav",
            "pcm_profile": "pcm16-48k/1", "sample_rate": 48000,
            "sample_count": 480000, "channel_count": 2}


def _audio_track(**changes: Any) -> dict[str, Any]:
    return {"id": "track_" + "2" * 24, "kind": "sound", "name": "Song", "resource_id": "audio_" + "1" * 24,
            "timeline_start": "0", "in_sample": 0, "out_sample": 480000,
            "monitor_gain": 1, "muted": False, "lane": "A", "resource": _audio_track_resource(),
            "signal_ids": ["signal_" + "3" * 24], **changes}


def _audio_signal(**changes: Any) -> dict[str, Any]:
    return {"id": "signal_" + "3" * 24, "track_id": "track_" + "2" * 24,
            "measurement": {"kind": "rms", "profile_id": "hann2048-hop512/1"},
            "gain": 1, "attack": 0, "release": 0, "normalization": "fixed_full_scale",
            "offset_ms": -20, "readiness": "ready",
            "modulators": [{"id": "mod_" + "4" * 24, "alias": "A", "name": "A", "on": True,
                            "output_min": 0, "output_max": 1, "mapped_targets": ["param/glow"]}],
            **changes}


def _audio_spec(**changes: Any) -> dict[str, Any]:
    return {"id": "signal_" + "3" * 24, "track_id": "track_" + "2" * 24,
            "measurement": {"kind": "rms", "profile_id": "hann2048-hop512/1"},
            "gain": 1, "attack": 0, "release": 0, "normalization": "fixed_full_scale",
            **changes}


def _audio_receipt(kind: str, request_id: str, *, state: str = "ready", result: Any = None,
                   progress: Any = None, **changes: Any) -> dict[str, Any]:
    return {"schema": 1, "kind": kind, "receipt_id": "r" * 24, "request_id": request_id,
            "owner_generation": 0, "source_generation": 1, "state": state, "progress": progress,
            "error": None, "result": result, **changes}


def _audio_page(**changes: Any) -> dict[str, Any]:
    return {"schema": 2, "shader": {"origin": "user", "shaderId": "aurora"},
            "project_context_witness": "wit", "selector": "tracks", "provenance": "saved",
            "owner": _audio_owner(), "base": _audio_base(), "entries": [_audio_track()],
            "total": 1, "next_cursor": None, **changes}


def _audio_server(monkeypatch, reply) -> tuple[Any, Any]:
    client = Client("http://127.0.0.1:9")
    monkeypatch.setattr(client, "request_json", reply)
    return HextileMcpServer(client=client, child_token="test"), client


def _audio_detail(code: str, status: int, **detail: Any) -> HextileClientError:
    body = {"code": code, "message": detail.pop("message", f"Refused {code}"),
            "next_step": detail.pop("next_step", "Read the current Audio state, then retry."), **detail}
    return HextileClientError(f"HTTP {status}", status_code=status, kind="http",
                              body=json.dumps({"detail": body}))


def test_audio_tool_schemas_are_closed_and_carry_required_identity() -> None:
    import hextile_mcp

    tool = _audio_tool
    schemas = {name: tool(name)["inputSchema"] for name in _AUDIO_ADDED}
    assert all(schema["type"] == "object" and schema["additionalProperties"] is False
               for schema in schemas.values())
    assert schemas["shader_get_audio"]["required"] == ["shader", "project_context_witness"]
    assert schemas["shader_get_audio"]["properties"]["limit"]["maximum"] == 50
    assert schemas["shader_get_audio"]["properties"]["cursor"]["maxLength"] == 160
    assert schemas["shader_get_audio"]["properties"]["selector"]["enum"] == [
        "tracks", "signals", "set_suggestion"]
    assert "request_id" not in schemas["audio_read_signal"]["properties"]  # native read-signal is closed without it
    for name in ("shader_edit_audio", "audio_prepare_resource", "audio_prepare_analysis",
                 "audio_prepare_signal"):
        assert "request_id" in schemas[name]["required"], name
        assert schemas[name]["properties"]["request_id"]["pattern"].endswith("[0-9a-f]{12}$")
    assert set(schemas["shader_edit_audio"]["required"]) == {"request_id", "owner", "command"}
    owner = schemas["shader_edit_audio"]["properties"]["owner"]
    assert owner["additionalProperties"] is False
    assert set(owner["required"]) == {"kind", "origin", "shader_id", "expected_working_revision",
                                      "expected_document_hash", "project_context_witness", "owner_generation"}
    assert len(schemas["shader_edit_audio"]["properties"]["command"]["oneOf"]) == 10  # TS4.1 adds receipt-less shaping
    wait = schemas["audio_get_preparation"]["properties"]["wait_s"]
    assert wait == {"type": "integer", "minimum": 0, "maximum": 25, "default": 0}
    assert "Pass wait_s 25 instead of calling again. wait_s bounds the re-reads after the first, normal read." \
        in tool("audio_get_preparation")["description"]
    assert schemas["audio_read_preview"]["properties"]["max_points"]["maximum"] == 128
    selector = schemas["audio_read_signal"]["properties"]["selector"]["oneOf"]
    assert selector[1]["properties"]["max_samples"]["maximum"] == 128
    for name in ("audio_prepare_signal",):
        assert schemas[name]["properties"]["signal_spec"]["properties"]["offset_ms"] == {
            "type": "integer", "minimum": -1000, "maximum": 1000}
        assert "offset_ms" not in schemas[name]["properties"]["signal_spec"]["required"]
    assert "audio_monitor_latency_ms" in hextile_mcp._PREFERENCE_CHANGES["properties"]
    assert tool("shader_get_audio")["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    assert tool("audio_get_preparation")["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    assert tool("audio_read_preview")["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    assert tool("audio_read_signal")["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    for name in ("audio_prepare_resource", "audio_prepare_analysis", "audio_prepare_signal",
                 "audio_release_preparation", "shader_edit_audio"):
        assert tool(name)["annotations"] == {"readOnlyHint": False, "destructiveHint": False}, name

    jsonschema.validate({"shader": {"origin": "user", "shaderId": "aurora"},
                         "project_context_witness": "wit", "selector": "signals", "limit": 50},
                        schemas["shader_get_audio"])
    jsonschema.validate({"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                         "command": {"command": "edit_signal", "signal_id": "signal_" + "3" * 24,
                                     "offset_ms": -1000}},
                        schemas["shader_edit_audio"])
    jsonschema.validate({"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                         "source": {"kind": "local_file", "path": "/music/song.wav"}},
                        schemas["audio_prepare_resource"])
    jsonschema.validate({"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                         "resource_id": "audio_" + "1" * 24, "profile_id": "hann2048-hop512/1",
                         "demand_id": _AUDIO_DEMAND}, schemas["audio_prepare_analysis"])
    jsonschema.validate({"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                         "signal_spec": _audio_spec(), "demand_id": _AUDIO_DEMAND},
                        schemas["audio_prepare_signal"])
    jsonschema.validate({"receipt": "r" * 24, "wait_s": 25}, schemas["audio_get_preparation"])
    jsonschema.validate({"receipt": "r" * 24, "kind": "waveform", "start_sample": 0,
                         "end_sample": 100, "max_points": 128}, schemas["audio_read_preview"])
    jsonschema.validate({"owner": _audio_owner(), "curve_handle": "h" * 24,
                         "selector": {"kind": "window", "start": {"num": "-1", "den": "2"},
                                      "end": {"num": "1", "den": "2"}, "max_samples": 128}},
                        schemas["audio_read_signal"])
    for bad in ({"command": "edit_signal", "signal_id": "signal_" + "3" * 24, "offset_ms": 1001},
                {"command": "set_track", "track_id": "track_" + "2" * 24,
                 "timeline_start": "0", "monitor_gain": 1},
                {"command": "attach_track", "receipt_id": "r" * 24,
                 "timeline_start": "0", "in_sample": 0}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({"request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": bad},
                                schemas["shader_edit_audio"])


@pytest.mark.parametrize("tool,args,names", [
    ("shader_get_audio", {}, ("missing project_context_witness, shader",)),
    ("shader_edit_audio", {}, ("missing command, owner, request_id",)),
    ("audio_prepare_resource", {}, ("missing owner, request_id, source",)),
    ("audio_prepare_analysis", {}, ("missing demand_id, owner, profile_id",)),
    ("audio_prepare_signal", {}, ("missing demand_id, owner, request_id, signal_spec",)),
    ("audio_get_preparation", {}, ("missing receipt",)),
    ("audio_release_preparation", {}, ("missing receipt",)),
    ("audio_read_preview", {}, ("missing kind, receipt",)),
    ("audio_read_signal", {}, ("missing curve_handle, owner, selector",)),
    ("shader_get_audio", {"shader": {"origin": "user", "shaderId": "aurora"},
                          "project_context_witness": "wit", "bogus": 1}, ("unknown bogus",)),
    ("audio_prepare_signal", {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                              "signal_spec": _audio_spec(), "demand_id": _AUDIO_DEMAND,
                              "bogus": 1}, ("unknown bogus",)),
    ("audio_prepare_resource", {"request_id": _AUDIO_REQUEST, "bogus": 1},
     ("missing owner, source", "unknown bogus")),
    ("shader_get_audio", {"shader": {"origin": "user", "shaderId": "aurora"},
                          "project_context_witness": "wit", "limit": 0}, ("limit",)),
    ("shader_get_audio", {"shader": {"origin": "user", "shaderId": "aurora"},
                          "project_context_witness": "wit", "selector": "everything"}, ("selector",)),
    ("shader_get_audio", {"shader": {"origin": "user", "shaderId": "aurora"},
                          "project_context_witness": "wit", "selector": "set_suggestion"}, ("track_id",)),
    ("audio_prepare_resource", {"request_id": "not-a-uuid", "owner": _audio_owner(),
                                "source": {"kind": "local_file", "path": "/x.wav"}}, ("request_id",)),
    ("audio_prepare_signal", {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                              "signal_spec": {**_audio_spec(), "offset_ms": 1001},
                              "demand_id": _AUDIO_DEMAND}, ("offset_ms",)),
    ("audio_read_preview", {"receipt": "r" * 24, "kind": "waveform", "start_sample": 0,
                            "end_sample": 100, "max_points": 129}, ("max_points",)),
    ("audio_read_preview", {"receipt": "r" * 24, "kind": "waveform", "start_sample": 0,
                            "end_sample": 100, "max_points": 8, "center_sample": 5}, ("center_sample",)),
    ("audio_read_preview", {"receipt": "r" * 24, "kind": "data", "start": {"num": "x", "den": "1"},
                            "end": {"num": "1", "den": "1"}, "max_points": 8}, ("invalid start",)),
    ("audio_read_signal", {"owner": _audio_owner(),
                           "curve_handle": "h" * 24,
                           "selector": {"kind": "window", "start": {"num": "0", "den": "1"},
                                        "end": {"num": "1", "den": "1"}, "max_samples": 129}},
     ("max_samples",)),
    ("shader_edit_audio", {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                           "command": {"command": "attach_track", "receipt_id": "r" * 24,
                                       "timeline_start": "0",
                                       "in_sample": 0}}, ("out_sample",)),
    ("shader_edit_audio", {"request_id": _AUDIO_REQUEST,
                           "owner": _audio_owner(expected_document_hash="sha256:" + "a" * 64),
                           "command": {"command": "edit_signal", "signal_id": "signal_" + "3" * 24,
                                       "offset_ms": 0}}, ("expected_document_hash",)),
    ("audio_get_preparation", {"receipt": "r" * 24, "wait_s": 26}, ("wait_s",)),
])
def test_audio_tool_refusals_are_closed_named_and_actionable(tool, args, names) -> None:
    client = Client(opener=lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("unexpected HTTP")))
    server = HextileMcpServer(client=client, child_token="test")
    reply = server.call_tool(tool, args)
    payload = json.loads(reply["content"][0]["text"])
    assert reply["isError"] is True
    assert payload["code"] in {"invalid_arguments", "budget"}
    assert payload["next_step"] and payload["message"] == payload["error"]
    for name in names:
        assert name in payload["message"]


def test_shader_get_audio_pages_rows_once_and_refuses_stale_or_foreign_cursors(monkeypatch) -> None:
    rows = [_audio_track(id="track_" + str(index) * 24) for index in range(3)]
    for index, row in enumerate(rows):
        row["resource_id"] = "audio_" + str(index) * 24
    replies = {
        None: _audio_page(entries=rows[:2], total=3, next_cursor="g:2"),
        "g:2": _audio_page(entries=rows[2:], total=3, next_cursor=None),
    }
    calls = []

    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, kwargs.get("params")))
        return replies[kwargs["params"].get("cursor")]

    server, client = _audio_server(monkeypatch, reply)
    args = {"shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "wit",
            "limit": 2}
    pages, cursor = [], None
    while True:
        result = client.get_shader_audio({**args, **({"cursor": cursor} if cursor else {})})
        pages.extend(result["entries"])
        assert result["total"] == 3 and len(result["entries"]) <= 2
        cursor = result["next_cursor"]
        if cursor is None:
            break
    assert [row["id"] for row in pages] == [row["id"] for row in rows]
    assert calls[0][1] == "/api/shaders/agent-operations/audio"
    assert calls[0][2]["selector"] == "tracks" and calls[0][2]["limit"] == 2

    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(
        _audio_detail("invalid_cursor", 422, next_step="Pass next_cursor exactly as returned.")))
    with pytest.raises(HextileClientError) as stale:
        client.get_shader_audio({**args, "cursor": "old:2"})
    assert (stale.value.receipt["code"], stale.value.status_code) == ("invalid_cursor", 422)
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(
        _audio_detail("page_changed", 409, next_step="Read again without cursor.")))
    with pytest.raises(HextileClientError) as changed:
        client.get_shader_audio({**args, "cursor": "g:2"})
    assert (changed.value.receipt["code"], changed.value.status_code) == ("page_changed", 409)
    assert changed.value.receipt["next_step"] == "Read again without cursor."
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(
        _audio_detail("invalid_cursor", 422, next_step="Pass next_cursor exactly as returned.")))
    with pytest.raises(HextileClientError) as invalid:
        client.get_shader_audio({**args, "cursor": "bad"})
    assert (invalid.value.receipt["code"], invalid.value.status_code) == ("invalid_cursor", 422)
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: {
        "schema": 2, "shader": args["shader"], "project_context_witness": "wit",
        "selector": "tracks", "provenance": "saved", "owner": _audio_owner(), "entries": rows})
    with pytest.raises(HextileClientError) as old:
        client.get_shader_audio(args)
    assert old.value.kind == "unsupported"
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: _audio_page(
        entries=rows[:1], total=2, next_cursor="g:2"))
    with pytest.raises(HextileClientError):
        client.get_shader_audio({**args, "cursor": "g:2"})
    suggestion = client.get_shader_audio  # selector suggestion has no paging rows
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: {**{
        key: value for key, value in _audio_page().items() if key not in {"entries", "total", "next_cursor"}},
        "selector": "set_suggestion", "suggestion": {
            "track_id": "track_" + "2" * 24, "lane": "A", "proposals": [
                {"alias": alias, "name": label, "output_min": 0, "output_max": 1,
                 "signal_spec": _audio_spec(offset_ms=0)}
                for alias, label in (("A", "Amp"), ("A1", "Bass"), ("A2", "Mids"), ("A3", "Highs"))],
            "modulator_slots": {"used": 1, "limit": 64}, "available": True}})
    page = suggestion({**args, "selector": "set_suggestion", "track_id": "track_" + "2" * 24})
    assert page["suggestion"]["available"] is True


def test_shader_edit_audio_closed_commands_and_saved_or_mounted_replies(monkeypatch) -> None:
    track_id, signal_id = "track_" + "2" * 24, "signal_" + "3" * 24
    posted = []
    state = {"reply": None}

    def reply(method, path, body=None, **kwargs):
        posted.append(body)
        return state["reply"]

    server, client = _audio_server(monkeypatch, reply)

    def saved(command: dict, request_id: str = _AUDIO_REQUEST) -> dict:
        return {"schema": 2, "request_id": request_id, "operation": "shader_edit_audio",
                "state": "saved", "save": "saved", "shader": {"origin": "user", "shaderId": "aurora"},
                "receipt": {"commit": 5, "revision": 4, "digest": "sha256:" + "c" * 64,
                            "command": command["command"]},
                "base": {**_audio_base(4)}}

    for command in (
        {"command": "attach_track", "receipt_id": "r" * 24,
         "timeline_start": "0"},
        {"command": "set_track", "track_id": track_id, "timeline_start": "0"},
        {"command": "set_track", "track_id": track_id, "timeline_start": "0",
         "in_sample": 0, "out_sample": 1000, "monitor_gain": 0.5, "muted": False},
        {"command": "replace_track", "track_id": track_id, "receipt_id": "r" * 24,
         "timeline_start": "0", "in_sample": 0, "out_sample": 1000},
        {"command": "remove_track", "track_id": track_id, "dependent_ids": ["mod_" + "4" * 24]},
        {"command": "create_signal", "receipt_id": "r" * 24, "alias": "A", "name": "Amp",
         "output_min": 0, "output_max": 1},
        {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 250},
        {"command": "edit_signal", "signal_id": signal_id, "receipt_id": "r" * 24},
        {"command": "edit_signal", "signal_id": signal_id, "receipt_id": "r" * 24,
         "modulator_id": "mod_" + "4" * 24, "name": "Amp", "output_min": 0, "output_max": 1},
        {"command": "create_set", "specs": [
            {"receipt_id": "r" * 24, "alias": alias, "name": label, "output_min": 0, "output_max": 1}
            for alias, label in (("A", "Amp"), ("A1", "Bass"), ("A2", "Mids"), ("A3", "Highs"))]},
        {"command": "remove_signal", "signal_id": signal_id, "dependent_ids": ["mod_" + "4" * 24]},
    ):
        state["reply"] = saved(command)
        result = server.call_tool("shader_edit_audio", {
            "request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": command})
        assert result["isError"] is False, command["command"]
        assert posted[-1] == {"schema": 2, "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
                              "command": command}

    state["reply"] = {"schema": 2, "request_id": _AUDIO_REQUEST, "operation": "shader_edit_audio",
                      "state": "applied", "shader": {"origin": "user", "shaderId": "aurora"},
                      "receipt": {"commit": 5, "revision": 4, "command": "remove_track"}}
    assert server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "remove_track", "track_id": track_id,
                    "dependent_ids": ["mod_" + "4" * 24]}})["isError"] is False

    invalid = [
        {"command": "attach_track", "receipt_id": "r" * 24,
         "timeline_start": "0", "in_sample": 0},
        {"command": "set_track", "track_id": track_id, "timeline_start": "0",
         "muted": True},
        {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 0, "receipt_id": "r" * 24},
        {"command": "create_set", "specs": []},
        {"command": "create_signal", "receipt_id": "r" * 24, "alias": "A__bad", "name": "Amp",
         "output_min": 0, "output_max": 1},
        {"command": "remove_signal", "signal_id": signal_id, "dependent_ids": ["bad"]},
        {"command": "restore_track", "from_request_id": "x", "track_id": track_id},
    ]
    for command in invalid:
        payload = json.loads(server.call_tool("shader_edit_audio", {
            "request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": command})["content"][0]["text"])
        assert payload["code"] == "invalid_arguments", command

    state["reply"] = {**saved({"command": "edit_signal"}), "base": None}
    payload = json.loads(server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 0}})["content"][0]["text"])
    assert payload["error"] == "Malformed Audio edit reply"
    state["reply"] = {key: value for key, value in saved({"command": "edit_signal"}).items()
                      if key != "base"}
    payload = json.loads(server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 0}})["content"][0]["text"])
    assert payload["error"] == "Malformed Audio edit reply"

    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(
        HextileClientError("connection lost", kind="app_down")))
    before = len(posted)
    payload = json.loads(server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 0}})["content"][0]["text"])
    assert len(posted) == before
    assert payload["kind"] == "audio_outcome_unknown"
    assert payload["receipt"] == {"request_id": _AUDIO_REQUEST}
    assert "shader_get_operation" in payload["error"] and "new id" in payload["error"]
    assert payload["code"] == "audio_outcome_unknown" and "same request_id" in payload["next_step"]
    # A pre-write 503 (busy) is still Unknown, with the same-id resend step; no new-id replay.
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(
        _audio_detail("busy", 503, next_step="Retry in a moment with the same request_id.")))
    payload = json.loads(server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 0}})["content"][0]["text"])
    assert (payload["kind"], payload["code"], payload["status_code"]) == ("audio_outcome_unknown",
                                                                          "audio_outcome_unknown", 503)
    assert payload["receipt"] == {"request_id": _AUDIO_REQUEST} and "same request_id" in payload["next_step"]
    # alias_collision keeps its bounded details so the agent can review the refreshed names.
    collision = {"track_id": track_id, "aliases": ["A", "A1"]}
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(_audio_detail(
        "alias_collision", 409, next_step="Review details.aliases and send create_set again.", details=collision)))
    payload = json.loads(server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "create_signal", "receipt_id": "r" * 24, "alias": "A", "name": "Amp",
                    "output_min": 0, "output_max": 1}})["content"][0]["text"])
    assert (payload["code"], payload["status_code"]) == ("alias_collision", 409)
    assert payload["receipt"]["details"] == collision and payload["next_step"].startswith("Review details")
    for bad in ({"path": "/home/person/song.wav"}, {"rows": list(range(65))}, {"x" * 70: 1}, ["A"]):
        monkeypatch.setattr(client, "request_json", lambda *_a, _bad=bad, **_k: (_ for _ in ()).throw(
            _audio_detail("alias_collision", 409, details=_bad)))
        payload = json.loads(server.call_tool("shader_edit_audio", {
            "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
            "command": {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 0}})["content"][0]["text"])
        assert payload["code"] == "alias_collision" and "details" not in payload["receipt"], bad
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(
        _audio_detail("stale_lease", 409, message="The human holds the code and can hand it back.",
                      next_step="Hand back, then retry with the same request_id.")))
    payload = json.loads(server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "edit_signal", "signal_id": signal_id, "offset_ms": 0}})["content"][0]["text"])
    assert (payload["code"], payload["status_code"]) == ("stale_lease", 409)
    assert payload["next_step"] == "Hand back, then retry with the same request_id."


def test_audio_malformed_write_reply_is_outcome_unknown_with_recovery(monkeypatch) -> None:
    """A post-write malformed reply is Unknown with the same code, step and receipt as a lost write."""
    reply = {"schema": 2, "request_id": _AUDIO_REQUEST, "operation": "shader_edit_audio",
             "state": "saved", "save": "saved", "shader": {"origin": "user", "shaderId": "aurora"},
             "receipt": {"commit": 5, "revision": 4, "digest": "sha256:" + "c" * 64,
                         "command": "edit_signal"},
             "base": None}
    server, _client = _audio_server(monkeypatch, lambda *_a, **_k: reply)
    payload = json.loads(server.call_tool("shader_edit_audio", {
        "request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
        "command": {"command": "edit_signal", "signal_id": "signal_" + "3" * 24, "offset_ms": 0}}
    )["content"][0]["text"])
    assert payload["error"] == "Malformed Audio edit reply"
    assert (payload["kind"], payload["code"], payload["status_code"]) == ("audio_outcome_unknown",
                                                                         "audio_outcome_unknown", None)
    assert payload["receipt"] == {"request_id": _AUDIO_REQUEST}
    assert "same request_id" in payload["next_step"]


@pytest.mark.parametrize("kind,source,result_key", [
    ("resource", {"source": {"kind": "local_file", "path": "/music/song.wav"}}, "resource"),
    ("analysis", {"resource_id": "audio_" + "1" * 24}, "analysis"),
    ("signal", {"signal_spec": _audio_spec()}, "signal"),
])
def test_audio_prepare_forwards_closed_bodies_and_accepts_receipt_states(
        monkeypatch, kind, source, result_key) -> None:
    posted = []
    ready = {
        "resource": _audio_resource(),
        "analysis": {"resource_id": "audio_" + "1" * 24, "canonical_sha256": "b" * 64,
                     "profile_id": "hann2048-hop512/1"},
        "signal": {"signal_id": "signal_" + "3" * 24, "resource_id": "audio_" + "1" * 24,
                   "canonical_sha256": "b" * 64,
                   "spec": {key: value for key, value in _audio_spec().items() if key != "offset_ms"},
                   "profile_id": "hann2048-hop512/1", "curve_sha256": "d" * 64,
                   "curve_handle": "h" * 24},
    }[kind]
    state = {"reply": _audio_receipt(kind, _AUDIO_REQUEST, result=ready)}

    def reply(method, path, body=None, **kwargs):
        posted.append((method, path, body))
        return state["reply"]

    server, client = _audio_server(monkeypatch, reply)
    args = {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(), **source}
    if kind in ("analysis", "signal"):
        args["demand_id"] = _AUDIO_DEMAND
    if kind == "analysis":
        args["profile_id"] = "hann2048-hop512/1"
    name = {"resource": "audio_prepare_resource", "analysis": "audio_prepare_analysis",
            "signal": "audio_prepare_signal"}[kind]
    result = server.call_tool(name, args)
    payload = json.loads(result["content"][0]["text"])
    assert result["isError"] is False and payload["state"] == "ready"
    sent = posted[-1][2]
    assert sent["schema"] == 1 and sent["request_id"] == _AUDIO_REQUEST and sent["owner"] == _audio_owner()
    if kind == "resource":
        assert sent["source"] == source["source"] and sent["source"] is not source["source"]
    elif kind == "analysis":
        assert set(sent) == {"schema", "owner", "request_id", "resource_id", "profile_id", "demand_id"}
    else:
        assert sent["signal_spec"] == _audio_spec() and sent["demand_id"] == _AUDIO_DEMAND

    state["reply"] = _audio_receipt(kind, _AUDIO_REQUEST, state="pending", progress=0.25)
    pending = json.loads(server.call_tool(name, args)["content"][0]["text"])
    assert (pending["state"], pending["progress"]) == ("pending", 0.25)
    state["reply"] = _audio_receipt(kind, _AUDIO_REQUEST, state="error", progress=None,
                                    error={"code": "analysis_unavailable", "message": "No analyzer"})
    failed = json.loads(server.call_tool(name, args)["content"][0]["text"])
    assert failed["state"] == "error" and failed["error"]["code"] == "analysis_unavailable"
    state["reply"] = _audio_receipt(kind, _AUDIO_REQUEST, state="cancelled")
    assert json.loads(server.call_tool(name, args)["content"][0]["text"])["state"] == "cancelled"
    for changed in ({"state": "ready", "result": None}, {"state": "cancelled", "result": ready},
                    {"request_id": _AUDIO_DEMAND}, {"owner_generation": -1},
                    {"progress": 1.5}, {"result": {**ready, "path": "/private"}}
                    if kind != "resource" else {"result": {**_audio_resource(), "path": "/private"}}):
        state["reply"] = {**_audio_receipt(kind, _AUDIO_REQUEST, result=ready), **changed}
        payload = json.loads(server.call_tool(name, args)["content"][0]["text"])
        assert payload["ok"] is False and "Malformed Audio" in payload["error"], changed

    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: (_ for _ in ()).throw(
        HextileClientError("connection lost", kind="app_down")))
    payload = json.loads(server.call_tool(name, args)["content"][0]["text"])
    assert payload["kind"] == "audio_outcome_unknown"
    assert payload["receipt"] == {"request_id": _AUDIO_REQUEST}
    assert "audio_get_preparation" in payload["error"]


def test_audio_preparation_status_and_reads_are_bounded(monkeypatch) -> None:
    ready = {"signal_id": "signal_" + "3" * 24, "resource_id": "audio_" + "1" * 24,
             "canonical_sha256": "b" * 64,
             "spec": {key: value for key, value in _audio_spec().items() if key != "offset_ms"},
             "profile_id": "hann2048-hop512/1", "curve_sha256": "d" * 64,
             "curve_handle": "h" * 24}
    receipt = _audio_receipt("signal", _AUDIO_REQUEST, result=ready)
    calls = []

    def reply(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs.get("params")))
        if path.startswith("/api/audio/preparations/") and path.endswith("/preview"):
            params = kwargs["params"]
            if params["kind"] == "waveform":
                return {"schema": 1, "canonical_sha256": "b" * 64, "pcm_profile": "pcm16-48k/1",
                        "sample_rate": 48000, "start_sample": params["start_sample"],
                        "end_sample": params["end_sample"],
                        "buckets": [{"start_sample": params["start_sample"],
                                     "end_sample": params["end_sample"], "min": -1, "max": 1}]}
            if params["kind"] == "spectrum":
                return {"schema": 1, "resource_id": "audio_" + "1" * 24, "canonical_sha256": "b" * 64,
                        "profile_id": "hann2048-hop512/1", "center": {"num": "0", "den": "1"},
                        "sample_rate": 48000, "fft_size": 2048, "powers": [0.0] * 1025}
            return {"schema": 1, "canonical_sha256": "b" * 64, "kind": "curve", "parser_version": 1,
                    "buckets": [{"start": {"num": "0", "den": "1"}, "end": {"num": "1", "den": "1"},
                                 "min": 0, "max": 1}]}
        if path.startswith("/api/audio/preparations/") and method == "DELETE":
            return _audio_receipt("signal", _AUDIO_REQUEST, state="cancelled")
        if path == "/api/audio/signals/read":
            if body["selector"]["kind"] == "time":
                return {"schema": 1, "signal_id": "signal_" + "3" * 24,
                        "time": body["selector"]["time"], "source_generation": 1,
                        "curve_sha256": "d" * 64, "state": "ready", "u": 0.5}
            return {"schema": 1, "signal_id": "signal_" + "3" * 24,
                    "resource_id": "audio_" + "1" * 24, "canonical_sha256": "b" * 64,
                    "profile_id": "hann2048-hop512/1", "curve_sha256": "d" * 64,
                    "source_generation": 1,
                    "spec": {key: value for key, value in _audio_spec().items() if key != "offset_ms"},
                    "offset_ms": 0,
                    "track": {"id": "track_" + "2" * 24, "resource_id": "audio_" + "1" * 24,
                              "timeline_start": "0", "in_sample": 0,
                              "out_sample": 480000},
                    "sample_rate": 48000, "hop": 512, "start": body["selector"]["start"],
                    "end": body["selector"]["end"],
                    "rows": [{"index": 0, "time": {"num": "0", "den": "1"}, "y": 0.5}],
                    "neighbors": []}
        return receipt

    server, client = _audio_server(monkeypatch, reply)
    with pytest.raises(HextileClientError) as too_big:
        client.read_audio_preview({"receipt": "r" * 24, "kind": "waveform", "start_sample": 0,
                                   "end_sample": 10, "max_points": 129})
    assert (too_big.value.code, too_big.value.status_code) == ("budget", 422)
    for bad in ({"receipt": "r" * 24, "kind": "waveform", "start_sample": 0, "end_sample": 10},
                {"receipt": "r" * 24, "kind": "spectrum"},
                {"receipt": "r" * 24, "kind": "data", "start": {"num": "0", "den": "1"},
                 "end": {"num": "1", "den": "1"}, "max_points": 129},
                {"receipt": "bad ref!", "kind": "spectrum", "center_sample": 0}):
        with pytest.raises(HextileClientError):
            client.read_audio_preview(bad)
    assert client.read_audio_preview({"receipt": "r" * 24, "kind": "waveform", "start_sample": 0,
                                      "end_sample": 480000, "max_points": 128})["buckets"][0]["max"] == 1
    assert len(client.read_audio_preview({"receipt": "r" * 24, "kind": "spectrum",
                                          "center_sample": 0})["powers"]) == 1025
    assert client.read_audio_preview({"receipt": "r" * 24, "kind": "data",
                                      "start": {"num": "0", "den": "1"},
                                      "end": {"num": "1", "den": "1"},
                                      "max_points": 8})["kind"] == "curve"
    status = client.audio_preparation("r" * 24)
    assert status["state"] == "ready" and status["result"]["curve_handle"] == "h" * 24
    released = client.audio_preparation(_AUDIO_REQUEST, release=True)
    assert released["state"] == "cancelled"
    frame = client.read_audio_signal({"owner": _audio_owner(),
                                      "curve_handle": "h" * 24,
                                      "selector": {"kind": "time",
                                                   "time": {"num": "1", "den": "2"}}})
    assert frame["u"] == 0.5
    window = client.read_audio_signal({"owner": _audio_owner(),
                                       "curve_handle": "h" * 24,
                                       "selector": {"kind": "window",
                                                    "start": {"num": "-1", "den": "2"},
                                                    "end": {"num": "1", "den": "2"},
                                                    "max_samples": 128}})
    assert window["rows"][0]["y"] == 0.5
    with pytest.raises(HextileClientError) as samples:
        client.read_audio_signal({"owner": _audio_owner(),
                                  "curve_handle": "h" * 24,
                                  "selector": {"kind": "window", "start": {"num": "0", "den": "1"},
                                               "end": {"num": "1", "den": "1"}, "max_samples": 129}})
    assert (samples.value.code, samples.value.status_code) == ("budget", 422)
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: {"schema": 1, "kind": "signal"})
    with pytest.raises(HextileClientError, match="^Malformed Audio preview reply$"):
        client.read_audio_preview({"receipt": "r" * 24, "kind": "spectrum", "center_sample": 0})


@pytest.mark.parametrize("data", [
    {"kind": "midi", "original_ext": "mid", "parser_version": 1, "duration": {"num": "4", "den": "1"},
     "note_count": 12},
    {"kind": "curve", "original_ext": "csv", "parser_version": 1, "duration": {"num": "4", "den": "1"},
     "row_count": 40, "columns": [{"min": 0, "max": 1}]},
    {"kind": "labels", "original_ext": "txt", "parser_version": 1, "duration": {"num": "4", "den": "1"},
     "label_count": 3},
])
def test_audio_prepare_resource_admits_data_resource_receipts(monkeypatch, data) -> None:
    record = {"id": "audio_" + "1" * 24, "display_name": "Notes", "original_sha256": _AUDIO_DIGEST,
              "canonical_sha256": "b" * 64, **data}
    reply = {"value": _audio_receipt("resource", _AUDIO_REQUEST, result=record, progress=1.0)}
    server, _client = _audio_server(monkeypatch, lambda *_a, **_k: reply["value"])
    args = {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(),
            "source": {"kind": "local_file", "path": "/music/notes." + data["original_ext"]}}
    payload = json.loads(server.call_tool("audio_prepare_resource", args)["content"][0]["text"])
    assert payload["state"] == "ready" and payload["result"] == record
    reply["value"] = _audio_receipt("resource", _AUDIO_REQUEST, result={**record, "path": "/private"})
    payload = json.loads(server.call_tool("audio_prepare_resource", args)["content"][0]["text"])
    assert payload["kind"] == "audio_outcome_unknown" and "Malformed Audio" in payload["error"]


def test_existing_shader_edit_takes_sampled_modulator_ids(monkeypatch) -> None:
    """shader_get_audio's sampled mod_ IDs flow through the existing shader_edit addresses unchanged."""
    sampled = "mod_" + "4" * 24
    edits = [{"op": "set", "address": ["modulators", sampled, "alias"], "value": "Bass"},
             {"op": "set", "address": ["modulators", sampled, "name"], "value": "Bass hit"},
             {"op": "set", "address": ["modulators", sampled, "on"], "value": False},
             {"op": "set", "address": ["scene.json", "channels", "param/glow", "driver"],
              "value": {"source": {"mapping": "glow_map"},
                        "mappings": [{"id": "glow_map", "modulator": sampled, "range": [0, 1]}]}}]
    client, sent = _capture(monkeypatch, {"schema": 2, "save": "saved", "results": [
        _merge_row(op="set", address=edit["address"], value=edit["value"]) for edit in edits],
        "commit": 5, "revision": 6})
    result = client.shader_edit(_package_args(edits=edits))
    assert sent[0][1] == "/api/shaders/aurora/agent/edits" and sent[0][2]["edits"] == edits
    assert [row["address"] for row in result["results"]] == [edit["address"] for edit in edits]


# ── Spectrum measurement, History and bounded reads (TS4.1) ─────────────────────────────────

def _spectrum_measurement(**changes: Any) -> dict[str, Any]:
    return {"kind": "spectrum", "profile_id": "hann2048-hop512/1", "bands": 32, "low_hz": 40, "high_hz": 16000,
            "floor_db": -80, "ceiling_db": 0, "peak": {"hold_ms": 500, "fall_db_per_s": 24}, **changes}


def _command_schema(name: str) -> list[dict[str, Any]]:
    return _audio_tool("shader_edit_audio")["inputSchema"]["properties"]["command"]["oneOf"]


def _admits(schema: dict[str, Any], value: Any) -> bool:
    try:
        jsonschema.validate(value, schema)
    except jsonschema.ValidationError:
        return False
    return True


def test_audio_prepare_signal_schema_admits_closed_spectrum_measurement() -> None:
    schema = _audio_tool("audio_prepare_signal")["inputSchema"]
    measurement = schema["properties"]["signal_spec"]["properties"]["measurement"]
    spectrum = next(row for row in measurement["oneOf"] if row["properties"]["kind"].get("const") == "spectrum")
    assert spectrum["properties"]["bands"]["enum"] == [8, 16, 31, 32, 64] and spectrum["additionalProperties"] is False
    assert set(spectrum["required"]) == {"kind", "profile_id", "bands", "low_hz", "high_hz", "floor_db",
                                         "ceiling_db", "peak"}
    call = {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "demand_id": _AUDIO_DEMAND}
    assert _admits(schema, {**call, "signal_spec": _audio_spec(measurement=_spectrum_measurement())})
    assert _admits(schema, {**call, "signal_spec": _audio_spec(measurement=_spectrum_measurement(peak=None))})
    for bad in (_spectrum_measurement(bands=12), {**_spectrum_measurement(), "extra": 1},
                _spectrum_measurement(peak={"hold_ms": 500}), _spectrum_measurement(profile_id="other/1"),
                {key: value for key, value in _spectrum_measurement().items() if key != "peak"}):
        assert not _admits(schema, {**call, "signal_spec": _audio_spec(measurement=bad)}), bad


def test_audio_prepare_signal_defaults_omitted_normalization_by_measurement(monkeypatch) -> None:
    posted = []
    server, _client = _audio_server(monkeypatch, lambda method, path, body=None, **kwargs: (
        posted.append(body), _audio_receipt("signal", _AUDIO_REQUEST, state="pending"))[1])
    call = {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "demand_id": _AUDIO_DEMAND}
    assert _admits(_audio_tool("audio_prepare_signal")["inputSchema"],
                   {**call, "signal_spec": {k: v for k, v in _audio_spec().items() if k != "normalization"}})
    band = {"kind": "band", "profile_id": "hann2048-hop512/1", "low_hz": 40, "high_hz": 120}
    for measurement, explicit, expected in (
            ({"kind": "rms", "profile_id": "hann2048-hop512/1"}, None, "track"), (band, None, "track"),
            (_spectrum_measurement(), None, "fixed_full_scale"),
            ({"kind": "rms", "profile_id": "hann2048-hop512/1"}, "fixed_full_scale", "fixed_full_scale"),
            (band, "rolling", "rolling")):
        spec = {k: v for k, v in _audio_spec(measurement=measurement).items() if k != "normalization"}
        if explicit is not None:
            spec["normalization"] = explicit
        result = server.call_tool("audio_prepare_signal", {**call, "signal_spec": spec})
        assert result["isError"] is False, result
        assert posted[-1]["signal_spec"]["normalization"] == expected, (measurement, explicit)


def test_shader_edit_audio_schema_admits_spectrum_history_lengths_only_where_shaping_exists() -> None:
    schema = _audio_tool("shader_edit_audio")["inputSchema"]
    signal, modulator = "signal_" + "3" * 24, "mod_" + "4" * 24
    shaping = {"name": "Bars", "output_min": 0, "output_max": 1}

    def ok(command: dict[str, Any]) -> bool:
        return _admits(schema, {"request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": command})

    for length in (1000, 2000, 4000, 8000, None):
        history = {"spectrum_history_ms": length}
        assert ok({"command": "create_signal", "receipt_id": "r" * 24, "alias": "S", **shaping, **history})
        assert ok({"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping, **history})
        assert ok({"command": "edit_signal", "signal_id": signal, "receipt_id": "r" * 24,
                   "modulator_id": modulator, **shaping, **history})
    assert ok({"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping})  # receipt-less
    for bad in ({"length_ms": 3000}, {"length_ms": 2000, "extra": 1}, {}, 3000):
        assert not ok({"command": "create_signal", "receipt_id": "r" * 24, "alias": "S", **shaping,
                       "spectrum_history_ms": bad}), bad
    spectrum_history = {"spectrum_history_ms": 2000}
    assert not ok({"command": "edit_signal", "signal_id": signal, "offset_ms": 5, **spectrum_history})
    assert not ok({"command": "edit_signal", "signal_id": signal, "receipt_id": "r" * 24, **spectrum_history})
    assert not ok({"command": "edit_signal", "signal_id": signal, "modulator_id": modulator,
                   "name": "Bars", **spectrum_history})  # partial shaping stays refused
    assert not ok({"command": "create_set", "specs": [
        {"receipt_id": "r" * 24, "alias": f"S{n}", **shaping, **spectrum_history} for n in range(4)]})
    # Exactly one branch admits each call (oneOf).
    command = {"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping}
    assert sum(_admits(branch, command) for branch in _command_schema("shader_edit_audio")) == 1


def test_spectrum_tool_descriptions_append_without_rewording() -> None:
    sentences = {
        "audio_prepare_signal": "No document mutation.",
        "audio_read_signal": "Pending or missing is never a ready zero.",
        "shader_get_audio": "no paths, media, curves or leases.",
        "shader_edit_audio": "never resend under a new id.",
    }
    for name, original in sentences.items():
        description = _audio_tool(name)["description"]
        assert original in description, name
    prepare = _audio_tool("audio_prepare_signal")["description"]
    assert "spectrum" in prepare and "spectrum_budget" in prepare
    read = _audio_tool("audio_read_signal")["description"]
    assert "max_samples x bands x planes" in read and "1024" in read and "budget" in read
    assert "interface" in _audio_tool("shader_get_audio")["description"]
    edit = _audio_tool("shader_edit_audio")["description"]
    assert "spectrum_history_ms" in edit and "history_unsupported" in edit and "measurement_shape" in edit


def test_client_forwards_spectrum_history_and_receipt_less_shaping(monkeypatch) -> None:
    posted = []
    signal, modulator = "signal_" + "3" * 24, "mod_" + "4" * 24

    def reply(method, path, body=None, **kwargs):
        posted.append(body["command"])
        return {"schema": 2, "request_id": body["request_id"], "operation": "shader_edit_audio", "state": "saved",
                "save": "saved", "shader": {"origin": "user", "shaderId": "aurora"},
                "receipt": {"commit": 5, "revision": 4, "digest": "sha256:" + "c" * 64,
                            "command": body["command"]["command"]}, "base": _audio_base(4)}

    server, client = _audio_server(monkeypatch, reply)
    shaping = {"name": "Bars", "output_min": 0, "output_max": 1}
    commands = [
        {"command": "create_signal", "receipt_id": "r" * 24, "alias": "S", **shaping,
         "spectrum_history_ms": 4000},
        {"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping},
        {"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping,
         "spectrum_history_ms": 8000},
        {"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping,
         "spectrum_history_ms": None},
        {"command": "edit_signal", "signal_id": signal, "receipt_id": "r" * 24, "modulator_id": modulator,
         **shaping, "spectrum_history_ms": 1000},
    ]
    for command in commands:
        client.edit_shader_audio({"request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": command})
    assert posted == commands
    for bad in ({"command": "edit_signal", "signal_id": signal, "offset_ms": 5, "spectrum_history_ms": None},
                {"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping,
                 "spectrum_history_ms": 3000},
                {"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, **shaping,
                 "spectrum_history_ms": True},
                {"command": "edit_signal", "signal_id": signal, "modulator_id": modulator, "name": "Bars",
                 "spectrum_history_ms": 2000}):
        with pytest.raises(HextileClientError):
            client.edit_shader_audio({"request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": bad})
    assert len(posted) == len(commands)  # nothing refused was sent


def test_client_reads_spectrum_frames_and_windows_and_lists_interface_rows(monkeypatch) -> None:
    bands = [0.25] * 32
    frame = {"schema": 1, "signal_id": "signal_" + "3" * 24, "time": {"num": "1", "den": "2"},
             "source_generation": 1, "curve_sha256": "d" * 64, "state": "ready", "u": 0.25,
             "values": bands, "peaks": None}
    state = {"reply": frame}
    server, client = _audio_server(monkeypatch, lambda *_a, **_k: state["reply"])
    selector = {"kind": "time", "time": {"num": "1", "den": "2"}}
    read = {"owner": _audio_owner(), "curve_handle": "h" * 24, "selector": selector}
    assert client.read_audio_signal(read)["values"] == bands
    for broken in ({key: value for key, value in frame.items() if key != "peaks"},
                   {**frame, "extra": 1}, {**frame, "values": "x"}, {**frame, "values": [0.5] * 65}):
        state["reply"] = broken
        with pytest.raises(HextileClientError, match="Malformed Audio signal read|Malformed Audio signal"):
            client.read_audio_signal(read)
    state["reply"] = {"schema": 1, "signal_id": "signal_" + "3" * 24, "resource_id": "audio_" + "1" * 24,
                      "canonical_sha256": "b" * 64, "profile_id": "hann2048-hop512/1", "curve_sha256": "d" * 64,
                      "source_generation": 1, "spec": _audio_spec(measurement=_spectrum_measurement()),
                      "offset_ms": 0, "track": {"id": "track_" + "2" * 24}, "sample_rate": 48000, "hop": 512,
                      "start": {"num": "0", "den": "1"}, "end": {"num": "1", "den": "8"},
                      "rows": [{"index": 0, "time": {"num": "0", "den": "1"}, "bands": bands, "peaks": bands}],
                      "neighbors": []}
    window = client.read_audio_signal({**read, "selector": {"kind": "window", "start": {"num": "0", "den": "1"},
                                                             "end": {"num": "1", "den": "8"}, "max_samples": 8}})
    assert window["rows"][0]["bands"] == bands
    interface = {"type": "spectrum", "names": ["S", "SCount", "SPeak"], "peak": True, "bands": 32,
                 "history": {"length_ms": 2000, "rows": 128, "spacing_ms": 15.75}, "units": 35}
    row = _audio_signal(measurement=_spectrum_measurement())
    row["modulators"][0]["interface"] = interface
    state["reply"] = _audio_page(selector="signals", entries=[row])
    page = client.get_shader_audio({"shader": {"origin": "user", "shaderId": "aurora"},
                                    "project_context_witness": "wit", "selector": "signals"})
    assert page["entries"][0]["modulators"][0]["interface"] == interface
    row["modulators"][0]["interface"] = {**interface, "hxSpectrum_S": 1}
    state["reply"] = _audio_page(selector="signals", entries=[row])
    with pytest.raises(HextileClientError, match="Malformed Audio page"):
        client.get_shader_audio({"shader": {"origin": "user", "shaderId": "aurora"},
                                 "project_context_witness": "wit", "selector": "signals"})


def test_client_closes_spectrum_frames_as_native_does(monkeypatch) -> None:
    bands = [0.25] * 8 + [0.5] * 8
    frame = {"schema": 1, "signal_id": "signal_" + "3" * 24, "time": {"num": "1", "den": "2"},
             "source_generation": 1, "curve_sha256": "d" * 64, "state": "ready", "u": 0.5,
             "values": bands, "peaks": bands}
    state = {"reply": frame}
    server, client = _audio_server(monkeypatch, lambda *_a, **_k: state["reply"])
    read = {"owner": _audio_owner(), "curve_handle": "h" * 24,
            "selector": {"kind": "time", "time": {"num": "1", "den": "2"}}}
    assert client.read_audio_signal(read)["u"] == 0.5
    for broken in ({**frame, "values": [], "u": 0},                 # not a native band count
                   {**frame, "values": [0.5] * 12, "u": 0.5},
                   {**frame, "values": [1.5] + bands[1:], "u": 1.5},  # outside [0, 1]
                   {**frame, "values": [-0.5] + bands[1:]},
                   {**frame, "peaks": bands[:-1]},                  # peaks length must equal values
                   {**frame, "peaks": [2.0] * 16},
                   {**frame, "u": 0.25}):                           # u must equal max(values)
        state["reply"] = broken
        with pytest.raises(HextileClientError, match="Malformed Audio signal"):
            client.read_audio_signal(read)


def test_client_requires_every_typed_interface_key_and_public_names(monkeypatch) -> None:
    interface = {"type": "spectrum", "names": ["S", "SCount", "SPeak"], "peak": True, "bands": 32,
                 "history": {"length_ms": 2000, "rows": 128, "spacing_ms": 15.75}, "units": 35}
    row = _audio_signal(measurement=_spectrum_measurement())
    state = {}
    server, client = _audio_server(monkeypatch, lambda *_a, **_k: state["reply"])
    read = {"shader": {"origin": "user", "shaderId": "aurora"}, "project_context_witness": "wit",
            "selector": "signals"}
    for good in (interface, {**interface, "history": None, "peak": False, "units": 17}):
        row["modulators"][0]["interface"] = good
        state["reply"] = _audio_page(selector="signals", entries=[row])
        assert client.get_shader_audio(read)["entries"][0]["modulators"][0]["interface"] == good
    for broken in ({key: value for key, value in interface.items() if key != "units"},
                   {**interface, "names": ["S", "hxSpectrum_S"]},
                   {**interface, "names": "S"}, {**interface, "peak": 1}, {**interface, "bands": "32"},
                   {**interface, "type": "waveform"}, {**interface, "units": -1},
                   {**interface, "history": {"length_ms": 2000, "rows": 128}}):
        row["modulators"][0]["interface"] = broken
        state["reply"] = _audio_page(selector="signals", entries=[row])
        with pytest.raises(HextileClientError, match="Malformed Audio page"):
            client.get_shader_audio(read)


def test_spectrum_refusals_relay_code_and_next_step(monkeypatch) -> None:
    signal, modulator = "signal_" + "3" * 24, "mod_" + "4" * 24
    refused = {}
    server, client = _audio_server(monkeypatch, lambda *_a, **_k: (_ for _ in ()).throw(refused["error"]))
    calls = {
        "measurement_shape": lambda: client.edit_shader_audio({
            "request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": {
                "command": "edit_signal", "signal_id": signal, "receipt_id": "r" * 24}}),
        "history_unsupported": lambda: client.edit_shader_audio({
            "request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "command": {
                "command": "edit_signal", "signal_id": signal, "modulator_id": modulator, "name": "Bars",
                "output_min": 0, "output_max": 1, "spectrum_history_ms": 2000}}),
        "spectrum_budget": lambda: client.prepare_audio_signal({
            "request_id": _AUDIO_REQUEST, "owner": _audio_owner(), "demand_id": _AUDIO_DEMAND,
            "signal_spec": _audio_spec(measurement=_spectrum_measurement())}),
        "budget": lambda: client.read_audio_signal({
            "owner": _audio_owner(), "curve_handle": "h" * 24, "selector": {
                "kind": "window", "start": {"num": "0", "den": "1"}, "end": {"num": "1", "den": "1"},
                "max_samples": 9}}),
    }
    for code, call in calls.items():
        refused["error"] = _audio_detail(code, 422, message="Refused " + code, next_step="Do the typed next step.")
        with pytest.raises(HextileClientError) as caught:
            call()
        assert caught.value.receipt["code"] == code and caught.value.receipt["next_step"] == "Do the typed next step."


_HIST_SHADER = {"origin": "user", "shaderId": "aurora"}


def test_history_rows_project_new_fields(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    row = {"document_ref": "rev:3", "changed": ["code"], "changed_count": 2, "restored_from": "rev:1",
           "thumbnail": True}
    monkeypatch.setattr(client, "request_json", lambda *_a, **_k: {
        "schema": 1, "shader": _HIST_SHADER, "project_context_witness": "wit", "kind": "revisions",
        "entries": [row], "next_cursor": None})
    out = client.get_shader_history({"shader": _HIST_SHADER, "project_context_witness": "wit"})
    assert out["entries"] == [row]


def _thumb_server(monkeypatch, status: int, body: bytes = b"\xff\xd8\xff\xd9"):
    import urllib.error
    import urllib.request
    seen = []

    class _R:
        headers = {"Content-Type": "image/jpeg"}

        def read(self, _n=-1):
            return body

        def __enter__(self):
            return self

        def __exit__(self, *_e):
            return None

    def opener(req, timeout=None):
        seen.append(req.full_url)
        if status == 404:
            raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO(b'{"code":"cover_not_found"}'))
        return _R()

    client = Client("http://127.0.0.1:9")
    client._opener = opener
    server = HextileMcpServer(client=client)
    return server, seen


def test_history_thumbnail_of_returns_image_content(monkeypatch) -> None:
    server, seen = _thumb_server(monkeypatch, 200)
    result = server.call_tool("shader_get_history", {"shader": _HIST_SHADER, "project_context_witness": "wit",
                                                     "thumbnail_of": "rev:7"})
    assert result["isError"] is False
    assert result["content"][0]["type"] == "image" and result["content"][0]["mimeType"] == "image/jpeg"
    assert len(seen) == 1 and "revision=7" in seen[0] and "w=192" in seen[0]


def test_history_thumbnail_of_missing_is_thumbnail_missing(monkeypatch) -> None:
    server, _seen = _thumb_server(monkeypatch, 404)
    result = server.call_tool("shader_get_history", {"shader": _HIST_SHADER, "project_context_witness": "wit",
                                                     "thumbnail_of": "rev:7"})
    assert result["isError"] is True
    assert "thumbnail_missing" in result["content"][0]["text"]


def test_format_two_discovery_keeps_order_ranges_and_unit_witnesses(monkeypatch):
    address = ["scene.json", "channels", "param/style", "value"]
    style = {"id": "style", "name": "Style", "type": "enum", "default": 0, "options": [
        {"value": 0, "name": "Soft"}, {"value": 1}], "value": 0, "address": address, "human": 7, "born": 2}
    zoom = {"id": "amount", "type": "float", "default": 1, "value": 1,
            "address": ["scene.json", "channels", "param/amount", "value"]}
    ranges = {"range": {"start": "0", "end": "17/2"}, "range_owner": "scene.json",
              "selected_range": {"start": "1/3", "end": "2"}}
    page = {"schema": 2, **ranges, "parameters": [style, zoom], "count": 2, "max_parameters": 1024,
            "next_cursor": None, "commit": 3, "revision": 2}
    client = Client("http://127.0.0.1:9")
    calls = []

    def read(path, **kwargs):
        calls.append((path, kwargs))
        return page

    monkeypatch.setattr(client, "get_json", read)
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    assert client.get_shader_parameters(session_id=request_id) == page
    assert calls[0][1]["headers"]["X-Hextile-Mcp-Session"] == request_id
    assert calls[0][1]["max_bytes"] == 65536
    page["schema"] = 1
    with pytest.raises(HextileClientError) as retired:
        client.get_shader_parameters(session_id=request_id)
    assert retired.value.code == "unsupported_version"

    shader = {"origin": "user", "shaderId": "aurora"}
    state = {"schema": 2, **ranges, "shader": shader, "project_context_witness": "wit",
             "status": "saved", "provenance": "mounted", "base": _audio_base(),
             "writable": True, "save_state": "saved", "capability": {}, "units": [
                 {"address": address, "human": 7, "born": 2}],
             "saved_values": {"param/style": 0}, "mounted_values": {"param/style": 1},
             "unaccepted_values": {"param/style": 0}}
    monkeypatch.setattr(client, "request_json", lambda *a, **k: deepcopy(state))
    assert client.get_shader_asset_state({"shader": shader, "project_context_witness": "wit"}) == state


def test_shader_member_edit_recovery_uses_the_original_request(monkeypatch):
    address = ["scene.json", "channels", "param/amount", "driver"]
    driver = {"source": "expression", "expression": {"formula": "gain", "refs": {"gain": {"control": "gain"}}}}
    edits = [
        {"op": "set", "address": address, "value": driver},
        {"op": "set", "address": ["scene.json", "range"], "value": {"start": "0", "end": "17/2"}},
        {"op": "move", "address": ["parameters", "amount"], "before": None, "born": 7, "placement": 2},
    ]
    args = _package_args(edits=edits, seen=[{"address": address, "human": 8}])
    jsonschema.validate(args, _schema("shader_edit")["inputSchema"])
    recorded = _saved_body(merge=[_merge_row(address=address, value=driver),
                                  _merge_row(op="move", address=edits[2]["address"])])
    calls = []

    def transport(method, path, body=None, **kwargs):
        calls.append((method, path, body))
        if method == "POST":
            raise HextileClientError("lost reply", kind="app_down")
        return deepcopy(recorded)

    client = Client("http://127.0.0.1:9")
    monkeypatch.setattr(client, "request_json", transport)
    with pytest.raises(HextileClientError) as lost:
        client.shader_edit(args)
    assert lost.value.receipt["request_id"] == args["request_id"]
    assert lost.value.receipt["next_action"] == "get_shader_update"
    assert client.get_shader_update(_package_args())["merge"] == recorded["merge"]
    assert calls == [("POST", "/api/shaders/aurora/agent/edits",
                      {key: value for key, value in args.items() if key != "shader_id"}),
                     ("GET", "/api/shaders/aurora/updates/req-1", None)]

    for edit, code in (
        ({"op": "set", "address": ["values", "amount"], "value": 1}, "unsupported_version"),
        ({"op": "set", "address": address, "value": {
            "expression": {"formula": "gain", "refs": {"gain": "controls.gain"}}}}, "unsupported_version"),
        ({"op": "set", "address": ["scene.json", "range"], "value": {
            "start": [0, 1], "end": [1, 1]}}, "unsupported_version"),
    ):
        with pytest.raises(HextileClientError) as refused:
            client.shader_edit(_package_args(edits=[edit]))
        assert refused.value.code == code
    with pytest.raises(HextileClientError, match="1 to 64 edits"):
        client.shader_edit(_package_args(edits=[{**edits[2], "before": "style"}]))
    assert len(calls) == 2


@pytest.mark.parametrize(("tool", "args"), [
    ("shader_list_assets", {"shelf": "user"}),
    ("shader_list_assets", {"shelf": "project"}),
    ("shader_create_asset", {"action": "new", "template_id": "hx_starter",
                             "project_context_witness": "witness", "request_id": "99691880-c837-4a06-9efc-40d750266fe9"}),
])
def test_shader_library_update_refusal_reaches_the_agent(monkeypatch, tool, args):
    message = "This Shader library needs updating. The user starts it in Settings > Storage."
    code = "shader_library_needs_update"
    client = Client("http://127.0.0.1:9")

    def request(*_args, **_kwargs):
        raise HextileClientError("HTTP 409", kind="http", status_code=409,
                                 body=json.dumps({"detail": {"code": code, "message": message}}))

    monkeypatch.setattr(client, "request_json", request)
    server = HextileMcpServer(client=client, child_token="test")
    result = server.call_tool(tool, args)
    assert result["isError"]
    error = json.loads(result["content"][0]["text"])
    assert (error["status_code"], error["code"], error["message"]) == (409, code, message)
    assert code in _audio_tool(tool)["description"]


def test_shader_retry_migration_uses_current_page_witness_and_native_result(monkeypatch):
    flagged = {"id": "aurora", "name": "Aurora", "migration_status": "needs_update",
               "reason": "A source reference could not be converted."}
    page = {"schema": 2, "project_context_witness": "current-library", "entries": [flagged],
            "next_cursor": "second-page", "project": {}}
    still_flagged = {"schema": 2, **flagged, "backup_location": "/verified/backup/aurora/shader.json"}
    converted = {"schema": 2, "id": "aurora", "name": "Aurora", "migration_status": "updated"}
    client = Client("http://127.0.0.1:9")
    calls = []
    native = iter((page, still_flagged, converted, {**still_flagged, "id": "other"}))

    def request(method, path, body=None, **kwargs):
        calls.append((method, path, body))
        return next(native)

    monkeypatch.setattr(client, "request_json", request)
    server = HextileMcpServer(client=client, child_token="test")
    listing = json.loads(server.call_tool("shader_list_assets", {})["content"][0]["text"])
    assert listing == page
    args = {"shader_id": listing["entries"][0]["id"], "project_context_witness": listing["project_context_witness"]}
    tool = _audio_tool("shader_retry_migration")
    jsonschema.validate(args, tool["inputSchema"])
    assert not tool["annotations"]["readOnlyHint"]
    names = {tool["name"] for tool in server.handle_rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
    assert "shader_retry_migration" in names
    assert not {"shader_start_migration", "shader_decline_migration",
                "shader_retry_library_migration", "shader_restore_library"} & names
    for expected in (still_flagged, converted):
        result = server.call_tool("shader_retry_migration", args)
        assert not result["isError"] and json.loads(result["content"][0]["text"]) == expected
    with pytest.raises(HextileClientError, match="Invalid Shader migration result"):
        client.retry_shader_migration(args)
    with pytest.raises(HextileClientError):
        client.retry_shader_migration({**args, "force": True})
    assert calls == [("GET", "/api/shaders/agent-operations/assets", None)] + [
        ("POST", "/api/shaders/agent-operations/migration/retry", args)] * 3


@pytest.mark.parametrize("action", ["restore", "copy"])
def test_shader_exact_revision_adoption_recovers_original_request(monkeypatch, action):
    request_id = "b5897a63-59a1-4d8f-aecb-36ba083fc1ea"
    shader = {"origin": "user", "shaderId": "aurora"}
    target = {"document_ref": "rev:2", "document_hash": "sha256:" + "c" * 64}
    args = {"request_id": request_id, "shader": shader, "project_context_witness": "wit",
            "base": _audio_base(), "target": target}
    if action == "copy":
        args["destination_origin"] = "project"
    operation = f"shader_{action}_revision"
    recorded = {"schema": 1, "operation": operation, "request_id": request_id, "state": "saved",
                "shader": shader, "project_context_witness": "wit"}
    calls = []

    def request(method, path, body=None, **kwargs):
        calls.append((method, path, body, kwargs.get("params")))
        if method == "POST":
            raise HextileClientError("reply lost", kind="app_down")
        return recorded

    client = Client("http://127.0.0.1:9")
    monkeypatch.setattr(client, "request_json", request)
    submit = client.restore_shader_revision if action == "restore" else client.copy_shader_revision
    with pytest.raises(HextileClientError) as lost:
        submit(args)
    assert lost.value.receipt == {"request_id": request_id}
    assert client.get_shader_operation({"request_id": request_id, "shader": shader,
                                        "project_context_witness": "wit", "scope": "asset"}) == recorded
    assert calls == [
        ("POST", f"/api/shaders/agent-operations/revisions/{action}",
         {**args, "expected_working_digest": args["base"]["document_hash"], "library_intent": "saved",
          "confirmation_scope": {"operation": operation, "shader": shader}}, None),
        ("GET", f"/api/shaders/agent-operations/operations/{request_id}", None,
         {"origin": "user", "shader_id": "aurora", "scope": "asset", "project_context_witness": "wit"}),
    ]


def test_format_two_guides_carry_current_examples_and_migration_recipe() -> None:
    """Changed guide examples match the format-2 schema and the shared migration/rebuild recipe."""
    from hextile_mcp import load_guide

    sys.path.insert(0, str(ROOT.parents[2] / "360-HEXTILE-APP"))
    from plugins.shader.backend.package.animation_members import validate_current_package

    guides = {name: " ".join(load_guide(name, detail=name == "workflow-schema")["markdown"].split())
              for name in ("workflow-schema", "best-practices", "recipes", "recipes-detail")}
    authoring = (ROOT / "skills" / "shader" / "references" / "authoring.md").read_text(encoding="utf-8")
    shader_skill = (ROOT / "skills" / "shader" / "SKILL.md").read_text(encoding="utf-8")
    hub = (ROOT / "skills" / "360-hextile" / "SKILL.md").read_text(encoding="utf-8")
    cookbook = (ROOT / "skills" / "360-hextile" / "references" / "shader-cookbook.md").read_text(encoding="utf-8")

    # Authoring carries canonical scene and preset member examples the format-2 validator admits.
    blocks = re.findall(r"```json\n(.*?)```", authoring, re.S)
    assert len(blocks) == 2
    scene, preset = (json.loads(block) for block in blocks)
    shader = {
        "hexshader": 2, "meta": {"name": "Example", "tags": []}, "space": "direction_360",
        "parameters": [
            {"id": "zoom", "type": "float", "default": 1, "min": 0, "max": 10, "step": 0.01,
             "widget": "slider", "name": "Zoom"},
            {"id": "tint", "type": "color", "default": [1, 0.4, 0.1], "name": "Tint"},
            {"id": "clouds", "type": "color_ramp", "name": "Clouds",
             "default": [{"id": "s1", "at": 0, "color": [0, 0, 0.2]}, {"id": "s2", "at": 1, "color": [1, 1, 1]}]},
            {"id": "glow", "type": "float", "default": 0.15, "min": 0, "max": 1, "step": 0.01,
             "widget": "slider", "name": "Glow"},
            {"id": "haze", "type": "float", "default": 0.2, "min": 0, "max": 1, "step": 0.01,
             "widget": "slider", "name": "Haze"},
        ],
        "controls": {
            "mouse": True, "profile": {"id": "x/1", "revision": 1, "name": "X"}, "instructions": "",
            "channels": [{"id": "x", "alias": "X", "name": "X", "mode": "accumulator", "unit": "unitless",
                          "min": 0, "max": 1, "default": 0}],
            "bindings": [], "camera": None,
        },
        "animation": {"on": True, "selected": None},
    }
    validate_current_package(shader, scene, presets={"warm": preset})

    # Current member paths, typed sources, exact times, move guards, preset hashes and refusals.
    for phrase in (
        "scene.json", "preset_hash", "shader_retry_migration", "backup_location", "read-only",
        "unsupported_version",
    ):
        assert phrase in guides["workflow-schema"], phrase
        assert phrase in authoring, phrase
    assert "shader_needs_keyframes_v3" not in authoring
    assert "render_scope" not in authoring
    assert "Timelines and keyframes" in authoring and "feature_not_licensed" in authoring
    assert '"schema": 2' in guides["workflow-schema"]
    assert '"schema": 2' in authoring
    for phrase in ("before_born", "before_placement", "placement", "fraction", "move"):
        assert phrase in authoring, phrase
        assert phrase in guides["workflow-schema"], phrase
    for phrase in ("preset_hash", "spectrum_history_ms", "muted",
                   "shader_retry_migration", "read-only"):
        assert phrase in guides["best-practices"], phrase
    for phrase in ("spectrum_history_ms", "scene.json", "shader_edit", '"schema":2'):
        assert phrase in cookbook, phrase
    for text in (shader_skill, hub):
        for phrase in ("unsupported_version", "shader_retry_migration", "older version", "schema"):
            assert phrase in text, phrase
    assert "shader_needs_keyframes_v3" not in hub
    assert "render_scope" not in hub
    assert "Timelines and keyframes" in shader_skill and "Timelines and keyframes" in hub
    assert "feature_not_licensed" in hub
    for phrase in ("Timelines and keyframes", "timeline_new", "key_add", "selected_range",
                   "scope", "timeline_id", "feature_not_licensed", "invalid_request",
                   "duplicate_id", "not_authorable", "unknown_timeline", "unknown_key",
                   "unknown_address", "not_keyable", "value_out_of_domain", "meaning_mismatch",
                   "policy_required", "key_collision", "budget_exceeded", "cycle",
                   "next_cursor"):
        assert phrase in guides["workflow-schema"], phrase
    assert "Timelines and keys" in guides["recipes"]
    assert "Timelines and keys" in guides["recipes-detail"]
    for name in ("workflow-schema", "best-practices", "recipes", "recipes-detail"):
        assert "shader_needs_keyframes_v3" not in guides[name], name

    # Migration recipe: collect flagged ids, shared retry, read-only backup rebuild, report and human controls.
    for text in (guides["recipes"], guides["recipes-detail"], authoring):
        for phrase in (
            "Whole-library Start, Retry and Restore are human actions",
            "shader_list_assets", "shader_retry_migration", "migration_status",
            "backup_location", "still flagged", "read-only", "rebuild",
            "converted", "rebuilt", "still-flagged", "values left to repair",
        ):
            assert phrase in text, phrase
    for phrase in ("next_cursor", "local_file_read", "local_file_stat", "shader_create_asset",
                   "presets/<preset id>.json", "old history", "read-only"):
        assert phrase in guides["recipes-detail"], phrase
    for guide in (guides["recipes"], shader_skill):
        assert any("shader_library_needs_update" in line and "Settings > Storage" in line
                   for line in guide.splitlines())


# ── Finding media and changing inputs (Task 1h.2) ──────────────────────────────────────────

_MEDIA_REQUEST = "7e720fa5-192b-47da-a705-ab3b5ddc979e"
_MEDIA_SHADER = {"origin": "user", "shaderId": "aurora"}
_BASE_ONE = {"kind": "saved", "working_revision": 1,
             "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64}


def _media_hit(**extra: Any) -> dict[str, Any]:
    hit = {"source": _FILE_SOURCE, "name": "sky.png", "project": "Shore",
           "kind": "image", "versions": None, "frames": None, "fps": None, "width": 2048,
           "height": 1024, "shape": "equirectangular", "created_at": "2026-12-20T10:00:00Z",
           "usable": True, "why_not": None}
    hit.update(extra)
    return hit


def _media_input(**extra: Any) -> dict[str, Any]:
    row = {"input": "input1", "new": False, "kind": "image", "name": "sky.png", "mode": "copy",
           "automatic": False, "source": _FILE_SOURCE, "taken": {"digest": "sha256:" + "d" * 64, "at": "2026-12-20T10:00:00Z"},
           "size": {"width": 2048, "height": 1024}, "state": "current", "reads": "yes",
           "settings": {"projection": "equirectangular", "filter": "linear", "edge_u": "repeat", "edge_v": "clamp",
                        "resolution": "full", "time_mode": "hold", "end_mode": "hold", "hold_index": 0, "fps": None}}
    row.update(extra)
    return row


def _edit_input_reply(**extra: Any) -> dict[str, Any]:
    body = {"request_id": _MEDIA_REQUEST,
            "saved": {"changed": True, "revision": 2, "commit": 3, "digest": "sha256:" + "c" * 64},
            "base": {**_BASE_ONE, "working_revision": 2},
            "inputs": [_media_input()], "reply": ["Attached sky.png to input1."],
            "visible": "yes",
            "how_to_show": {"function": "hxTexture", "argument": "uInput1", "example": "hxTexture(uInput1, uv)"},
            "jobs": []}
    body.update(extra)
    return body


def _json_example(description: str) -> Any:
    at = description.index("Example: ") + len("Example: ")
    value, _end = json.JSONDecoder().raw_decode(description, at)
    return value


def test_media_and_input_tools_are_closed_labelled_and_their_examples_validate() -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tools = {tool["name"]: tool for tool in (*TOOLS, *SHADER_EXTENSION_TOOLS)}
    media, edit = tools["find_shader_media"], tools["shader_edit_input"]
    assert media["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    assert edit["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    for schema in (media["inputSchema"], edit["inputSchema"]):
        assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert media["inputSchema"]["required"] == ["words", "kind", "where"]
    assert media["inputSchema"]["properties"]["kind"]["enum"] == ["image", "sequence", "video", "all"]
    search = {"words": "clouds", "kind": "image", "where": "here"}
    jsonschema.validate(search, media["inputSchema"])
    for bad in ({}, {**search, "kind": "audio"}, {**search, "extra": 1}, {**search, "cursor": ""}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, media["inputSchema"])
    # One form at a time: edits or locate, never both or neither.
    use = {"op": "use", "input": "input1", "source": _FILE_SOURCE, "mode": "linked",
           "automatic": True, "resolution": "8k", "projection": "equirectangular"}
    edits = [use,
             {"op": "mode", "input": "input2", "mode": "direct", "automatic": False},
             {"op": "automatic", "input": "input2", "on": True},
             {"op": "update", "input": "input1"},
             {"op": "unlink", "input": "new:sky"},
             {"op": "settings", "input": "input1", "filter": "mipmap", "edge_u": "repeat",
              "edge_v": "clamp"},
             {"op": "remove", "input": "input3"}]
    edits = [*edits,
             {"op": "range", "input": "input1", "in": {"seconds": 10}, "out": {"frame": 1500}},
             {"op": "range", "input": "new:clip", "in": None, "out": None},
             {"op": "time", "input": "input1", "mode": "play", "speed": 0.5, "end": "hold"},
             {"op": "time", "input": "input1", "mode": "play", "speed": -0.5, "end": "loop"},
             {"op": "time", "input": "input1", "mode": "hold", "at": {"frame": 10}},
             {"op": "time", "input": "input1", "mode": "param", "param": "bass"},
             {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time",
              "driver": True, "end": "hold"},
             {"op": "time", "input": "input1", "mode": "param", "param": "clip_time",
              "driver": True, "keys": "keep"},
             {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time", "now": 0.2}]
    # Time and proxy edits in their own batch: a batch holds at most 16 edits.
    time_proxy = [
        {"op": "time", "input": "input1", "mode": "play", "speed": -0.5, "end": "hold"},
        {"op": "time", "input": "input1", "mode": "param", "param": "bass"},
        {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time",
         "driver": True, "end": "hold"},
        {"op": "time", "input": "input1", "mode": "param", "param": "clip_time",
         "driver": True, "keys": "keep"},
        {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time", "now": 0.2},
        {"op": "settings", "input": "input1", "proxy": "half"},
        {"op": "settings", "input": "input1", "proxy": "full"},
        {"op": "settings", "input": "input1", "proxy": 1080},
        {"op": "settings", "input": "input1", "filter": "nearest", "proxy": "half"},
    ]
    form_a = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER, "edits": edits}
    form_b = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER,
              "locate": {"input": "input1", "path": "D:\\media\\sky.png"}}
    form_c = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER, "copy": "status"}
    form_d = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER, "edits": time_proxy}
    jsonschema.validate(form_a, edit["inputSchema"])
    jsonschema.validate(form_b, edit["inputSchema"])
    jsonschema.validate(form_c, edit["inputSchema"])
    jsonschema.validate(form_d, edit["inputSchema"])
    for bad in ({**form_a, "locate": form_b["locate"]}, {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER},
                {**form_a, "edits": []}, {**form_a, "edits": [use] * 17},
                {**form_a, "edits": [{**use, "range": ["0", "1"]}]},
                {**form_a, "edits": [{**use, "time": "0"}]},
                {**form_a, "edits": [{**use, "mode": "stream"}]},
                {**form_a, "edits": [{**use, "extra": 1}]},
                {**form_a, "edits": [{"op": "settings", "input": "input1", "filter": "box"}]},
                {**form_a, "edits": [{"op": "settings", "input": "input1", "resolution": "4k"}]},
                {**form_a, "edits": [{**use, "source": "D:\\media\\sky.png"}]},
                {**form_a, "edits": [{"op": "automatic", "input": "input1", "on": 1}]},
                {**form_a, "edits": [{"op": "update", "input": "input1", "mode": "copy"}]},
                {**form_b, "locate": {"input": "new:sky", "path": "D:\\media\\sky.png"}},
                {**form_b, "locate": {"input": "input1", "path": "relative.png"}},
                {**form_b, "extra": 1},
                {**form_a, "copy": "status"},
                {**form_a, "edits": [{"op": "range", "input": "input1"}]},
                {**form_a, "edits": [{"op": "range", "input": "input1", "in": {"seconds": -1}}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "play", "speed": 0}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param"}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param", "param": ""}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param", "param": "bass",
                                      "keys": "drop"}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param", "param": "bass",
                                      "now": 1}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param", "param": "bass",
                                      "keys": "keep"}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param",
                                      "param": "new:clip time", "keys": "keep", "driver": True}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param", "param": "bass",
                                      "speed": 1}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "param", "param": "new:",
                                      "now": -1}]},
                {**form_a, "edits": [{"op": "settings", "input": "input1", "proxy": "small"}]},
                {**form_a, "edits": [{"op": "settings", "input": "input1", "proxy": 1}]},
                {**form_a, "edits": [{"op": "settings", "input": "input1", "proxy": 2.5}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "hold"}]},
                {**form_a, "edits": [{"op": "time", "input": "input1", "mode": "hold", "at": None}]},
                {**form_c, "copy": "later"}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, edit["inputSchema"])
    # Every printed example validates against its schema, and the input tool names the /mnt path trap.
    printed = [tool for tool in tools.values() if "Example: {" in tool["description"]]
    assert {tool["name"] for tool in printed} >= {"find_shader_media", "shader_edit_input",
                                                    "register_sequence_folder", "preflight_shader_sequence",
                                                    "shader_export_bundle", "shader_export_to_project",
                                                    "shader_import_bundle", "shader_get_operation"}
    for tool in printed:
        jsonschema.validate(_json_example(tool["description"]), tool["inputSchema"])
    text = edit["description"]
    for phrase in ("saying done without a code edit", "without looking", "choosing the look for the person",
                   "/mnt/e/...", "E:\\...", "two different times", "0 to 1 instead of seconds",
                   "below 0 plays backwards", "mode param", "new:<name>", "driver true",
                   "keys \"keep\"", "seconds from in", "proxy", "full, half, or the longer side",
                   "copy \"status\"", "earlier version in history"):
        assert phrase in text, phrase
    assert "not there yet" not in text and "needs_step_3" not in text
    state_text = tools["shader_get_asset_state"]["description"]
    for phrase in ("controlled_by", "play|hold|slider|keys|driver", "proxy", "choice", "progress"):
        assert phrase in state_text, phrase
    assert "read-only" in media["description"].lower()
    assert "Example:" in media["description"]
    # shader_edit gains origin; history seals accept destructive and input_update.
    shader_edit = tools["shader_edit"]
    assert shader_edit["inputSchema"]["properties"]["origin"]["enum"] == ["builtin", "user", "project"]
    assert "origin" not in shader_edit["inputSchema"]["required"]
    for reason in ("destructive", "input_update"):
        assert reason in tools["shader_get_history"]["description"]


def test_find_shader_media_posts_the_closed_body_and_checks_hits(monkeypatch) -> None:
    video = _media_hit(kind="video", name="ink.mp4", bytes=1234, copy_bytes=1234,
                       why_not={"code": "clip_unreadable", "message": "This clip can't be read."})
    client, sent = _capture(monkeypatch, {"hits": [_media_hit(kind="render", versions={"step": "head"}),
                                                   _media_hit(usable=False, why_not={
        "code": "missing_file", "message": "The file is gone."}), video],
                                           "next_cursor": "c2", "total": 3,
                                           "skipped": [{"name": "Old", "why": "This Project folder cannot be read."}]})
    args = {"words": "sky", "kind": "image", "where": "D:\\media", "cursor": "c1"}
    result = client.find_shader_media(args)
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/find-media", args)
    assert result["hits"][1]["why_not"]["code"] == "missing_file" and result["next_cursor"] == "c2"
    assert result["hits"][2]["copy_bytes"] == 1234 and result["hits"][2]["why_not"]["code"] == "clip_unreadable"
    for bad in ({"hits": [{"source": "x"}], "next_cursor": None, "total": 0, "skipped": []},
                {"hits": [_media_hit(kind="audio")], "next_cursor": None, "total": 1, "skipped": []},
                {"hits": [], "next_cursor": None, "total": -1, "skipped": []},
                {"hits": [], "next_cursor": None, "total": 0}):
        client, _sent = _capture(monkeypatch, bad)
        with pytest.raises(HextileClientError, match="Invalid media search result"):
            client.find_shader_media({"words": "", "kind": "all", "where": "recent"})
    client, sent = _capture(monkeypatch, {"hits": [], "next_cursor": None, "total": 0, "skipped": []})
    for bad in ({"words": "", "kind": "audio", "where": "here"}, {"words": "", "kind": "all", "where": "somewhere"},
                {"words": "", "kind": "all"}, {**{"words": "", "kind": "all", "where": "here"}, "extra": 1}):
        with pytest.raises(HextileClientError):
            client.find_shader_media(bad)
    assert sent == []
    server = HextileMcpServer(client=client)
    server._mcp_enabled_until = float("inf")
    result = server.call_tool("find_shader_media", {"words": "", "kind": "all", "where": "here"})
    assert result["isError"] is False


def test_the_row_of_an_input_whose_source_is_away_is_read() -> None:
    row = _media_input(state="offline", now=None, reason="The Project this picture comes from was not found.",
                       actions=["locate", "use", "automatic", "unlink", "settings", "remove"])
    assert _valid_input_row(row, state=True)


@pytest.mark.parametrize(("edit", "says"), [
    ({"op": "use", "source": {}}, "use needs input; input is input1, input2 ... or new:<name>"),
    ({"op": "attach", "input": "input1"}, "op is one of use, mode"),
    ({"op": "mode", "input": "input1", "mode": "link"}, "mode is one of copy, direct, linked"),
    ({"op": "remove", "input": "input1", "keep": True}, "remove does not take keep"),
    ({"op": "use", "input": "input1", "source": "sky.png"}, "source is a hit's source"),
    ({"op": "use", "input": "input1", "source": {}, "range": {}}, "use does not take range"),
    ({"op": "range", "input": "input1"}, "range needs in or out"),
    ({"op": "time", "input": "input1", "mode": "hold"}, "hold needs at"),
    ({"op": "time", "input": "input1", "mode": "play", "end": "stop"}, "end is loop or hold"),
    ({"op": "update", "input": "sky"}, "or new:<name> to make a new one"),
])
def test_a_wrong_input_edit_says_what_is_wrong(monkeypatch, edit, says) -> None:
    client, sent = _capture(monkeypatch, _edit_input_reply())
    with pytest.raises(HextileClientError) as refused:
        client.edit_shader_input({"request_id": _MEDIA_REQUEST, "shader": {"origin": "user", "shaderId": "aurora"},
                                  "edits": [{"op": "update", "input": "input1"}, edit]})
    assert "Edit 2 is wrong: " in str(refused.value) and says in str(refused.value) and sent == []


def test_clip_edits_copy_replies_and_sequence_folder_validate(monkeypatch) -> None:
    from hextile_client import _input_edit_problem
    client, sent = _capture(monkeypatch, _edit_input_reply(
        inputs=[_media_input(kind="video", mode="direct", automatic=None,
                             clip={"frames": 330, "seconds": 11.0},
                             range={"in": {"frame": 0, "seconds": 0.0}, "out": {"frame": 300, "seconds": 10.0}},
                             time={"mode": "play", "speed": 1, "end": "loop"})]))
    edits = [{"op": "range", "input": "input1", "in": {"frame": 30}, "out": {"seconds": 10}},
             {"op": "time", "input": "input1", "mode": "play", "speed": 0.5, "end": "hold"},
             {"op": "time", "input": "input1", "mode": "hold", "at": {"frame": 5}}]
    args = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER, "edits": edits}
    assert client.edit_shader_input(args)["inputs"][0]["clip"]["frames"] == 330
    assert sent[-1][2]["edits"] == edits
    for good in ({"op": "range", "input": "input1", "in": None},
                 {"op": "range", "input": "new:flow", "out": {"seconds": 3.5}},
                 {"op": "time", "input": "input1", "mode": "play"},
                 {"op": "time", "input": "input1", "mode": "play", "speed": 2, "end": "loop"},
                 {"op": "time", "input": "input1", "mode": "play", "speed": -0.5, "end": "hold"},
                 {"op": "time", "input": "input1", "mode": "hold", "at": {"seconds": 0}},
                 {"op": "time", "input": "input1", "mode": "param", "param": "bass"},
                 {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time",
                  "driver": True, "end": "hold", "now": 0.2},
                 {"op": "time", "input": "input1", "mode": "param", "param": "clip_time",
                  "driver": True, "keys": "keep"},
                 {"op": "settings", "input": "input1", "proxy": "half"},
                 {"op": "settings", "input": "input1", "proxy": "full"},
                 {"op": "settings", "input": "input1", "proxy": 1080},
                 {"op": "settings", "input": "input1", "filter": "mipmap", "proxy": "half"}):
        assert _input_edit_problem(good) is None, good
    for bad in ({"op": "range", "input": "input1"},
                {"op": "range", "input": "input1", "in": {"seconds": -1}},
                {"op": "range", "input": "input1", "in": {"frame": 1.5}},
                {"op": "time", "input": "input1", "mode": "hold"},
                {"op": "time", "input": "input1", "mode": "play", "end": "stop"},
                {"op": "time", "input": "input1", "mode": "play", "at": {"frame": 1}},
                {"op": "time", "input": "input1", "mode": "play", "speed": 0},
                {"op": "time", "input": "input1", "mode": "param"},
                {"op": "time", "input": "input1", "mode": "param", "param": "bass", "keys": "keep"},
                {"op": "time", "input": "input1", "mode": "param", "param": "bass", "now": 0},
                {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time",
                 "keys": "keep", "driver": True},
                {"op": "time", "input": "input1", "mode": "param", "param": "bass", "speed": 1},
                {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time",
                 "driver": "yes"},
                {"op": "time", "input": "input1", "mode": "param", "param": "new:clip time",
                 "now": -1},
                {"op": "settings", "input": "input1", "proxy": "small"},
                {"op": "settings", "input": "input1", "proxy": 1},
                {"op": "settings", "input": "input1", "proxy": 2.5},
                {"op": "range", "input": "input1", "in": {"seconds": 1}, "extra": 1}):
        assert _input_edit_problem(bad), bad
    # copy status asks about the edit's request_id and reads its own reply shape.
    now = {"request_id": _MEDIA_REQUEST, "copy": {"state": "copying", "inputs": ["new:a"], "name": "even.mp4",
                                                  "bytes": 100, "done": 40, "error": None},
           "reply": ["even.mp4 is being copied: 40%. Nothing changes until it is whole."]}
    client, sent = _capture(monkeypatch, now)
    assert client.edit_shader_input({"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER,
                                     "copy": "status"})["copy"]["state"] == "copying"
    assert sent[-1][2] == {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER, "copy": "status"}
    saved = {"request_id": _MEDIA_REQUEST, "copy": {"state": "saved", "inputs": ["input1"], "name": "even.mp4",
                                                    "bytes": 100, "done": 100, "error": None},
             "inputs": [_media_input()], "reply": ["even.mp4 is in the Shader now."],
             "visible": "no", "how_to_show": {"function": "hxSampleInput1", "argument": "hx.uv",
                                              "example": "vec4 color = hxSampleInput1(hx.uv);"}}
    client, _sent = _capture(monkeypatch, saved)
    assert client.edit_shader_input({"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER,
                                     "copy": "cancel"})["copy"]["state"] == "saved"
    # A first reply with jobs is accepted and kept.
    jobs = _edit_input_reply(saved={"changed": False, "revision": 2, "commit": 3, "digest": "sha256:" + "c" * 64},
                             jobs=[{"request_id": _MEDIA_REQUEST, "state": "copying", "inputs": ["new:a"],
                                    "name": "even.mp4", "bytes": 100, "done": 0, "error": None, "answer": None}])
    client, _sent = _capture(monkeypatch, jobs)
    assert client.edit_shader_input(args)["jobs"][0]["state"] == "copying"
    for bad in ({**now, "copy": {"state": "lost"}}, {**now, "copy": {"state": "copying", "bytes": -1}},
                {**saved, "copy": {"state": "saved"}, "visible": "maybe"},
                _edit_input_reply(jobs=[{"state": "copying", "bytes": "big"}])):
        client, _sent = _capture(monkeypatch, bad)
        with pytest.raises(HextileClientError):
            client.edit_shader_input({"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER,
                                      "copy": "status"} if "copy" in bad else args)
    # register_sequence_folder posts the closed body, keeps the ready source and parses refusals.
    reply = {"sequence_id": "seq_" + "ab" * 16,
             "source": {"kind": "sequence", "home": {"output": "here"}, "name": "Walk",
                        "sequence_id": "seq_" + "ab" * 16},
             "name": "Walk", "frames": 3, "fps": [24, 1], "seconds": 0.125, "width": 32, "height": 16,
             "written": "E:\\Shots\\walk\\.hextile\\sequence.json",
             "reply": ["Walk is a sequence of 3 pictures at 24 a second (0.125 s).",
                       "A small file was written in that folder: E:\\Shots\\walk\\.hextile\\sequence.json."]}
    client, sent = _capture(monkeypatch, reply)
    got = client.register_sequence_folder({"folder_path": "E:\\Shots\\walk", "name": "Walk",
                                           "frame_rate": {"num": 24, "den": 1}})
    assert got["source"]["sequence_id"] == reply["sequence_id"]
    assert sent[-1][:2] == ("POST", "/api/sequences/register-folder/agent")
    for bad in ({"folder_path": "Shots\\walk"}, {"folder_path": "E:\\Shots", "frame_rate": {"num": 0, "den": 1}},
                {"folder_path": "E:\\Shots", "extra": 1}):
        with pytest.raises(HextileClientError):
            client.register_sequence_folder(bad)
    def refuse(method, path, body=None, **kwargs):
        raise HextileClientError("HTTP 422", status_code=422, kind="http", body=json.dumps({"detail": {
            "code": "use_windows_path", "message": "Use the Windows path form for this folder or file.",
            "next_step": {"tool": "register_sequence_folder",
                          "arguments": {"folder_path": "E:\\Shots\\walk", "name": "Walk"}}}}))
    client, _sent = _capture(monkeypatch, reply)
    monkeypatch.setattr(client, "request_json", refuse)
    with pytest.raises(HextileClientError) as refused:
        client.register_sequence_folder({"folder_path": "/mnt/e/Shots/walk", "name": "Walk"})
    assert refused.value.receipt["code"] == "use_windows_path"
    assert refused.value.receipt["next_step"]["arguments"]["folder_path"] == "E:\\Shots\\walk"
    for bad in ({**reply, "sequence_id": "nope"}, {**reply, "source": {}}, {**reply, "reply": []}):
        client, _sent = _capture(monkeypatch, bad)
        with pytest.raises(HextileClientError):
            client.register_sequence_folder({"folder_path": "E:\\Shots\\walk"})
    # The tool is listed, closed, mutating and has a validating example.
    tools = {t["name"]: t for t in TOOLS}
    folder = tools["register_sequence_folder"]
    assert folder["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    assert folder["inputSchema"]["required"] == ["folder_path"]
    jsonschema.validate(_json_example(folder["description"]), folder["inputSchema"])


def test_preflight_short_form_keeps_ready_request_and_render_uses_it(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tools = {t["name"]: t for t in (*TOOLS, *SHADER_EXTENSION_TOOLS)}
    digest = "sha256:" + "a" * 64
    full = {"shader_ref": {"origin": "user", "id": "aurora"}, "project_context_witness": "w",
            "working_revision": 2, "document_hash": digest, "source_hash": digest,
            "resource_manifest_hash": None, "idempotency_key": "key-1", "name": "walk",
            "frame_rate": {"num": 24, "den": 1}, "frame_count": 48,
            "start_time": {"num": "0", "den": "1"}, "end_time": {"num": "2", "den": "1"},
            "width": 1024, "height": 512, "seed": 0,
            "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
            "folder_export": {"destination_folder": "E:\\Out\\walk", "format": "PNG", "quality_if_jpg": None}}
    short = {key: value for key, value in full.items()
             if key not in {"shader_ref", "project_context_witness", "working_revision", "document_hash",
                            "source_hash", "resource_manifest_hash", "idempotency_key"}}
    short["shader"] = {"origin": "user", "shaderId": "aurora"}
    jsonschema.validate(short, tools["preflight_shader_sequence"]["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(short, tools["render_shader_sequence"]["inputSchema"])
    jsonschema.validate(full, tools["render_shader_sequence"]["inputSchema"])
    # Both preflight descriptions say the answer's request is sent unchanged to render_shader_sequence.
    assert "answer's request is sent unchanged to render_shader_sequence" in tools["preflight_shader_sequence"]["description"]
    assert "answer's request is sent unchanged to render_shader_sequence" in tools["render_shader_sequence"]["description"]
    client = Client(opener=lambda *_a, **_k: pytest.fail("injected"))
    monkeypatch.setattr(client, "get_capabilities", lambda: {"native_render": {
        "contract": "native-render/1", "sequences": {}, "stills": {}}})
    seen = []
    def post(path, body, headers=None):
        seen.append((path, body, headers))
        return {"sequence_id": "seq_" + "ab" * 16, "status": "ready", "request_hash": digest,
                "request": {**full, "idempotency_key": "filled-key"}}
    monkeypatch.setattr(client, "post_json", post)
    result = client.preflight_shader_sequence(short)
    assert seen[-1][0].endswith("/api/shaders/sequences/preflight") and seen[-1][1]["shader"] == short["shader"]
    assert seen[-1][2] is None  # no witness header when left out
    assert result["request"]["shader_ref"] == {"origin": "user", "id": "aurora"}
    # render_shader_sequence takes the answer's request unchanged.
    sent = []
    def post_render(path, body, headers=None):
        sent.append((path, body, headers))
        return {"sequence_id": "seq_" + "ab" * 16, "status": "queued", "request_hash": digest}
    monkeypatch.setattr(client, "post_json", post_render)
    client.render_shader_sequence(result["request"])
    assert sent[-1][1]["idempotency_key"] == "filled-key"
    assert sent[-1][2] == {"X-Hextile-Project-Witness": "w"}
    with pytest.raises(HextileClientError):
        client.render_shader_sequence(short)
    with pytest.raises(HextileClientError):
        client.preflight_shader_sequence({**short, "shader": {"origin": "user"}})


def test_shader_edit_input_saves_returns_base_and_reports_refusals(monkeypatch) -> None:
    from hextile_client import error_payload
    client, sent = _capture(monkeypatch, _edit_input_reply())
    args = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER,
            "edits": [{"op": "use", "input": "input1", "source": _FILE_SOURCE}]}
    result = client.edit_shader_input(args)
    assert sent[-1] == ("POST", "/api/shaders/agent-operations/edit-input", args)
    assert result["base"] == {**_BASE_ONE, "working_revision": 2}
    assert result["inputs"][0]["input"] == "input1" and result["how_to_show"]["function"] == "hxTexture"
    # locate is its own form and its reply carries located and inputs only.
    located = {"request_id": _MEDIA_REQUEST, "located": True, "inputs": [_media_input()],
               "reply": ["Linked input1 to D:\\media\\sky.png."]}
    client, sent = _capture(monkeypatch, located)
    assert client.edit_shader_input({"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER,
                                     "locate": {"input": "input1", "path": "D:\\media\\sky.png"}})["located"] is True
    assert sent[-1][1] == "/api/shaders/agent-operations/edit-input"
    # The app may omit base.kind; the next base still has it.
    client, _sent = _capture(monkeypatch, _edit_input_reply(base={
        "working_revision": 2, "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64}))
    assert client.edit_shader_input(args)["base"]["kind"] == "saved"
    # A base is null when something else was saved meanwhile; the reply is still read.
    client, _sent = _capture(monkeypatch, _edit_input_reply(base=None))
    assert client.edit_shader_input(args)["base"] is None
    # Local checks run before any HTTP call.
    client, sent = _capture(monkeypatch, _edit_input_reply())
    for bad in ({"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER},
                {**args, "locate": {"input": "input1", "path": "D:\\media\\sky.png"}},
                {**args, "request_id": "not-a-uuid"},
                {**args, "shader": {"origin": "elsewhere", "shaderId": "aurora"}},
                {**args, "edits": [{"op": "range", "input": "input1"}]},
                {**args, "locate": {"input": "input1", "path": "/mnt/e/media/sky.png"}}):
        with pytest.raises(HextileClientError) as refused:
            client.edit_shader_input(bad)
        assert refused.value.status_code == 422
    assert sent == []
    # A refusal keeps code, message, its structured next_step and the input as it is now.
    for next_step in ({"tool": "shader_get_asset_state", "arguments": {"shader": _MEDIA_SHADER}},
                      {"ask": "Which image should input1 use?"},
                      {"do": "Open the Shader Workshop, then try again."}, None):
        detail = {"code": "seen_needed", "message": "The person changed this input.",
                  "next_step": next_step, "now": _media_input(state="behind")}
        def refuse(method, path, body=None, **kwargs):
            raise HextileClientError("HTTP 409", status_code=409, kind="http",
                                     body=json.dumps({"detail": detail}))
        client, _sent = _capture(monkeypatch, _edit_input_reply())
        monkeypatch.setattr(client, "request_json", refuse)
        with pytest.raises(HextileClientError) as refused:
            client.edit_shader_input(args)
        payload = error_payload(refused.value)
        assert payload["code"] == "seen_needed" and payload["message"] == detail["message"]
        assert payload["receipt"]["next_step"] == next_step
        assert payload["receipt"]["now"]["state"] == "behind"
    # shader_needs_workshop carries message and next_step through the plain refusal.
    def needs(method, path, body=None, **kwargs):
        raise HextileClientError("HTTP 403", status_code=403, kind="http", body=json.dumps({"detail": {
            "code": "shader_needs_workshop", "message": "Open this Shader in the Workshop first.",
            "next_step": "Ask the user to open the Shader Workshop."}}))
    client, _sent = _capture(monkeypatch, _edit_input_reply())
    monkeypatch.setattr(client, "request_json", needs)
    with pytest.raises(HextileClientError) as refused:
        client.edit_shader_input(args)
    payload = error_payload(refused.value)
    assert payload["code"] == "shader_needs_workshop"
    assert payload["message"] == "Open this Shader in the Workshop first."
    assert payload["next_step"] == "Ask the user to open the Shader Workshop."
    # A lost or malformed 2xx reply is unknown, never a silent save.
    for reply in ({"request_id": _MEDIA_REQUEST}, _edit_input_reply(base={}), _edit_input_reply(visible="maybe")):
        client, _sent = _capture(monkeypatch, reply)
        with pytest.raises(HextileClientError) as unknown:
            client.edit_shader_input(args)
        assert unknown.value.kind == "other" or unknown.value.kind == "shader_input_outcome_unknown"
    client, _sent = _capture(monkeypatch, HextileClientError("down", kind="app_down"))
    with pytest.raises(HextileClientError) as lost:
        client.edit_shader_input(args)
    assert lost.value.kind == "shader_input_outcome_unknown" and lost.value.receipt["request_id"] == _MEDIA_REQUEST


def test_preview_still_and_sequence_preflight_report_automatic_input_updates(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tools = {tool["name"]: tool for tool in (*TOOLS, *SHADER_EXTENSION_TOOLS)}
    # studio_surface_id is optional on preview, still preflight and still export.
    digest = "sha256:" + "a" * 64
    owner = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER, "project_context_witness": "w",
             "base": {**_BASE_ONE, "document_hash": digest, "source_hash": digest}}
    preview = {**owner, "mode": "still", "width": 512, "height": 256,
               "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0}}
    still = {**owner, "profile": "shader-linear-rgba-exr/1",
             "output": {"width": 512, "height": 256, "output_path": "D:/Temp/x.exr"}}
    export = {key: value for key, value in still.items() if key not in {"output", "profile"}} | {
        "preflight_request_id": _MEDIA_REQUEST, "profile": "shader-linear-rgba-exr/1"}
    for name, args in (("shader_request_preview", preview), ("shader_preflight_still_export", still),
                       ("shader_export_still", export)):
        assert "studio_surface_id" not in tools[name]["inputSchema"]["required"], name
        jsonschema.validate(args, tools[name]["inputSchema"])
        assert "studio_surface_id" in tools[name]["inputSchema"]["properties"]
    for name in ("shader_preflight_still_export", "shader_request_preview", "preflight_shader_sequence"):
        assert "automatic input updates" in tools[name]["description"], name
    client = Client(opener=lambda *_a, **_k: pytest.fail("request_json is injected"))
    monkeypatch.setattr(client, "get_capabilities", _inspector_capabilities)
    sent = []
    update = [{"id": "input1", "name": "sky.png", "version": 3}]
    failed = [{"id": "input2", "reason": "missing_file", "message": "The file is gone."}]
    proxies = [{"id": "input3", "name": "ink.mp4", "message": "ink.mp4 renders from its proxy, which can be softer."}]
    new_base = {**_BASE_ONE, "working_revision": 2}
    def reply(method, path, body=None, **kwargs):
        sent.append((path, body, kwargs.get("headers")))
        return {"request_id": _MEDIA_REQUEST, "state": "pending",
                "inputs_updated": update, "inputs_failed": failed, "base": new_base, "inputs_from_proxy": proxies}
    monkeypatch.setattr(client, "request_json", reply)
    from hextile_client import _shader_output_receipt
    for call, args in ((client.request_shader_preview, preview), (client.preflight_shader_still, still)):
        result = call(args)
        assert result["inputs_updated"] == update and result["inputs_failed"] == failed
        assert result["base"] == new_base and result["inputs_from_proxy"] == proxies
        assert sent[-1][2]["X-Hextile-Shader-Inputs"] == "2"
    assert sent[0][0].endswith("/output/preview")
    assert sent[1][0].endswith("/output/still/preflight")
    # A wrong shape in the input update fields is refused.
    monkeypatch.setattr(client, "request_json", lambda *a, **k: {
        "request_id": _MEDIA_REQUEST, "state": "pending", "inputs_updated": [{"id": "input1"}],
        "inputs_failed": [], "base": new_base, "private": "leak"})
    with pytest.raises(HextileClientError) as error:
        client.preflight_shader_still(still)
    assert error.value.kind == "shader_output_outcome_unknown"


def test_sequence_preflight_returns_input_updates_without_the_inputs_header(monkeypatch) -> None:
    body = {"shader_ref": {"origin": "user", "id": "aurora"}, "project_context_witness": "w",
            "working_revision": 1, "document_hash": "sha256:" + "a" * 64,
            "source_hash": "sha256:" + "b" * 64, "idempotency_key": "k-1", "name": "test",
            "frame_rate": {"num": 24, "den": 1}, "frame_count": 3, "start_time": {"num": "0", "den": "1"},
            "end_time": {"num": "1", "den": "8"}, "width": 16, "height": 8, "seed": 0,
            "publication_mode": "deferred",
            "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0}}
    client = Client(opener=lambda *_a, **_k: pytest.fail("injected"))
    monkeypatch.setattr(client, "get_capabilities", lambda: {"native_render": {
        "contract": "native-render/1", "stills": {}, "sequences": {}}})
    seen = []
    update = [{"id": "input1", "name": "sky.png", "version": 2}]
    failed = [{"id": "input2", "reason": "offline", "message": "The file is offline."}]
    proxies = [{"id": "input3", "name": "ink.mp4", "message": "ink.mp4 renders from its proxy, which can be softer."}]
    def post(path, payload, headers=None):
        seen.append((path, payload, headers))
        return {"sequence_id": "seq_" + "ab" * 16, "status": "ready",
                "request_hash": "sha256:" + "a" * 64, "inputs_updated": update, "inputs_failed": failed,
                "inputs_from_proxy": proxies}
    monkeypatch.setattr(client, "post_json", post)
    result = client.preflight_shader_sequence(body)
    assert result["inputs_updated"] == update and result["inputs_failed"] == failed
    assert result["inputs_from_proxy"] == proxies
    assert "X-Hextile-Shader-Inputs" not in (seen[-1][2] or {})


def test_agent_caller_header_is_the_process_session_on_every_app_call(monkeypatch) -> None:
    import uuid
    seen = []
    class Response:
        status = 200
        def __init__(self, payload): self.payload = payload
        def read(self): return json.dumps(self.payload).encode()
        def __enter__(self): return self
        def __exit__(self, *_args): return None
    def opener(req, timeout=None):
        seen.append({key.lower(): value for key, value in req.header_items()})
        url = req.full_url
        if url.endswith("/api/agent/mcp-status") or url.endswith("/api/agent/events"):
            return Response({"enabled": True})
        if "/asset-state" in url:
            return Response({"schema": 2, "shader": _MEDIA_SHADER, "project_context_witness": "wit",
                             "status": "saved", "provenance": "saved", "base": {"kind": "saved", "working_revision": 1,
                             "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64},
                             "capability": {}, "writable": True, "save_state": "saved"})
        if url.endswith("/find-media"):
            return Response({"hits": [], "next_cursor": None, "total": 0, "skipped": []})
        raise AssertionError(f"unexpected {url}")
    client = Client(base_url="http://127.0.0.1:9", opener=opener)
    server = HextileMcpServer(client=client)
    server._mcp_enabled_until = float("inf")
    assert server.call_tool("shader_get_asset_state", {"shader": _MEDIA_SHADER, "project_context_witness": "wit"})["isError"] is False
    assert server.call_tool("find_shader_media", {"words": "", "kind": "all", "where": "here"})["isError"] is False
    caller = server._ensure_session_id()
    uuid.UUID(caller)
    assert len(seen) >= 2
    assert all(row.get("x-hextile-agent-caller") == caller for row in seen)
    server._mcp_enabled_until = 0.0
    assert server.call_tool("find_shader_media", {"words": "", "kind": "all", "where": "here"})["isError"] is False
    assert all(row.get("x-hextile-agent-caller") == caller for row in seen)


def test_shader_edit_forwards_origin_and_accepts_input_update_seals(monkeypatch) -> None:
    client = Client("http://127.0.0.1:9")
    sent = []
    def reply(method, path, body=None, **kwargs):
        sent.append((method, path, body))
        if path.endswith("/history"):
            return {"schema": 1, "shader": _MEDIA_SHADER, "project_context_witness": "wit", "kind": "revisions",
                    "entries": [{"document_ref": "rev:1", "seal": {"reason": "destructive", "actor": "agent", "at": "t"}},
                                {"document_ref": "rev:2", "seal": {"reason": "input_update", "actor": "agent", "at": "t"}}],
                    "next_cursor": None}
        return {"schema": 2, "save": "saved", "results": [_merge_row()], "commit": 4, "revision": 2}
    monkeypatch.setattr(client, "request_json", reply)
    edits = [{"op": "set", "address": ["scene.json", "channels", "param/zoom", "value"], "value": 0.5}]
    args = _package_args(edits=edits, origin="user")
    assert client.shader_edit(args)["save"] == "saved"
    assert sent[-1][1] == "/api/shaders/aurora/agent/edits" and sent[-1][2]["origin"] == "user"
    with pytest.raises(HextileClientError):
        client.shader_edit(_package_args(edits=edits, origin="elsewhere"))
    rows = client.get_shader_history({"shader": _MEDIA_SHADER, "project_context_witness": "wit"})["entries"]
    assert [row["seal"]["reason"] for row in rows] == ["destructive", "input_update"]



_SHARE_DIGEST = "sha256:" + "a" * 64
_SHARE = {"request_id": _MEDIA_REQUEST, "shader": _MEDIA_SHADER, "project_context_witness": "w",
          "base": {**_BASE_ONE, "document_hash": _SHARE_DIGEST, "source_hash": _SHARE_DIGEST}}
_SHARED = {"request_id": _MEDIA_REQUEST, "state": "saved", "stack": "v2", "output_name": "Ink v1.2 (é).hexshader",
           "output_path": "E:\\Share\\Ink v1.2 (é).hexshader", "resource_count": 1, "resource_bytes": 5,
           "bytes": 900, "clips": "originals"}


def _share_status(operation="shader_export_bundle", state="running", **extra):
    owner = {"scope": "creation"} if operation == "shader_import_bundle" else {"scope": "output", "shader": _MEDIA_SHADER}
    return {"schema": 1, "request_id": _MEDIA_REQUEST, "operation": operation, "state": state,
            "project_context_witness": "w", **owner, **extra}


def _share_client(monkeypatch, answer):
    client, sent = Client("http://127.0.0.1:9"), []
    def reply(method, path, body=None, **kwargs):
        sent.append((method, path.rsplit("agent-operations/", 1)[1], body, kwargs))
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(client, "request_json", reply)
    return client, sent


def test_an_export_needs_no_open_shader_and_no_presets_or_credits(monkeypatch) -> None:
    client, sent = _share_client(monkeypatch, _SHARED)
    assert client.export_shader_bundle({**_SHARE, "clips": "originals"}) == _SHARED
    [(method, path, body, options)] = sent
    assert (method, path) == ("POST", "output/bundle")
    assert options["headers"] == {"X-Hextile-Shader-Inputs": "2"}
    assert body == {**_SHARE, "clips": "originals"}
    pinned = {**_SHARE, "expected_provenance_hash": _SHARE_DIGEST, "expected_presets": [
        {"id": "warm", "revision": 1, "preset_hash": _SHARE_DIGEST}]}
    client.export_shader_bundle(pinned)
    assert sent[-1][2] == pinned
    copied = {"request_id": _MEDIA_REQUEST, "state": "accepted", "shader_id": "aurora", "target_name": "Dome Show",
              "destination_project": "E:\\Dome Show", "bytes": 900, "clips": None, "replaced": True}
    client, sent = _share_client(monkeypatch, copied)
    assert client.export_shader_to_project({**_SHARE, "destination_project": "E:\\Dome Show"}) == copied
    assert len(sent) == 1 and sent[0][1] == "output/project"
    with pytest.raises(HextileClientError, match="originals, proxy or link"):
        client.export_shader_to_project({**_SHARE, "clips": "small"})
    assert len(sent) == 1


def test_sizes_only_answers_what_each_clip_choice_costs(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    problem = {"input": "input1", "name": "ink.mp4", "reason": "That file was not found."}
    link = {"can": True, "bytes": 900, "problems": []}
    sizes = {**link, "suggested": "link", "choices": [
        {"id": "originals", "can": False, "bytes": None, "problems": [problem]},
        {"id": "proxy", "can": True, "bytes": None, "problems": []}, {"id": "link", **link}]}
    for name, call, path in (("shader_export_bundle", "export_shader_bundle", "output/bundle"),
                             ("shader_export_to_project", "export_shader_to_project", "output/project")):
        tool = next(tool for tool in SHADER_EXTENSION_TOOLS if tool["name"] == name)
        asked = {**_SHARE, "sizes_only": True}
        jsonschema.validate(asked, tool["inputSchema"])
        assert tool["annotations"]["destructiveHint"] is (name == "shader_export_to_project")
        for answer in (sizes, {**link, "choices": [], "suggested": None}):
            client, sent = _share_client(monkeypatch, answer)
            assert getattr(client, call)(asked) == answer
            assert sent[0][:3] == ("POST", path, asked) and sent[0][3]["timeout"] == 300
        for wrong in (_SHARED, {**sizes, "path": "x"}, {**sizes, "suggested": "huge"}):
            client, _sent = _share_client(monkeypatch, wrong)
            with pytest.raises(HextileClientError, match="Invalid Shader export sizes"):
                getattr(client, call)(asked)
        with pytest.raises(HextileClientError, match="true or false"):
            getattr(client, call)({**_SHARE, "sizes_only": "true"})


def test_a_running_export_or_import_says_how_to_follow_it_and_can_be_cancelled(monkeypatch) -> None:
    from hextile_mcp import SHADER_EXTENSION_TOOLS
    tool = next(tool for tool in SHADER_EXTENSION_TOOLS if tool["name"] == "shader_get_operation")
    assert tool["annotations"]["readOnlyHint"] is False
    imported = {"request_id": _MEDIA_REQUEST, "project_context_witness": "w",
                "input_path": "E:\\Share\\ink.hexshader", "collision_intent": "fork"}
    monkeypatch.setattr("hextile_client.Path", PurePosixPath)
    for operation, call, args in (
            ("shader_export_bundle", "export_shader_bundle", _SHARE),
            ("shader_export_to_project", "export_shader_to_project", _SHARE),
            ("shader_import_bundle", "import_shader_bundle", imported)):
        running = _share_status(operation, progress={"step": "file", "done": 3, "total": 9})
        client, sent = _share_client(monkeypatch, running)
        answer = getattr(client, call)(args)
        assert {key: answer[key] for key in running} == running
        follow = answer["next_step"]
        assert follow["tool"] == "shader_get_operation"
        jsonschema.validate(follow["arguments"], tool["inputSchema"])
        assert client.get_shader_operation(follow["arguments"]) == running
        assert sent[-1][:2] == ("GET", "operations/" + _MEDIA_REQUEST)
        assert sent[-1][3]["headers"] == {"X-Hextile-Shader-Inputs": "2"}
        cancelled = _share_status(operation, "cancelled")
        client, sent = _share_client(monkeypatch, cancelled)
        assert client.get_shader_operation({**follow["arguments"], "cancel": True}) == cancelled
        assert sent[0][:3] == ("POST", f"operations/{_MEDIA_REQUEST}/cancel", {"project_context_witness": "w"})
        client, _sent = _share_client(monkeypatch, HextileClientError("lost", kind="app_down"))
        with pytest.raises(HextileClientError) as lost:
            getattr(client, call)(args)
        assert lost.value.receipt["next_action"] == follow
    with pytest.raises(HextileClientError, match="Only an export or an import"):
        client.get_shader_operation({"request_id": _MEDIA_REQUEST, "project_context_witness": "w",
                                     "shader": _MEDIA_SHADER, "cancel": True})


def test_how_a_job_ended_is_read_with_its_error_and_choices(monkeypatch) -> None:
    args = {"request_id": _MEDIA_REQUEST, "project_context_witness": "w", "scope": "output", "shader": _MEDIA_SHADER}
    blocked = {"code": "export_blocked", "message": "Originals cannot be exported. ink.mp4: That file was not found.",
               "next_step": "Choose Proxy or Link only.",
               "choices": [{"id": "proxy", "bytes": None}, {"id": "link", "bytes": 900}]}
    for status in (_share_status(state="refused", error=blocked), _share_status(state="saved", receipt=_SHARED),
                   _share_status(state="interrupted", error={"code": "interrupted", "message": "The app closed."})):
        client, _sent = _share_client(monkeypatch, status)
        assert client.get_shader_operation(args) == status
    for wrong in (_share_status(state="saved"), _share_status(progress={"step": "file"}),
                  _share_status(state="refused", error={**blocked, "choices": ["link"]}),
                  _share_status(state="saved", receipt=_SHARED, private="x")):
        client, _sent = _share_client(monkeypatch, wrong)
        with pytest.raises(HextileClientError):
            client.get_shader_operation(args)
    # After a restart the digest of an imported file is not known any more.
    saved = _share_status("shader_import_bundle", "saved", receipt={
        "stack": "v2", "shader": _MEDIA_SHADER, "working_revision": 1, "document_hash": _SHARE_DIGEST})
    client, _sent = _share_client(monkeypatch, saved)
    assert client.get_shader_operation({"request_id": _MEDIA_REQUEST, "project_context_witness": "w",
                                        "scope": "creation"}) == saved


def test_sharing_refusals_say_what_to_do(monkeypatch) -> None:
    def refused(status=409, **detail):
        body = json.dumps({"detail": detail})
        client, _sent = _share_client(monkeypatch, HextileClientError(
            "HTTP", status_code=status, kind="http", body=body))
        server = HextileMcpServer(client=client)
        server._mcp_enabled_until = float("inf")
        result = server.call_tool("shader_export_bundle", dict(_SHARE))
        assert result["isError"] is True
        return json.loads(result["content"][0]["text"])
    blocked = refused(code="export_blocked", message="ink.mp4: That file was not found.",
                      next_step="Choose Link only.", choices=[{"id": "link", "bytes": 900}])
    assert blocked["code"] == "export_blocked" and blocked["receipt"]["choices"] == [{"id": "link", "bytes": 900}]
    assert blocked["next_step"] == "Choose Link only."
    exists = refused(code="destination_exists")  # The app sends the code alone.
    assert exists["code"] == "destination_exists" and "another file name" in exists["next_step"]
    windows = {"tool": "shader_export_bundle", "arguments": {**_SHARE, "output_path": "E:\\Share\\a.hexshader"}}
    assert refused(422, code="use_windows_path", message="Use the Windows path form.",
                   next_step=windows)["next_step"] == windows
    assert refused(422, code="member_damaged", message="proxy.mp4 in this file is damaged.")["code"] == "member_damaged"
