"""Local drift + handshake tests for hextile-agent (plugin repo only).

- Tool names mentioned in SKILL.md ⊆ MCP TOOL_NAMES
- Tool count matches TOOL_NAMES; OPEN-4 annotation sets partition
- Client maps connection refusal → app-down wording
- Probe maps 404 on workflows/run → upgrade
"""

from __future__ import annotations

import ast
import http.client
import importlib.util
import io
import json
import re
import sys
import urllib.error
from pathlib import Path
from typing import Any, Optional
from unittest import mock

import pytest
import jsonschema

ROOT = Path(__file__).resolve().parents[1]
MCP_DIR = ROOT / "mcp"
sys.path.insert(0, str(MCP_DIR))

from hextile_client import (  # noqa: E402
    APP_DOWN_MSG,
    BATCH_UNAVAILABLE_MSG,
    UPGRADE_MSG,
    Client,
    HextileClientError,
    error_payload,
)
import hextile_mcp  # noqa: E402
from hextile_mcp import (  # noqa: E402
    GUIDE_NAMES,
    TOOL_NAMES,
    TOOLS,
    SHADER_EXTENSION_TOOLS,
    HextileMcpServer,
    _BATCH_TOOLS,
    _DESTRUCTIVE,
    _MUTATING,
    _READ_ONLY,
    load_guide,
)

INSTALL_SPEC = importlib.util.spec_from_file_location(
    "hextile_codex_install", ROOT / "codex" / "install.py"
)
assert INSTALL_SPEC is not None and INSTALL_SPEC.loader is not None
INSTALL_MODULE = importlib.util.module_from_spec(INSTALL_SPEC)
INSTALL_SPEC.loader.exec_module(INSTALL_MODULE)


# P5 copies this name list as a frozenset tripwire in APP backend/api/routes/agent_events.py.
EXPECTED_TOOLS = (
    "call_hextile_api",
    "list_hotkeys",
    "inspect_hotkey",
    "set_hotkey_bindings",
    "remove_hotkey_binding",
    "restore_hotkey",
    "reset_hotkeys",
    "list_workflows",
    "get_workflow",
    "get_capabilities",
    "get_config_schema",
    "list_processors",
    "get_processor_schema",
    "get_plugin_catalog",
    "get_app_preferences",
    "update_app_preferences",
    "get_storage_summary",
    "get_cache_buckets",
    "clear_disposable_cache",
    "get_license_status",
    "get_agent_preferences",
    "save_agent_preferences",
    "describe_image",
    "get_live_context",
    "apply_config_delta",
    "save_workflow",
    "delete_workflow",
    "run_workflow",
    "validate_config",
    "get_status",
    "get_gpu_diagnostics",
    "get_seed_memory_advice",
    "get_render_config",
    "get_logs",
    "list_runs",
    "search_library_prompts",
    "cancel_run",
    "retry_run",
    "queue_render_pass",
    "list_queued_passes",
    "remove_queued_pass",
    "generate_seed",
    "get_seed_job",
    "list_seed_history",
    "get_seed_batch",
    "cancel_seed",
    "list_360_loras",
    "list_installed_models",
    "get_model_readiness",
    "get_model_download_queue",
    "install_model",
    "repair_model",
    "cancel_model_download",
    "get_guide",
    "search_docs",
    "read_doc",
    "extract_sequence_video",
    "create_video_sequence",
    "make_sequence_working_copy",
    "get_sequence_working_copy",
    "cancel_sequence_working_copy",
    "create_sequence",
    "start_sequence",
    "get_sequence",
    "list_sequences",
    "list_sequence_frames",
    "inspect_sequence_upscale",
    "upscale_sequence",
    "get_sequence_upscale_request",
    "resume_sequence",
    "retry_sequence_failed_frames",
    "stop_sequence",
    "rename_sequence",
    "set_sequence_lifecycle",
    "set_sequence_tags",
    "set_sequence_cover",
    "get_sequence_tags",
    "preflight_batch",
    "get_batch_preflight",
    "start_batch",
    "list_batches",
    "get_batch",
    "get_batch_items",
    "pause_batch",
    "resume_batch",
    "cancel_batch",
    "retry_batch",
    "import_batch_outputs",
    "get_unreal_export_catalog",
    "preflight_unreal_export",
    "export_to_unreal_project",
    "preflight_file_export",
    "export_render_file",
    "capture_reframe_shot",
    "list_reframe_shots",
    "read_reframe_shot",
    "delete_reframe_shot",
    "apply_render_offset",
    "list_render_offsets",
    "apply_render_mirror",
    "list_render_mirrors",
    "apply_render_depinch",
    "list_render_depinches",
    "apply_render_mobius_warp",
    "list_render_mobius_warps",
    "apply_render_kaleidoscope",
    "list_render_kaleidoscopes",
    "get_layer_draft",
    "generate_layer",
    "get_layer_generation",
    "cancel_layer_generation",
    "rematte_layer",
    "land_generated_layer",
    "commit_layer_draft",
    "preflight_spot_clone",
    "clone_spot",
    "get_spot_clone",
    "get_shader_parameters",
    "shader_edit",
    "find_shader_media",
    "shader_edit_input",
    "register_sequence_folder",
    "preflight_shader_sequence",
    "inspect_shader_sequence_output",
    "render_shader_sequence",
    "get_shader_sequence",
    "control_shader_sequence",
    "preflight_shader_sequence_export",
    "export_shader_sequence",
    "open_shader_workspace",
    "register_shader_update",
    "get_shader_update",
    "request_shader_doctor",
    "get_shader_doctor",
    "get_fractal_context",
    "apply_fractal_edits",
    "control_fractal_timeline",
    "open_fractal_scene",
    "save_fractal_scene",
    "get_fractal_request",
    "capture_fractal_still",
    "preflight_fractal_sequence",
    "inspect_fractal_sequence_output",
    "render_fractal_sequence",
    "get_fractal_sequence",
    "control_fractal_sequence",
    "preflight_fractal_sequence_export",
    "export_fractal_sequence",
    "get_local_access_status",
    "local_file_stat",
    "local_file_read",
    "local_file_write_begin",
    "local_file_write_append",
    "local_file_write_abort",
    "local_file_write_commit",
    "local_file_write_status",
    "list_palettes",
    "generate_colors",
    "save_palettes",
    "move_palettes",
    "rename_palette_group",
    "copy_palettes",
    "import_palettes",
    "export_palettes",
    "delete_palettes",
    "list_keyframe_curves",
    "get_keyframe_curve",
    "save_keyframe_curve",
    "delete_keyframe_curve",
    "look_at_library_items",
    "rename_library_items",
    "list_effects",
    "get_render_effects",
    "edit_render_effects",
    "commit_render_effects",
    "look_at_render",
    "try_edit",
    "finish_edit",
    "set_render_version",
    "preview_template_masks",
    "create_reframe_sequence",
    "get_reframe_sequence",
    "edit_reframe_sequence",
    "look_at_reframe",
    "preflight_reframe_render",
    "render_reframe",
    "get_reframe_render",
    "cancel_reframe_render",
    "inspect_sequence_convert",
    "preview_sequence_convert",
    "convert_sequence",
    "get_sequence_convert_requests",
    "stop_sequence_convert",
)

FRACTAL_CANONICAL_AHEAD = frozenset({
    "get_fractal_context",
    "apply_fractal_edits",
    "control_fractal_timeline",
    "open_fractal_scene",
    "save_fractal_scene",
    "get_fractal_request",
    "capture_fractal_still",
    "preflight_fractal_sequence",
    "inspect_fractal_sequence_output",
    "render_fractal_sequence",
    "get_fractal_sequence",
    "control_fractal_sequence",
    "preflight_fractal_sequence_export",
    "export_fractal_sequence",
})


def test_tool_names_match_surface() -> None:
    assert tuple(TOOL_NAMES) == EXPECTED_TOOLS
    assert len(TOOLS) == len(EXPECTED_TOOLS)
    assert {t["name"] for t in TOOLS} == set(EXPECTED_TOOLS)
    assert _BATCH_TOOLS <= set(EXPECTED_TOOLS)
    assert len(_BATCH_TOOLS) == 11


def test_open4_annotations_partition() -> None:
    assert _READ_ONLY | _MUTATING == set(TOOL_NAMES)
    assert _READ_ONLY.isdisjoint(_MUTATING)
    for t in TOOLS:
        ann = t.get("annotations") or {}
        name = t["name"]
        if name in _READ_ONLY:
            assert ann.get("readOnlyHint") is True
            assert ann.get("destructiveHint") is False
        else:
            assert ann.get("readOnlyHint") is False
        if name in _DESTRUCTIVE:
            assert ann.get("destructiveHint") is True
        else:
            assert ann.get("destructiveHint") is False
    for name in (
        "get_batch_preflight",
        "list_batches",
        "get_batch",
        "get_batch_items",
    ):
        assert name in _READ_ONLY
    for name in (
        "preflight_batch",
        "start_batch",
        "pause_batch",
        "resume_batch",
        "cancel_batch",
        "retry_batch",
        "import_batch_outputs",
    ):
        assert name in _MUTATING
    assert "cancel_batch" in _DESTRUCTIVE
    assert "get_unreal_export_catalog" in _READ_ONLY
    assert "preflight_unreal_export" in _READ_ONLY
    assert "export_to_unreal_project" in _MUTATING
    assert "preflight_file_export" in _READ_ONLY
    assert "export_render_file" in _MUTATING
    assert "describe_image" in _MUTATING
    assert "get_gpu_diagnostics" in _READ_ONLY
    assert "search_library_prompts" in _READ_ONLY
    assert "get_seed_memory_advice" in _READ_ONLY
    assert "retry_run" in _MUTATING
    assert {"get_model_readiness", "get_model_download_queue"} <= _READ_ONLY
    assert {"install_model", "repair_model", "cancel_model_download"} <= _MUTATING
    assert "cancel_model_download" in _DESTRUCTIVE
    assert {"preflight_spot_clone", "get_spot_clone"} <= _READ_ONLY
    assert "clone_spot" in _MUTATING
    assert "get_shader_parameters" in _READ_ONLY
    assert "shader_edit" in _MUTATING
    assert "shader_edit" not in _DESTRUCTIVE
    assert "find_shader_media" in _READ_ONLY
    assert "shader_edit_input" in _MUTATING
    assert "shader_edit_input" not in _DESTRUCTIVE
    assert "register_sequence_folder" in _MUTATING
    assert "register_sequence_folder" not in _READ_ONLY and "register_sequence_folder" not in _DESTRUCTIVE
    assert "preflight_shader_sequence" in _MUTATING
    assert "preflight_shader_sequence" not in _READ_ONLY
    assert "get_shader_update" in _READ_ONLY
    assert "get_shader_doctor" in _READ_ONLY
    assert "request_shader_doctor" in _MUTATING
    assert "request_shader_doctor" not in _DESTRUCTIVE
    assert {"open_shader_workspace", "register_shader_update"} <= _MUTATING
    assert not {"open_shader_workspace", "register_shader_update"} & _DESTRUCTIVE
    assert {
        "get_fractal_context", "get_fractal_request",
        "preflight_fractal_sequence", "inspect_fractal_sequence_output",
        "get_fractal_sequence", "preflight_fractal_sequence_export",
    } <= _READ_ONLY
    assert {
        "apply_fractal_edits", "control_fractal_timeline", "open_fractal_scene", "save_fractal_scene",
        "capture_fractal_still", "render_fractal_sequence", "control_fractal_sequence", "export_fractal_sequence",
    } <= _MUTATING
    assert not FRACTAL_CANONICAL_AHEAD & _DESTRUCTIVE
    assert {
        "get_local_access_status", "local_file_stat", "local_file_read", "local_file_write_status",
    } <= _READ_ONLY
    assert {
        "local_file_write_begin", "local_file_write_append",
        "local_file_write_abort", "local_file_write_commit",
    } <= _MUTATING
    assert "local_file_write_commit" in _DESTRUCTIVE
    assert not {
        "local_file_write_begin", "local_file_write_append", "local_file_write_abort",
    } & _DESTRUCTIVE
    assert {
        "get_config_schema", "list_processors", "get_processor_schema", "get_plugin_catalog",
    } <= _READ_ONLY
    assert {
        "get_app_preferences", "get_storage_summary", "get_cache_buckets", "get_license_status",
    } <= _READ_ONLY
    assert {"update_app_preferences", "save_agent_preferences", "clear_disposable_cache"} <= _MUTATING
    assert "get_agent_preferences" in _READ_ONLY
    assert "clear_disposable_cache" in _DESTRUCTIVE
    assert "update_app_preferences" not in _DESTRUCTIVE


_LOCAL_FILE_TOOLS = (
    "get_local_access_status",
    "local_file_stat",
    "local_file_read",
    "local_file_write_begin",
    "local_file_write_append",
    "local_file_write_abort",
    "local_file_write_commit",
    "local_file_write_status",
)
_SESSION_ID = "11111111-1111-4111-8111-111111111111"
_REQUEST_ID = "22222222-2222-4222-8222-222222222222"
_WRITE_ID = "33333333-3333-4333-8333-333333333333"
_SHA256 = "ab" * 32


def _allow_app_mcp_sdk_import() -> None:
    """APP disconnect imports the MCP SDK. This repo's mcp/ folder shadows that name."""
    import types

    root = ROOT.resolve()
    for key in list(sys.modules):
        if key == "mcp" or key.startswith("mcp."):
            loc = str(getattr(sys.modules[key], "__file__", "") or getattr(sys.modules[key], "__path__", ""))
            if str((ROOT / "mcp").resolve()) in loc:
                del sys.modules[key]
    held = sys.path[:]
    sys.path[:] = [entry for entry in sys.path if entry and Path(entry).resolve() != root]
    try:
        from mcp import ClientSession  # noqa: F401
        from mcp.client.stdio import stdio_client  # noqa: F401
    except ImportError:
        mcp_mod = types.ModuleType("mcp")
        mcp_mod.__spec__ = importlib.util.spec_from_loader("mcp", None)  # find_spec refuses a module without one
        mcp_mod.ClientSession = object
        mcp_mod.StdioServerParameters = object
        client_mod = types.ModuleType("mcp.client")
        stdio_mod = types.ModuleType("mcp.client.stdio")

        def stdio_client(*_args, **_kwargs):
            raise RuntimeError("mcp sdk is not installed")

        stdio_mod.stdio_client = stdio_client
        client_mod.stdio = stdio_mod
        mcp_mod.client = client_mod
        sys.modules["mcp"] = mcp_mod
        sys.modules["mcp.client"] = client_mod
        sys.modules["mcp.client.stdio"] = stdio_mod
    finally:
        sys.path[:] = held


def test_call_hextile_api_uses_native_settings_and_openapi(tmp_path, monkeypatch):
    """Real native routes/settings persistence; only the in-process HTTP wire is adapted."""
    _allow_app_mcp_sdk_import()
    sys.path.insert(0, str(ROOT.parents[2] / "360-HEXTILE-APP"))
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend import settings
    from backend.api import trusted_local
    from backend.api.routes import settings as settings_route
    from urllib.parse import urlsplit
    monkeypatch.setattr(settings.SettingsManager, "_get_settings_file_path", lambda self: tmp_path / "settings.json")
    manager = settings.SettingsManager()
    manager.update(mcp_enabled=True)
    monkeypatch.setattr(settings.SettingsManager, "_instance", manager)
    app = FastAPI()
    app.middleware("http")(trusted_local.mcp_master_gate)
    app.include_router(settings_route.router)
    native = TestClient(app, base_url="http://127.0.0.1")
    requests = []
    class Reply(io.BytesIO):
        status = 200
        def getcode(self): return self.status
    def opener(req, timeout=None):
        requests.append(req)
        url = urlsplit(req.full_url)
        assert url.netloc == "127.0.0.1:8000"
        assert req.get_header("X-hextile-agent") == "mcp"
        response = native.request(req.method, url.path + ("?" + url.query if url.query else ""),
            content=req.data, headers=dict(req.header_items()))
        if response.status_code >= 400:
            raise urllib.error.HTTPError(req.full_url, response.status_code, "native refusal", {}, io.BytesIO(response.content))
        result = Reply(response.content); result.status = response.status_code
        return result
    client = Client(opener=opener)
    server = HextileMcpServer(client=client)
    first = client.call_hextile_api({"method": "GET", "path": "/api/settings"})
    assert first["mcp_enabled"] is True and "gallery_api_key" not in first
    changed = server.call_tool("call_hextile_api", {"method": "PATCH", "path": "/api/settings",
        "body": {"show_chat_icon": False}})
    assert changed["isError"] is False
    assert json.loads(changed["content"][0]["text"])["show_chat_icon"] is False
    assert json.loads((tmp_path / "settings.json").read_text())["show_chat_icon"] is False
    schema = client.call_hextile_api({"method": "GET", "path": "/openapi.json"})
    assert "patch" in schema["paths"]["/api/settings"]
    before = len(requests)
    for bad in ({"method": "OPTIONS", "path": "/api/settings"},
                {"method": "GET", "path": "http://evil.invalid/api/settings"},
                {"method": "GET", "path": "//evil.invalid/api/settings"},
                {"method": "GET", "path": "/api/../settings"},
                {"method": "POST", "path": "/openapi.json"},
                {"method": "GET", "path": "/api/settings", "headers": {"X-Hextile-Agent": "human"}},
                {"method": "GET", "path": "/api/settings", "query": []}):
        with pytest.raises(HextileClientError): client.call_hextile_api(bad)
    assert len(requests) == before
    assert client.call_hextile_api({"method": "PATCH", "path": "/api/settings", "body": {"mcp_enabled": False}})["mcp_enabled"] is False
    for method, path in (("GET", "/api/settings"), ("PATCH", "/api/settings"), ("GET", "/openapi.json")):
        before = len(requests)
        with pytest.raises(HextileClientError) as off:
            client.call_hextile_api({"method": method, "path": path, "body": {"mcp_enabled": True}})
        assert off.value.status_code == 403 and len(requests) == before + 1
    # No HTTP-status envelope, header override or mutation retry was introduced.
    tool = next(row for row in TOOLS if row["name"] == "call_hextile_api")
    assert tool["annotations"]["readOnlyHint"] is False and tool["annotations"]["destructiveHint"] is True
    assert len(TOOLS) == 193 and len(SHADER_EXTENSION_TOOLS) == 55


def test_trusted_local_file_contract() -> None:
    for name in _LOCAL_FILE_TOOLS:
        assert name in EXPECTED_TOOLS
        assert name in TOOL_NAMES
        assert name in {t["name"] for t in TOOLS}

    access = _tool_schema("get_local_access_status")
    assert access["properties"] == {}
    assert access.get("additionalProperties") is False
    assert "required" not in access

    stat = _tool_schema("local_file_stat")
    assert set(stat["properties"]) == {"path"}
    assert stat["required"] == ["path"]
    assert stat["additionalProperties"] is False

    read = _tool_schema("local_file_read")
    assert set(read["properties"]) == {"path", "expected_version", "offset", "max_bytes", "encoding"}
    assert read["required"] == ["path", "expected_version", "offset", "max_bytes"]
    assert read["properties"]["max_bytes"]["maximum"] == 32768
    assert read["properties"]["encoding"]["enum"] == ["utf-8", "base64"]
    jsonschema.validate(
        {"path": "/tmp/x", "expected_version": "v1", "offset": 0, "max_bytes": 1024},
        read,
    )
    jsonschema.validate(
        {"path": "/tmp/x", "expected_version": "v1", "offset": 0, "max_bytes": 1024, "encoding": "base64"},
        read,
    )

    begin = _tool_schema("local_file_write_begin")
    assert begin["required"] == ["request_id", "path", "mode", "expected_sha256", "total_bytes"]
    assert begin["properties"]["mode"]["enum"] == ["create", "replace"]
    jsonschema.validate(
        {"request_id": _REQUEST_ID, "path": "/tmp/x", "mode": "create",
         "expected_sha256": None, "total_bytes": 4},
        begin,
    )
    jsonschema.validate(
        {"request_id": _REQUEST_ID, "path": "/tmp/x", "mode": "replace",
         "expected_sha256": _SHA256, "total_bytes": 4},
        begin,
    )
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(
            {"request_id": _REQUEST_ID, "path": "/tmp/x", "mode": "replace",
             "expected_sha256": "not-a-hash", "total_bytes": 4},
            begin,
        )

    append = _tool_schema("local_file_write_append")
    assert append["required"] == ["write_id", "index", "data_base64"]
    assert append["properties"]["data_base64"]["maxLength"] == 87384
    jsonschema.validate({"write_id": _WRITE_ID, "index": 0, "data_base64": "YQ=="}, append)

    for name in ("local_file_write_abort", "local_file_write_commit"):
        schema = _tool_schema(name)
        assert schema["required"] == ["write_id"]
        assert set(schema["properties"]) == {"write_id"}

    status_schema = _tool_schema("local_file_write_status")
    assert status_schema["required"] == ["request_id"]
    jsonschema.validate({"request_id": _REQUEST_ID}, status_schema)

    seen: list[tuple[str, str, Any, dict[str, str]]] = []

    class Response:
        status = 200

        def __init__(self, body: Any) -> None:
            self.body = body

        def read(self) -> bytes:
            return json.dumps(self.body).encode("utf-8")

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req: Any, timeout: Any = None) -> Response:
        headers = {k.lower(): v for k, v in req.header_items()}
        payload = json.loads(req.data) if req.data else None
        seen.append((req.get_method(), req.full_url, payload, headers))
        url = req.full_url
        if url.endswith("/api/agent/events"):
            return Response({"ok": True})
        if url.endswith("/api/agent/mcp-status"):
            return Response({"enabled": True})
        if "/api/agent/local-files/stat" in url:
            return Response({"size": 4, "sha256": _SHA256, "version": "v1"})
        if "/api/agent/local-files/read" in url:
            return Response({
                "offset": 0, "next_offset": 4, "eof": True,
                "encoding": "utf-8", "data": "abcd", "version": "v1",
            })
        if url.endswith("/api/agent/local-files/writes"):
            return Response({
                "request_id": _REQUEST_ID, "write_id": _WRITE_ID,
                "status": "pending", "next_offset": 0,
            })
        if url.endswith(f"/writes/{_WRITE_ID}/chunks"):
            return Response({"next_offset": 4})
        if url.endswith(f"/writes/{_WRITE_ID}/abort"):
            return Response({
                "request_id": _REQUEST_ID, "write_id": _WRITE_ID, "status": "aborted",
            })
        if url.endswith(f"/writes/{_WRITE_ID}/commit"):
            return Response({
                "request_id": _REQUEST_ID, "write_id": _WRITE_ID,
                "status": "committed", "sha256": _SHA256, "size": 4,
            })
        if url.endswith(f"/writes/requests/{_REQUEST_ID}"):
            return Response({
                "request_id": _REQUEST_ID, "write_id": _WRITE_ID, "status": "revoked",
                "path": "/secret", "content": "nope",
            })
        if "/api/agent/live-context" in url:
            return Response({
                "trusted_local_full_access": True,
                "follow": {"on": True, "secret": "drop-me"},
                "current_surface": {
                    "kind": "fractal_workshop",
                    "scene_id": "scn_abcdef12",
                    "path": "/should-not-leak",
                },
            })
        raise AssertionError(f"unexpected URL {url}")

    server = HextileMcpServer(client=Client(opener=opener))
    server.session_id = _SESSION_ID

    access_result = server.call_tool("get_local_access_status", {})
    assert access_result["isError"] is False
    assert json.loads(access_result["content"][0]["text"]) == {
        "enabled": True,
    }

    stat_result = server.call_tool("local_file_stat", {"path": "/tmp/x"})
    assert json.loads(stat_result["content"][0]["text"])["sha256"] == _SHA256
    read_result = server.call_tool("local_file_read", {
        "path": "/tmp/x", "expected_version": "v1", "offset": 0, "max_bytes": 1024, "encoding": "utf-8",
    })
    assert json.loads(read_result["content"][0]["text"])["encoding"] == "utf-8"

    begin_result = server.call_tool("local_file_write_begin", {
        "request_id": _REQUEST_ID, "path": "/tmp/x", "mode": "create",
        "expected_sha256": None, "total_bytes": 4,
    })
    assert json.loads(begin_result["content"][0]["text"])["write_id"] == _WRITE_ID
    append_result = server.call_tool("local_file_write_append", {
        "write_id": _WRITE_ID, "index": 0, "data_base64": "YQ==",
    })
    assert json.loads(append_result["content"][0]["text"])["next_offset"] == 4
    abort_result = server.call_tool("local_file_write_abort", {"write_id": _WRITE_ID})
    assert json.loads(abort_result["content"][0]["text"])["status"] == "aborted"
    commit_result = server.call_tool("local_file_write_commit", {"write_id": _WRITE_ID})
    assert json.loads(commit_result["content"][0]["text"])["status"] == "committed"
    status_result = server.call_tool("local_file_write_status", {"request_id": _REQUEST_ID})
    status_payload = json.loads(status_result["content"][0]["text"])
    assert status_payload["request_id"] == _REQUEST_ID
    assert status_payload["write_id"] == _WRITE_ID
    assert status_payload["status"] == "revoked"
    assert "path" not in status_payload
    assert "content" not in status_payload

    file_calls = [row for row in seen if "/api/agent/local-files" in row[1] or row[1].endswith("/mcp-status")]
    assert ("GET", "http://127.0.0.1:8000/api/agent/mcp-status") == file_calls[0][:2]
    assert "path=%2Ftmp%2Fx" in file_calls[1][1]
    assert file_calls[1][0] == "GET"
    assert "/api/agent/local-files/stat" in file_calls[1][1]
    assert "/api/agent/local-files/read" in file_calls[2][1]
    assert "expected_version=v1" in file_calls[2][1]
    assert "offset=0" in file_calls[2][1]
    assert "max_bytes=1024" in file_calls[2][1]
    assert "encoding=utf-8" in file_calls[2][1]
    assert file_calls[3][0:3] == (
        "POST", "http://127.0.0.1:8000/api/agent/local-files/writes",
        {"request_id": _REQUEST_ID, "path": "/tmp/x", "mode": "create",
         "expected_sha256": None, "total_bytes": 4},
    )
    assert file_calls[4][0:3] == (
        "POST", f"http://127.0.0.1:8000/api/agent/local-files/writes/{_WRITE_ID}/chunks",
        {"index": 0, "data_base64": "YQ=="},
    )
    assert file_calls[5][0:3] == (
        "POST", f"http://127.0.0.1:8000/api/agent/local-files/writes/{_WRITE_ID}/abort", {},
    )
    assert file_calls[6][0:3] == (
        "POST", f"http://127.0.0.1:8000/api/agent/local-files/writes/{_WRITE_ID}/commit", {},
    )
    assert file_calls[7][0:2] == (
        "GET", f"http://127.0.0.1:8000/api/agent/local-files/writes/requests/{_REQUEST_ID}",
    )
    for method, url, _body, headers in file_calls[3:]:
        assert headers["x-hextile-mcp-session"] == _SESSION_ID
        assert headers["x-hextile-agent"] == "mcp"
    for method, url, _body, headers in file_calls[:3]:
        assert "x-hextile-mcp-session" not in headers

    fractal = server.call_tool("get_fractal_context", {})
    assert fractal["isError"] is False
    fractal_payload = json.loads(fractal["content"][0]["text"])
    assert "trusted_local_full_access" not in fractal_payload
    assert fractal_payload["scene_id"] == "scn_abcdef12"
    assert "follow" not in fractal_payload and "fractal_grant" not in fractal_payload
    assert "path" not in fractal_payload
    assert "secret" not in json.dumps(fractal_payload)

    disabled: list[str] = []

    def disabled_request(method: str, path: str, body: Any = None, **kwargs: Any) -> Any:
        disabled.append(path)
        if path == "/api/agent/mcp-status":
            return {"enabled": False}
        if path.startswith("/api/agent/local-files/writes/requests/"):
            return {
                "request_id": _REQUEST_ID, "write_id": _WRITE_ID, "status": "revoked",
            }
        if path == "/api/agent/events":
            return {"ok": True}
        raise AssertionError(f"diagnostic tools must not call {path}")

    diagnostic_client = Client()
    diagnostic_client.request_json = disabled_request  # type: ignore[method-assign]
    diagnostic = HextileMcpServer(client=diagnostic_client)
    diagnostic.session_id = _SESSION_ID
    off_status = diagnostic.call_tool("get_local_access_status", {})
    assert off_status["isError"] is False
    assert json.loads(off_status["content"][0]["text"]) == {
        "enabled": False,
    }
    off_write = diagnostic.call_tool("local_file_write_status", {"request_id": _REQUEST_ID})
    assert off_write["isError"] is False
    assert json.loads(off_write["content"][0]["text"])["status"] == "revoked"
    refused_stat = diagnostic.call_tool("local_file_stat", {"path": "/tmp/x"})
    assert refused_stat["isError"] is True
    assert "disabled" in refused_stat["content"][0]["text"].lower()
    refused_list = diagnostic.call_tool("list_workflows", {})
    assert refused_list["isError"] is True
    assert "/api/agent/local-files/stat" not in disabled
    assert "/api/workflows" not in disabled


def _names_from_assign(source: str, target: str) -> set[str]:
    """The names written out in ``target``, alone or as the left side of a union."""
    for node in ast.parse(source).body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == target for t in node.targets):
            continue
        value = node.value.left if isinstance(node.value, ast.BinOp) else node.value
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "frozenset":
            value = value.args[0]
        return set(ast.literal_eval(value))
    raise AssertionError(f"{target} assign not found")


def _pipeline_tool_names(source: str) -> set[str]:
    """The agent tools the APP's sequence pipelines declare; ``TOOL_NAMES`` is joined with them."""
    pipelines = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                     if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "PIPELINES")
    return {name for entry in pipelines.values() for name in entry.get("agents", {}).get("tools", ())}


def test_app_tool_names_ast_equals() -> None:
    backend = ROOT.parents[2] / "360-HEXTILE-APP" / "backend"
    app_path = backend / "api" / "routes" / "agent_events.py"
    assert app_path.is_file(), f"missing sibling APP inventory: {app_path}"
    app_names = _names_from_assign(app_path.read_text(encoding="utf-8"), "TOOL_NAMES") | _pipeline_tool_names(
        (backend / "services" / "sequence_pipelines.py").read_text(encoding="utf-8"))
    # T15.2 must publish the committed canonical inventory with its bundle.
    # A deliberately unvendored APP is a dependency failure, never false green.
    assert set(TOOL_NAMES) == app_names


def test_gpu_diagnostics_and_retry_client_routes() -> None:
    seen: list[tuple[str, str, Any]] = []

    class Response:
        status = 200

        def read(self) -> bytes:
            return b'{"device_index": 1, "accounting": {"nvml_sample_age_ms": 123}}'

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req: Any, timeout: Any = None) -> Response:
        seen.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None))
        return Response()

    client = Client(opener=opener)
    result = client.get_gpu_diagnostics()
    assert result["accounting"]["nvml_sample_age_ms"] == 123
    client.retry_run("render-1")
    client.retry_run("render-1", vram_recovery=False)
    client.retry_run("render-1", vram_recovery=True)
    assert seen == [
        ("GET", "http://127.0.0.1:8000/api/processors/vram-status", None),
        ("POST", "http://127.0.0.1:8000/api/renders/render-1/retry", None),
        ("POST", "http://127.0.0.1:8000/api/renders/render-1/retry", None),
        ("POST", "http://127.0.0.1:8000/api/renders/render-1/retry", {"vram_recovery": True}),
    ]


def test_gpu_diagnostics_tool_and_retry_mapping() -> None:
    client = mock.Mock()
    client.get_gpu_diagnostics.return_value = {"device_index": 1}
    server = HextileMcpServer(client=client)
    assert server._get_gpu_diagnostics({}) == {"device_index": 1}
    client.get_gpu_diagnostics.assert_called_once_with()
    server._retry_run({"run_id": "render-1"})
    server._retry_run({"run_id": "render-1", "vram_recovery": False})
    server._retry_run({"run_id": "render-1", "vram_recovery": True})
    assert client.retry_run.call_args_list == [
        mock.call("render-1", vram_recovery=False),
        mock.call("render-1", vram_recovery=False),
        mock.call("render-1", vram_recovery=True),
    ]
    assert _tool_schema("get_gpu_diagnostics")["properties"] == {}
    assert _tool_schema("retry_run")["properties"]["vram_recovery"]["type"] == "boolean"


def test_search_library_prompts_forwards_page_without_paths_or_retry() -> None:
    page = {
        "hits": [{"kind": "render", "id": "render-1", "snippet": "moonlight"}],
        "next_cursor": "opaque-next-page",
        "scanned": 3,
        "skipped": {"oversized": 0, "unreadable": 0},
    }
    args = {
        "query": "moonlight",
        "kinds": ["render", "sequence"],
        "lifecycle_status": "archived",
        "limit": 4,
        "cursor": "opaque-prior-page",
    }
    response = mock.MagicMock(status=200)
    response.read.return_value = json.dumps(page).encode("utf-8")
    response.__enter__.return_value = response
    opener = mock.Mock(return_value=response)
    server = HextileMcpServer(client=Client(opener=opener))
    assert server._search_library_prompts(args) == page
    opener.assert_called_once()
    request = opener.call_args.args[0]
    assert request.get_method() == "POST"
    assert request.full_url == "http://127.0.0.1:8000/api/renders/library-prompts/search"
    assert json.loads(request.data) == args
    schema = _tool_schema("search_library_prompts")
    assert schema["required"] == ["query"]
    assert set(schema["properties"]) == set(args)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["kinds"]["items"]["enum"] == ["render", "sequence"]
    assert schema["properties"]["kinds"]["maxItems"] == 2
    assert schema["properties"]["lifecycle_status"]["enum"] == ["active", "archived", "trashed"]
    assert schema["properties"]["limit"]["maximum"] == 50
    assert schema["properties"]["cursor"]["maxLength"] == 1024


def test_seed_memory_advice_keeps_separate_samples_and_typed_errors() -> None:
    seen: list[str] = []
    gpu = {"card": {"free_gb": 8}, "accounting": {"nvml_sample_age_ms": 1200}}
    advice = {"risk": "caution", "free_gb": 7.5, "total_gb": 16}

    class Response:
        status = 200

        def __init__(self, data: Any) -> None:
            self.data = data

        def read(self) -> bytes:
            return json.dumps(self.data).encode()

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req: Any, timeout: Any = None) -> Response:
        seen.append(req.full_url)
        return Response(gpu if len(seen) == 1 else advice)

    result = HextileMcpServer(client=Client(opener=opener))._get_seed_memory_advice({
        "lora_path": "my lora", "width": 1600, "height": 800, "cpu_offload": True,
    })
    assert result == {"sampling": "separate", "gpu": gpu, "advice": advice}
    assert result["gpu"]["card"]["free_gb"] != result["advice"]["free_gb"]
    assert "nvml_sample_age_ms" not in result["advice"]
    assert seen == [
        "http://127.0.0.1:8000/api/processors/vram-status",
        "http://127.0.0.1:8000/api/360-lora/memory-advice?lora_path=my+lora&width=1600&height=800&cpu_offload=True",
    ]
    assert _tool_schema("get_seed_memory_advice")["required"] == ["lora_path", "width", "height"]

    def missing(_req: Any, timeout: Any = None) -> Any:
        raise urllib.error.HTTPError("/memory-advice", 422, "bad preset", {}, io.BytesIO(b"bad preset"))

    with pytest.raises(HextileClientError) as caught:
        Client(opener=missing).get_seed_memory_advice("lora", 1600, 800)
    assert caught.value.status_code == 422
    assert caught.value.kind == "http"


def test_model_tool_schemas_are_closed_and_targeted() -> None:
    for name in ("get_model_readiness", "get_model_download_queue", "install_model",
                 "repair_model", "cancel_model_download"):
        assert _tool_schema(name)["additionalProperties"] is False
    assert _tool_schema("get_model_download_queue")["properties"] == {}
    override = _tool_schema("get_model_readiness")["properties"]["overrides"]
    assert override["maxItems"] == 32
    assert override["items"]["additionalProperties"] is False
    assert override["items"]["required"] == ["pipeline_id", "model_id"]
    assert _tool_schema("install_model")["required"] == ["pipeline_id", "model_id", "bundle"]
    assert _tool_schema("cancel_model_download")["required"] == [
        "pipeline_id", "model_id", "expected_queue_entry_id"
    ]
    for name in ("install_model", "repair_model", "cancel_model_download"):
        assert "approved" not in _tool_schema(name)["properties"]
        assert "path" not in _tool_schema(name)["properties"]


def test_model_client_routes_and_unknown_outcome() -> None:
    seen: list[tuple[str, str, Any]] = []

    class Response:
        status = 200

        def __init__(self, bundle: bool = False) -> None:
            self.bundle = bundle

        def read(self) -> bytes:
            result: dict[str, Any] = {"success": True, "message": "Queued"}
            if self.bundle:
                result.update(model_dispositions={}, failed_model_ids=[])
            return json.dumps(result).encode("utf-8")

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req: Any, timeout: Any = None) -> Response:
        seen.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None))
        return Response("/queue/pipeline/" in req.full_url)

    client = Client(opener=opener)
    client.get_model_readiness([{"pipeline_id": "sdxl", "model_id": "base"}])
    client.get_model_download_queue()
    client.install_model_single("sdxl", "base")
    client.install_model_bundle("sdxl", "base", "fingerprint")
    client.repair_model("sdxl", "base/part")
    client.cancel_model_download("sdxl", "base/part", "entry-id")
    assert seen == [
        ("POST", "http://127.0.0.1:8000/api/models/selection-catalog",
         {"overrides": [{"pipeline_id": "sdxl", "model_id": "base"}]}),
        ("GET", "http://127.0.0.1:8000/api/models/queue", None),
        ("POST", "http://127.0.0.1:8000/api/models/queue/add",
         {"pipeline_id": "sdxl", "model_id": "base"}),
        ("POST", "http://127.0.0.1:8000/api/models/queue/pipeline/sdxl?selected_model_id=base&expected_selection_fingerprint=fingerprint", None),
        ("POST", "http://127.0.0.1:8000/api/models/sdxl/base%2Fpart/repair", None),
        ("POST", "http://127.0.0.1:8000/api/models/sdxl/base%2Fpart/cancel?expected_queue_entry_id=entry-id", None),
    ]

    def lost(_req: Any, timeout: Any = None) -> None:
        raise urllib.error.URLError(ConnectionResetError("lost acknowledgement"))

    with pytest.raises(HextileClientError) as ei:
        Client(opener=lost).repair_model("sdxl", "base")
    assert ei.value.kind == "model_outcome_unknown"
    assert "read the download queue" in str(ei.value)


@pytest.mark.parametrize("raw", [b"", b"{", b'"ok"', b'{"success":true}'])
def test_model_ambiguous_2xx_acknowledgement_is_unknown(raw: bytes) -> None:
    calls = 0

    class Response:
        status = 200

        def read(self) -> bytes:
            return raw

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(_req: Any, timeout: Any = None) -> Response:
        nonlocal calls
        if not _req.full_url.endswith("/api/agent/events"):
            calls += 1
        return Response()

    result = HextileMcpServer(client=Client(opener=opener)).call_tool(
        "repair_model", {"pipeline_id": "sdxl", "model_id": "base"}
    )
    assert calls == 1
    assert result["isError"] is True
    payload = json.loads(result["content"][0]["text"])
    assert payload["kind"] == "model_outcome_unknown"
    assert "read the download queue" in payload["error"]


def test_model_truncated_2xx_acknowledgement_is_unknown() -> None:
    class Response:
        status = 200

        def read(self) -> bytes:
            raise http.client.IncompleteRead(b'{"success":true', 3)

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    result = HextileMcpServer(client=Client(opener=lambda *_args, **_kwargs: Response())).call_tool(
        "install_model", {"pipeline_id": "sdxl", "model_id": "base", "bundle": False}
    )
    assert result["isError"] is True
    assert json.loads(result["content"][0]["text"])["kind"] == "model_outcome_unknown"


def test_model_action_rejection_retains_app_details_and_success_stays_success() -> None:
    queue_status = {"queued": [{"pipeline_id": "sdxl", "model_id": "base",
                                "queue_entry_id": "entry"}]}
    single_reject = {"success": False, "message": "Cannot queue", "queue_status": queue_status}
    partial_bundle = {
        "success": False, "message": "Added 1 required models to queue (1 rejected)",
        "queue_status": queue_status,
        "model_dispositions": {
            "base": {"disposition": "newly_queued", "reason": None},
            "refiner": {"disposition": "rejected", "reason": "Not enough disk"},
        },
        "failed_model_ids": ["refiner"],
    }
    admitted = {"success": True, "message": "Queued", "queue_status": queue_status}
    responses = [single_reject, partial_bundle, admitted]

    class Response:
        status = 200

        def __init__(self, data: dict[str, Any]) -> None:
            self.data = data

        def read(self) -> bytes:
            return json.dumps(self.data).encode("utf-8")

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req: Any, timeout: Any = None) -> Response:
        if req.full_url.endswith("/api/agent/events"):
            return Response({"ok": True})
        if req.full_url.endswith("/selection-catalog"):
            return Response({"models": [{"pipeline_id": "sdxl", "id": "base",
                                        "selection_fingerprint": "fp"}]})
        return Response(responses.pop(0))

    server = HextileMcpServer(client=Client(opener=opener))
    single = server.call_tool("install_model", {
        "pipeline_id": "sdxl", "model_id": "base", "bundle": False,
    })
    bundle = server.call_tool("install_model", {
        "pipeline_id": "sdxl", "model_id": "base", "bundle": True,
        "expected_selection_fingerprint": "fp",
    })
    success = server.call_tool("repair_model", {"pipeline_id": "sdxl", "model_id": "base"})

    assert single["isError"] is True
    assert json.loads(single["content"][0]["text"]) == single_reject
    assert bundle["isError"] is True
    assert json.loads(bundle["content"][0]["text"]) == partial_bundle
    assert success["isError"] is False
    assert json.loads(success["content"][0]["text"]) == admitted
    assert responses == []


def test_model_handlers_require_current_preconditions_and_exact_target() -> None:
    client = mock.Mock()
    server = HextileMcpServer(client=client)
    client.get_model_readiness.return_value = {"models": [{
        "pipeline_id": "sdxl", "id": "base", "selection_fingerprint": "fp",
    }]}
    client.get_model_download_queue.return_value = {"queued": [{
        "pipeline_id": "sdxl", "model_id": "base", "queue_entry_id": "entry",
    }], "downloads": []}
    server._install_model({"pipeline_id": "sdxl", "model_id": "base", "bundle": True,
                           "expected_selection_fingerprint": "fp"})
    client.get_model_readiness.assert_called_once_with([])
    client.install_model_bundle.assert_called_once_with("sdxl", "base", "fp")
    server._install_model({"pipeline_id": "sdxl", "model_id": "base", "bundle": False})
    client.install_model_single.assert_called_once_with("sdxl", "base")
    server._repair_model({"pipeline_id": "sdxl", "model_id": "base"})
    client.repair_model.assert_called_once_with("sdxl", "base")
    server._cancel_model_download({"pipeline_id": "sdxl", "model_id": "base",
                                   "expected_queue_entry_id": "entry"})
    client.cancel_model_download.assert_called_once_with("sdxl", "base", "entry")

    client.get_model_readiness.return_value = {"models": [{"pipeline_id": "sdxl", "id": "base"}]}
    with pytest.raises(HextileClientError):
        server._install_model({"pipeline_id": "sdxl", "model_id": "base", "bundle": True,
                               "expected_selection_fingerprint": "fp"})
    client.get_model_readiness.return_value = {"models": [{
        "pipeline_id": "sdxl", "id": "base", "selection_fingerprint": "new-fp",
    }]}
    with pytest.raises(HextileClientError) as stale_selection:
        server._install_model({"pipeline_id": "sdxl", "model_id": "base", "bundle": True,
                               "expected_selection_fingerprint": "fp"})
    assert stale_selection.value.status_code == 409
    client.get_model_download_queue.return_value = {"queued": [{
        "pipeline_id": "sdxl", "model_id": "base",
    }], "downloads": []}
    with pytest.raises(HextileClientError):
        server._cancel_model_download({"pipeline_id": "sdxl", "model_id": "base",
                                       "expected_queue_entry_id": "entry"})
    client.get_model_download_queue.return_value = {"queued": [{
        "pipeline_id": "sdxl", "model_id": "base", "queue_entry_id": "new-entry",
    }], "downloads": []}
    with pytest.raises(HextileClientError) as stale_entry:
        server._cancel_model_download({"pipeline_id": "sdxl", "model_id": "base",
                                       "expected_queue_entry_id": "entry"})
    assert stale_entry.value.status_code == 409
    with pytest.raises(HextileClientError):
        server._repair_model({"pipeline_id": "sdxl", "model_id": "base", "path": "/tmp/x"})
    with pytest.raises(HextileClientError):
        server._install_model({"pipeline_id": "sdxl", "model_id": "base", "bundle": False,
                               "approved": True})
    client.install_model_bundle.assert_called_once()
    client.cancel_model_download.assert_called_once()


@pytest.mark.parametrize("status", [403, 404, 409, 422])
def test_model_http_errors_remain_tool_errors(status: int) -> None:
    def rejected(req: Any, timeout: Any = None) -> None:
        raise urllib.error.HTTPError(
            url=req.full_url, code=status, msg="rejected", hdrs=None,
            fp=io.BytesIO(b'{"detail":"rejected"}'),
        )

    result = HextileMcpServer(client=Client(opener=rejected)).call_tool(
        "repair_model", {"pipeline_id": "sdxl", "model_id": "base"}
    )
    assert result["isError"] is True
    payload = json.loads(result["content"][0]["text"])
    assert payload["status_code"] == status
    assert payload["kind"] == "http"


def test_skill_tool_names_subset_of_mcp() -> None:
    skill = (ROOT / "skills" / "360-hextile" / "SKILL.md").read_text(encoding="utf-8")
    tools_section = re.search(
        r"^## Tools$(.*?)(?=^## |\Z)", skill, re.MULTILINE | re.DOTALL
    )
    assert tools_section is not None, "SKILL.md tools section missing"
    toolish = set(
        re.findall(
            r"^\|\s*`([a-z_][a-z0-9_]*)`\s*\|",
            tools_section.group(1),
            re.MULTILINE,
        )
    )
    # Every canonical tool must appear in the skill.
    missing_in_skill = set(TOOL_NAMES) - toolish
    assert not missing_in_skill, f"SKILL.md missing tools: {missing_in_skill}"
    # No toolish names outside the MCP list.
    extra = toolish - set(TOOL_NAMES)
    assert not extra, f"SKILL.md mentions unknown tools: {extra}"


def test_codex_installer_removes_complete_bare_mcp_section() -> None:
    config = """\
[mcp_servers.hextile]
command = "python3"
args = ["/old/mcp.py", "--legacy"]
env = { HEXTILE_TEST = "1" }

[features]
apps = true
"""
    cleaned = INSTALL_MODULE._remove_hextile_section(config)
    assert "mcp_servers.hextile" not in cleaned
    assert "/old/mcp.py" not in cleaned
    assert cleaned.strip() == '[features]\napps = true'


def test_codex_installer_toml_escapes_mcp_script_path(tmp_path: Path) -> None:
    script = tmp_path / 'quoted "dir"' / "hextile_mcp.py"
    block = INSTALL_MODULE.mcp_block(script)
    escaped = json.dumps(str(script.resolve()))
    assert f"args = [{escaped}]" in block


def test_skill_has_no_stale_spellings() -> None:
    skill = (ROOT / "skills" / "360-hextile" / "SKILL.md").read_text(encoding="utf-8")
    # Stale spellings must not appear as positive instructions.
    # "not `/api/lora-360`" is allowed once as a negation — flag raw path usage.
    assert ".workflow.json" not in skill
    assert "hextile mcp" not in skill.lower()
    # Forbid positive /api/lora-360 endpoint (allow "not … lora-360").
    for m in re.finditer(r"/api/lora-360", skill):
        start = max(0, m.start() - 20)
        window = skill[start : m.end() + 5]
        assert "not" in window.lower(), f"stale positive path near: {window!r}"


def test_client_connection_refused_message() -> None:
    def boom(_req, timeout=None):  # noqa: ANN001
        raise urllib.error.URLError(ConnectionRefusedError("Connection refused"))

    client = Client(opener=boom)
    with pytest.raises(HextileClientError) as ei:
        client.list_workflows()
    err = ei.value
    assert err.kind == "app_down"
    assert "isn't running" in str(err)
    assert "Launch 360 Hextile" in str(err)
    assert APP_DOWN_MSG in str(err)


def test_client_404_run_is_upgrade() -> None:
    def boom(req, timeout=None):  # noqa: ANN001
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"detail":"Not Found"}'),
        )

    client = Client(opener=boom)
    with pytest.raises(HextileClientError) as ei:
        client.run_workflow(workflow_id="quick-scout", dry_run=True)
    err = ei.value
    assert err.kind == "upgrade"
    assert "Upgrade 360 Hextile" in str(err)
    assert UPGRADE_MSG in str(err)


def test_probe_422_means_ok() -> None:
    def boom(req, timeout=None):  # noqa: ANN001
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=422,
            msg="Unprocessable",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"detail":"workflow_id is required"}'),
        )

    client = Client(opener=boom)
    result = client.probe()
    assert result["ok"] is True


def test_mcp_list_workflows_app_down_is_tool_error() -> None:
    def boom(_req, timeout=None):  # noqa: ANN001
        raise urllib.error.URLError(ConnectionRefusedError("Connection refused"))

    server = HextileMcpServer(client=Client(opener=boom))
    result = server.call_tool("list_workflows", {})
    assert result["isError"] is True
    text = result["content"][0]["text"]
    assert "isn't running" in text or "Launch 360 Hextile" in text


def test_mcp_tools_list_rpc() -> None:
    server = HextileMcpServer(client=Client(opener=lambda *a, **k: None))
    resp = server.handle_rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    )
    assert resp is not None
    names = [t["name"] for t in resp["result"]["tools"]]
    assert set(server._handlers) == set(names)
    discovered = {tool["name"]: tool for tool in resp["result"]["tools"]}
    opened = discovered["open_shader_workspace"]["inputSchema"]
    got = discovered["get_shader_update"]["inputSchema"]
    registered = discovered["register_shader_update"]["inputSchema"]
    created = discovered["shader_create_asset"]["inputSchema"]
    assert "oneOf" not in created
    assert {"request_id", "project_context_witness", "action", "template_id", "space", "source", "title"} <= set(created["properties"])
    edited = discovered["shader_edit"]["inputSchema"]
    package = {"shader_id": "aurora", "request_id": "req-1"}
    digest = "sha256:" + "ab" * 32
    lease = {"holder": "agent", "generation": 0}
    assert set(opened["required"]) == {"shader_id", "request_id"}
    assert set(opened["properties"]) == {"shader_id", "request_id"}
    assert set(got["required"]) == {"shader_id", "request_id"}
    assert set(registered["required"]) == {"schema", "shader_id", "request_id", "digest", "lease"}
    assert set(registered["properties"]) == {"schema", "shader_id", "request_id", "digest", "lease", "seen"}
    assert set(edited["required"]) == {"schema", "shader_id", "request_id", "edits"}
    assert set(edited["properties"]) == {"schema", "shader_id", "request_id", "edits", "origin", "lease", "seen",
                                         "expected_working_digest"}
    jsonschema.validate(package, opened)
    jsonschema.validate(package, got)
    jsonschema.validate({**package, "schema": 2, "digest": digest, "lease": lease}, registered)
    jsonschema.validate({**package, "schema": 2, "edits": [{"op": "set", "address": ["parameters", "fog"], "value": 0.2}]}, edited)
    for schema in (opened, got, registered, edited):
        assert schema["additionalProperties"] is False
        assert not {"apply", "approved", "git", "source", "path", "complete_candidate", "handle", "change_id"} & schema["properties"].keys()
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**package, "handle": "workspace_1"}, opened)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**package, "schema": 2, "edits": []}, edited)
    assert not any("git" in name or name in {"apply_shader", "compile_shader", "read_resource"} for name in names)
    assert discovered["get_shader_update"]["annotations"]["readOnlyHint"] is True
    assert discovered["open_shader_workspace"]["annotations"]["readOnlyHint"] is False
    assert discovered["register_shader_update"]["annotations"]["readOnlyHint"] is False
    for method in ("resources/list", "resources/read"):
        response = server.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": method, "params": {}})
        assert response["error"]["code"] == -32601
    assert names == list(EXPECTED_TOOLS) + [tool["name"] for tool in SHADER_EXTENSION_TOOLS]



_AUDIO_TOOLS = {
    "shader_get_audio": True, "audio_get_preparation": True, "audio_read_preview": True, "audio_read_signal": True,
    "shader_edit_audio": False, "audio_prepare_resource": False, "audio_prepare_analysis": False,
    "audio_prepare_signal": False, "audio_release_preparation": False,
}


def test_audio_tools_catalog_control_lane_and_guides() -> None:
    server = HextileMcpServer(client=Client(opener=lambda *a, **k: None))
    listed = {t["name"]: t for t in server.handle_rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]}
    for name, read_only in _AUDIO_TOOLS.items():
        assert listed[name]["annotations"] == {"readOnlyHint": read_only, "destructiveHint": False}, name
        assert listed[name]["inputSchema"]["additionalProperties"] is False, name
    # Preparation status/release stay serviceable in the reserved control lane; frozen companion retry too.
    assert {"audio_get_preparation", "audio_release_preparation", "get_shader_sequence",
            "control_shader_sequence"} <= hextile_mcp._CONTROL_TOOLS
    actions = {action for row in listed["control_shader_sequence"]["inputSchema"]["oneOf"]
               for action in row["properties"]["action"].get("enum", [row["properties"]["action"].get("const")])}
    assert "retry_companions" in actions
    latency = listed["update_app_preferences"]["inputSchema"]["properties"]["changes"]["properties"]
    assert {"type": "integer", "minimum": 0, "maximum": 500} in latency["audio_monitor_latency_ms"]["anyOf"]
    # Canonical guides name the real tools and the wait/refusal/paging/companion recovery.
    guides = {name: load_guide(name)["markdown"] for name in ("recipes", "recipes-detail", "best-practices")}
    shader_skill = (ROOT / "skills" / "shader" / "SKILL.md").read_text(encoding="utf-8")
    authoring = (ROOT / "skills" / "shader" / "references" / "authoring.md").read_text(encoding="utf-8")
    for text in (*guides.values(), shader_skill):
        for phrase in ("audio-signals/1", "shader_get_audio", "audio_prepare_signal", "audio_get_preparation",
                       "page_changed", "invalid_cursor", "next_step", "retry_companions"):
            assert phrase in text, phrase
    for phrase in ("shader_edit_audio", "stale_lease", "alias_in_code", "audio_outcome_unknown", "recipes-detail"):
        assert phrase in authoring, phrase
    for name in _AUDIO_TOOLS:
        assert name in guides["best-practices"] and name in guides["recipes-detail"] + guides["recipes"], name
    assert '"wait_s":25' in guides["recipes"] and "invalid_arguments" in guides["recipes-detail"]



_APP_AUDIO_OPERATIONS = """
import json, sys, types
try:
    import mcp.client.stdio  # noqa: F401
except ImportError:  # APP copilot imports the MCP SDK; discovery itself does not use it.
    for name in ("mcp", "mcp.client", "mcp.client.stdio"):
        sys.modules[name] = types.ModuleType(name)
    sys.modules["mcp"].ClientSession = sys.modules["mcp"].StdioServerParameters = object
    sys.modules["mcp.client.stdio"].stdio_client = None
from backend.api.models.native_render_contract import audio_signal_capabilities
print(json.dumps(audio_signal_capabilities()))
"""


def test_audio_tools_match_app_audio_signals_discovery() -> None:
    """Canonical Audio tools and edit commands equal APP audio-signals/1, read in a child process."""
    import subprocess

    app = ROOT.parents[2] / "360-HEXTILE-APP"
    assert (app / "backend").is_dir(), f"missing sibling APP: {app}"
    done = subprocess.run([sys.executable, "-c", _APP_AUDIO_OPERATIONS], cwd=app, capture_output=True,
                          text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    capability = json.loads(done.stdout.strip().splitlines()[-1])
    assert capability["contract"] == "audio-signals/1" and capability["available"] is True, capability
    assert set(_AUDIO_TOOLS) == set(capability["operations"]["tools"])
    edit = next(tool for tool in SHADER_EXTENSION_TOOLS if tool["name"] == "shader_edit_audio")
    commands = {row["properties"]["command"]["const"] for row in edit["inputSchema"]["properties"]["command"]["oneOf"]}
    assert commands == set(capability["operations"]["edit_commands"])


def test_mcp_initialize() -> None:
    server = HextileMcpServer()
    resp = server.handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        }
    )
    assert resp is not None
    assert resp["result"]["serverInfo"]["name"] == "hextile"
    assert resp["result"]["serverInfo"]["version"] == "0.6.36"
    assert resp["result"]["protocolVersion"] == "2024-11-05"
    assert "tools" in resp["result"]["capabilities"]
    instructions = resp["result"]["instructions"]
    assert 'get_live_context(view="shader")' in instructions
    assert "lost_to_human" in instructions and "workflow-schema" in instructions
    guidance = load_guide("workflow-schema", detail=True)["markdown"]
    for term in ("executable_capabilities", "execution_ready", "conventions/1", "modulation/2",
                 "keyboard/mouse", "MIDI/OSC/gamepad", "preflight_shader_sequence",
                 "get_shader_sequence", "control_shader_sequence"):
        assert term in guidance


def test_private_headers_are_request_local() -> None:
    seen: list[dict[str, str]] = []

    class _Resp:
        status = 200

        def read(self) -> bytes:
            return b"{}"

        def getcode(self) -> int:
            return 200

        def __enter__(self):
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req, timeout=None):  # noqa: ANN001
        seen.append({k.lower(): v for k, v in req.header_items()})
        return _Resp()

    client = Client(opener=opener, internal_mode=True)
    with client.request_headers(
        {"X-Hextile-Copilot-Token": "secret", "X-Hextile-Op": "op-a"}
    ):
        client.run_workflow(workflow_id="quick-scout")
    client.run_workflow(workflow_id="quick-scout")
    Client(opener=opener).run_workflow(workflow_id="quick-scout")

    assert seen[0]["x-hextile-copilot-token"] == "secret"
    assert seen[0]["x-hextile-op"] == "op-a"
    assert seen[0]["x-hextile-agent"] == "mcp"
    assert "x-hextile-copilot-token" not in seen[1]
    assert "x-hextile-op" not in seen[1]
    assert seen[2]["x-hextile-agent"] == "mcp"


def test_seed_client_uses_exact_job_routes_and_preserves_result() -> None:
    seen: list[tuple[str, str, Any, float | None]] = []
    request_id = "b7519ceb-e344-464d-923c-ef16e02050e6"
    receipt = {
        "job_id": request_id,
        "status": "partial",
        "completed_variations": [
            {"index": 2, "id": "v2", "path": "D:/seeds/v2.png", "seed": 42}
        ],
        "variation_errors": [{"index": 0, "message": "failed"}],
        "error": {"code": "generation_failed", "message": "one variation failed"},
    }

    class _Resp:
        status = 200

        def __init__(self, body: Any) -> None:
            self.body = body

        def read(self) -> bytes:
            return json.dumps(self.body).encode()

        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req, timeout=None):  # noqa: ANN001
        seen.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None, timeout))
        if req.get_method() == "GET":
            return _Resp(receipt)
        return _Resp({"job_id": request_id, "status": "accepted"})

    client = Client(opener=opener)
    ack = client.generate_seed("look", request_id=request_id, lora_path="lora", base_model="sdxl", n=4)
    assert ack == {"job_id": request_id, "status": "accepted"}
    assert seen[0][0:2] == ("POST", "http://127.0.0.1:8000/api/360-lora/jobs")
    assert seen[0][2] == {
        "request_id": request_id, "prompt": "look", "lora_path": "lora",
        "base_model": "sdxl", "num_variations": 4,
    }
    assert seen[0][3] == 30.0
    client.generate_seed(
        "look", request_id=request_id, lora_path="lora", base_model="sdxl", n=4,
        width=1600, height=800, resolution_preset="1600x800", cpu_offload=True,
        allow_low_vram=True,
    )
    assert seen[1][2] == {
        **seen[0][2], "width": 1600, "height": 800,
        "resolution_preset": "1600x800", "cpu_offload": True, "allow_low_vram": True,
    }
    assert client.get_seed_job(request_id) == receipt
    assert seen[2][0:2] == ("GET", f"http://127.0.0.1:8000/api/360-lora/jobs/{request_id}")
    client.cancel_seed(request_id)
    assert seen[3][0:2] == ("POST", f"http://127.0.0.1:8000/api/360-lora/jobs/{request_id}/cancel")
    with pytest.raises(HextileClientError, match="canonical UUID"):
        client.generate_seed("look", request_id="bad-id", lora_path="lora", base_model="sdxl")
    assert len(seen) == 4


def test_seed_tools_require_exact_ids_and_activity_keeps_seed_out_of_run() -> None:
    posted: list[dict[str, Any]] = []
    request_id = "b7519ceb-e344-464d-923c-ef16e02050e6"

    class FakeClient:
        def generate_seed(self, _prompt: str, **kwargs: Any) -> dict[str, Any]:
            return {"job_id": kwargs["request_id"], "run_id": "wrong-run", "status": "accepted"}

        def get_seed_job(self, job_id: str) -> dict[str, Any]:
            return {"job_id": job_id, "run_id": "wrong-run", "status": "partial", "completed_variations": [{"index": 2, "path": "D:/v2.png", "seed": 42}]}

        def cancel_seed(self, job_id: str) -> dict[str, Any]:
            return {"job_id": job_id, "run_id": "wrong-run", "status": "cancelling"}

        def post_activity(self, envelope: dict[str, Any]) -> None:
            posted.append(envelope)

    server = HextileMcpServer(client=FakeClient())  # type: ignore[arg-type]
    for name in ("generate_seed", "get_seed_job", "cancel_seed"):
        assert "job_id" in _tool_schema(name)["properties"] or name == "generate_seed"
        required = "request_id" if name == "generate_seed" else "job_id"
        assert required in _tool_schema(name)["required"]
        assert server.call_tool(name, {})["isError"] is True
    posted.clear()
    generated = server.call_tool("generate_seed", {
        "request_id": request_id, "prompt": "look", "lora_path": "lora", "base_model": "sdxl",
    })
    assert generated["isError"] is False
    got = server.call_tool("get_seed_job", {"job_id": request_id})
    assert got["isError"] is False
    assert json.loads(got["content"][0]["text"])["completed_variations"][0]["index"] == 2
    cancelled = server.call_tool("cancel_seed", {"job_id": request_id})
    assert cancelled["isError"] is False
    assert {event["seed"]["job_id"] for event in posted} == {request_id}
    assert not any("run" in event for event in posted)
    assert [event["seed"].get("status") for event in posted if event["phase"] != "started"] == ["accepted", "partial", "cancelling"]


def test_seed_tool_forwards_only_explicit_options() -> None:
    client = mock.Mock()
    server = HextileMcpServer(client=client)
    base = {
        "request_id": "b7519ceb-e344-464d-923c-ef16e02050e6",
        "prompt": "look", "lora_path": "lora", "base_model": "sdxl",
    }
    server._generate_seed(base)
    assert client.generate_seed.call_args == mock.call(
        "look", request_id=base["request_id"], lora_path="lora", base_model="sdxl", n=4,
    )
    server._generate_seed({
        **base, "width": 1600, "height": 800, "resolution_preset": "1600x800",
        "cpu_offload": False, "allow_low_vram": True, "approved": True,
    })
    assert client.generate_seed.call_args == mock.call(
        "look", request_id=base["request_id"], lora_path="lora", base_model="sdxl", n=4,
        width=1600, height=800, resolution_preset="1600x800",
        cpu_offload=False, allow_low_vram=True,
    )
    props = _tool_schema("generate_seed")["properties"]
    assert {"resolution_preset", "cpu_offload", "allow_low_vram"} <= set(props)
    assert "approved" not in props


def test_uncertain_seed_ack_names_recoverable_job_id() -> None:
    request_id = "b7519ceb-e344-464d-923c-ef16e02050e6"

    def timeout(_req: Any, timeout: Any = None) -> Any:
        raise urllib.error.URLError(TimeoutError("timed out"))

    client = Client(opener=timeout)
    with pytest.raises(HextileClientError) as caught:
        client.generate_seed("look", request_id=request_id, lora_path="lora", base_model="sdxl")
    assert caught.value.kind == "app_down"
    assert request_id in str(caught.value)
    assert "get_seed_job" in str(caught.value)


def test_save_workflow_rejects_builtin() -> None:
    client = Client(opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no HTTP")))
    with pytest.raises(HextileClientError) as ei:
        client.save_workflow("builtin", "x", {"pipeline": "sd21"})
    assert ei.value.status_code == 403
    assert "immutable" in str(ei.value).lower()


def test_delete_workflow_rejects_builtin() -> None:
    client = Client(opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no HTTP")))
    with pytest.raises(HextileClientError) as ei:
        client.delete_workflow("builtin", "quick-scout")
    assert ei.value.status_code == 403


def test_list_runs_sends_lifecycle_query() -> None:
    seen: dict[str, str] = {}

    class _Resp:
        status = 200

        def read(self) -> bytes:
            return json.dumps({"data": {"renders": []}}).encode()

        def getcode(self) -> int:
            return 200

        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req, timeout=None):  # noqa: ANN001
        seen["url"] = req.full_url
        return _Resp()

    client = Client(opener=opener)
    client.list_runs("archived")
    assert "lifecycle_status=archived" in seen["url"]
    assert seen["url"].rstrip("/").endswith("renders") or "/renders/" in seen["url"]


def test_queued_pass_tools_use_exact_routes_and_typed_schemas() -> None:
    qid = "a" * 32
    seen: list[tuple[str, str, Any]] = []
    replies = iter([
        (200, json.dumps({"queued_pass": {
            "id": qid, "scope": "current_pass", "active_pass_index": 1, "created_at": "t",
        }}).encode()),
        (200, json.dumps([{
            "id": qid, "scope": "current_pass", "active_pass_index": 1, "created_at": "t",
        }]).encode()),
        (204, b""),
    ])

    class _Resp:
        def __init__(self, status: int, body: bytes) -> None:
            self.status = status
            self._body = body

        def read(self) -> bytes:
            return self._body

        def getcode(self) -> int:
            return self.status

        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def opener(req: Any, timeout: Any = None) -> _Resp:
        seen.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None))
        return _Resp(*next(replies))

    client = Client(opener=opener)
    client.queue_render_pass("render 1", "current_pass", {"pipeline": "sd21"}, active_pass_index=1)
    client.list_queued_passes("render 1")
    assert client.remove_queued_pass("render 1", qid) is None
    assert seen == [
        ("POST", "http://127.0.0.1:8000/api/renders/render%201/queued-passes",
         {"scope": "current_pass", "config": {"pipeline": "sd21"}, "active_pass_index": 1}),
        ("GET", "http://127.0.0.1:8000/api/renders/render%201/queued-passes", None),
        ("DELETE", f"http://127.0.0.1:8000/api/renders/render%201/queued-passes/{qid}", None),
    ]
    queue = _tool_schema("queue_render_pass")
    assert queue["properties"]["scope"]["enum"] == ["current_pass", "all_passes"]
    assert queue["properties"]["active_pass_index"] == {"type": "integer", "minimum": 0, "default": 0}
    assert queue["required"] == ["render_id", "scope", "config"]
    assert _tool_schema("list_queued_passes")["required"] == ["render_id"]
    assert _tool_schema("remove_queued_pass")["required"] == ["render_id", "queued_pass_id"]
    assert _tool("list_queued_passes")["annotations"]["readOnlyHint"] is True
    assert _tool("remove_queued_pass")["annotations"]["destructiveHint"] is True


def test_get_guide_reads_real_markdown() -> None:
    listed = load_guide("index")
    assert set(listed["guides"]) == set(GUIDE_NAMES)
    assert set(load_guide("")["guides"]) == set(GUIDE_NAMES)
    for page in (listed, load_guide("")):
        prose = page["markdown"]
        assert "A workflow starts with get_capabilities." in prose
        assert "does not call get_capabilities." in prose
        assert "Shader edits use shader_edit, which saves itself; register_shader_update is only for the file-workspace flow." in prose
        assert "Read merge. Watch compile. Only the human moves the lease." in prose
        assert "A still is shader_preflight_still_export then shader_export_still using that preflight_request_id; no preview is needed first." in prose
        assert "A sequence is preflight_shader_sequence then render_shader_sequence." in prose
        assert "same saved hashes and the same frozen inputs." in prose
        assert "Width and height are top-level on shader_request_preview." in prose
        assert "preserve_360 is for Dome and Reframe; on Reframe send false for Direct or omit it for Preserve 360°." in prose
    guides = {name: load_guide(name)["markdown"] for name in GUIDE_NAMES}
    assert "shader.json" in guides["best-practices"]
    assert "seen" in guides["best-practices"]
    assert "stale_lease" in guides["best-practices"]
    assert "unused helpers" in guides["best-practices"]
    assert "mixed legacy Projects" in guides["best-practices"]
    assert "user's instruction" in guides["best-practices"]
    assert "accepted snapshot only" in guides["best-practices"]
    assert "shader.json" in guides["recipes"]
    assert "source.glsl" in guides["recipes"]
    assert "new request id" in guides["recipes"]
    assert "Read merge" in guides["recipes"]
    assert "Native render requests" not in guides["workflow-schema"]
    detail = load_guide("workflow-schema", detail=True)["markdown"]
    assert "shader.json" in detail
    assert "source.glsl" in detail
    assert "No GLSL bodies belong in durable JSON" in detail
    assert "Shader package" in detail
    assert "Register saves" in detail
    assert "Read merge. Watch compile. Only the human moves the lease." in guides["workflow-schema"]
    for name in ("gitignore.txt", "gitattributes.txt"):
        url = f"https://360hextile.com/static/templates/shaders/{name}"
        assert url in guides["best-practices"]
        assert url in guides["website-index"]
    assert "https://360hextile.com/docs/create/shader" in guides["website-index"]
    assert "https://360hextile.com/docs/user-guide/agent-mode" in guides["website-index"]
    schema = load_guide("workflow-schema")
    body = schema["markdown"]
    assert "HextileConfig" in body
    assert "input.source" in body or "`file` or `render`" in body
    site = load_guide("website-index")
    assert "360hextile.com/docs/hextile/" in site["markdown"]
    assert "get_guide" in site["markdown"]
    assert "https://360hextile.com/docs/user-guide/storage-and-backup" in site["markdown"]
    client = Client(opener=lambda *_a, **_k: pytest.fail("guides must be local"))
    client.post_activity = mock.Mock()  # APP telemetry is independent of local guide reads.
    server = HextileMcpServer(client=client)
    for name in ("index", *GUIDE_NAMES):
        response = server.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": "get_guide", "arguments": {"name": name}}})
        result = response["result"]
        assert result["isError"] is False
        assert json.loads(result["content"][0]["text"]) == load_guide(name)
        if name != "index":
            assert load_guide(name)["markdown"].strip()
    refused = server.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                "params": {"name": "get_guide", "arguments": {"name": "../../private"}}})
    assert refused["result"]["isError"] is True
    assert "Unknown guide" in refused["result"]["content"][0]["text"]


def test_get_guide_field_lookup_uses_closed_shader_schemas() -> None:
    schema = _tool_schema("get_guide")
    assert schema["additionalProperties"] is False
    assert {"name", "field", "detail"} <= schema["properties"].keys()
    preview = load_guide(field="shader_request_preview.output")
    variants = {row["variant"] for row in preview["records"]}
    assert "equirectangular" in variants and "dome" in variants
    assert all(row["tool"] == "shader_request_preview" for row in preview["records"])
    preserved = [row for row in preview["records"] if row["leaf"] == "preserve_360"]
    # Dome preservation and the Reframe method (the Reframe branch has no named variant).
    assert {row["variant"] for row in preserved} == {"dome", "unspecified"}
    width = load_guide(field="output.width")
    assert width["answer"] == "width is top-level on shader_request_preview"
    assert "nearest" not in width
    assert any(row["tool"] == "shader_request_preview" and row["variant"] == "top-level" and row["leaf"] == "width"
               for row in width["records"])
    unknown = load_guide(field="output.not_a_real_leaf")
    assert "answer" not in unknown
    assert 1 <= len(unknown["nearest"]) <= 5
    opened = next(tool["description"] for tool in TOOLS if tool["name"] == "open_shader_workspace")
    assert opened.startswith("Use to get a Shader ready for shader_edit") and "Pass shader_id and request_id only." in opened
    assert "recorded result" in opened
    for phrase in ("Attach native files", "materialize", "authoring.md", "before attaching", "source-modules/1",
                   "Leave Apply to the human"):
        assert phrase not in opened
    local = Client(opener=lambda *a, **k: pytest.fail("field lookup needs no HTTP"))
    local.post_activity = mock.Mock()
    server = HextileMcpServer(client=local)
    reply = server.call_tool("get_guide", {"field": "output.width"})
    assert reply["isError"] is False
    body = json.loads(reply["content"][0]["text"])
    assert body["answer"] == width["answer"]
    encoded = json.dumps(body)
    assert encoded.index(body["answer"]) < encoded.find("nearest") or "nearest" not in body


def test_mcp_get_guide_and_save_builtin() -> None:
    local = Client(opener=lambda *a, **k: pytest.fail("local guide needs no HTTP"))
    local.post_activity = mock.Mock()
    server = HextileMcpServer(client=local)
    ok = server.call_tool("get_guide", {"name": "recipes"})
    assert ok["isError"] is False
    assert "list_360_loras" in ok["content"][0]["text"]
    err = server.call_tool(
        "save_workflow",
        {"origin": "builtin", "id": "nope", "document": {"pipeline": "sd21"}},
    )
    assert err["isError"] is True
    assert "immutable" in err["content"][0]["text"].lower()


_COOKBOOK_IDS = (
    "coordinates",
    "direction-ramp",
    "clock-pose",
    "playable-pose",
    "heightfield",
    "sphere-trace",
    "repetition",
    "still-image",
    "history",
    "palette-fog-light",
    "graphic-print",
    "poles-seam",
    "landscape-flythrough",
    "tunnel-flight",
    "still-on-sphere",
    "playable-flight",
)
_COOKBOOK_FIELDS = (
    "Visual intent:",
    "Prerequisites:",
    "Construction:",
    "Controls:",
    "Variations:",
    "Performance:",
    "Troubleshooting:",
    "360:",
    "Combinations:",
    "Provenance:",
    "Evidence:",
    "Adaptation:",
)
_COOKBOOK_TAGS = {
    "direction", "camera", "playable", "heightfield", "march", "repetition",
    "image", "history", "lighting", "palette", "graphic", "poles", "performance",
}
_PERSONAL_ALIASES = (
    "28d544abba10", "5bbc7a261cd4", "0141596f2afb", "d199fba6f51d",
    "b96c13e83264", "63e49d6a35b0", "c042ecbf2cca", "44afa9d78275",
    "2881cd4ab7a0", "4d7d2915748c",
)


def _canonical_guide_json(result: dict[str, Any]) -> bytes:
    return json.dumps(
        result, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def _cookbook_server() -> HextileMcpServer:
    client = Client(opener=lambda *_a, **_k: pytest.fail("guides must be local"))
    client.post_activity = mock.Mock()
    return HextileMcpServer(client=client)


class _CookbookReadSpy:
    def __init__(self, handle: Any, reads: list[int]) -> None:
        self._handle = handle
        self._reads = reads

    def read(self, n: int = -1) -> bytes:
        self._reads.append(n)
        return self._handle.read(n)

    def __enter__(self) -> "_CookbookReadSpy":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self._handle.close()
        return False


def _spy_cookbook_reads(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    reads: list[int] = []
    real_open = Path.open

    def wrapped(self: Path, *args: Any, **kwargs: Any) -> Any:
        handle = real_open(self, *args, **kwargs)
        mode = args[0] if args else kwargs.get("mode", "r")
        if self.name == "shader-cookbook.md" and "r" in str(mode) and "w" not in str(mode):
            return _CookbookReadSpy(handle, reads)
        return handle

    monkeypatch.setattr(Path, "open", wrapped)
    return reads


def _use_cookbook_root(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    monkeypatch.setattr(hextile_mcp, "_GUIDE_ROOT", root)


def _expect_cookbook_error(message: str) -> None:
    with pytest.raises(HextileClientError) as caught:
        load_guide("shader-cookbook")
    assert str(caught.value) == message
    assert caught.value.kind == "other"


@pytest.mark.parametrize("case", [
    "missing-file",
    "missing-split",
    "duplicate-split",
    "longer-heading-only",
    "invalid-utf8",
    "raw-50000-ok",
    "raw-50001-refuse",
    "raw-50001-non-utf8-before-decode",
    "index-6000-ok",
    "index-6001-refuse",
    "trim-does-not-save-prefix",
    "json-overflow",
    "longer-heading-beside-exact",
    "real-page",
    "field-wins",
    "malformed-detail",
    "unknown-and-traversal",
])
def test_shader_cookbook_bounds_privacy_and_split(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    reads = _spy_cookbook_reads(monkeypatch)
    page = tmp_path / "shader-cookbook.md"

    def plant(payload: bytes) -> None:
        page.write_bytes(payload)
        _use_cookbook_root(monkeypatch, tmp_path)

    if case == "missing-file":
        _use_cookbook_root(monkeypatch, tmp_path)
        _expect_cookbook_error("Guide file missing: shader-cookbook.md")
        assert reads == []
        return

    if case == "missing-split":
        plant(b"no marker\n")
        _expect_cookbook_error("shader-cookbook is missing its cards split")
        return

    if case == "duplicate-split":
        plant(b"idx\n## Cards\n## Cards\n")
        _expect_cookbook_error("shader-cookbook has a malformed cards split")
        return

    if case == "longer-heading-only":
        plant(b"## Cards tonight\nbody\n")
        _expect_cookbook_error("shader-cookbook is missing its cards split")
        return

    if case == "invalid-utf8":
        plant(b"abc\xff\n")
        _expect_cookbook_error("Guide file is not UTF-8")
        assert reads == [50001]
        return

    if case == "raw-50000-ok":
        prefix = b"a\n"
        marker = b"## Cards\n"
        raw = prefix + marker + (b"x" * (50000 - len(prefix) - len(marker)))
        assert len(raw) == 50000
        plant(raw)
        short = load_guide("shader-cookbook")
        full = load_guide("shader-cookbook", detail=True)
        assert short["markdown"] == "a\n"
        assert full["markdown"].encode("utf-8") == raw
        assert short["detail"] is False and full["detail"] is True
        assert all(len(_canonical_guide_json(item)) <= 65536 for item in (short, full))
        assert reads == [50001, 50001]
        return

    if case == "raw-50001-refuse":
        head = b"a\n## Cards\n"
        plant(head + (b"y" * (50001 - len(head))))
        assert page.stat().st_size == 50001
        _expect_cookbook_error("shader-cookbook exceeds its size bound")
        assert reads == [50001]
        return

    if case == "raw-50001-non-utf8-before-decode":
        plant(b"\xff" * 50001)
        _expect_cookbook_error("shader-cookbook exceeds its size bound")
        assert reads == [50001]
        return

    if case == "index-6000-ok":
        prefix = b"a" * 5999 + b"\n"
        assert len(prefix) == 6000
        plant(prefix + b"## Cards\ncard\n")
        short = load_guide("shader-cookbook")
        full = load_guide("shader-cookbook", detail=True)
        assert short["markdown"] == prefix.decode("utf-8")
        assert len(short["markdown"].encode("utf-8")) == 6000
        assert "## Cards" in full["markdown"]
        assert "## Cards" not in short["markdown"]
        return

    if case == "index-6001-refuse":
        plant((b"b" * 6000) + b"\n## Cards\ncard\n")
        _expect_cookbook_error("shader-cookbook index exceeds its size bound")
        return

    if case == "trim-does-not-save-prefix":
        prefix = (b" " * 6001) + b"\n"
        assert len(prefix) > 6000
        assert len((prefix.decode("utf-8").rstrip() + "\n").encode("utf-8")) <= 6000
        plant(prefix + b"## Cards\ncard\n")
        _expect_cookbook_error("shader-cookbook index exceeds its size bound")
        return

    if case == "json-overflow":
        prefix = b"idx\n"
        raw = prefix + b"## Cards\n" + (b"\x01" * 12000) + b"\n"
        assert len(raw) <= 50000 and len(prefix) <= 6000
        plant(raw)
        alone = {
            "name": "shader-cookbook",
            "path": str(page),
            "markdown": "idx\n",
            "detail": False,
        }
        assert len(_canonical_guide_json(alone)) <= 65536
        for flag in (False, True):
            with pytest.raises(HextileClientError) as caught:
                load_guide("shader-cookbook", detail=flag)
            assert str(caught.value) == "shader-cookbook result exceeds its size bound"
            assert caught.value.kind == "other"
        return

    if case == "longer-heading-beside-exact":
        plant(b"## Cards tonight\n## Cards\nbody\n")
        full = load_guide("shader-cookbook", detail=True)
        assert full["markdown"] == "## Cards tonight\n## Cards\nbody\n"
        assert full["detail"] is True
        short = load_guide("shader-cookbook")
        assert short["markdown"] == "## Cards tonight\n"
        return

    if case == "field-wins":
        found = load_guide(name="not-a-guide", field="output.width")
        assert found["answer"] == "width is top-level on shader_request_preview"
        again = load_guide(name="../shader-cookbook", field="shader_request_preview.output")
        assert again["records"]
        assert reads == []
        return

    if case == "malformed-detail":
        reply = _cookbook_server().call_tool(
            "get_guide", {"detail": "yes", "field": "output.width"},
        )
        assert reply["isError"] is True
        assert "detail must be a boolean" in reply["content"][0]["text"]
        assert "width is top-level" not in reply["content"][0]["text"]
        assert reads == []
        return

    if case == "unknown-and-traversal":
        for name in ("../../private", "shader-cookbook/../../secrets", "../shader-cookbook"):
            with pytest.raises(HextileClientError) as caught:
                load_guide(name)
            assert str(caught.value).startswith("Unknown guide ")
            assert caught.value.kind == "other"
        refused = _cookbook_server().handle_rpc({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "get_guide", "arguments": {"name": "../../private"}},
        })
        assert refused["result"]["isError"] is True
        assert "Unknown guide" in refused["result"]["content"][0]["text"]
        assert reads == []
        return

    if case != "real-page":
        raise AssertionError(case)

    short = load_guide("shader-cookbook")
    full = load_guide("shader-cookbook", detail=True)
    assert reads == [50001, 50001]
    assert set(short) == {"name", "path", "markdown", "detail"}
    assert set(full) == {"name", "path", "markdown", "detail"}
    assert short["name"] == full["name"] == "shader-cookbook"
    assert short["detail"] is False and full["detail"] is True
    assert str(short["path"]).endswith("shader-cookbook.md")
    assert short["path"] == full["path"]
    assert isinstance(short["markdown"], str) and isinstance(full["markdown"], str)
    disk = Path(full["path"]).read_bytes()
    assert len(disk) <= 50000
    assert b"\r" not in disk
    text = disk.decode("utf-8")
    assert full["markdown"] == text
    lines = text.splitlines(keepends=True)
    markers = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == "## Cards"]
    assert markers == [markers[0]] and len(markers) == 1
    prefix = "".join(lines[:markers[0]])
    assert len(prefix.encode("utf-8")) <= 6000
    assert short["markdown"] == prefix.rstrip() + "\n"
    assert len(short["markdown"].encode("utf-8")) <= 6000
    assert "## Cards" not in short["markdown"]
    assert "### coordinates" not in short["markdown"]
    assert "## Cards" in full["markdown"]
    for item in (short, full):
        assert len(_canonical_guide_json(item)) <= 65536
    positions = [short["markdown"].index(f"{name} —") for name in _COOKBOOK_IDS]
    assert positions == sorted(positions)
    headings = [full["markdown"].index(f"### {name}\n") for name in _COOKBOOK_IDS]
    assert headings == sorted(headings)
    for part in full["markdown"].split("\n### ")[1:]:
        spots = [part.find("\n" + label) for label in _COOKBOOK_FIELDS]
        assert all(spot >= 0 for spot in spots)
        assert spots == sorted(spots)
        tag_line = next(line for line in part.splitlines() if "Tags:" in line)
        tags = [tag.strip() for tag in tag_line.split("Tags:", 1)[1].strip().rstrip(".").split(",") if tag.strip()]
        assert 1 <= len(tags) <= 4
        assert set(tags) <= _COOKBOOK_TAGS
    # Cards carry no code; the one fenced section is the spectrum guide (TS4.1), whose GLSL is its contract.
    assert "```" not in full["markdown"].split("\n## Using the spectrum in a shader\n")[0]
    assert all(alias not in full["markdown"] for alias in _PERSONAL_ALIASES)
    listed = load_guide("index")
    assert listed["hint"] == "Call get_guide with name= one of these titles."
    assert 'A Shader technique question is get_guide(name="shader-cookbook") and does not open a Shader.' in listed["markdown"]
    assert "A workflow starts with get_capabilities." in listed["markdown"]
    guide = next(tool for tool in TOOLS if tool["name"] == "get_guide")
    assert "shader cookbook" in guide["description"]
    assert "shader-cookbook" in guide["inputSchema"]["properties"]["name"]["description"]
    detail_help = guide["inputSchema"]["properties"]["detail"]["description"]
    assert "Native render requests" in detail_help
    assert "exact ## Cards" in detail_help
    assert "list_360_loras" in load_guide("recipes")["markdown"]
    skill = (ROOT / "skills" / "shader" / "SKILL.md").read_text(encoding="utf-8")
    connect, _, edit = skill.partition("## Edit")
    assert "shader-cookbook" not in connect
    assert 'get_guide(name="shader-cookbook")' in edit


def test_codex_install_copies_references(tmp_path: Path) -> None:
    INSTALL_MODULE.ensure_skills(tmp_path, dry_run=False)
    dest = tmp_path / ".agents" / "skills" / "360-hextile" / "references" / "best-practices.md"
    assert dest.is_file()
    assert "Authority" in dest.read_text(encoding="utf-8")


def _tool(name: str) -> dict[str, Any]:
    for tool in TOOLS:
        if tool["name"] == name:
            return tool
    raise AssertionError(f"missing tool {name}")


def _tool_schema(name: str) -> dict[str, Any]:
    return _tool(name)["inputSchema"]


def test_every_tool_input_schema_is_a_top_level_object() -> None:
    # Claude Code rejects the whole tools/list when any inputSchema lacks type:object.
    assert [tool["name"] for tool in TOOLS if tool["inputSchema"].get("type") != "object"] == []


def test_marketplace_readme_lists_every_mcp_tool() -> None:
    readme = (ROOT.parents[1] / "README.md").read_text(encoding="utf-8")
    listed = re.findall(r"^\| `([a-z0-9_]+)` \|", readme.split("### `hextile` MCP server")[1].split("\n### ")[0], re.M)
    listed_tools = TOOLS + hextile_mcp.SHADER_EXTENSION_TOOLS
    assert sorted(listed) == sorted(tool["name"] for tool in listed_tools)
    assert f"— {len(listed_tools)} tools" in readme


def test_batch_tool_schemas_forbid_additional_properties() -> None:
    for name in sorted(_BATCH_TOOLS):
        schema = _tool_schema(name)
        assert schema.get("additionalProperties") is False
        for prop in (schema.get("properties") or {}).values():
            if isinstance(prop, dict) and prop.get("type") == "object" and "properties" in prop:
                assert prop.get("additionalProperties") is False, name


def test_batch_unavailable_is_capability_error() -> None:
    def boom(req, timeout=None):  # noqa: ANN001
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=409,
            msg="Conflict",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"code":"batch_unavailable","message":"Batch workflows are disabled"}'),
        )

    client = Client(opener=boom)
    with pytest.raises(HextileClientError) as ei:
        client.list_batches()
    err = ei.value
    assert err.kind == "capability"
    assert err.status_code == 409
    assert BATCH_UNAVAILABLE_MSG in str(err)
    payload = error_payload(err)
    assert payload["ok"] is False
    assert payload["kind"] == "capability"
    assert payload["code"] == "batch_unavailable"

    server = HextileMcpServer(client=Client(opener=boom))
    result = server.call_tool("list_batches", {})
    assert result["isError"] is True
    text = result["content"][0]["text"]
    assert "batch_unavailable" in text
    assert "unavailable" in text.lower()


def test_batch_missing_route_is_capability_error() -> None:
    def boom(req, timeout=None):  # noqa: ANN001
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"detail":"Not Found"}'),
        )

    client = Client(opener=boom)
    with pytest.raises(HextileClientError) as ei:
        client.preflight_batch(
            {
                "idempotency_key": "k",
                "workflow": {"kind": "catalog", "id": "upres-still", "origin": "builtin"},
                "input": {"kind": "folder", "path": "D:/in"},
                "output": {"directory": "D:/out", "format": "png"},
            }
        )
    assert ei.value.kind == "capability"


def test_unknown_batch_job_stays_http() -> None:
    def boom(req, timeout=None):  # noqa: ANN001
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"code":"unknown_job","message":"unknown job"}'),
        )

    client = Client(opener=boom)
    with pytest.raises(HextileClientError) as ei:
        client.get_batch("01Jmissing")
    assert ei.value.kind == "http"
    assert ei.value.status_code == 404


def test_get_batch_preflight_polls_scanning(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    class FakeClient:
        def get_batch_preflight(self, preflight_id: str, **kwargs: Any) -> dict[str, Any]:
            calls["n"] += 1
            if calls["n"] < 3:
                return {"status": "scanning", "can_start": False, "preflight_id": preflight_id}
            return {
                "status": "ready",
                "can_start": True,
                "spec_hash": "sha256:abc",
                "preflight_id": preflight_id,
                "issues": [],
            }

    sleeps: list[float] = []
    monkeypatch.setattr("hextile_mcp.time.sleep", lambda s: sleeps.append(s))
    server = HextileMcpServer(client=FakeClient())  # type: ignore[arg-type]
    result = server.call_tool("get_batch_preflight", {"preflight_id": "pf1"})
    assert result["isError"] is False
    body = json.loads(result["content"][0]["text"])
    assert body["status"] == "ready"
    assert body["spec_hash"] == "sha256:abc"
    assert calls["n"] == 3
    assert sleeps == [2.0, 4.0]


def test_batch_activity_omits_run_id() -> None:
    posted: list[dict[str, Any]] = []

    class FakeClient:
        def start_batch(self, **kwargs: Any) -> dict[str, Any]:
            return {"job_id": "01Jbatch", "run_id": "01Jbatch", "status": "queued"}

        def post_activity(self, envelope: dict[str, Any]) -> None:
            posted.append(envelope)

        def cancel_batch(self, job_id: str, **kwargs: Any) -> dict[str, Any]:
            return {"job_id": job_id, "run_id": job_id, "status": "cancelled"}

    server = HextileMcpServer(client=FakeClient())  # type: ignore[arg-type]
    ok = server.call_tool(
        "start_batch",
        {
            "preflight_id": "pf1",
            "spec_hash": "sha256:abc",
            "idempotency_key": "k1",
        },
    )
    assert ok["isError"] is False
    phases = [e["phase"] for e in posted]
    assert "started" in phases and "succeeded" in phases
    for envelope in posted:
        assert envelope["tool"] == "start_batch"
        assert "run" not in envelope
    posted.clear()
    cancelled = server.call_tool(
        "cancel_batch",
        {"job_id": "01Jbatch", "idempotency_key": "k2", "expected_revision": 1},
    )
    assert cancelled["isError"] is False
    assert any(e["phase"] == "cancelled" for e in posted)
    for envelope in posted:
        assert "run" not in envelope


def test_py_files_compile() -> None:
    import py_compile

    for rel in (
        "mcp/hextile_client.py",
        "mcp/hextile_mcp.py",
        "codex/install.py",
        "tests/test_tool_list_drift.py",
    ):
        py_compile.compile(str(ROOT / rel), doraise=True)


def test_cookbook_spectrum_section_matches_generated_names() -> None:
    text = load_guide("shader-cookbook", detail=True)["markdown"]
    section = text.split("## Using the spectrum in a shader\n", 1)[1].split("\n## ", 1)[0]
    assert "SCount" in section and "SHistory(" in section and "SPeak(" in section and "SHistoryRows" in section
    assert "hxSpectrum" not in text and "hxSpectrumHistory" not in text  # public names only
    for example in ("Bars with peak caps", "Radial spectrum", "Scrolling waterfall", "Spectrum landscape"):
        assert example in section
    assert "SHistory(x, below)" in section and "height(uv)" in section
    assert "Using the spectrum in a shader" in load_guide("shader-cookbook")["markdown"]  # the index points at the section
    recipes = load_guide("recipes")["markdown"]
    assert ("Audio visualizer: prepare a Spectrum signal, create_signal, read `<alias>Count`/`<alias>(i)` in GLSL; "
            "call `<alias>History(x, age)` for waterfalls (History turns on when the shader uses it)") in recipes
