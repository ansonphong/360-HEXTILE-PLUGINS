"""Typed Mirror writes and committed-result recovery through the native HTTP contract."""

import json

import pytest

from test_app_settings_storage_mcp import _native, _payload, _preferences, _server, _tool


RENDER = "render-123"
PARENT = "source_123"
NODE = "012345abcdef"
OTHER_NODE = "012345abcdee"
CATALOG = "/api/plugins/catalog"
MIRROR = f"/api/renders/{RENDER}/mirror"
GRAPH = f"/api/renders/{RENDER}/graph"
SETTINGS = "/api/settings"
PARAMS = {"mode": "fold", "axis_yaw": 180, "axis_pitch": -25.5}
REQUEST = {"render_id": RENDER, "parent_id": PARENT, **PARAMS, "axis_yaw": -180}
DIMENSIONS = {"width": 2048, "height": 1024}
SECRET = "D:/private/renders/pano.png"
BAKE = {"available": True, "inventory_state": "included", "policy_state": "qualified"}
TOOL = {
    "id": "tool", "type": "viewer.tool", "schema_version": 1, "status": "supported",
    "native_adapter": "mirror.viewer.v1", "contract_version": "viewer-tool/1",
    "enablement_setting": "edit_mirror_enabled", "available": True,
    "operation_access": {"bake": BAKE},
}
PACKAGE = {
    "id": "hextile.edit.mirror", "kind": "bundled", "version": "1", "schema_version": 1, "enabled": True,
    "implementation": {"kind": "bundled", "descriptor_version": "1"},
}


def _json(status, value):
    return status, json.dumps(value).encode()


def _catalog(tool=TOOL, **package_changes):
    return _json(200, {"packages": [{
        **PACKAGE, "contributions": [tool], **package_changes,
    }]})


@pytest.mark.parametrize("option", [{}, {"output_format": "jpg", "mode": "reflect"}])
def test_mirror_sends_explicit_source_and_native_axes_and_projects_acknowledgement(option):
    tool = _tool("apply_render_mirror")
    assert set(tool["inputSchema"]["required"]) == {"render_id", "parent_id", "mode", "axis_yaw", "axis_pitch"}
    assert tool["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    server, _, calls = _server({
        ("GET", CATALOG): _catalog(),
        ("POST", MIRROR): _json(200, {"render_id": RENDER, "node_id": NODE, "path": SECRET, **DIMENSIONS}),
    })
    result = server.call_tool("apply_render_mirror", {**REQUEST, **option})
    assert not result["isError"]
    assert _payload(result) == {"render_id": RENDER, "parent_id": PARENT, "node_id": NODE, **DIMENSIONS}
    assert _native(calls) == [
        {"method": "GET", "path": CATALOG, "query": "", "body": None},
        {"method": "POST", "path": MIRROR, "query": "", "body": {
            "parent_id": PARENT, **PARAMS, "axis_yaw": -180, **option,
        }},
    ]


@pytest.mark.parametrize("change", [
    {"render_id": "../other"}, {"parent_id": ""}, {"mode": "swap"}, {"axis_yaw": "10"},
    {"axis_yaw": float("inf")}, {"axis_pitch": True}, {"axis_pitch": 90.01},
    {"output_format": None}, {"output_format": "webp"}, {"enabled": True},
])
def test_mirror_invalid_arguments_are_refused_before_native_io(change):
    server, _, calls = _server({})
    result = server.call_tool("apply_render_mirror", {**REQUEST, **change})
    assert result["isError"]
    assert _payload(result)["status_code"] == 422
    assert _native(calls) == []


@pytest.mark.parametrize("catalog", [
    _json(404, {"detail": "Not Found"}), _json(200, {"packages": []}),
    _catalog(kind="external"), _catalog(contributions=[TOOL, TOOL]),
    _catalog(contributions=[TOOL, {**TOOL, "id": "other"}]),
    _catalog(version="2"), _catalog(schema_version=True), _catalog(enabled=None), _catalog(host_api="2"),
    _catalog(host_api="/v2"),
    _catalog(implementation={"kind": "external", "descriptor_version": "1"}),
    _catalog(implementation={"kind": "bundled", "descriptor_version": "2"}),
    _json(200, {"packages": [{"id": PACKAGE["id"], "kind": "bundled", "contributions": [TOOL]}]}),
    _catalog({**TOOL, "schema_version": "1"}), _catalog({**TOOL, "available": "true"}),
    _catalog({**TOOL, "enablement_setting": "edit_offset_enabled"}),
    _catalog({**TOOL, "id": "other"}), _catalog({**TOOL, "type": "image.operation"}),
    _catalog({**TOOL, "native_adapter": "mirror.viewer.v2"}),
    _catalog({**TOOL, "contract_version": "viewer-tool/2"}),
    _catalog({**TOOL, "operation_access": {"preview": BAKE}}),
    _catalog({**TOOL, "operation_access": {"bake": BAKE, "preview": BAKE}}),
    _catalog({**TOOL, "operation_access": {"bake": {**BAKE, "policy_state": "policy_unqualified"}}}),
])
def test_mirror_never_writes_to_a_legacy_or_unqualified_peer(catalog):
    server, _, calls = _server({
        ("GET", CATALOG): catalog,
        ("POST", MIRROR): _json(200, {"render_id": RENDER, "node_id": NODE, **DIMENSIONS}),
    })
    result = server.call_tool("apply_render_mirror", REQUEST)
    assert result["isError"]
    assert _payload(result)["code"] == "mirror_update_required"
    assert [call["path"] for call in _native(calls)] == [CATALOG]


def test_mirror_rechecks_catalog_before_a_later_bake():
    responses = {
        ("GET", CATALOG): _catalog(),
        ("POST", MIRROR): _json(200, {"render_id": RENDER, "node_id": NODE, **DIMENSIONS}),
    }
    server, _, calls = _server(responses)
    assert not server.call_tool("apply_render_mirror", REQUEST)["isError"]
    disabled = {**BAKE, "available": False, "reason": "disabled"}
    responses[("GET", CATALOG)] = _catalog({
        **TOOL, "available": False, "reason": "disabled", "operation_access": {"bake": disabled},
    }, enabled=False)
    denied = server.call_tool("apply_render_mirror", REQUEST)
    assert denied["isError"]
    assert _payload(denied)["code"] == "plugin_operation_unavailable"
    assert [call["path"] for call in _native(calls)] == [CATALOG, MIRROR, CATALOG]


@pytest.mark.parametrize("catalog", [
    _catalog(enabled=False),
    _catalog({**TOOL, "available": False}),
    _catalog({**TOOL, "operation_access": {"bake": {**BAKE, "inventory_state": "missing"}}}),
    _catalog({**TOOL, "operation_access": {"bake": {"available": True, "policy_state": "qualified"}}}),
])
def test_mirror_requires_included_inventory_and_availability_even_if_bake_is_advertised(catalog):
    server, _, calls = _server({("GET", CATALOG): catalog})
    result = server.call_tool("apply_render_mirror", REQUEST)
    assert result["isError"]
    assert _payload(result)["code"] == "plugin_operation_unavailable"
    assert [call["path"] for call in _native(calls)] == [CATALOG]


@pytest.mark.parametrize("ack,code", [
    (_json(403, {"detail": {"code": "plugin_operation_unavailable", "message": SECRET}}), "plugin_operation_unavailable"),
    (_json(404, {"detail": SECRET}), "mirror_source_unavailable"),
    (_json(500, {"detail": SECRET}), "mirror_outcome_unknown"),
    (_json(200, {"render_id": "other", "node_id": NODE, **DIMENSIONS}), "mirror_outcome_unknown"),
    ((200, b"not JSON"), "mirror_outcome_unknown"),
    ("down", "mirror_outcome_unknown"),
])
def test_mirror_unknown_or_refused_write_is_never_replayed(ack, code):
    server, _, calls = _server({("GET", CATALOG): _catalog(), ("POST", MIRROR): ack})
    result = server.call_tool("apply_render_mirror", REQUEST)
    error = _payload(result)
    assert result["isError"] and error["code"] == code
    assert [call["path"] for call in _native(calls)] == [CATALOG, MIRROR]
    assert SECRET not in result["content"][0]["text"]
    if code == "mirror_outcome_unknown":
        assert error["kind"] == code
        assert error["receipt"] == {
            "state": "unknown", "render_id": RENDER, "parent_id": PARENT, "reconcile": "list_render_mirrors",
        }

def test_mirror_recovery_lists_only_committed_matching_nodes_without_discovery_or_paths():
    assert _tool("list_render_mirrors")["annotations"]["readOnlyHint"]
    stored = {
        "id": NODE, "parent": PARENT, "op": "mirror", "status": "final", "path": SECRET,
        "created_at": "2026-12-03T19:00:00+00:00", "params": PARAMS, **DIMENSIONS,
    }
    root = {key: value for key, value in stored.items() if key != "parent"}
    root_id = "123456abcdec"
    server, _, calls = _server({("GET", GRAPH): _json(200, {"nodes": [
        {**root, "id": root_id}, {**stored, "id": OTHER_NODE}, {**stored, "id": "123456abcdef", "status": "draft"},
        {**stored, "id": "123456abcdee", "parent": "other"}, {**stored, "id": "123456abcded", "op": "offset"}, stored,
    ]})})
    query = {"render_id": RENDER, "parent_id": PARENT, "limit": 1}
    result = server.call_tool("list_render_mirrors", query)
    assert not result["isError"]
    assert _payload(result) == {"render_id": RENDER, "mirrors": [{
        "node_id": NODE, "parent_id": PARENT, "created_at": stored["created_at"], **PARAMS, **DIMENSIONS,
    }], "next_after_node_id": NODE}
    page = _payload(server.call_tool("list_render_mirrors", {**query, "after_node_id": NODE}))
    assert [row["node_id"] for row in page["mirrors"]] == [OTHER_NODE]
    assert page["next_after_node_id"] is None
    exact = _payload(server.call_tool("list_render_mirrors", {**query, "node_id": OTHER_NODE}))
    assert [row["node_id"] for row in exact["mirrors"]] == [OTHER_NODE]
    historical = _payload(server.call_tool("list_render_mirrors", {"render_id": RENDER, "node_id": root_id}))
    assert historical["mirrors"][0]["parent_id"] is None
    stale = _payload(server.call_tool("list_render_mirrors", {**query, "after_node_id": "123456abcdee"}))
    assert stale["code"] == "mirror_cursor_stale"
    assert all(call["path"] == GRAPH for call in _native(calls))


def test_mirror_reports_the_graph_limit_instead_of_a_false_empty_page():
    oversized = b" " * (1024 * 1024) + b'{"nodes":[]}'
    server, _, _ = _server({("GET", GRAPH): (200, oversized)})
    result = server.call_tool("list_render_mirrors", {"render_id": RENDER})
    assert result["isError"]
    assert _payload(result)["code"] == "mirror_graph_too_large"


def test_mirror_preference_is_optional_for_old_peers_and_checks_the_write_acknowledgement():
    old = _preferences()
    old.pop("edit_mirror_enabled", None)
    change = {"changes": {"edit_mirror_enabled": True}}
    server, _, calls = _server({("GET", SETTINGS): _json(200, old)})
    assert "edit_mirror_enabled" not in _payload(server.call_tool("get_app_preferences", {}))
    assert _payload(server.call_tool("update_app_preferences", change))["status_code"] == 501
    assert all(call["method"] == "GET" for call in _native(calls))

    current = {**old, "edit_mirror_enabled": False}
    for ack in (old, current, {**current, "edit_mirror_enabled": True}):
        server, _, calls = _server({("GET", SETTINGS): _json(200, current), ("PATCH", SETTINGS): _json(200, ack)})
        result = _payload(server.call_tool("update_app_preferences", change))
        if ack.get("edit_mirror_enabled") is True:
            assert result["edit_mirror_enabled"] is True
        else:
            assert result["kind"] == "settings_outcome_unknown"
        assert _native(calls)[-1]["body"] == change["changes"]


@pytest.mark.parametrize("preference", ["edit_mirror_enabled", "edit_offset_enabled"])
def test_mixed_preference_patch_accepts_native_acknowledgement_of_a_noop_null(preference):
    current = _preferences(**{preference: True, "show_chat_icon": False})
    updated = {**current, "show_chat_icon": True}
    changes = {preference: None, "show_chat_icon": True}
    server, _, calls = _server({("GET", SETTINGS): _json(200, current), ("PATCH", SETTINGS): _json(200, updated)})
    result = server.call_tool("update_app_preferences", {"changes": changes})
    assert not result["isError"]
    assert _payload(result)[preference] is True
    assert _payload(result)["show_chat_icon"] is True
    assert [(row["method"], row["body"]) for row in _native(calls)] == [("GET", None), ("PATCH", changes)]
