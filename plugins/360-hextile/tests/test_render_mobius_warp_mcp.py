"""Möbius Warp native admission and original-request recovery through MCP."""

import json

import pytest

from test_app_settings_storage_mcp import _native, _payload, _preferences, _server, _tool

RENDER = "render-123"
PARENT = "source_123"
NODE = "012345abcdef"
OTHER_NODE = "012345abcdee"
CATALOG = "/api/plugins/catalog"
BAKE_ROUTE = f"/api/renders/{RENDER}/mobius-warp"
GRAPH = f"/api/renders/{RENDER}/graph"
SETTINGS = "/api/settings"
APPLY = "apply_render_mobius_warp"
LIST = "list_render_mobius_warps"
PREFERENCE = "edit_mobius_warp_enabled"
PACKAGE_ID = "hextile.edit.mobiuswarp"
AIM = {"yaw": -15, "pitch": 30, "zoom": 1.25}
DEFAULTS = {"roll": 0, "twist": 0, "twist_reach": 0.5, "twist_curve": "smooth", "twist_core": 0}
SWIRL = {"roll": -10, "twist": 56, "twist_reach": 0.6, "twist_curve": "soft", "twist_core": 0.15}
REQUEST = {"render_id": RENDER, "parent_id": PARENT, **AIM}
DIMENSIONS = {"width": 2048, "height": 1024}
SECRET = "D:/private/renders/pano.png"
BAKE = {
    "available": True, "reason": None, "blockers": [], "inventory_state": "included",
    "policy_state": "qualified", "snapshot_digest": "a" * 64,
}
DISABLED = {
    **BAKE, "available": False, "reason": "disabled",
    "blockers": [{"class": "desire", "code": "disabled", "target": f"{PACKAGE_ID}#tool"}],
}
OPERATIONS = {"bake": BAKE, "bake-image": BAKE}
TOOL = {
    "id": "tool", "type": "viewer.tool", "schema_version": 1, "status": "supported",
    "native_adapter": "mobius-warp.viewer.v1", "contract_version": "viewer-tool/1",
    "enablement_setting": PREFERENCE, "available": True, "operation_access": OPERATIONS,
}
PACKAGE = {
    "id": PACKAGE_ID, "kind": "bundled", "version": "1", "schema_version": 1, "enabled": True,
    "implementation": {"kind": "bundled", "descriptor_version": "1"},
}


def _json(status, value):
    return status, json.dumps(value).encode()


def _catalog(**tool_changes):
    return _json(200, {"packages": [{**PACKAGE, "contributions": [{**TOOL, **tool_changes}]}]})


@pytest.mark.parametrize("options,swirl,output_format", [
    ({}, DEFAULTS, "png"),
    ({**SWIRL, "output_format": "jpg"}, SWIRL, "jpg"),
])
def test_mobius_warp_only_requires_the_render_bake_to_be_available(options, swirl, output_format):
    tool = _tool(APPLY)
    assert set(tool["inputSchema"]["required"]) == {"render_id", "parent_id", "yaw", "pitch", "zoom"}
    assert tool["inputSchema"]["properties"]["zoom"]["exclusiveMinimum"] == 0
    assert tool["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    catalog = _catalog(operation_access={**OPERATIONS, "bake-image": DISABLED})
    server, _, calls = _server({
        ("GET", CATALOG): catalog,
        ("POST", BAKE_ROUTE): _json(200, {"render_id": RENDER, "node_id": NODE, "path": SECRET, **DIMENSIONS}),
    })
    result = server.call_tool(APPLY, {**REQUEST, **options})
    assert not result["isError"]
    assert _payload(result) == {"render_id": RENDER, "parent_id": PARENT, "node_id": NODE, **DIMENSIONS}
    assert _native(calls) == [
        {"method": "GET", "path": CATALOG, "query": "", "body": None},
        {"method": "POST", "path": BAKE_ROUTE, "query": "",
         "body": {"parent_id": PARENT, **AIM, **swirl, "output_format": output_format}},
    ]


@pytest.mark.parametrize("change", [
    {"parent_id": "../other"}, {"zoom": 0}, {"zoom": float("inf")}, {"yaw": True},
    {"twist_reach": "0.6"}, {"twist_curve": 0.6}, {"twist_core": None}, {"output_format": "webp"},
])
def test_mobius_warp_rejects_legacy_or_invalid_apply_arguments_before_native_io(change):
    server, _, calls = _server({})
    result = server.call_tool(APPLY, {**REQUEST, **change})
    assert result["isError"] and _payload(result)["status_code"] == 422
    assert not _native(calls)


@pytest.mark.parametrize("catalog,code", [
    (_catalog(native_adapter="mobius-warp.viewer.v2"), "mobius_warp_update_required"),
    (_catalog(enablement_setting="edit_depinch_enabled"), "mobius_warp_update_required"),
    (_catalog(operation_access={"bake": BAKE}), "mobius_warp_update_required"),
    (_catalog(operation_access={**OPERATIONS, "preview": BAKE}), "mobius_warp_update_required"),
    (_catalog(operation_access={**OPERATIONS, "bake-image": {**DISABLED, "blockers": []}}),
     "mobius_warp_update_required"),
    (_catalog(operation_access={**OPERATIONS, "bake": DISABLED}), "plugin_operation_unavailable"),
])
def test_mobius_warp_refuses_incompatible_or_disabled_render_bakes_before_post(catalog, code):
    server, _, calls = _server({("GET", CATALOG): catalog})
    result = server.call_tool(APPLY, REQUEST)
    assert result["isError"] and _payload(result)["code"] == code
    assert [call["path"] for call in _native(calls)] == [CATALOG]


@pytest.mark.parametrize("ack", [
    _json(500, {"detail": SECRET}),
    _json(200, {"render_id": "other", "node_id": NODE, **DIMENSIONS}),
    "down",
])
def test_mobius_warp_returns_the_original_request_for_recovery_without_replaying(ack):
    server, _, calls = _server({("GET", CATALOG): _catalog(), ("POST", BAKE_ROUTE): ack})
    result = server.call_tool(APPLY, REQUEST)
    error = _payload(result)
    assert result["isError"] and error["code"] == "mobius_warp_outcome_unknown"
    assert error["receipt"] == {"state": "unknown", "render_id": RENDER, "parent_id": PARENT, "reconcile": LIST}
    assert [call["path"] for call in _native(calls)] == [CATALOG, BAKE_ROUTE]
    assert SECRET not in result["content"][0]["text"]


def test_mobius_warp_treats_an_acknowledgement_naming_the_parent_as_uncertain():
    request = {**REQUEST, "parent_id": NODE}
    server, _, calls = _server({
        ("GET", CATALOG): _catalog(),
        ("POST", BAKE_ROUTE): _json(200, {"render_id": RENDER, "node_id": NODE, **DIMENSIONS}),
    })
    reply = server.call_tool(APPLY, request)
    error = _payload(reply)
    assert reply["isError"] and error["code"] == "mobius_warp_outcome_unknown"
    assert error["receipt"] == {"state": "unknown", "render_id": RENDER, "parent_id": NODE, "reconcile": LIST}
    assert [call["path"] for call in _native(calls)] == [CATALOG, BAKE_ROUTE]


def test_mobius_warp_recovers_current_and_legacy_commits_under_the_original_parent():
    assert _tool(LIST)["annotations"]["readOnlyHint"]
    saved = {
        "id": NODE, "op": "mobius_warp", "parent": {"kind": "node", "node_id": PARENT},
        "created_at": "2026-12-03T19:00:00+00:00", "path": SECRET, **DIMENSIONS,
    }
    external = "123456abcdec"
    server, _, calls = _server({("GET", GRAPH): _json(200, {"nodes": [
        {**saved, "id": OTHER_NODE, "parent": PARENT, "params": {**AIM, "twist_curve": 0.8}},
        {**saved, "id": external, "parent": {"kind": "file", "ref": SECRET}, "params": AIM},
        {**saved, "id": "123456abcdef", "status": "draft", "params": AIM},
        {**saved, "status": "final", "params": {**AIM, **SWIRL, "private_path": SECRET}},
    ]})})
    filters = {"render_id": RENDER, "parent_id": PARENT, "limit": 1}
    result = server.call_tool(LIST, filters)
    row = {"parent_id": PARENT, "created_at": saved["created_at"], **AIM, **DIMENSIONS}
    assert _payload(result) == {
        "render_id": RENDER, "mobius_warps": [{**row, **SWIRL, "node_id": NODE}], "next_after_node_id": NODE,
    }
    page = _payload(server.call_tool(LIST, {**filters, "after_node_id": NODE}))
    assert page == {"render_id": RENDER, "mobius_warps": [
        {**row, **DEFAULTS, "twist_reach": 0.8, "node_id": OTHER_NODE},
    ], "next_after_node_id": None}
    exact = server.call_tool(LIST, {"render_id": RENDER, "node_id": external})
    assert _payload(exact)["mobius_warps"][0]["parent_id"] is None
    assert SECRET not in result["content"][0]["text"] + exact["content"][0]["text"]
    assert [call["path"] for call in _native(calls)] == [GRAPH, GRAPH, GRAPH]


def test_mobius_warp_reports_an_oversized_graph_without_claiming_no_commits():
    server, _, _ = _server({("GET", GRAPH): (200, b" " * (1024 * 1024) + b'{"nodes":[]}')})
    result = server.call_tool(LIST, {"render_id": RENDER})
    assert result["isError"] and _payload(result)["code"] == "mobius_warp_graph_too_large"


def test_mobius_warp_preference_requires_current_native_support_and_matching_ack():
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
        result = _payload(server.call_tool("update_app_preferences", changes))
        if acknowledgement[PREFERENCE]:
            assert result[PREFERENCE] is True
        else:
            assert result["kind"] == "settings_outcome_unknown"
        assert _native(calls)[-1]["body"] == changes["changes"]
