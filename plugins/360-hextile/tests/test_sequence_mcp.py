"""Fake-opener HTTP tests for sequence Client methods and MCP tools/list.

No live APP, no GPU, no network.
"""

from __future__ import annotations

import io
import asyncio
import http.client
import importlib.util
import json
import jsonschema
import sys
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
MCP_DIR = ROOT / "mcp"
sys.path.insert(0, str(MCP_DIR))

from hextile_client import (  # noqa: E402
    LONG_OPERATION_TIMEOUT_S,
    Client,
    HextileClientError,
)
from hextile_mcp import HextileMcpServer  # noqa: E402

SEQUENCE_TOOLS = (
    "extract_sequence_video",
    "create_sequence",
    "start_sequence",
    "get_sequence",
    "list_sequences",
    "list_sequence_frames",
    "rename_sequence",
    "set_sequence_lifecycle",
    "set_sequence_tags",
    "set_sequence_cover",
    "get_sequence_tags",
    "stop_sequence",
    "create_video_sequence",
    "make_sequence_working_copy",
    "get_sequence_working_copy",
    "cancel_sequence_working_copy",
)


def test_shader_sequence_wait_caps_at_25_and_stops_on_terminal(monkeypatch) -> None:
    import hextile_mcp

    now = [0.0]
    calls = []

    class Event:
        def is_set(self):
            return False

        def wait(self, seconds):
            now[0] += seconds
            return False

    class FakeClient:
        def get_shader_sequence(self, sequence_id, timeout=None):
            calls.append(sequence_id)
            return {"sequence_id": sequence_id, "status": "processing"}

    server = HextileMcpServer(client=FakeClient())
    server._wait_shutdown = Event()
    monkeypatch.setattr(hextile_mcp, "time", SimpleNamespace(monotonic=lambda: now[0]))
    sid = "seq_" + "a" * 32
    result = server._get_shader_sequence({"sequence_id": sid, "wait_s": 25})
    assert result["status"] == "processing" and result["waited_s"] == 25
    assert calls == [sid] * 25
    server.client.get_shader_sequence = lambda sequence_id, timeout=None: {"sequence_id": sequence_id, "status": "paused"}
    result = server._get_shader_sequence({"sequence_id": sid, "wait_s": 25})
    assert result["status"] == "paused" and result["waited_s"] == 0
    assert now[0] == 25
    for bad in (-1, 26, 2.5, "2", True):
        with pytest.raises(HextileClientError) as error:
            server._get_shader_sequence({"sequence_id": sid, "wait_s": bad})
        assert error.value.status_code == 422


def test_shader_sequence_wait_stops_on_unknown_projected_status() -> None:
    sid = "seq_" + "a" * 32
    seen: list[str] = []

    def opener(req: Any, timeout=None) -> _Resp:
        seen.append(req.full_url)
        return _Resp({"sequence_id": sid, "status": "future_native_state"})

    server = HextileMcpServer(client=Client(base_url=BASE, opener=opener))
    result = server._get_shader_sequence({"sequence_id": sid, "wait_s": 25})
    assert result == {"sequence_id": sid, "waited_s": 0.0}
    assert seen == [f"{BASE}/api/shaders/sequences/{sid}"]


@pytest.mark.parametrize("pending_status", ["queued", "running"])
def test_shader_sequence_waits_for_folder_publication(monkeypatch, pending_status) -> None:
    import hextile_mcp

    now = [0.0]
    reads = []

    class Event:
        def is_set(self):
            return False

        def wait(self, seconds):
            now[0] += seconds
            return False

    class FakeClient:
        def get_shader_sequence(self, sequence_id, timeout=None):
            reads.append(sequence_id)
            folder_status = pending_status if len(reads) == 1 else "completed"
            return {"sequence_id": sequence_id, "status": "completed",
                    "folder_export": {"status": folder_status}}

    server = HextileMcpServer(client=FakeClient())
    server._wait_shutdown = Event()
    monkeypatch.setattr(hextile_mcp, "time", SimpleNamespace(monotonic=lambda: now[0]))
    sid = "seq_" + "b" * 32
    result = server._get_shader_sequence({"sequence_id": sid, "wait_s": 25})
    assert result["folder_export"]["status"] == "completed"
    assert result["waited_s"] == 1
    assert reads == [sid, sid]


def test_shader_sequence_waits_while_companions_are_publishing(monkeypatch) -> None:
    import hextile_mcp

    now = [0.0]
    reads = []

    class Event:
        def is_set(self):
            return False

        def wait(self, seconds):
            now[0] += seconds
            return False

    class FakeClient:
        def get_shader_sequence(self, sequence_id, timeout=None):
            reads.append(sequence_id)
            publishing = len(reads) == 1
            return {"sequence_id": sequence_id, "status": "completed",
                    "companions": {"state": "pending" if publishing else "ready",
                                   "publishing": publishing, "retry_allowed": publishing}}

    server = HextileMcpServer(client=FakeClient())
    server._wait_shutdown = Event()
    monkeypatch.setattr(hextile_mcp, "time", SimpleNamespace(monotonic=lambda: now[0]))
    sid = "seq_" + "c" * 32
    result = server._get_shader_sequence({"sequence_id": sid, "wait_s": 25})
    assert result["companions"] == {"state": "ready", "publishing": False, "retry_allowed": False}
    assert result["waited_s"] == 1
    assert reads == [sid, sid]


@pytest.mark.parametrize("state", ["pending", "partial", "error", "ready"])
def test_shader_sequence_wait_ends_on_recorded_companion_outcome(state) -> None:
    reads = []

    class FakeClient:
        def get_shader_sequence(self, sequence_id, timeout=None):
            reads.append(sequence_id)
            return {"sequence_id": sequence_id, "status": "completed",
                    "companions": {"state": state, "publishing": False,
                                   "retry_allowed": state != "ready"}}

    sid = "seq_" + "d" * 32
    result = HextileMcpServer(client=FakeClient())._get_shader_sequence({"sequence_id": sid, "wait_s": 25})
    assert result["waited_s"] == 0 and result["companions"]["state"] == state
    assert reads == [sid]


def test_output_job_wait_continues_while_companions_publish(monkeypatch) -> None:
    import hextile_mcp

    now = [0.0]
    reads = []

    class Event:
        def is_set(self):
            return False

        def wait(self, seconds):
            now[0] += seconds
            return False

    class FakeClient:
        def get_shader_output_job(self, args, timeout=None):
            reads.append(dict(args))
            publishing = len(reads) == 1
            return {"state": "completed", "job": {"state": "completed"},
                    "companions": {"state": "pending" if publishing else "ready",
                                   "publishing": publishing, "retry_allowed": publishing}}

    server = HextileMcpServer(client=FakeClient())
    server._wait_shutdown = Event()
    monkeypatch.setattr(hextile_mcp, "time", SimpleNamespace(monotonic=lambda: now[0]))
    result = server._shader_get_output_job({"request_id": "request-1", "wait_s": 25})
    assert result["companions"]["state"] == "ready" and result["waited_s"] == 1
    assert reads == [{"request_id": "request-1"}] * 2


# Full HextileConfig-shaped object (not a pipeline-only stub). Nested keys
# prove create_sequence emits the complete object, not a subset.
FULL_CONFIG: dict[str, Any] = {
    "pipeline": "realesrgan",
    "hextile": {
        "template": "Dodecahedron",
        "render_tiles": "all",
        "tile_input_width": 512,
        "tile_output_width": 512,
    },
    "diffusion": {
        "model": "realesrgan-x4plus",
        "seed": -1,
        "strength": 0.45,
        "guidance_scale": 7.5,
        "num_inference_steps": 20,
    },
    "input": {
        "format": "equirectangular",
        "mode": "sequence",
        "source": "file",
        "path": "/frames/stills",
        "width": 2048,
        "height": 1024,
    },
    "upscale": {
        "model": "realesrgan-x4plus",
        "scale_factor": 4,
        "tile_size": 0,
        "template": "",
    },
    "output": {
        "format": "equirectangular",
        "width": 8192,
        "height": 4096,
        "file_format": "PNG",
    },
    "prompt": {
        "global": "identity-check",
        "negative": "blurry",
        "directional": {"enabled": False},
    },
    "post_process": {"enabled": False, "hooks": []},
    "sequence": {"enabled": False},
}

BASE = "http://hextile.test"


class _Resp:
    status = 200

    def __init__(self, payload: Any = None) -> None:
        self._payload = {} if payload is None else payload

    def read(self, size: int = -1) -> bytes:
        data = json.dumps(self._payload).encode()
        return data if size < 0 else data[:size]

    def getcode(self) -> int:
        return 200

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _recorder(seen: dict[str, Any], payload: Any = None):
    def opener(req, timeout=None):  # noqa: ANN001
        seen["url"] = req.full_url
        seen["data"] = req.data
        seen["timeout"] = timeout
        seen["method"] = req.get_method()
        return _Resp(payload)

    return opener


def _client(seen: dict[str, Any], payload: Any = None) -> Client:
    return Client(base_url=BASE, opener=_recorder(seen, payload))


def _http_error_opener(code: int, msg: str):
    def opener(req, timeout=None):  # noqa: ANN001
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=code,
            msg=msg,
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(json.dumps({"detail": msg}).encode()),
        )

    return opener


def test_extract_sequence_video_posts_path_and_generate_timeout() -> None:
    seen: dict[str, Any] = {}
    _client(seen).extract_sequence_video("/clips/scene.mp4")
    assert seen["method"] == "POST"
    assert seen["url"] == f"{BASE}/api/sequences/extract-video"
    assert json.loads(seen["data"]) == {"video_path": "/clips/scene.mp4"}
    assert seen["timeout"] == LONG_OPERATION_TIMEOUT_S
    assert LONG_OPERATION_TIMEOUT_S == 300.0


def test_create_sequence_posts_full_config_lossless() -> None:
    seen: dict[str, Any] = {}
    _client(seen).create_sequence("/frames/stills", FULL_CONFIG, name="upres-folder")
    assert seen["method"] == "POST"
    assert seen["url"] == f"{BASE}/api/sequences/create"
    body = json.loads(seen["data"])
    assert body["folder_path"] == "/frames/stills"
    assert body["name"] == "upres-folder"
    assert body["config"] == FULL_CONFIG
    assert set(body["config"]) == set(FULL_CONFIG)
    assert body["config"]["hextile"]["template"] == "Dodecahedron"
    assert body["config"]["diffusion"]["model"] == "realesrgan-x4plus"
    assert body["config"]["input"] == FULL_CONFIG["input"]
    assert body["config"]["upscale"] == FULL_CONFIG["upscale"]


def test_start_sequence_quotes_id() -> None:
    seen: dict[str, Any] = {}
    sequence_id = "seq_a/b"
    _client(seen).start_sequence(sequence_id)
    quoted = urllib.parse.quote(sequence_id, safe="")
    assert quoted == "seq_a%2Fb"
    assert seen["method"] == "POST"
    assert seen["url"] == f"{BASE}/api/sequences/{quoted}/start"
    assert "/seq_a/b/" not in seen["url"]


def test_stop_sequence_quotes_id() -> None:
    seen: dict[str, Any] = {}
    sequence_id = "seq id"
    _client(seen).stop_sequence(sequence_id)
    quoted = urllib.parse.quote(sequence_id, safe="")
    assert quoted == "seq%20id"
    assert seen["method"] == "POST"
    assert seen["url"] == f"{BASE}/api/sequences/{quoted}/stop"


def test_get_sequence_gets_quoted_id() -> None:
    seen: dict[str, Any] = {}
    sequence_id = "seq_a/b"
    _client(seen).get_sequence(sequence_id)
    quoted = urllib.parse.quote(sequence_id, safe="")
    assert seen["method"] == "GET"
    assert seen["url"] == f"{BASE}/api/sequences/{quoted}"
    assert seen["data"] is None


def test_list_sequences_default_lifecycle_active() -> None:
    seen: dict[str, Any] = {}
    _client(seen).list_sequences()
    assert seen["method"] == "GET"
    assert seen["url"] == f"{BASE}/api/sequences/?lifecycle_status=active"


def test_list_sequences_passes_lifecycle_status() -> None:
    seen: dict[str, Any] = {}
    _client(seen).list_sequences("archived")
    assert seen["method"] == "GET"
    assert seen["url"] == f"{BASE}/api/sequences/?lifecycle_status=archived"


def test_extract_sequence_video_402_is_hextile_client_error() -> None:
    client = Client(
        base_url=BASE,
        opener=_http_error_opener(402, "Payment Required"),
    )
    with pytest.raises(HextileClientError) as ei:
        client.extract_sequence_video("/v.mp4")
    assert ei.value.status_code == 402


def test_create_sequence_400_is_hextile_client_error() -> None:
    client = Client(
        base_url=BASE,
        opener=_http_error_opener(400, "Bad Request"),
    )
    with pytest.raises(HextileClientError) as ei:
        client.create_sequence("/frames/stills", FULL_CONFIG)
    assert ei.value.status_code == 400


def test_mcp_tools_list_includes_sequence_names() -> None:
    server = HextileMcpServer(client=Client(opener=lambda *a, **k: None))
    resp = server.handle_rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    )
    assert resp is not None
    names = [t["name"] for t in resp["result"]["tools"]]
    for name in SEQUENCE_TOOLS:
        assert name in names


@pytest.mark.parametrize(('tool', 'args', 'method', 'suffix', 'body'), [
    ('rename_sequence', {'name': '  A new name  '}, 'PATCH', 'name', {'name': 'A new name'}),
    ('set_sequence_lifecycle', {'status': 'archived'}, 'PATCH', 'status', {'status': 'archived'}),
    ('set_sequence_tags', {'tag_ids': ['tag_a', 'tag_b']}, 'PUT', 'tags', ['tag_a', 'tag_b']),
    ('set_sequence_cover', {'frame': 12}, 'PUT', 'cover', {'frame': 12}),
    ('set_sequence_cover', {'time_s': 1.5}, 'PUT', 'cover', {'time_s': 1.5}),
])
def test_sequence_metadata_tools_use_native_operations(tool, args, method, suffix, body):
    seen = {}
    recorder = _recorder(seen, {'sequence_id': 'seq/a b', 'name': 'A new name'})
    def opener(request, timeout=None):
        return _Resp() if '/api/agent/events' in request.full_url else recorder(request, timeout)
    server = HextileMcpServer(client=Client(base_url=BASE, opener=opener))
    result = server.call_tool(tool, {'sequence_id': 'seq/a b', **args})
    assert not result.get('isError')
    assert seen['method'] == method
    assert seen['url'].endswith(f'/api/sequences/seq%2Fa%20b/{suffix}')
    assert json.loads(seen['data']) == body
    listed = server.handle_rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}})
    definition = next(t for t in listed['result']['tools'] if t['name'] == tool)
    assert definition['annotations']['readOnlyHint'] is False
    jsonschema.validate({'sequence_id': 'seq/a b', **args}, definition['inputSchema'])


@pytest.mark.parametrize(('tool', 'args'), [
    ('rename_sequence', {'name': '   '}),
    ('rename_sequence', {'name': 'x' * 121}),
    ('set_sequence_lifecycle', {'status': 'deleted'}),
    ('set_sequence_tags', {'tag_ids': 'tag_a'}),
    ('set_sequence_cover', {}),
    ('set_sequence_cover', {'frame': 1, 'time_s': 2.0}),
    ('set_sequence_cover', {'frame': 1, 'clear': True}),
    ('set_sequence_cover', {'frame': -1}),
])
def test_sequence_metadata_tools_reject_invalid_values_without_http(tool, args):
    seen = {}
    def opener(request, timeout=None):
        if '/api/agent/events' not in request.full_url:
            seen['url'] = request.full_url
        return _Resp()
    result = HextileMcpServer(client=Client(base_url=BASE, opener=opener)).call_tool(tool, {'sequence_id': 'seq_test', **args})
    assert result.get('isError') and not seen


def test_set_sequence_cover_clear_uses_delete():
    seen = {}
    recorder = _recorder(seen, {'cover_rev': None})
    def opener(request, timeout=None):
        return _Resp() if '/api/agent/events' in request.full_url else recorder(request, timeout)
    server = HextileMcpServer(client=Client(base_url=BASE, opener=opener))
    result = server.call_tool('set_sequence_cover', {'sequence_id': 'seq_a', 'clear': True})
    assert not result.get('isError')
    assert seen['method'] == 'DELETE' and seen['url'].endswith('/api/sequences/seq_a/cover')


def test_sequence_tag_read_recovers_selected_ids_without_mutation():
    seen = {}
    assert _client(seen, {'tags': [{'tag_id': 'tag_a'}]}).get_sequence_tags('seq/a')['tags'][0]['tag_id'] == 'tag_a'
    assert seen['method'] == 'GET' and seen['url'].endswith('/api/sequences/seq%2Fa/tags')


def test_shader_render_export_mcp_tool_chain() -> None:
    server = HextileMcpServer(client=Client(opener=lambda *a, **k: None))
    listed = server.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    tools = {tool["name"]: tool for tool in listed["result"]["tools"]}
    assert {"preflight_shader_sequence", "render_shader_sequence", "get_shader_sequence"} <= tools.keys()
    assert {"preflight_shader_sequence_export", "export_shader_sequence", "control_shader_sequence"} <= tools.keys()
    body = {"shader_ref": {"origin": "project", "id": "aurora"},
            "project_context_witness": "project-witness", "working_revision": 2,
            "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64,
            "idempotency_key": "native-001", "name": "Aurora", "frame_rate": {"num": 24, "den": 1},
            "frame_count": 48, "start_time": {"num": "0", "den": "1"},
            "end_time": {"num": "2", "den": "1"}, "width": 2048, "height": 1024,
            "seed": 7, "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
            "publication_mode": "deferred"}
    for name in ("preflight_shader_sequence", "render_shader_sequence"):
        schema = tools[name]["inputSchema"]
        jsonschema.validate(body, schema)
        assert schema["additionalProperties"] is False
        # Preflight may first save automatic input updates; only get/preflight_export stay read-only.
        assert tools[name]["annotations"]["readOnlyHint"] is False
        for bad in ({**body, "folder_export": {"destination_folder": "C:\\private"}},
                    {**body, "publication_mode": "automatic"},
                    {**body, "seed": float("inf")}):
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(bad, schema)
    assert tools["get_shader_sequence"]["annotations"]["readOnlyHint"] is True
    assert tools["preflight_shader_sequence_export"]["annotations"]["readOnlyHint"] is True
    assert tools["export_shader_sequence"]["annotations"]["readOnlyHint"] is False
    assert tools["control_shader_sequence"]["annotations"]["readOnlyHint"] is False
    with pytest.raises(HextileClientError):
        Client().preflight_shader_sequence({**body, "frame_count": 49})
    dome = {**body, "width": 2048, "height": 2048,
            "output": {"projection": "fulldome_angular", "diameter": 2048,
                       "fov_deg": 360, "pan": 0, "tilt": 0, "roll": 0}}
    jsonschema.validate(dome, tools["render_shader_sequence"]["inputSchema"])
    for bad in ({**dome, "output": {**dome["output"], "fov_deg": 361}},
                {**body, "start_time": {"num": "1", "den": "2"}}):
        with pytest.raises(HextileClientError):
            Client().render_shader_sequence(bad)
    guide = (ROOT / "skills" / "360-hextile" / "references" / "recipes-detail.md").read_text(encoding="utf-8")
    import re
    example = json.loads(re.search(r"## Saved Shader native sequence.*?```json\n(.*?)\n```", guide, re.S).group(1))
    jsonschema.validate(example, tools["render_shader_sequence"]["inputSchema"])
    from test_tool_list_drift import _allow_app_mcp_sdk_import
    _allow_app_mcp_sdk_import()
    sys.path.insert(0, str(ROOT.parents[2] / "360-HEXTILE-APP"))
    from backend.api.routes.shaders_pkg.sequences import SequenceRequest
    example_request = SequenceRequest.model_validate(example)
    assert example_request.publication_mode is None and example_request.folder_export.format == 'JPG'

    seen: list[Any] = []
    sid = "seq_" + "a" * 32
    digest = "sha256:" + "c" * 64
    attempt = "attempt_" + "c" * 32
    run_id = "d" * 32
    folder = {"sequence_id": sid, "destination_folder": "C:\\Chosen\\Frames", "format": "PNG"}
    jsonschema.validate(folder, tools["preflight_shader_sequence_export"]["inputSchema"])
    jsonschema.validate({**folder, "transaction_fingerprint": digest},
                        tools["export_shader_sequence"]["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**folder, "format": "JPG"},
                            tools["preflight_shader_sequence_export"]["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**folder, "quality_if_jpg": 90},
                            tools["preflight_shader_sequence_export"]["inputSchema"])
    for invalid in ({**folder, "format": "JPG"}, {**folder, "quality_if_jpg": 80},
                    {**folder, "format": "GIF"}):
        with pytest.raises(HextileClientError):
            Client().preflight_shader_sequence_export(invalid)
    for action in ("stop", "resume", "cancel_export", "retry_export"):
        args = {"sequence_id": sid, "action": action}
        if action == "stop":
            args["run_id"] = run_id
        if action.endswith("export"):
            args["attempt_id"] = attempt
        jsonschema.validate(args, tools["control_shader_sequence"]["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"sequence_id": sid, "action": "retry_export"},
                            tools["control_shader_sequence"]["inputSchema"])
    with pytest.raises(HextileClientError):
        Client().control_shader_sequence({"sequence_id": sid, "action": "retry_export"})
    class Response:
        status = 200
        def __init__(self, payload: Any) -> None:
            self.payload = payload
        def read(self) -> bytes:
            return json.dumps(self.payload).encode()
        def __enter__(self):
            return self
        def __exit__(self, *_exc: object) -> None:
            return None
    def opener(req: Any, timeout=None):
        seen.append(req)
        if req.full_url.endswith("/export/preflight"):
            return Response({"sequence_id": sid, "attempt_id": attempt,
                             "transaction_fingerprint": digest, "status": "ready",
                             "destination_folder": "C:\\private\\frames"})
        if req.full_url.endswith("/preflight"):
            return Response({"sequence_id": sid, "status": "ready", "request_hash": digest,
                             "private_path": "C:\\secret\\frames"})
        if req.full_url.endswith("/export"):
            return Response({"sequence_id": sid, "attempt_id": attempt,
                             "transaction_fingerprint": digest, "status": "queued",
                             "destination_folder": "C:\\private\\frames"})
        if req.full_url.endswith(("/stop", "/resume", "/export/cancel", "/export/retry")):
            return Response({"sequence_id": sid, "status": "queued", "path": "C:\\private",
                             "folder_export": {"attempt_id": attempt, "status": "queued"}})
        if req.get_method() == "POST":
            return Response({"sequence_id": sid, "status": "queued", "request_hash": digest,
                             "recipe_hash": digest})
        return Response({"sequence_id": sid, "status": "completed", "request_hash": digest,
                         "frames_completed": 48, "frame_count": 48,
                         "shader_source": {"source": "secret formula", "path": "C:\\secret"},
                         "folder_export": {"destination_folder": "C:\\secret", "status": "completed",
                                           "frames_completed": 48},
                         "error": "C:\\secret", "publication_attempts": [{"attempt_id": "attempt_" + "b" * 32,
                             "status": "completed", "destination_folder": "C:\\secret"}]})
    transport = Client(base_url=BASE, opener=opener)
    assert transport.preflight_shader_sequence(body) == {"sequence_id": sid, "status": "ready", "request_hash": digest}
    assert transport.render_shader_sequence(body)["request_hash"] == digest
    status_result = transport.get_shader_sequence(sid)
    assert status_result["frames_completed"] == 48
    assert status_result["folder_export"] == {"status": "completed", "frames_completed": 48}
    assert "C:\\secret" not in json.dumps(status_result) and "formula" not in json.dumps(status_result)
    assert [req.get_method() for req in seen] == ["POST", "POST", "GET"]
    assert [req.full_url for req in seen] == [f"{BASE}/api/shaders/sequences/preflight",
                                              f"{BASE}/api/shaders/sequences",
                                              f"{BASE}/api/shaders/sequences/{sid}"]
    assert all(req.get_header("X-hextile-project-witness") == "project-witness" for req in seen[:2])
    assert all(json.loads(req.data) == body for req in seen[:2])
    assert transport.preflight_shader_sequence_export(folder) == {
        "sequence_id": sid, "attempt_id": attempt, "transaction_fingerprint": digest, "status": "ready"}
    assert transport.export_shader_sequence({**folder, "transaction_fingerprint": digest})["status"] == "queued"
    assert transport.control_shader_sequence({"sequence_id": sid, "action": "cancel_export",
                                              "attempt_id": attempt})["attempt_id"] == attempt
    assert [req.full_url.rsplit("/api", 1)[-1] for req in seen[-3:]] == [
        f"/shaders/sequences/{sid}/export/preflight", f"/shaders/sequences/{sid}/export",
        f"/shaders/sequences/{sid}/export/cancel"]
    assert json.loads(seen[-1].data) == {"attempt_id": attempt}
    for action, suffix in (("stop", "/stop"), ("resume", "/resume"),
                           ("retry_export", "/export/retry")):
        arguments = {"sequence_id": sid, "action": action}
        if action == "stop":
            arguments["run_id"] = run_id
        if action == "retry_export":
            arguments["attempt_id"] = attempt
        assert transport.control_shader_sequence(arguments)["action"] == action
        assert seen[-1].full_url.endswith(suffix)
    lost = Client(opener=lambda *_a, **_kw: (_ for _ in ()).throw(urllib.error.URLError(TimeoutError())))
    with pytest.raises(HextileClientError) as uncertain:
        lost.render_shader_sequence(body)
    assert uncertain.value.kind == "shader_sequence_outcome_unknown"
    with pytest.raises(HextileClientError) as uncertain_export:
        lost.export_shader_sequence({**folder, "transaction_fingerprint": digest})
    assert uncertain_export.value.kind == "shader_sequence_outcome_unknown"
    assert "Chosen" not in str(uncertain_export.value)
    for bad in ({"sequence_id": sid, "status": 17},
                {"sequence_id": sid},
                {"sequence_id": "seq_" + "f" * 32, "status": "queued"}):
        malformed = Client(opener=lambda *_a, _bad=bad, **_kw: Response(_bad))
        for action_args in ({"sequence_id": sid, "action": "stop", "run_id": run_id},
                            {"sequence_id": sid, "action": "retry_export", "attempt_id": attempt}):
            with pytest.raises(HextileClientError) as control_unknown:
                malformed.control_shader_sequence(action_args)
            assert control_unknown.value.kind == "shader_sequence_outcome_unknown"
            assert "GET" in str(control_unknown.value)
    for bad in ({"sequence_id": sid, "attempt_id": attempt,
                 "transaction_fingerprint": digest, "status": 17},
                {"sequence_id": sid, "attempt_id": attempt,
                 "transaction_fingerprint": digest},
                {"sequence_id": "seq_" + "f" * 32, "attempt_id": attempt,
                 "transaction_fingerprint": digest, "status": "queued"}):
        malformed = Client(opener=lambda *_a, _bad=bad, **_kw: Response(_bad))
        with pytest.raises(HextileClientError) as export_unknown:
            malformed.export_shader_sequence({**folder, "transaction_fingerprint": digest})
        assert export_unknown.value.kind == "shader_sequence_outcome_unknown"
        assert "GET" in str(export_unknown.value)
    missing = Client(opener=_http_error_opener(404, "C:\\private\\formula"))
    with pytest.raises(HextileClientError) as unknown:
        missing.get_shader_sequence(sid)
    assert unknown.value.kind == "shader_sequence_outcome_unknown"
    assert "private" not in str(unknown.value)
    def stale_opener(req: Any, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 422, "Unprocessable", {},
                                     io.BytesIO(b'{"detail":{"code":"stale_document_hash","source":"C:\\\\private"}}'))
    with pytest.raises(HextileClientError) as stale:
        Client(opener=stale_opener).preflight_shader_sequence(body)
    assert stale.value.receipt == {"code": "stale_document_hash"}
    assert "private" not in str(stale.value) and "private" not in json.dumps(stale.value.receipt)
    with pytest.raises(HextileClientError) as refused:
        Client(opener=stale_opener).render_shader_sequence(body)
    assert refused.value.kind == "http" and refused.value.status_code == 422
    assert refused.value.receipt == {"code": "stale_document_hash"}

    # A lost or malformed response must not expose transport text or replay a render.
    private = "C:\\private\\shader-formula"
    for name, args in (("preflight_shader_sequence", body),
                       ("render_shader_sequence", body),
                       ("get_shader_sequence", {"sequence_id": sid})):
        for failure in (http.client.BadStatusLine(private), RuntimeError(private)):
            calls: list[Any] = []
            def broken(req: Any, timeout=None):
                if "/api/shaders/sequences" in req.full_url:
                    calls.append(req)
                raise failure
            result = HextileMcpServer(client=Client(opener=broken)).call_tool(name, args)
            payload = json.loads(result["content"][0]["text"])
            assert result["isError"] is True
            assert "shader-formula" not in json.dumps(result) and "trace" not in payload
            assert len(calls) == 1
            assert payload["kind"] == ("shader_sequence_outcome_unknown" if name == "render_shader_sequence" else "other")

    class Interrupted(Response):
        def read(self) -> bytes:
            raise http.client.IncompleteRead(private.encode())
    for name, args in (("preflight_shader_sequence", body),
                       ("render_shader_sequence", body),
                       ("get_shader_sequence", {"sequence_id": sid})):
        result = HextileMcpServer(client=Client(opener=lambda *_a, **_k: Interrupted({}))).call_tool(name, args)
        payload = json.loads(result["content"][0]["text"])
        assert "shader-formula" not in json.dumps(result) and "trace" not in payload
        assert payload["kind"] == ("shader_sequence_outcome_unknown" if name == "render_shader_sequence" else "other")

    class UnexpectedClient:
        def preflight_shader_sequence(self, _args: Any) -> Any:
            raise RuntimeError(private)
        render_shader_sequence = preflight_shader_sequence
        get_shader_sequence = preflight_shader_sequence
    for name, args in (("preflight_shader_sequence", body),
                       ("render_shader_sequence", body),
                       ("get_shader_sequence", {"sequence_id": sid})):
        result = HextileMcpServer(client=UnexpectedClient()).call_tool(name, args)
        payload = json.loads(result["content"][0]["text"])
        assert "shader-formula" not in json.dumps(result) and "trace" not in payload
        assert payload["kind"] == ("shader_sequence_outcome_unknown" if name == "render_shader_sequence" else "other")

    for status in (500, 503):
        calls: list[Any] = []
        def admitted_then_error(req: Any, timeout=None):
            if "/api/shaders/sequences" in req.full_url:
                calls.append(req)
            if req.get_method() == "POST":
                raise urllib.error.HTTPError(req.full_url, status, private, {}, io.BytesIO(private.encode()))
            return Response({"sequence_id": sid, "status": "queued", "request_hash": digest})
        recovery_server = HextileMcpServer(client=Client(opener=admitted_then_error))
        result = recovery_server.call_tool("render_shader_sequence", body)
        payload = json.loads(result["content"][0]["text"])
        assert result["isError"] is True and payload["kind"] == "shader_sequence_outcome_unknown"
        assert payload["receipt"] == {"status": "unknown"}
        assert "GET" in payload["error"] and "request_hash" in payload["error"]
        assert "shader-formula" not in json.dumps(result) and "trace" not in payload
        assert [req.get_method() for req in calls] == ["POST"]
        recovered = recovery_server.call_tool("get_shader_sequence", {"sequence_id": sid})
        assert json.loads(recovered["content"][0]["text"])["request_hash"] == digest
        assert [req.get_method() for req in calls] == ["POST", "GET"]
        preflight = recovery_server.call_tool("preflight_shader_sequence", body)
        preflight_error = json.loads(preflight["content"][0]["text"])
        assert preflight_error["kind"] == "http" and preflight_error["status_code"] == status

    sdk_spec = importlib.util.find_spec("mcp")
    if sdk_spec is not None and sdk_spec.origin is not None:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        script = ("import sys; sys.path.insert(0, " + repr(str(MCP_DIR)) + "); "
                  "import hextile_mcp; original=hextile_mcp.HextileMcpServer; "
                  "hextile_mcp.HextileMcpServer=lambda: original(client=FakeClient(), child_token='test'); "
                  "raise SystemExit(hextile_mcp.main())")
        script = ("class FakeClient:\n"
                  "    def preflight_shader_sequence(self, args): return {'sequence_id':'" + sid + "','status':'ready','request_hash':'" + digest + "'}\n"
                  "    def render_shader_sequence(self, args): return {'sequence_id':'" + sid + "','status':'queued','request_hash':'" + digest + "'}\n"
                  "    def get_shader_sequence(self, sid, timeout=None): return {'sequence_id':sid,'status':'completed','frames_completed':48}\n"
                  "    def control_shader_sequence(self, args): return {'sequence_id':args['sequence_id'],'action':args['action'],'status':'queued'}\n"
                  "    def preflight_shader_sequence_export(self, args): return {'sequence_id':args['sequence_id'],'attempt_id':'" + attempt + "','transaction_fingerprint':'" + digest + "','status':'ready'}\n"
                  "    def export_shader_sequence(self, args): return {'sequence_id':args['sequence_id'],'attempt_id':'" + attempt + "','transaction_fingerprint':'" + digest + "','status':'queued'}\n"
                  + script)
        async def exercise_sdk() -> None:
            params = StdioServerParameters(command=sys.executable, args=["-c", script])
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    catalog = await session.list_tools()
                    assert {"preflight_shader_sequence", "render_shader_sequence", "get_shader_sequence",
                            "control_shader_sequence", "preflight_shader_sequence_export",
                            "export_shader_sequence"} <= {tool.name for tool in catalog.tools}
                    for name, args in (("preflight_shader_sequence", body), ("render_shader_sequence", body),
                                       ("get_shader_sequence", {"sequence_id": sid}),
                                       ("control_shader_sequence", {"sequence_id": sid, "action": "stop", "run_id": run_id}),
                                       ("preflight_shader_sequence_export", folder),
                                       ("export_shader_sequence", {**folder, "transaction_fingerprint": digest})):
                        result = await session.call_tool(name, args)
                        assert result.isError is False
                        assert json.loads(result.content[0].text)["sequence_id"] == sid
        asyncio.run(exercise_sdk())


@pytest.mark.parametrize('capture_id', [None, '7e720fa5-192b-47da-a705-ab3b5ddc979e'])
@pytest.mark.parametrize('processing', [None, 'auto', 'cpu'])
def test_native_shader_direct_inspect_continue_and_observed_stop(capture_id, processing) -> None:
    tools = {tool["name"]: tool for tool in HextileMcpServer(client=Client()).handle_rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]}
    digest = "sha256:" + "a" * 64
    sequence_id = "seq_" + "b" * 32
    run_id = "c" * 32
    folder = {"destination_folder": "C:\\chosen\\native", "format": "JPG", "quality_if_jpg": 91}
    request = {"shader_ref": {"origin": "project", "id": "aurora"},
               "project_context_witness": "project-witness", "working_revision": 2,
               "document_hash": digest, "source_hash": digest,
               "idempotency_key": "direct-1", "name": "Aurora",
               "frame_rate": {"num": 24, "den": 1}, "frame_count": 24,
               "start_time": {"num": "0", "den": "1"}, "end_time": {"num": "1", "den": "1"},
               "width": 2048, "height": 1024, "seed": 7, "supersampling": 1.25,
               "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
               "folder_export": folder}
    if capture_id is not None:
        request['input_capture_id'] = capture_id
    if processing is not None:
        request['raster_policy'] = {'profile': 'shader-raster-policy/1', 'processing': processing}
        from hextile_client import validate_shader_sequence_request
        for level in (0, 6):
            png = {**request, 'folder_export': {**folder, 'format': 'PNG', 'quality_if_jpg': None},
                   'raster_policy': {**request['raster_policy'], 'png_compress_level': level}}
            jsonschema.validate(png, tools['render_shader_sequence']['inputSchema'])
            validate_shader_sequence_request(png)
        for invalid in (None, {**request['raster_policy'], 'png_compress_level': 0},
                        {**request['raster_policy'], 'processing': True}):
            with pytest.raises(HextileClientError):
                validate_shader_sequence_request({**request, 'raster_policy': invalid})
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate({**request, 'raster_policy': invalid}, tools['render_shader_sequence']['inputSchema'])
        with pytest.raises(HextileClientError):
            validate_shader_sequence_request({**request, 'folder_export': None, 'publication_mode': 'deferred'})
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**request, 'input_sample': {}}, tools['render_shader_sequence']['inputSchema'])
    jsonschema.validate(request, tools["render_shader_sequence"]["inputSchema"])
    jsonschema.validate({"request": request}, tools["inspect_shader_sequence_output"]["inputSchema"])
    control = {"sequence_id": sequence_id, "action": "continue", "request": request,
               "inspection_fingerprint": digest}
    jsonschema.validate(control, tools["control_shader_sequence"]["inputSchema"])
    seen: list[Any] = []
    def opener(req: Any, timeout=None):
        seen.append(req)
        if req.full_url.endswith("/capabilities"):
            return _Resp({"native_render": {"contract": "native-render/1", "sequences": {'shader': {
                'input_snapshot': {'contract': 'shader-sequence-input/1'}}}, "stills": {},
                'shader_raster_policy': {'profile': 'shader-raster-policy/1'}}})
        if req.full_url.endswith("/inspect"):
            return _Resp({"status": "unfinished", "sequence_id": sequence_id,
                          "producer": "shader", "render_identity": digest, "recipe_hash": digest,
                          "destination_folder": folder["destination_folder"], "format": "JPG",
                          "quality_if_jpg": 91, "frames_completed": 7, "frame_count": 24,
                          "native_status": "incomplete", "publication_state": "direct",
                          "inspection_fingerprint": digest, "ownership_live": False})
        if req.full_url.endswith("/continue"):
            return _Resp({"sequence_id": sequence_id, "status": "queued", "run_id": run_id})
        if req.full_url.endswith("/stop"):
            return _Resp({"sequence_id": sequence_id, "status": "processing"})
        if req.get_method() == "GET":
            return _Resp({"sequence_id": sequence_id, "status": "processing",
                          "frames_completed": 7, "frame_count": 24, "ownership_live": True,
                          "render_observation": {"run_id": run_id, "revision": 3,
                                                 "phase": "checking", "checked_count": 2,
                                                 "check_total": 7, "verified_cursor": 0,
                                                 "durations_ms": [120], "sample_count": 1},
                          "continuation_receipt": {"key": request["idempotency_key"],
                                                   "request_hash": digest,
                                                   "inspection_fingerprint": digest, "run_id": run_id},
                          "accepted_settings": {"supersampling": 1.25, "frame_count": 24,
                                                "selected_resource_frames": [{"private": "resource"}]}})
        raise AssertionError(req.full_url)
    client = Client(base_url=BASE, opener=opener)
    inspected = client.inspect_shader_sequence_output({"request": request})
    assert inspected["inspection_fingerprint"] == digest
    assert "destination_folder" not in inspected
    accepted = client.control_shader_sequence(control)
    assert json.loads(seen[-1].data)['request'] == request
    assert accepted["run_id"] == run_id
    detail = client.get_shader_sequence(sequence_id)
    assert detail["frames_completed"] == 7
    assert detail["render_observation"]["verified_cursor"] == 0
    assert detail["render_observation"]["checked_count"] == 2
    assert detail["continuation_receipt"]["run_id"] == run_id
    assert detail["accepted_settings"] == {"supersampling": 1.25, "frame_count": 24}
    assert client.control_shader_sequence({"sequence_id": sequence_id, "action": "stop",
                                           "run_id": run_id})["run_id"] == run_id
    assert json.loads(seen[-1].data) == {"run_id": run_id}
    assert any(req.get_header("X-hextile-project-witness") == "project-witness"
               for req in seen if req.full_url.endswith(("/inspect", "/continue")))
    assert folder["destination_folder"] not in json.dumps(inspected)


def test_native_saved_frame_estimate_projection_drops_untrusted_fields():
    from hextile_client import _native_sequence_fields
    estimate = {"profile": "shader-render-estimate/1", "basis": "saved_frames", "approximate": True,
                "frame_count": 24, "remaining_frames": 17, "total_ms": 26000,
                "remaining_ms": 17000, "sample_count": 7, "includes_output": True}
    data = {"producer": "shader", "render_estimate": estimate}
    assert _native_sequence_fields(data)["render_estimate"] == estimate
    for patch in ({"total_ms": float("inf")}, {"remaining_frames": 25}, {"sample_count": True},
                  {"private_lease": "hidden"}, {"basis": "preview"}):
        assert _native_sequence_fields({**data, "render_estimate": {**estimate, **patch}})["render_estimate"] is None
    assert _native_sequence_fields({**data, "render_estimate": None})["render_estimate"] is None
    assert "render_estimate" not in _native_sequence_fields({"producer": "shader"})


def _companion_status(**patch: Any) -> dict[str, Any]:
    row = {"state": "partial", "error": "companion_conflict", "revision": 3,
           "closure_sha256": "a" * 64, "destination": "C:\\renders\\chosen",
           "files": [{"name": "soundtrack-track_" + "0123456789abcdef01234567" + ".wav",
                      "published": True, "sha256": "b" * 64, "size": 44},
                     {"name": "timing.json", "published": False, "sha256": "c" * 64, "size": 128}],
           "attempt_id": "attempt_" + "d" * 32, "frames_complete": True, "retry_allowed": True,
           "publishing": False}
    row.update(patch)
    return row


def test_get_shader_sequence_projects_frozen_audio_companions_and_large_estimate() -> None:
    sid = "seq_" + "e" * 32
    estimate = {"profile": "shader-render-estimate/1", "basis": "saved_frames", "approximate": True,
                "frame_count": 54000, "remaining_frames": 0, "total_ms": 5_400_000,
                "remaining_ms": 0, "sample_count": 3, "includes_output": True}
    payload = {"sequence_id": sid, "status": "completed", "producer": "shader",
               "companions": _companion_status(), "render_estimate": estimate}
    seen: dict[str, Any] = {}
    detail = _client(seen, payload).get_shader_sequence(sid)
    assert seen["url"] == f"{BASE}/api/shaders/sequences/{sid}"
    assert detail["companions"] == _companion_status()
    # The exact frozen artifact identity and the admitted destination survive for retry_companions.
    assert detail["companions"]["closure_sha256"] == "a" * 64
    assert detail["companions"]["destination"] == "C:\\renders\\chosen"
    assert detail["companions"]["files"][1] == {"name": "timing.json", "published": False,
                                                "sha256": "c" * 64, "size": 128}
    assert detail["render_estimate"]["frame_count"] == 54000


@pytest.mark.parametrize("patch", [
    {"state": "publishing"},
    {"retry_allowed": "yes"},
    {"destination": "relative/chosen"},
    {"closure_sha256": "sha256:" + "a" * 64},
    {"attempt_id": "d" * 32},
    {"files": [{"name": "C:/private.wav", "published": True}]},
    {"files": [{"name": "timing.json", "published": True, "size": 0}]},
    {"private_key": "drop"},
])
def test_get_shader_sequence_drops_malformed_companion_projection(patch) -> None:
    sid = "seq_" + "e" * 32
    payload = {"sequence_id": sid, "status": "completed", "producer": "shader",
               "companions": {**_companion_status(), **patch}}
    assert "companions" not in _client({}, payload).get_shader_sequence(sid)


def test_output_job_receipt_projects_companion_delivery() -> None:
    from hextile_client import _shader_output_receipt

    args = {"request_id": "11111111-1111-4111-8111-111111111111", "profile": "png-master/1",
            "shader": {"origin": "user", "shaderId": "known"}, "project_context_witness": "w"}
    result = {"request_id": args["request_id"], "profile": "png-master/1", "state": "processing",
              "job": {"id": "a" * 32, "shader_ref": args["shader"], "state": "processing",
                      "progress": 0.5, "output_identity": None},
              "companions": _companion_status()}
    assert _shader_output_receipt("get_job", args, result)["companions"] == _companion_status()
    with pytest.raises(HextileClientError):
        _shader_output_receipt("get_job", args,
                               {**result, "companions": {**_companion_status(), "state": "publishing"}})


def test_control_shader_sequence_retry_companions_maps_the_native_route() -> None:
    sid = "seq_" + "f" * 32
    body = {"sequence_id": sid, "action": "retry_companions", "closure_sha256": "a" * 64,
            "receipt_revision": 3, "attempt_id": None, "destination": "C:\\renders\\chosen"}
    seen: dict[str, Any] = {}
    companions = _companion_status(state="ready", error=None, retry_allowed=False)
    result = _client(seen, {"sequence_id": sid, "companions": companions}).control_shader_sequence(body)
    assert seen["method"] == "POST"
    assert seen["url"] == f"{BASE}/api/shaders/sequences/{sid}/companions/retry"
    assert json.loads(seen["data"]) == {"intent": "companions_only", "closure_sha256": "a" * 64,
                                        "receipt_revision": 3, "attempt_id": None,
                                        "destination": "C:\\renders\\chosen"}
    assert result == {"sequence_id": sid, "action": "retry_companions", "companions": companions}


@pytest.mark.parametrize("code,step", [
    ("companion_retry_stale", "Read get_shader_sequence again before retrying the soundtrack files."),
    ("frozen_identity", "Read get_shader_sequence again; use start_over if it persists."),
])
def test_control_shader_sequence_retry_companions_refusal_keeps_typed_guidance(code, step) -> None:
    sid = "seq_" + "f" * 32
    body = {"sequence_id": sid, "action": "retry_companions", "closure_sha256": "a" * 64,
            "receipt_revision": 0, "attempt_id": None, "destination": "/renders/chosen"}

    def opener(req, timeout=None):
        raise urllib.error.HTTPError(url=req.full_url, code=409, msg="Conflict", hdrs=None,
                                     fp=io.BytesIO(json.dumps({"detail": {"code": code}}).encode()))

    with pytest.raises(HextileClientError) as error:
        Client(base_url=BASE, opener=opener).control_shader_sequence(body)
    assert error.value.status_code == 409
    assert error.value.receipt["code"] == code
    assert error.value.receipt["next_step"] == step


def test_sequence_refusal_codes_stay_out_of_render_diagnostic_causes() -> None:
    from hextile_client import _shader_render_diagnostic

    diagnostic = {"cause": "storage_no_space", "phase": "publishing", "terminal": True,
                  "output": {"published": None, "verified": None, "basis": "unknown"},
                  "message": "native", "next_action": {}}
    assert _shader_render_diagnostic(diagnostic) is not None
    assert _shader_render_diagnostic({**diagnostic, "cause": "companion_collision"}) is None


def test_get_shader_sequence_video_encode_failure_guides_retry_encode() -> None:
    """A failed MP4 after complete frames is a video encode failure, not a publish failure."""
    sid = "seq_" + "e" * 32
    payload = {
        "sequence_id": sid, "status": "completed",
        "video_output": {"status": "failed", "encode_id": "enc_" + "c" * 32,
                         "reason": "soundtrack_sync_mismatch"},
        "diagnostic": {"cause": "video_encode_failed", "phase": "publishing",
                       "terminal": True,
                       "output": {"published": None, "verified": None, "basis": "unknown"},
                       "message": "native", "next_action": {}},
    }
    detail = _client({}, payload).get_shader_sequence(sid)
    assert detail["video_output"]["status"] == "failed"
    diagnostic = detail["diagnostic"]
    assert diagnostic["cause"] == "video_encode_failed"
    assert diagnostic["message"] == "Frames complete · MP4 not created"
    assert diagnostic["next_action"]["kind"] == "retry_encode"
    assert "control_shader_sequence" in diagnostic["next_action"]["message"]
    assert "retry_encode" in diagnostic["next_action"]["message"]
    assert "frames are kept" in diagnostic["next_action"]["message"]


def test_get_shader_sequence_reframe_projects_video_fields() -> None:
    """Reframe MP4 status carries video_output, cancel_allowed and the encode diagnostic like other projections."""
    sid = "seq_" + "f" * 32
    payload = {
        "sequence_id": sid, "status": "completed",
        "output": {"projection": "reframe", "camera_id": "b", "width": 2, "height": 4, "fit": "keep_fov"},
        "video_output": {"status": "failed", "encode_id": "enc_" + "c" * 32},
        "cancel_allowed": False,
        "diagnostic": {"cause": "video_encode_failed", "phase": "publishing", "terminal": True,
                       "output": {"published": None, "verified": None, "basis": "unknown"},
                       "message": "native", "next_action": {}},
    }
    detail = _client({}, payload).get_shader_sequence(sid)
    assert detail["output"] == payload["output"]
    assert {"video_output", "cancel_allowed", "diagnostic"} <= detail.keys()
    assert detail["video_output"]["status"] == "failed"
    assert detail["diagnostic"]["cause"] == "video_encode_failed"


def test_get_shader_sequence_accepted_settings_keep_the_request_shaped_video_intent() -> None:
    """accepted_settings.video survives closed, so the original MP4 request can be rebuilt."""
    sid = "seq_" + "e" * 32
    intent = {"codec": None, "encoder": "auto", "rate_control": "quality", "quality": {"preset": "high", "value": None},
              "loops": 2, "advanced": {"depth": "8bit", "speed": "balanced", "keyframe_interval_s": 1,
                                       "audio_kbps": 256, "soundtrack_limiter": True},
              "format": "MP4", "keep_frames": False, "include_soundtrack": None}
    payload = {"sequence_id": sid, "producer": "shader", "status": "completed",
               "folder_export": {"format": "JPG", "quality_if_jpg": 100},
               "accepted_settings": {"width": 1080, "height": 1920, "video": intent}}
    detail = _client({}, payload).get_shader_sequence(sid)
    assert detail["accepted_settings"]["video"] == intent
    for bad in ({**intent, "encoder_name": "libx264"}, {**intent, "format": "MOV"}):
        payload["accepted_settings"]["video"] = bad
        assert "video" not in _client({}, payload).get_shader_sequence(sid)["accepted_settings"]


@pytest.mark.parametrize("bad", [
    {"missing": "receipt_revision"},
    {"closure_sha256": "not-hex"},
    {"receipt_revision": -1},
    {"receipt_revision": True},
    {"attempt_id": "d" * 32},
    {"destination": "relative/chosen"},
    {"unknown": True},
])
def test_control_shader_sequence_retry_companions_bad_arguments(bad) -> None:
    sid = "seq_" + "a" * 32
    valid = {"sequence_id": sid, "action": "retry_companions", "closure_sha256": "a" * 64,
             "receipt_revision": 0, "attempt_id": None, "destination": "/renders/chosen"}
    args = dict(valid)
    if "missing" in bad:
        args.pop(bad["missing"])
    else:
        args.update(bad)
    calls: list[str] = []
    def opener(req, timeout=None):
        calls.append(req.full_url)
        return _Resp()

    result = HextileMcpServer(client=Client(base_url=BASE, opener=opener)).call_tool(
        "control_shader_sequence", args)
    assert result["isError"]
    payload = json.loads(result["content"][0]["text"])
    assert payload["code"] == "invalid_arguments" and payload["next_step"]
    assert not any(url.endswith("/companions/retry") for url in calls)


def _scope_body(**extra: Any) -> dict[str, Any]:
    return {"shader_ref": {"origin": "user", "id": "aurora"},
            "project_context_witness": "w", "working_revision": 1,
            "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64,
            "idempotency_key": "one", "name": "Scope", "width": 8, "height": 4, "seed": 1,
            "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
            "folder_export": {"destination_folder": "/tmp/scope", "format": "PNG", "quality_if_jpg": None},
            **extra}


def test_scoped_shader_render_requests_validate_scope_and_timing_exclusivity() -> None:
    from hextile_client import validate_shader_sequence_request
    base = _scope_body()
    validate_shader_sequence_request(base)
    validate_shader_sequence_request({**base, "scope": "whole"})
    validate_shader_sequence_request({**base, "scope": "selected", "timeline_id": "tl_rise"})
    validate_shader_sequence_request({**base, "frame_rate": {"num": 24, "den": 1}, "frame_count": 48})
    for bad in ({**base, "scope": "whole", "frame_count": 48},
                {**base, "scope": "selected", "start_time": {"num": "0", "den": "1"}},
                {**base, "scope": "other"}, {**base, "frame_count": 1},
                {**base, "timeline_id": ""}):
        with pytest.raises(HextileClientError):
            validate_shader_sequence_request(bad)


def test_preflight_projects_scope_timeline_and_resolved_schedule() -> None:
    sid = "seq_" + "a" * 32
    schedule = {"start_time": {"num": "1", "den": "1"}, "end_time": {"num": "2", "den": "1"},
                "frame_rate": {"num": 24, "den": 1}, "frame_count": 24}
    payload = {"sequence_id": sid, "status": "ready", "request_hash": "sha256:" + "c" * 64,
               "scope": "selected", "timeline_id": "tl_rise", "schedule": schedule}
    seen: dict[str, Any] = {}
    body = _scope_body(scope="selected", timeline_id="tl_rise")
    client = _client(seen, payload)
    client._require_native_render = lambda **_kwargs: None
    result = client.preflight_shader_sequence(body)
    assert result["scope"] == "selected" and result["timeline_id"] == "tl_rise"
    assert result["schedule"] == schedule
    sent = json.loads(seen["data"])
    assert sent["scope"] == "selected" and sent["timeline_id"] == "tl_rise" and "frame_count" not in sent
    bad = {**payload, "schedule": {**schedule, "frame_count": 0}}
    bad_client = _client({}, bad)
    bad_client._require_native_render = lambda **_kwargs: None
    with pytest.raises(HextileClientError):
        bad_client.preflight_shader_sequence(body)


def test_native_render_new_semantics_require_advertised_contract() -> None:
    body = {"shader_ref": {"origin": "user", "id": "known"},
            "project_context_witness": "w", "working_revision": 1,
            "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64,
            "idempotency_key": "one", "name": "One", "frame_rate": {"num": 1, "den": 1},
            "frame_count": 1, "start_time": {"num": "0", "den": "1"},
            "end_time": {"num": "1", "den": "1"}, "width": 1024, "height": 512,
            "seed": 0, "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
            "folder_export": {"destination_folder": "/chosen", "format": "PNG"}}
    seen: list[str] = []
    def old_peer(req: Any, timeout=None):
        seen.append(req.full_url)
        return _Resp({"capabilities": []})
    client = Client(base_url=BASE, opener=old_peer)
    with pytest.raises(HextileClientError) as error:
        client.render_shader_sequence(body)
    assert error.value.status_code == 501
    assert seen == [f"{BASE}/api/workflows/capabilities"]
    capture = {"producer": "mounted_shader_writer", "requires_finished_frame": True,
               "caller_supplied_packets": False, "allow_unpreviewed_revision": True}
    native = {"contract": "native-render/1", "sequences": {}, "stills": {},
              "still_capture": capture}
    assert _client({}, {"native_render": native}).get_capabilities()["native_render"]["still_capture"] == capture


def test_sequence_frame_page_is_bounded_and_redacts_private_data():
    seen = {}
    client = _client(seen, {'page': 1, 'page_size': 2, 'total_frames': 2, 'total_pages': 1,
                            'frames': [{'index': 0, 'status': 'completed', 'output_file': 'output/a.png',
                                        'source_file': 'C:/private/a.png', 'content_sha256': 'secret'},
                                       {'index': 1, 'status': 'failed', 'error_message': 'C:/private'}]})
    result = client.list_sequence_frames('seq_a', page_size=2)
    assert result['frames'] == [{'index': 0, 'status': 'completed',
                                'output_handle': '/api/sequences/seq_a/frame-output/0'},
                               {'index': 1, 'status': 'failed'}]
    assert seen['url'].endswith('/api/sequences/seq_a/frames?page=1&page_size=2')
    for page, size in ((0, 2), (1, 101), (True, 2)):
        with pytest.raises(HextileClientError):
            client.list_sequence_frames('seq_a', page, size)
    response = HextileMcpServer(client=client).handle_rpc(
        {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}})
    tools = {tool['name']: tool for tool in response['result']['tools']}
    jsonschema.validate({'sequence_id': 'seq_a', 'page_size': 100}, tools['list_sequence_frames']['inputSchema'])


def test_bounded_sequence_summary_and_run_controls():
    seen = {}
    sid, run_id = 'seq_' + 'a' * 32, 'b' * 32
    client = _client(seen, {'sequence_id': sid, 'status': 'processing', 'run_id': run_id,
                            'source_folder': 'C:/private', 'frames': [{'source_file': 'secret'}],
                            'frame_rate': {'num': 30000, 'den': 1001, 'hash': 'private'}})
    summary = client.get_sequence_summary(sid)
    assert summary == {'sequence_id': sid, 'status': 'processing', 'run_id': run_id,
                       'frame_rate': {'num': 30000, 'den': 1001}}
    assert seen['url'].endswith(f'/{sid}?include_frames=false')
    for action, method in (('resume', client.resume_sequence), ('retry-failed', client.retry_sequence_failed_frames),
                           ('stop', client.stop_sequence)):
        method(sid, run_id)
        assert seen['url'].endswith(f'/{sid}/{action}') and json.loads(seen['data']) == {'run_id': run_id}
    with pytest.raises(HextileClientError):
        client.resume_sequence(sid, 'stale')


def test_only_derived_summary_and_run_fenced_stop_bypass_disabled_gate():
    class DisabledClient:
        _opener = None
        def request_json(self, *args, **kwargs):
            return {'enabled': False}
        def get_sequence_summary(self, sid):
            return {'sequence_id': sid, 'status': 'processing'}
        def stop_sequence(self, sid, run_id=None):
            return {'sequence_id': sid, 'status': 'cancelled'}
    server = HextileMcpServer(client=DisabledClient())
    sid, run_id = 'seq_' + 'a' * 32, 'b' * 32
    for name, args in [('get_sequence', {'sequence_id': sid}),
                       ('stop_sequence', {'sequence_id': sid, 'run_id': run_id})]:
        assert not server.call_tool(name, args).get('isError', False)
    for name, args in [('get_sequence', {'sequence_id': 'seq_legacy'}),
                       ('stop_sequence', {'sequence_id': sid}),
                       ('resume_sequence', {'sequence_id': sid, 'run_id': run_id}),
                       ('list_sequence_frames', {'sequence_id': sid})]:
        assert server.call_tool(name, args)['isError']


def test_sequence_upscale_admission_recovery_and_unsupported_peer():
    import uuid
    request_id = str(uuid.uuid4())
    sid = 'seq_' + uuid.UUID(request_id).hex
    seen = []
    def opener(req, timeout=None):
        seen.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None))
        if req.full_url.endswith('/capabilities'):
            return _Resp({'sequence_upscale': {'version': 1, 'scope_witness_version': 1, 'scales': [2, 4]}})
        if '/upscale-requests/' in req.full_url:
            return _Resp({'request_id': request_id, 'state': 'accepted', 'sequence_id': sid,
                          'project': 'C:/private', 'request_hash': 'private'})
        if req.get_method() == 'GET':
            return _Resp({'eligible': True, 'scope_witness': 'c' * 64, 'frame_count': 2, 'frame_rate': {'num': 30000, 'den': 1001},
                          'scales': [{'scale_factor': 2, 'width': 20, 'height': 10, 'eligible': True}],
                          'source_path': 'C:/private'})
        return _Resp({'sequence_id': sid, 'source_path': 'C:/private', 'scale_factor': 2, 'run_id': 'a' * 32, 'frame_rate': {'num': 30000, 'den': 1001}})
    client = Client(base_url=BASE, opener=opener)
    assert client.inspect_sequence_upscale('seq_source')['frame_rate'] == {'num': 30000, 'den': 1001}
    assert client.upscale_sequence('seq_source', request_id, 'C:/private', 2) == {'request_id': request_id, 'sequence_id': sid, 'scale_factor': 2, 'run_id': 'a' * 32, 'frame_rate': {'num': 30000, 'den': 1001}}
    assert client.get_sequence_upscale_request(request_id) == {'request_id': request_id, 'state': 'accepted', 'sequence_id': sid}
    assert seen[-2][2] == {'request_id': request_id, 'project': 'C:/private', 'scale_factor': 2}
    with pytest.raises(HextileClientError) as exc:
        _client({}, {}).inspect_sequence_upscale('seq_source')
    assert exc.value.status_code == 501


def test_upscale_lost_reply_retains_original_request_and_safe_status():
    import uuid
    request_id = str(uuid.uuid4())
    sid = 'seq_' + uuid.UUID(request_id).hex
    def opener(req, timeout=None):
        if req.full_url.endswith('/capabilities'):
            return _Resp({'sequence_upscale': {'version': 1}})
        if req.get_method() == 'POST':
            raise urllib.error.URLError('lost')
        if '/upscale-requests/' in req.full_url:
            return _Resp({'request_id': request_id, 'state': 'accepted', 'sequence_id': sid})
        return _Resp({'sequence_id': sid, 'status': 'processing',
                      'derivation': {'operation': 'upscale', 'source_sequence_id': 'seq_source',
                                     'source_name': 'Source', 'scale': 2, 'scale_factor': 2, 'model': 'realesrgan-x4plus',
                                     'execution_mode': 'raw', 'source_manifest_digest': 'private'},
                      'upscale': {'run_id': 'b' * 32, 'revision': 3, 'phase': 'saving',
                                  'latest_frame': 1, 'secret': 'private'}})
    client = Client(base_url=BASE, opener=opener)
    with pytest.raises(HextileClientError) as exc:
        client.upscale_sequence('seq_source', request_id, None, 2)
    assert exc.value.kind == 'sequence_upscale_outcome_unknown' and exc.value.receipt == {'request_id': request_id}
    assert client.get_sequence_upscale_request(request_id)['sequence_id'] == sid
    status = client.get_sequence_summary(sid)
    assert status['derivation'] == {'operation': 'upscale', 'source_sequence_id': 'seq_source', 'source_name': 'Source', 'scale': 2,
                                    'scale_factor': 2, 'model': 'realesrgan-x4plus', 'execution_mode': 'raw'}
    assert status['upscale'] == {'run_id': 'b' * 32, 'revision': 3, 'phase': 'saving', 'latest_frame': 1}


def test_upscale_original_receipt_distinguishes_unknown_and_preserves_public_run():
    import uuid
    request_id = str(uuid.uuid4())
    sid = 'seq_' + uuid.UUID(request_id).hex
    def missing(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 404, 'not found', None,
            io.BytesIO(json.dumps({'detail': {'code': 'unknown_request', 'state': 'unknown'}}).encode()))
    client = Client(base_url=BASE, opener=missing)
    assert client.get_sequence_upscale_request(request_id) == {'request_id': request_id, 'state': 'unknown'}
    with pytest.raises(HextileClientError):
        Client(base_url=BASE, opener=_http_error_opener(404, 'other')).get_sequence_upscale_request(request_id)
    client = _client({}, {'request_id': request_id, 'state': 'accepted', 'sequence_id': sid,
                          'run_id': 'a' * 32, 'scale_factor': 4, 'phase': 'partial', 'revision': 5,
                          'settled': True, 'stopping': False, 'frames_completed': 9, 'latest_frame': 8,
                          'source_manifest_digest': 'private', 'project': 'C:/private'})
    assert client.get_sequence_upscale_request(request_id) == {
        'request_id': request_id, 'state': 'accepted', 'sequence_id': sid, 'run_id': 'a' * 32,
        'scale_factor': 4, 'phase': 'partial', 'revision': 5, 'settled': True,
        'stopping': False, 'frames_completed': 9, 'latest_frame': 8}
    with pytest.raises(HextileClientError):
        client.upscale_sequence('seq_source', request_id, None, 2, 'x' * 121)


def test_upscale_receipt_requires_original_deterministic_child():
    import uuid
    request_id = str(uuid.uuid4())
    for state in ('reserved', 'interrupted', 'accepted'):
        for child in (None, 'seq_' + 'f' * 32):
            client = _client({}, {'request_id': request_id, 'state': state, 'sequence_id': child})
            with pytest.raises(HextileClientError):
                client.get_sequence_upscale_request(request_id)
    client = _client({}, {'request_id': request_id, 'state': 'removed'})
    assert client.get_sequence_upscale_request(request_id) == {'request_id': request_id, 'state': 'removed'}


def test_upscale_post_invalid_json_preserves_original_request():
    import uuid
    request_id = str(uuid.uuid4())
    class BadResponse(_Resp):
        def read(self, size=-1):
            return b'{"private":"C:/secret"'
    def opener(req, timeout=None):
        return _Resp({'sequence_upscale': {'version': 1}}) if req.full_url.endswith('/capabilities') else BadResponse()
    with pytest.raises(HextileClientError) as exc:
        Client(base_url=BASE, opener=opener).upscale_sequence('seq_source', request_id, None, 2)
    assert exc.value.kind == 'sequence_upscale_outcome_unknown'
    assert exc.value.receipt == {'request_id': request_id}
    assert 'secret' not in str(exc.value)


def test_sequence_reads_and_controls_redact_private_http_errors():
    def opener(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 409, 'conflict', None, io.BytesIO(
            b'{"detail":{"code":"storage_unavailable","metadata_path":"C:/private/secret"}}'))
    client = Client(base_url=BASE, opener=opener)
    for operation in (lambda: client.get_sequence_summary('seq_a'),
                      lambda: client.list_sequence_frames('seq_a'),
                      lambda: client.resume_sequence('seq_a', 'a' * 32)):
        with pytest.raises(HextileClientError) as exc:
            operation()
        assert exc.value.status_code == 409 and exc.value.receipt == {'code': 'storage_unavailable'}
        assert 'private' not in str(exc.value) and exc.value.body is None


def test_sequence_list_preserves_public_derived_and_legacy_metadata():
    sid = 'seq_' + 'a' * 32
    client = _client({}, [{'sequence_id': sid, 'status': 'processing', 'frame_rate': {'num': 30000, 'den': 1001},
                           'tags': ['tag_a'], 'is_favorite': True, 'sequence_type_id': 'legacy',
                           'derivation': {'operation': 'upscale', 'source_sequence_id': 'seq_parent',
                                          'scale_factor': 2, 'model': 'realesrgan-x4plus',
                                          'execution_mode': 'raw', 'source_manifest_digest': 'private'},
                           'upscale': {'run_id': 'b' * 32, 'revision': 1, 'phase': 'saving'},
                           'source_available': True, 'metadata_path': 'C:/private'}])
    result = HextileMcpServer(client=client).call_tool('list_sequences', {})
    payload = json.loads(result['content'][0]['text'])[0]
    assert payload['frame_rate'] == {'num': 30000, 'den': 1001}
    assert payload['tags'] == ['tag_a'] and payload['is_favorite'] is True and payload['sequence_type_id'] == 'legacy'
    assert payload['derivation']['source_sequence_id'] == 'seq_parent' and payload['upscale']['revision'] == 1
    assert payload['source_available'] is True and 'private' not in json.dumps(payload)


def test_upscale_scope_discovery_and_create_never_exposes_project_locator():
    import uuid
    request_id = str(uuid.uuid4())
    sid = 'seq_' + uuid.UUID(request_id).hex
    token = 'a' * 64
    seen = []
    def opener(req, timeout=None):
        seen.append((req.full_url, json.loads(req.data) if req.data else None))
        if req.full_url.endswith('/capabilities'):
            return _Resp({'sequence_upscale': {'version': 1, 'scope_witness_version': 1}})
        if req.get_method() == 'GET':
            return _Resp({'eligible': True, 'scope_witness': token, 'project': 'C:/private'})
        return _Resp({'sequence_id': sid, 'project': 'C:/private'})
    client = Client(base_url=BASE, opener=opener)
    inspected = client.inspect_sequence_upscale('seq_source')
    assert inspected == {'eligible': True, 'scope_witness': token}
    assert client.upscale_sequence('seq_source', request_id, None, 2, scope_witness=token)['sequence_id'] == sid
    assert seen[-1][1] == {'request_id': request_id, 'scale_factor': 2, 'scope_witness': token}
    server = HextileMcpServer(client=client)
    listed = server.handle_rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}})
    schema = next(tool['inputSchema'] for tool in listed['result']['tools'] if tool['name'] == 'upscale_sequence')
    body = {'source_id': 'seq_source', 'request_id': request_id, 'scale_factor': 2, 'scope_witness': token}
    jsonschema.validate(body, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**body, 'project': None}, schema)
    assert server.call_tool('upscale_sequence', {**body, 'project': None})['isError']
    recovered = _client({}, {'request_id': request_id, 'state': 'interrupted', 'sequence_id': sid,
                              'scope_witness': token, 'source_id': 'seq_source', 'requested_name': None,
                              'scale_factor': 2, 'project': 'C:/private'}).get_sequence_upscale_request(request_id)
    assert recovered['scope_witness'] == token and recovered['source_id'] == 'seq_source'
    assert recovered['requested_name'] is None and 'C:/private' not in json.dumps(recovered)
    with pytest.raises(HextileClientError) as old:
        _client({}, {'sequence_upscale': {'version': 1}}).inspect_sequence_upscale('seq_source')
    assert old.value.status_code == 501


def test_shader_saved_recipe_and_replacement_recover_original_request_without_private_data(monkeypatch):
    from hextile_client import validate_shader_sequence_request, project_shader_sequence_recovery, _native_inspection_result
    digest, old, new = 'sha256:' + 'a' * 64, 'seq_' + 'b' * 32, 'seq_' + 'c' * 32
    request = {'shader_ref': {'origin': 'project', 'id': 'aurora'},
        'project_context_witness': 'witness', 'working_revision': 2,
        'document_hash': digest, 'source_hash': digest, 'idempotency_key': 'replacement-1',
        'name': 'Aurora', 'frame_rate': {'num': 24, 'den': 1}, 'frame_count': 24,
        'start_time': {'num': '0', 'den': '1'}, 'end_time': {'num': '1', 'den': '1'},
        'width': 2048, 'height': 1024, 'seed': 7,
        'output': {'projection': 'equirectangular', 'pan': 0, 'tilt': 0, 'roll': 0},
        'folder_export': {'destination_folder': 'C:/private/frames', 'format': 'JPG', 'quality_if_jpg': 91},
        'saved_sequence': {'sequence_id': old, 'recipe_hash': digest}}
    tools = {row['name']: row for row in HextileMcpServer(client=Client()).handle_rpc(
        {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}})['result']['tools']}
    action = {'sequence_id': old, 'action': 'start_over', 'request': request,
              'inspection_fingerprint': digest, 'confirmed': True}
    assert tools['control_shader_sequence']['annotations']['destructiveHint'] is True
    validate_shader_sequence_request(request)
    jsonschema.validate(request, tools['render_shader_sequence']['inputSchema'])
    jsonschema.validate(action, tools['control_shader_sequence']['inputSchema'])
    for bad in ({**request['saved_sequence'], 'source': 'private'}, {'sequence_id': old, 'recipe_hash': 'invalid'}):
        with pytest.raises(HextileClientError):
            validate_shader_sequence_request({**request, 'saved_sequence': bad})
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**request, 'saved_sequence': bad}, tools['render_shader_sequence']['inputSchema'])
    private = {**request, 'input_sample': {'source': 'private shader source'},
               'input_capture_id': 'private-input', 'name': 'private-name'}
    details = {'counts_verified': False, 'capabilities': {'use_saved_settings': True, 'start_over': True,
        'private': 'private'}, 'saved_settings': private, 'differences': [
        {'field': 'dimensions', 'label': 'private', 'saved': [2048, 1024], 'current': [4096, 2048]},
        {'field': 'source', 'saved': digest, 'current': digest},
        {'field': 'source', 'saved': 'private shader source', 'current': digest},
        {'field': 'inputs', 'saved': {'private': 'private'}, 'current': None}]}
    projected = project_shader_sequence_recovery(details)
    assert projected['counts_verified'] is False
    assert projected['saved_settings']['saved_sequence'] == request['saved_sequence']
    assert projected['saved_settings']['folder_export'] == {'format': 'JPG', 'quality_if_jpg': 91}
    assert [row['field'] for row in projected['differences']] == ['dimensions', 'source']
    assert 'private' not in json.dumps(projected) and 'witness' not in json.dumps(projected)
    inspected = _native_inspection_result({**details, 'status': 'conflict', 'sequence_id': old,
        'producer': 'shader', 'render_identity': digest, 'recipe_hash': digest,
        'inspection_fingerprint': digest, 'destination_folder': 'C:/private/frames',
        'format': 'EXR', 'quality_if_jpg': None, 'frames_completed': 3, 'frame_count': 24,
        'native_status': 'incomplete', 'publication_state': 'direct'}, 'shader')
    assert inspected['sequence_id'] == old and inspected['status'] == 'conflict'
    assert inspected['differences'] == projected['differences']
    assert 'private' not in json.dumps(inspected)
    calls = []
    client = Client()
    capabilities = {'native_render': {'contract': 'native-render/1', 'sequences': {'shader': {
        'recovery': {'profile': 'shader-sequence-recovery/1'}}}, 'stills': {}}}
    monkeypatch.setattr(client, 'get_capabilities', lambda: capabilities)
    def reply(path, body, **kwargs):
        calls.append((path, body, kwargs))
        return {'sequence_id': new, 'replaced_sequence_id': old, 'status': 'queued',
                'request_hash': digest, 'recipe_hash': digest, 'archive_folder': 'C:/private/archive'}
    monkeypatch.setattr(client, 'post_json', reply)
    result = client.control_shader_sequence(action)
    assert result == {'sequence_id': new, 'replaced_sequence_id': old, 'status': 'queued',
                      'request_hash': digest, 'recipe_hash': digest, 'action': 'start_over'}
    assert calls[-1][0] == f'/api/shaders/sequences/{old}/start-over'
    assert calls[-1][1] == {'request': request, 'inspection_fingerprint': digest, 'confirmed': True}
    for confirmed in (False, 1, None):
        with pytest.raises(HextileClientError):
            client.control_shader_sequence({**action, 'confirmed': confirmed})
    assert len(calls) == 1
    def lost(*args, **kwargs):
        raise HextileClientError('C:/private/transport', kind='app_down')
    monkeypatch.setattr(client, 'post_json', lost)
    with pytest.raises(HextileClientError) as error:
        client.control_shader_sequence(action)
    assert error.value.kind == 'shader_sequence_outcome_unknown'
    assert error.value.receipt == {'status': 'unknown', 'sequence_id': old, 'action': 'start_over',
        'inspection_fingerprint': digest, 'idempotency_key': request['idempotency_key']}
    assert 'identical original' in str(error.value) and 'private' not in str(error.value)
    monkeypatch.setattr(client, 'get_capabilities', lambda: {'native_render': {
        'contract': 'native-render/1', 'sequences': {}, 'stills': {}}})
    with pytest.raises(HextileClientError) as old_peer:
        client.control_shader_sequence(action)
    assert old_peer.value.status_code == 501
    # Preserve the native deferred PNG-master restriction when syncing an older
    # canonical snapshot that previously advertised a nonexistent EXR conversion.
    deferred_exr = {'sequence_id': old, 'destination_folder': 'C:/selected', 'format': 'EXR'}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(deferred_exr, tools['preflight_shader_sequence_export']['inputSchema'])
    with pytest.raises(HextileClientError) as refused_exr:
        client.preflight_shader_sequence_export(deferred_exr)
    assert refused_exr.value.status_code == 422
    recovery = {'sequence_id': old, 'action': 'recover_start_over', 'new_sequence_id': new,
        'destination_folder': request['folder_export']['destination_folder'], 'confirmed': True,
        'project_context_witness': 'witness'}
    jsonschema.validate(recovery, tools['control_shader_sequence']['inputSchema'])
    monkeypatch.setattr(client, 'get_capabilities', lambda: capabilities)
    monkeypatch.setattr(client, 'post_json', reply)
    assert client.control_shader_sequence(recovery)['sequence_id'] == new
    assert calls[-1][0] == f'/api/shaders/sequences/{old}/start-over/recover'
    assert calls[-1][1] == {'new_sequence_id': new, 'destination_folder': request['folder_export']['destination_folder'], 'confirmed': True}
    pending = _native_inspection_result({'status': 'unavailable', 'code': 'sequence_replacement_pending',
        'counts_verified': False, 'capabilities': {'recover_start_over': True},
        'replacement': {'sequence_id': old, 'new_sequence_id': new, 'request_hash': digest, 'phase': 'moving',
                        'request': private, 'recovered_request': private}}, 'shader')
    assert pending['replacement'] == {'sequence_id': old, 'new_sequence_id': new, 'request_hash': digest, 'phase': 'moving'}
    assert pending['capabilities'] == {'recover_start_over': True}
    assert 'private' not in json.dumps(pending)


# ── MP4 video intent, encode control and projection (SHADER-VIDEO-OUTPUT T3.1) ──

def _video_request(video: Any = None) -> dict[str, Any]:
    request = {
        "shader_ref": {"origin": "project", "id": "aurora"},
        "project_context_witness": "project-witness", "working_revision": 2,
        "document_hash": "sha256:" + "a" * 64, "source_hash": "sha256:" + "b" * 64,
        "idempotency_key": "aurora-mp4-001", "name": "Aurora MP4",
        "frame_rate": {"num": 24, "den": 1}, "frame_count": 1,
        "start_time": {"num": "0", "den": "1"}, "end_time": {"num": "1", "den": "24"},
        "width": 1024, "height": 512, "seed": 1,
        "output": {"projection": "equirectangular", "pan": 0, "tilt": 0, "roll": 0},
        "folder_export": {"destination_folder": "C:\\Renders\\Aurora", "format": "JPG",
                          "quality_if_jpg": 100},
    }
    if video is not None:
        request["video"] = video
    return request


def _video_schemas() -> dict[str, Any]:
    tools = {tool["name"]: tool for tool in HextileMcpServer(client=Client()).handle_rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]}
    return tools


def _video_plan_block(**overrides: Any) -> dict[str, Any]:
    leaf = {"available": True, "encoder": "h264_nvenc"}
    unavailable = {"available": False, "reason": "video_depth_unsupported"}
    block = {
        "format": "MP4", "codec": "h264", "encoder": "h264_nvenc", "encoder_class": "auto",
        "is_gpu": True, "pixel_format": "yuv420p", "rate_control": "quality", "depth": "8bit",
        "speed": "balanced", "keyframe_interval_s": 1, "audio_kbps": 256,
        "soundtrack_limiter": True, "loops": 4, "keep_frames": False,
        "include_soundtrack": None, "soundtrack": "included", "soundtrack_tracks": 2,
        "options": {"h264": {"gpu": {"8bit": leaf, "10bit": unavailable},
                             "cpu": {"8bit": {"available": True, "encoder": "libx264"},
                                     "10bit": unavailable}},
                    "hevc": {"gpu": {"8bit": leaf, "10bit": leaf},
                             "cpu": {"8bit": {"available": True, "encoder": "libx265"},
                                     "10bit": {"available": True, "encoder": "libx265"}}}},
        "frames_bytes": 500, "video_bytes_estimate": 1000, "video_bytes_bound": 2000,
        "estimate_kind": "heuristic", "peak_bytes": 2500, "final_bytes": 1000,
        "quality": {"preset": "high", "value": None},
    }
    block.update(overrides)
    return block


def _video_status(**overrides: Any) -> dict[str, Any]:
    value = {"status": "encoding", "encode_id": "enc_" + "c" * 32, "file": "Aurora MP4.mp4",
             "codec": "h264", "encoder": "h264_nvenc", "rate_control": "quality", "depth": "8bit",
             "loops": 4, "keep_frames": False, "soundtrack": "included",
             "soundtrack_tracks": {"mixed": 2, "dropped": 1}, "frames_removal": "none",
             "total_frames": 96, "frames_encoded": 12,
             "progress": {"done": 12, "total": 96}, "export_id": "export-1"}
    value.update(overrides)
    return value


def test_shader_video_intent_schema_and_client_accept_design_bounds() -> None:
    from hextile_client import validate_shader_sequence_request
    tools = _video_schemas()
    schema = tools["render_shader_sequence"]["inputSchema"]
    # Defaults-only intent: one JPG-100 destination plus the MP4 object.
    for request in (_video_request({"format": "MP4"}),
                    _video_request({"format": "MP4", "quality": {"preset": "max", "value": 40},
                                    "loops": 100, "keep_frames": True,
                                    "include_soundtrack": False,
                                    "advanced": {"depth": "8bit", "speed": "slow",
                                                 "keyframe_interval_s": 10, "audio_kbps": 320,
                                                 "soundtrack_limiter": False}}),
                    _video_request({"format": "MP4", "codec": "hevc", "encoder": "cpu",
                                    "rate_control": "bitrate",
                                    "bitrate": {"target_mbps": 400, "max_mbps": 800},
                                    "advanced": {"depth": "10bit"}})):
        jsonschema.validate(request, schema)
        validate_shader_sequence_request(request)
    assert "video" in schema["properties"]
    for name in ("preflight_shader_sequence", "render_shader_sequence"):
        assert "video" in tools[name]["inputSchema"]["properties"]
    assert "video" in tools["inspect_shader_sequence_output"]["inputSchema"]["properties"]["request"]["properties"]


@pytest.mark.parametrize("video", [
    {"format": "MP4", "encoder": "nvenc"},
    {"format": "MP4", "codec": "av1"},
    {"format": "MP4", "rate_control": "vbr"},
    {"format": "MP4", "quality": {"preset": "best"}},
    {"format": "MP4", "quality": {"preset": "high", "value": 9}},
    {"format": "MP4", "quality": {"preset": "high", "value": 41}},
    {"format": "MP4", "codec": "h264", "advanced": {"depth": "10bit"}},
    {"format": "MP4", "bitrate": {"target_mbps": 0.5}},
    {"format": "MP4", "bitrate": {"target_mbps": 401}},
    {"format": "MP4", "rate_control": "bitrate", "bitrate": {"max_mbps": 801}},
    {"format": "MP4", "advanced": {"keyframe_interval_s": 0.4}},
    {"format": "MP4", "advanced": {"keyframe_interval_s": 11}},
    {"format": "MP4", "advanced": {"audio_kbps": 128}},
    {"format": "MP4", "advanced": {"speed": "turbo"}},
    {"format": "MP4", "advanced": {"depth": "12bit"}},
    {"format": "MP4", "rate_control": "quality", "bitrate": {"target_mbps": 20}},
    {"format": "MP4", "rate_control": "bitrate", "quality": {"preset": "high"}},
    {"format": "MP4", "unknown": 1},
    {"format": "MP4", "quality": {"preset": "high", "unknown": 1}},
    {"format": "MP4", "advanced": {"unknown": 1}},
    {"format": "MP4", "loops": 0},
    {"format": "MP4", "loops": 101},
    {"format": "MP4", "loops": 2.5},
    {"format": "MP4", "loops": True},
    {"format": "MKV"},
])
def test_shader_video_intent_schema_and_client_refuse_invalid(video) -> None:
    from hextile_client import validate_shader_sequence_request
    schema = _video_schemas()["render_shader_sequence"]["inputSchema"]
    request = _video_request(video)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(request, schema)
    with pytest.raises(HextileClientError):
        validate_shader_sequence_request(request)


def test_shader_video_intent_client_checks_max_not_below_target() -> None:
    from hextile_client import validate_shader_sequence_request
    schema = _video_schemas()["render_shader_sequence"]["inputSchema"]
    request = _video_request({"format": "MP4", "rate_control": "bitrate",
                              "bitrate": {"target_mbps": 80, "max_mbps": 40}})
    jsonschema.validate(request, schema)  # the pair rule is client-checked (design §3)
    with pytest.raises(HextileClientError):
        validate_shader_sequence_request(request)
    validate_shader_sequence_request(_video_request({
        "format": "MP4", "rate_control": "bitrate", "bitrate": {"target_mbps": 80, "max_mbps": 80}}))


@pytest.mark.parametrize("folder,mode", [
    ({"destination_folder": "C:\\Renders\\Aurora", "format": "EXR", "quality_if_jpg": None}, None),
])
def test_shader_video_intent_refuses_exr_destination(folder, mode) -> None:
    from hextile_client import validate_shader_sequence_request
    schema = _video_schemas()["render_shader_sequence"]["inputSchema"]
    request = {**_video_request({"format": "MP4"}), "folder_export": folder}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(request, schema)
    with pytest.raises(HextileClientError):
        validate_shader_sequence_request(request)


def test_shader_video_intent_refuses_deferred_render() -> None:
    from hextile_client import validate_shader_sequence_request
    schema = _video_schemas()["render_shader_sequence"]["inputSchema"]
    request = {**_video_request({"format": "MP4"}), "folder_export": None,
               "publication_mode": "deferred"}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(request, schema)
    with pytest.raises(HextileClientError):
        validate_shader_sequence_request(request)


def test_export_shader_sequence_frames_stay_png_jpg_and_mp4_is_the_optional_video() -> None:
    tools = _video_schemas()
    schema = tools["export_shader_sequence"]["inputSchema"]
    assert "video" not in schema["required"]
    assert schema["properties"]["video"] == tools["render_shader_sequence"]["inputSchema"]["properties"]["video"]
    assert "MP4" not in schema["properties"]["format"]["enum"]
    assert tools["preflight_shader_sequence_export"]["inputSchema"]["properties"]["format"]["enum"] == ["PNG", "JPG"]


@pytest.mark.parametrize("action,suffix", [("cancel_encode", "video/cancel"),
                                           ("retry_encode", "video/retry")])
def test_control_encode_actions_require_and_map_the_observed_encode_id(action, suffix) -> None:
    sid, encode_id = "seq_" + "f" * 32, "enc_" + "a" * 32
    seen: dict[str, Any] = {}
    reply = {"sequence_id": sid, "status": "completed",
             "video_output": _video_status(status="queued", encode_id=encode_id),
             "cancel_allowed": True}
    result = _client(seen, reply).control_shader_sequence(
        {"sequence_id": sid, "action": action, "encode_id": encode_id})
    assert seen["method"] == "POST" and seen["url"] == f"{BASE}/api/shaders/sequences/{sid}/{suffix}"
    assert json.loads(seen["data"]) == {"encode_id": encode_id}
    assert result["sequence_id"] == sid and result["action"] == action
    assert result["status"] == "completed" and result["encode_id"] == encode_id
    video = result["video_output"]
    assert video["status"] == "queued" and video["encode_id"] == encode_id
    assert video["loops"] == 4 and video["total_frames"] == 96
    assert "progress" not in video and "export_id" not in video
    assert result["cancel_allowed"] is True


def test_retry_encode_reports_the_new_attempt_id() -> None:
    sid = "seq_" + "f" * 32
    seen: dict[str, Any] = {}
    new_id = "enc_" + "d" * 32
    reply = {"sequence_id": sid, "status": "completed",
             "video_output": _video_status(status="queued", encode_id=new_id),
             "cancel_allowed": True}
    result = _client(seen, reply).control_shader_sequence(
        {"sequence_id": sid, "action": "retry_encode", "encode_id": "enc_" + "a" * 32})
    assert result["encode_id"] == new_id and result["video_output"]["encode_id"] == new_id


def test_cancel_encode_never_answers_for_another_attempt() -> None:
    sid = "seq_" + "f" * 32
    reply = {"sequence_id": sid, "status": "completed",
             "video_output": _video_status(encode_id="enc_" + "d" * 32), "cancel_allowed": True}
    with pytest.raises(HextileClientError):
        _client({}, reply).control_shader_sequence(
            {"sequence_id": sid, "action": "cancel_encode", "encode_id": "enc_" + "a" * 32})


@pytest.mark.parametrize("bad", [
    {"missing": "encode_id"}, {"encode_id": "attempt_" + "a" * 32},
    {"encode_id": "enc_short"}, {"unknown": True},
])
def test_control_encode_bad_arguments_send_nothing(bad) -> None:
    sid = "seq_" + "a" * 32
    args = {"sequence_id": sid, "action": "retry_encode", "encode_id": "enc_" + "a" * 32}
    if "missing" in bad:
        args.pop(bad["missing"])
    else:
        args.update(bad)
    calls: list[str] = []
    def opener(req, timeout=None):
        calls.append(req.full_url)
        return _Resp()
    assert HextileMcpServer(client=Client(base_url=BASE, opener=opener)).call_tool(
        "control_shader_sequence", args)["isError"]
    assert not any(url.endswith(("/video/cancel", "/video/retry")) for url in calls)
    tools = _video_schemas()
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(args, tools["control_shader_sequence"]["inputSchema"])


def test_cancel_encode_bypasses_the_disabled_mcp_gate() -> None:
    sid, encode_id = "seq_" + "a" * 32, "enc_" + "b" * 32
    class DisabledClient:
        _opener = None
        def request_json(self, *args, **kwargs):
            return {"enabled": False}
        def control_shader_sequence(self, args):
            return {"sequence_id": sid, "action": args["action"], "status": "completed",
                    "encode_id": encode_id, "cancel_allowed": False}
    server = HextileMcpServer(client=DisabledClient())
    assert not server.call_tool("control_shader_sequence",
                                {"sequence_id": sid, "action": "cancel_encode",
                                 "encode_id": encode_id}).get("isError", False)
    assert server.call_tool("control_shader_sequence",
                            {"sequence_id": sid, "action": "retry_encode",
                             "encode_id": encode_id})["isError"]


@pytest.mark.parametrize("action,suffix", [("cancel_encode", "video/cancel"),
                                           ("retry_encode", "video/retry")])
def test_encode_control_lost_reply_keeps_the_observed_encode_id(action, suffix) -> None:
    sid, encode_id = "seq_" + "a" * 32, "enc_" + "b" * 32
    def lost(req, timeout=None):
        raise urllib.error.URLError("reply lost")
    with pytest.raises(HextileClientError) as error:
        Client(base_url=BASE, opener=lost).control_shader_sequence(
            {"sequence_id": sid, "action": action, "encode_id": encode_id})
    assert error.value.kind == "shader_sequence_outcome_unknown"
    assert error.value.receipt == {"status": "unknown", "sequence_id": sid,
                                   "encode_id": encode_id, "action": action}
    assert "compare encode_id" in str(error.value) and "blindly repost" in str(error.value)


_NATIVE_CAPABILITIES = {"native_render": {"contract": "native-render/1", "sequences": {
    "shader": {"recovery": {"profile": "shader-sequence-recovery/1"}}}, "stills": {}}}


def _capabilities_then_refusal(detail: dict[str, Any]):
    def opener(req, timeout=None):
        if req.full_url.endswith("/api/workflows/capabilities"):
            return _Resp(_NATIVE_CAPABILITIES)
        raise urllib.error.HTTPError(
            url=req.full_url, code=422, msg="Unprocessable Entity", hdrs=None,
            fp=io.BytesIO(json.dumps({"detail": detail}).encode()))
    return opener


def test_video_loop_inexact_preflight_and_render_project_loop_fit() -> None:
    loop_fit = {"shorter": {"frame_count": 445,
                            "duration": {"num": "89089", "den": "6000"}, "seconds": 14.848166666666666},
                "longer": {"frame_count": 450,
                           "duration": {"num": "3003", "den": "200"}, "seconds": 15.015}}
    client = Client(base_url=BASE, opener=_capabilities_then_refusal({
        "code": "video_loop_inexact", "message": "Loops need an exact loop length",
        "loop_fit": loop_fit, "private": "C:/secret"}))
    body = _video_request({"format": "MP4", "loops": 3})
    for call in (client.preflight_shader_sequence, client.render_shader_sequence):
        with pytest.raises(HextileClientError) as error:
            call(body)
        assert error.value.status_code == 422
        assert error.value.receipt["loop_fit"] == loop_fit
        assert error.value.receipt["next_step"] == "Set the render length to one of loop_fit, or use loops 1."
        assert "private" not in json.dumps(error.value.receipt)


def test_inspect_video_loop_inexact_project_loop_fit() -> None:
    loop_fit = {"longer": {"frame_count": 450,
                           "duration": {"num": "3003", "den": "200"}, "seconds": 15.015}}
    with pytest.raises(HextileClientError) as error:
        Client(base_url=BASE, opener=_capabilities_then_refusal({
            "code": "video_loop_inexact", "loop_fit": loop_fit})).inspect_shader_sequence_output(
            {"request": _video_request({"format": "MP4", "loops": 3})})
    assert error.value.receipt["loop_fit"] == loop_fit


def test_preflight_and_inspect_project_the_video_plan_block() -> None:
    sid = "seq_" + "e" * 32
    block = _video_plan_block()
    preflight_payload = {"sequence_id": sid, "status": "ready",
                         "request_hash": "sha256:" + "a" * 64, "video": block}
    inspect_payload = {"status": "new", "code": None, "counts_verified": False,
                       "video": {**block, "private": "drop"}}
    def opener(req, timeout=None):
        if req.full_url.endswith("/api/workflows/capabilities"):
            return _Resp(_NATIVE_CAPABILITIES)
        if req.full_url.endswith("/api/shaders/sequences/preflight"):
            return _Resp(preflight_payload)
        if req.full_url.endswith("/api/shaders/sequences/inspect"):
            return _Resp(inspect_payload)
        raise AssertionError(req.full_url)
    client = Client(base_url=BASE, opener=opener)
    preflight = client.preflight_shader_sequence(_video_request({"format": "MP4", "loops": 4}))
    assert preflight["video"] == block
    inspect = client.inspect_shader_sequence_output(
        {"request": _video_request({"format": "MP4", "loops": 4})})
    assert inspect["video"] == block
    assert "private" not in json.dumps(inspect)


def test_get_shader_sequence_projects_only_the_closed_video_output() -> None:
    sid = "seq_" + "e" * 32
    payload = {"sequence_id": sid, "status": "completed",
               "video_output": _video_status(),
               "cancel_allowed": True}
    detail = _client({}, payload).get_shader_sequence(sid)
    assert detail["video_output"] == {
        "status": "encoding", "encode_id": "enc_" + "c" * 32, "file": "Aurora MP4.mp4",
        "codec": "h264", "encoder": "h264_nvenc", "rate_control": "quality", "depth": "8bit",
        "loops": 4, "soundtrack": "included",
        "soundtrack_tracks": {"mixed": 2, "dropped": 1}, "frames_removal": "none",
        "total_frames": 96, "frames_encoded": 12}
    # keep_frames, progress and export_id are native-internal: not part of the closed projection.
    assert "keep_frames" not in detail["video_output"]
    assert detail["cancel_allowed"] is True
    # total_frames is the native loops × frame count and `loops` survives.
    assert detail["video_output"]["total_frames"] == 4 * 24
    # The older native record carries only the plan's track count.
    older = _client({}, {"sequence_id": sid, "status": "completed",
                         "video_output": _video_status(soundtrack_tracks=None,
                                                       soundtrack_track_count=3)}).get_shader_sequence(sid)
    assert older["video_output"]["soundtrack_tracks"] == {"mixed": 3, "dropped": 0}
    # A malformed known field drops the projection instead of exposing it.
    for patch in ({"status": "future"}, {"encoder": "libsvtav1"}, {"loops": 0},
                  {"file": "C:/private/x.mp4"}, {"reason": "C:/private"}):
        assert "video_output" not in _client(
            {}, {"sequence_id": sid, "status": "completed",
                 "video_output": {**_video_status(), **patch}}).get_shader_sequence(sid)


@pytest.mark.parametrize("payload,waits", [
    ({"status": "completed", "video_output": {"status": "queued"}}, True),
    ({"status": "completed", "video_output": {"status": "encoding"}}, True),
    ({"status": "completed", "video_output": {"status": "verifying"}, "cancel_allowed": False}, True),
    ({"status": "completed", "video_output": {"status": "pending"}, "ownership_live": True}, True),
    ({"status": "completed", "video_output": {"status": "pending"}, "ownership_live": False}, False),
    ({"status": "incomplete", "error": "stop_requested",
      "video_output": {"status": "pending"}, "ownership_live": False}, False),
    ({"status": "failed", "video_output": {"status": "pending"}, "ownership_live": False}, False),
])
def test_get_shader_sequence_waits_only_for_actual_video_work(monkeypatch, payload, waits) -> None:
    import hextile_mcp
    now = [0.0]
    reads = []

    class Event:
        def is_set(self):
            return False

        def wait(self, seconds):
            now[0] += seconds
            return False

    class FakeClient:
        def get_shader_sequence(self, sequence_id, timeout=None):
            reads.append(sequence_id)
            if len(reads) == 1:
                return {"sequence_id": sequence_id, **payload}
            return {"sequence_id": sequence_id, "status": "completed",
                    "video_output": {"status": "completed"}, "ownership_live": False}

    server = HextileMcpServer(client=FakeClient())
    server._wait_shutdown = Event()
    monkeypatch.setattr(hextile_mcp, "time", SimpleNamespace(monotonic=lambda: now[0]))
    sid = "seq_" + "d" * 32
    result = server._get_shader_sequence({"sequence_id": sid, "wait_s": 25})
    if waits:  # one re-read shows the terminal state, so the wait ends there
        assert result["video_output"]["status"] == "completed" and result["waited_s"] == 1
        assert reads == [sid, sid]
    else:  # a stopped/failed render or an idle completed + pending returns at once
        assert result["video_output"]["status"] == "pending" and result["waited_s"] == 0
        assert reads == [sid]


@pytest.mark.parametrize("code", [
    "video_unavailable", "video_size_unsupported", "video_depth_unsupported",
    "video_encoder_unavailable", "video_params_invalid", "video_loop_inexact",
    "video_intermediate_unsupported", "video_route_unsupported", "video_publish_in_progress",
    "sequence_frames_removed", "soundtrack_incomplete", "soundtrack_digest_mismatch",
    "soundtrack_sync_mismatch",
])
def test_every_video_and_soundtrack_refusal_code_carries_next_step_guidance(code) -> None:
    import hextile_client
    assert code in hextile_client._SHADER_SEQUENCE_REFUSAL_GUIDANCE
    error = HextileClientError("refused", status_code=409, kind="http",
                               body=json.dumps({"detail": {"code": code}}))
    guided = Client._shader_sequence_error(error)
    assert guided.receipt["code"] == code and guided.receipt["next_step"]
    if code == "video_loop_inexact":
        assert "loop_fit" in guided.receipt["next_step"]
    if code == "soundtrack_incomplete":
        assert guided.receipt["next_step"] == "run retry_companions, then retry_encode."
    if code in hextile_client._CORE_SEQUENCE_REFUSAL_GUIDANCE:
        assert hextile_client._SHADER_SEQUENCE_REFUSAL_GUIDANCE[code] is \
            hextile_client._CORE_SEQUENCE_REFUSAL_GUIDANCE[code]


@pytest.mark.parametrize("video_status", ["interrupted", "pending"])
def test_reload_is_retried_from_the_returned_public_encode_id(video_status) -> None:
    sid = "seq_" + "a" * 32
    encode_id = "enc_" + "b" * 32
    status = _client({}, {"sequence_id": sid, "status": "completed", "ownership_live": False,
                          "video_output": _video_status(status=video_status, encode_id=encode_id),
                          "cancel_allowed": False}).get_shader_sequence(sid)
    seen: dict[str, Any] = {}
    reply = {"sequence_id": sid, "status": "completed",
             "video_output": _video_status(status="queued", encode_id=encode_id),
             "cancel_allowed": True}
    result = _client(seen, reply).control_shader_sequence({
        "sequence_id": sid, "action": "retry_encode",
        "encode_id": status["video_output"]["encode_id"]})
    assert seen["url"] == f"{BASE}/api/shaders/sequences/{sid}/video/retry"
    assert result["video_output"]["status"] == "queued"


def test_shader_export_video_schema_client_receipt_and_status_forward_the_mp4() -> None:
    tools = _video_schemas()
    sid, digest = "seq_" + "a" * 32, "sha256:" + "c" * 64
    attempt = "attempt_" + "c" * 32
    folder = {"sequence_id": sid, "destination_folder": "C:\\Chosen\\Frames", "format": "JPG",
              "quality_if_jpg": 100, "video": {"format": "MP4", "keep_frames": False, "loops": 2}}
    jsonschema.validate(folder, tools["preflight_shader_sequence_export"]["inputSchema"])
    jsonschema.validate({**folder, "transaction_fingerprint": digest},
                        tools["export_shader_sequence"]["inputSchema"])
    jsonschema.validate({**folder, "video": None}, tools["preflight_shader_sequence_export"]["inputSchema"])
    for bad in ({**folder, "video": {"format": "GIF"}}, {**folder, "video": {"format": "MP4", "loops": 0}}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, tools["preflight_shader_sequence_export"]["inputSchema"])
        with pytest.raises(HextileClientError):
            Client().preflight_shader_sequence_export(bad)
    assert "MP4" in tools["export_shader_sequence"]["description"]
    assert "video" in tools["preflight_shader_sequence_export"]["description"]
    seen: list[Any] = []

    class Response:
        status = 200

        def __init__(self, payload: Any) -> None:
            self.payload = payload

        def read(self) -> bytes:
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

    receipt = {"sequence_id": sid, "attempt_id": attempt, "transaction_fingerprint": digest,
               "video": _video_plan_block(loops=2, soundtrack="none", soundtrack_tracks=0),
               "video_file": "Orbit Cam.mp4", "width": 1080, "height": 1920,
               "destination_folder": "C:\\private"}

    def opener(req: Any, timeout=None):
        seen.append(req)
        if req.full_url.endswith("/export/preflight"):
            return Response({**receipt, "status": "ready"})
        if req.full_url.endswith("/export"):
            return Response({**receipt, "status": "queued"})
        return Response({"sequence_id": sid, "status": "completed", "frame_count": 48,
                         "folder_export": {"attempt_id": attempt, "status": "completed",
                                           "destination_folder": "C:\\secret",
                                           "video_output": _video_status(file="Orbit Cam.mp4")}})

    transport = Client(base_url=BASE, opener=opener)
    preflight = transport.preflight_shader_sequence_export(folder)
    assert preflight["video"]["loops"] == 2 and preflight["video_file"] == "Orbit Cam.mp4"
    assert (preflight["width"], preflight["height"]) == (1080, 1920)
    assert json.loads(seen[-1].data)["video"] == folder["video"]
    exported = transport.export_shader_sequence({**folder, "transaction_fingerprint": digest})
    assert exported["status"] == "queued" and exported["video_file"] == "Orbit Cam.mp4"
    assert json.loads(seen[-1].data) == {"destination_folder": "C:\\Chosen\\Frames", "format": "JPG",
                                         "quality_if_jpg": 100, "video": folder["video"],
                                         "transaction_fingerprint": digest}
    status = transport.get_shader_sequence(sid)
    video = status["folder_export"]["video_output"]
    assert video["status"] == "encoding" and video["encode_id"] == "enc_" + "c" * 32
    assert video["file"] == "Orbit Cam.mp4" and "export_id" not in video
    assert "private" not in json.dumps([preflight, exported]) and "secret" not in json.dumps(status)
    # A frame-only export body is unchanged.
    transport.preflight_shader_sequence_export({key: folder[key] for key in folder if key != "video"})
    assert "video" not in json.loads(seen[-1].data)


JOB = "wc_" + "a" * 32


def _video_server(routes: dict[str, Any], seen: list[tuple[str, str, Any]]) -> HextileMcpServer:
    def opener(req, timeout=None):  # noqa: ANN001
        if "/api/agent/events" in req.full_url:
            return _Resp()
        path = req.full_url[len(BASE):]
        seen.append((req.get_method(), path, json.loads(req.data) if req.data else None))
        return _Resp(routes[path.split("?")[0]])

    return HextileMcpServer(client=Client(base_url=BASE, opener=opener))


def test_create_video_sequence_posts_path() -> None:
    seen: list[Any] = []
    server = _video_server({"/api/sequences/create-video": {"sequence_id": "seq_v"}}, seen)
    result = server.call_tool("create_video_sequence", {"path": "D:/v.mp4", "name": "V", "source_format": "fulldome"})
    assert not result.get("isError")
    assert seen == [("POST", "/api/sequences/create-video",
                     {"path": "D:/v.mp4", "name": "V", "source_format": "fulldome"})]


def test_working_copy_start_with_range_status_and_cancel() -> None:
    seen: list[Any] = []
    sid = "seq_" + "b" * 32
    routes = {f"/api/sequences/{sid}/working-copy": {"job_id": JOB},
              f"/api/sequences/working-copy/{JOB}": {"status": "running"},
              f"/api/sequences/working-copy/{JOB}/cancel": {"status": "cancelled"}}
    server = _video_server(routes, seen)
    assert not server.call_tool("make_sequence_working_copy",
                                {"sequence_id": sid, "start_frame": 10, "end_frame": 20, "name": "C"}).get("isError")
    assert not server.call_tool("get_sequence_working_copy", {"job_id": JOB}).get("isError")
    assert not server.call_tool("cancel_sequence_working_copy", {"job_id": JOB}).get("isError")
    assert seen == [("POST", f"/api/sequences/{sid}/working-copy", {"start_frame": 10, "end_frame": 20, "name": "C"}),
                    ("GET", f"/api/sequences/working-copy/{JOB}", None),
                    ("POST", f"/api/sequences/working-copy/{JOB}/cancel", None)]


def test_working_copy_without_range_uses_whole_video_or_refuses() -> None:
    sid = "seq_" + "c" * 32
    seen: list[Any] = []
    routes = {f"/api/sequences/{sid}/working-copy/estimate": {"frame_count": 240, "max_frames": 10000, "range_required": False},
              f"/api/sequences/{sid}/working-copy": {"job_id": JOB}}
    server = _video_server(routes, seen)
    assert not server.call_tool("make_sequence_working_copy", {"sequence_id": sid}).get("isError")
    assert seen[-1] == ("POST", f"/api/sequences/{sid}/working-copy", {"start_frame": 0, "end_frame": 240})
    seen.clear()
    routes[f"/api/sequences/{sid}/working-copy/estimate"] = {"frame_count": 50000, "max_frames": 10000, "range_required": True}
    result = server.call_tool("make_sequence_working_copy", {"sequence_id": sid})
    assert result.get("isError") and "10000" in json.dumps(result)
    assert [row[0] for row in seen] == ["GET"]


@pytest.mark.parametrize("tool, args", [
    ("create_video_sequence", {"path": "D:/v.mp4", "extra": 1}),
    ("make_sequence_working_copy", {"sequence_id": "seq_x", "extra": 1}),
    ("get_sequence_working_copy", {"job_id": JOB, "extra": 1}),
    ("cancel_sequence_working_copy", {"job_id": JOB, "extra": 1}),
])
def test_video_tools_refuse_unknown_argument(tool, args) -> None:
    seen: list[Any] = []
    result = _video_server({}, seen).call_tool(tool, args)
    assert result.get("isError") and not seen


def test_sequence_public_fields_keep_video_source() -> None:
    video = {"path": "D:/v.mp4", "duration_s": 4.0, "width": 3840, "height": 1920, "has_audio": True,
             "source_format": "equirectangular", "online": True, "poster": "x", "secret": "y"}
    out = Client._sequence_public_fields({"sequence_id": "s", "storage": {"layout": "video", "ownership": "borrowed", "root": "D:/p"},
                                          "video_source": video})
    assert out["video_source"] == {k: video[k] for k in ("path", "duration_s", "width", "height", "has_audio", "source_format", "online")}
    assert out["storage"] == {"layout": "video", "ownership": "borrowed"}
