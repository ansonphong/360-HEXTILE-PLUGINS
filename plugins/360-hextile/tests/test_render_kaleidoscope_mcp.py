"""Kaleidoscope native admission and original-request recovery through MCP."""

import json

import pytest

from test_app_settings_storage_mcp import _native, _payload, _preferences, _server, _tool


APPLY = "apply_render_kaleidoscope"
LIST = "list_render_kaleidoscopes"
PREFERENCE = "edit_kaleidoscope_enabled"
PACKAGE = "hextile.edit.kaleidoscope"
RENDER = "render-123"
PARENT = "source_123"
NODE = "012345abcdef"
CATALOG = "/api/plugins/catalog"
BAKE_ROUTE = f"/api/renders/{RENDER}/kaleidoscope"
GRAPH = f"/api/renders/{RENDER}/graph"
SETTINGS = "/api/settings"
REQUEST = {"render_id": RENDER, "parent_id": PARENT}
SIZE = {"width": 2048, "height": 1024}
DEFAULTS = {
    "mode": "radial", "aim_yaw": 0, "aim_pitch": 0, "phase": 0, "source_angle": 0,
    "segments": 12, "preset": "2_3_3", "order_n": 6,
}
SPHERICAL = {"mode": "spherical", "aim_pitch": -45, "preset": "2_2_n", "order_n": 9}
PRIVATE_PATH = "D:/private/renders/pano.png"
BAKE = {
    "available": True, "reason": None, "blockers": [], "inventory_state": "included",
    "policy_state": "qualified", "snapshot_digest": "a" * 64,
}
DISABLED = {
    **BAKE, "available": False, "reason": "disabled",
    "blockers": [{"class": "desire", "code": "disabled", "target": f"{PACKAGE}#tool"}],
}


def _json(status, value):
    return status, json.dumps(value).encode()


def _catalog(**tool_changes):
    tool = {
        "id": "tool", "type": "viewer.tool", "schema_version": 1, "status": "supported",
        "native_adapter": "kaleidoscope.viewer.v1", "contract_version": "viewer-tool/1",
        "enablement_setting": PREFERENCE, "available": True, "operation_access": {"bake": BAKE},
        **tool_changes,
    }
    return _json(200, {"packages": [{
        "id": PACKAGE, "kind": "bundled", "version": "1", "schema_version": 1, "enabled": True,
        "implementation": {"kind": "bundled", "descriptor_version": "1"}, "contributions": [tool],
    }]})


@pytest.mark.parametrize("options", [{"segments": 8, "phase": 24}, SPHERICAL])
def test_apply_exposes_both_shapes_and_uses_one_native_door(options):
    tool = _tool(APPLY)
    assert set(tool["inputSchema"]["required"]) == {"render_id", "parent_id"}
    assert tool["inputSchema"]["properties"]["mode"]["enum"] == ["radial", "spherical"]
    assert tool["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    server, _, calls = _server({
        ("GET", CATALOG): _catalog(),
        ("POST", BAKE_ROUTE): _json(200, {"render_id": RENDER, "node_id": NODE, "path": PRIVATE_PATH, **SIZE}),
    })
    assert _payload(server.call_tool(APPLY, {**REQUEST, **options})) == {**REQUEST, "node_id": NODE, **SIZE}
    assert _native(calls) == [
        {"method": "GET", "path": CATALOG, "query": "", "body": None},
        {"method": "POST", "path": BAKE_ROUTE, "query": "",
         "body": {"parent_id": PARENT, **DEFAULTS, **options, "output_format": "png"}},
    ]


def test_apply_leaves_inactive_spherical_fields_to_native_normalization():
    options = {"mode": "spherical", "preset": "2_3_5", "segments": 7, "order_n": 25}
    server, _, calls = _server({
        ("GET", CATALOG): _catalog(),
        ("POST", BAKE_ROUTE): _json(200, {"render_id": RENDER, "node_id": NODE, **SIZE}),
    })
    assert _payload(server.call_tool(APPLY, {**REQUEST, **options}))["node_id"] == NODE
    assert _native(calls)[-1]["body"] == {"parent_id": PARENT, **DEFAULTS, **options, "output_format": "png"}


@pytest.mark.parametrize("change", [
    {"parent_id": "../elsewhere"}, {"segments": 11}, {"aim_pitch": 91}, {"phase": float("inf")},
    {"mode": "euclidean"}, {"output_format": "webp"}, {**SPHERICAL, "order_n": 25},
])
def test_apply_rejects_invalid_arguments_before_native_io(change):
    server, _, calls = _server({})
    reply = server.call_tool(APPLY, {**REQUEST, **change})
    assert reply["isError"] and _payload(reply)["status_code"] == 422
    assert not _native(calls)


@pytest.mark.parametrize("catalog,code", [
    (_catalog(native_adapter="kaleidoscope.viewer.v2"), "kaleidoscope_update_required"),
    (_catalog(operation_access={"bake": BAKE, "bake-image": BAKE}), "kaleidoscope_update_required"),
    (_catalog(operation_access={"bake": {**BAKE, "snapshot_digest": ""}}), "kaleidoscope_update_required"),
    (_catalog(operation_access={"bake": DISABLED}), "plugin_operation_unavailable"),
])
def test_apply_refuses_an_unqualified_or_disabled_native_door(catalog, code):
    server, _, calls = _server({("GET", CATALOG): catalog})
    reply = server.call_tool(APPLY, REQUEST)
    assert reply["isError"] and _payload(reply)["code"] == code
    assert [call["path"] for call in _native(calls)] == [CATALOG]


@pytest.mark.parametrize("ack", ["down", _json(200, {"render_id": RENDER, "node_id": NODE, **SIZE})])
def test_uncertain_apply_keeps_the_original_request_and_is_never_replayed(ack):
    original = {**REQUEST, "parent_id": NODE}
    server, _, calls = _server({("GET", CATALOG): _catalog(), ("POST", BAKE_ROUTE): ack})
    reply = server.call_tool(APPLY, original)
    error = _payload(reply)
    assert reply["isError"] and error["code"] == "kaleidoscope_outcome_unknown"
    assert error["receipt"] == {"state": "unknown", **original, "reconcile": LIST}
    assert [call["path"] for call in _native(calls)] == [CATALOG, BAKE_ROUTE]


def test_recovery_pages_both_shapes_from_the_original_parent_without_catalog_access():
    assert _tool(LIST)["annotations"]["readOnlyHint"]
    older = "012345abcdee"
    created = "2026-12-04T00:00:00+00:00"
    saved = {"op": "kaleidoscope", "created_at": created, "path": PRIVATE_PATH, **SIZE}
    server, _, calls = _server({("GET", GRAPH): _json(200, {"nodes": [
        {**saved, "id": older, "parent": PARENT, "params": DEFAULTS},
        {**saved, "id": NODE, "parent": {"kind": "node", "node_id": PARENT}, "status": "final",
         "params": {**DEFAULTS, **SPHERICAL, "private_path": PRIVATE_PATH}},
        {**saved, "id": "012345abcddd", "parent": "other", "params": DEFAULTS},
    ]})})
    filters = {**REQUEST, "limit": 1}
    reply = server.call_tool(LIST, filters)
    row = {"parent_id": PARENT, "created_at": created, **SIZE, **DEFAULTS}
    assert _payload(reply) == {
        "render_id": RENDER, "kaleidoscopes": [{**row, **SPHERICAL, "node_id": NODE}],
        "next_after_node_id": NODE,
    }
    page = server.call_tool(LIST, {**filters, "after_node_id": NODE})
    assert _payload(page) == {
        "render_id": RENDER, "kaleidoscopes": [{**row, "node_id": older}], "next_after_node_id": None,
    }
    assert PRIVATE_PATH not in reply["content"][0]["text"]
    assert [call["path"] for call in _native(calls)] == [GRAPH, GRAPH]


@pytest.mark.parametrize("params,normalized", [
    ({"phase": 540, "preset": "2_3_5", "order_n": 8}, {"phase": 180}),
    ({"mode": "spherical", "source_angle": -181, "segments": 7, "preset": "2_3_5", "order_n": 8},
     {"mode": "spherical", "source_angle": 179, "preset": "2_3_5"}),
])
def test_recovery_normalizes_supported_historical_rows(params, normalized):
    created = "2026-12-04T00:00:00+00:00"
    server, _, _ = _server({("GET", GRAPH): _json(200, {"nodes": [{
        "id": NODE, "op": "kaleidoscope", "parent": PARENT, "status": "final", "created_at": created,
        "params": {**DEFAULTS, **params}, **SIZE,
    }]})})
    reply = server.call_tool(LIST, REQUEST)
    assert not reply["isError"]
    assert _payload(reply)["kaleidoscopes"] == [{
        "node_id": NODE, "parent_id": PARENT, "created_at": created, **SIZE, **DEFAULTS, **normalized,
    }]


@pytest.mark.parametrize("tool,op,params", [
    (LIST, "kaleidoscope", DEFAULTS),
    ("list_render_mobius_warps", "mobius_warp", {"yaw": 15, "pitch": 0, "zoom": 1.2}),
])
@pytest.mark.parametrize("parent", [NODE, {"kind": "node", "node_id": NODE}])
def test_recovery_refuses_a_committed_node_that_is_its_own_parent(tool, op, params, parent):
    server, _, calls = _server({("GET", GRAPH): _json(200, {"nodes": [{
        "id": NODE, "op": op, "parent": parent, "params": params, **SIZE,
        "status": "final", "created_at": "2026-12-04T00:00:00+00:00",
    }]})})
    reply = server.call_tool(tool, {"render_id": RENDER, "parent_id": NODE})
    assert reply["isError"] and _payload(reply)["status_code"] == 502
    assert [call["path"] for call in _native(calls)] == [GRAPH]


def test_preferences_require_native_support_and_a_matching_acknowledgement():
    old = _preferences()
    old.pop(PREFERENCE, None)
    current = {**old, PREFERENCE: False}
    changes = {"changes": {PREFERENCE: True}}
    server, _, calls = _server({("GET", SETTINGS): _json(200, old)})
    assert PREFERENCE not in _payload(server.call_tool("get_app_preferences", {}))
    assert _payload(server.call_tool("update_app_preferences", changes))["status_code"] == 501
    assert all(call["method"] == "GET" for call in _native(calls))

    for acknowledgement in (current, {**current, PREFERENCE: True}):
        server, _, calls = _server({
            ("GET", SETTINGS): _json(200, current), ("PATCH", SETTINGS): _json(200, acknowledgement),
        })
        assert _payload(server.call_tool("get_app_preferences", {}))[PREFERENCE] is False
        reply = _payload(server.call_tool("update_app_preferences", changes))
        if acknowledgement[PREFERENCE]:
            assert reply[PREFERENCE] is True
        else:
            assert reply["kind"] == "settings_outcome_unknown"
        assert _native(calls)[-1]["body"] == changes["changes"]
