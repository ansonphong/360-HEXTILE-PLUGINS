"""De-Pinch native admission, wire bounds, and recovery through MCP."""

import json

import pytest

from test_app_settings_storage_mcp import _native, _payload, _preferences, _server, _tool

RENDER = "render-123"
PARENT = "source_123"
NODE = "012345abcdef"
OTHER_NODE = "012345abcdee"
CATALOG = "/api/plugins/catalog"
BAKE_ROUTE = f"/api/renders/{RENDER}/depinch"
GRAPH = f"/api/renders/{RENDER}/graph"
SETTINGS = "/api/settings"
APPLY = "apply_render_depinch"
LIST = "list_render_depinches"
PREFERENCE = "edit_depinch_enabled"
PARAMS = {"pole": "south", "strength": 0.45, "curve": 4.5, "radius": 0.6}
REQUEST = {"render_id": RENDER, "parent_id": PARENT, **PARAMS}
DIMENSIONS = {"width": 2048, "height": 1024}
SECRET = "D:/private/renders/pano.png"
BAKE = {
    "available": True, "reason": None, "blockers": [], "inventory_state": "included",
    "policy_state": "qualified", "snapshot_digest": "a" * 64,
}
DISABLED_BAKE = {
    **BAKE, "available": False, "reason": "disabled",
    "blockers": [{"class": "desire", "code": "disabled", "target": "hextile.edit.depinch#tool"}],
}
OMITTED_BAKE = {
    **BAKE, "available": False, "inventory_state": "omitted", "reason": "not_shipped",
    "blockers": [{"class": "inventory", "code": "not_shipped", "target": "bake"}],
}
OPERATIONS = {"bake": BAKE, "bake-image": BAKE}
TOOL = {
    "id": "tool", "type": "viewer.tool", "schema_version": 1, "status": "supported",
    "native_adapter": "depinch.viewer.v1", "contract_version": "viewer-tool/1",
    "enablement_setting": PREFERENCE, "available": True, "operation_access": OPERATIONS,
}
PACKAGE = {
    "id": "hextile.edit.depinch", "kind": "bundled", "version": "1", "schema_version": 1, "enabled": True,
    "implementation": {"kind": "bundled", "descriptor_version": "1"},
}


def _json(status, value):
    return status, json.dumps(value).encode()


def _catalog(tool=TOOL, **package_changes):
    return _json(200, {"packages": [{
        **PACKAGE, "contributions": [tool], **package_changes,
    }]})


@pytest.mark.parametrize("options,wire", [
    ({}, {"pole": "north", "strength": 0, "curve": 1, "radius": 1, "output_format": "png"}),
    ({**PARAMS, "output_format": "jpg"}, {**PARAMS, "output_format": "jpg"}),
])
def test_depinch_sends_the_native_parameters_from_an_exact_source(options, wire):
    tool = _tool(APPLY)
    assert set(tool["inputSchema"]["required"]) == {"render_id", "parent_id", "strength", "curve"}
    assert tool["inputSchema"]["properties"]["radius"]["exclusiveMinimum"] == 0
    assert tool["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    image_access = DISABLED_BAKE
    server, _, calls = _server({
        ("GET", CATALOG): _catalog({**TOOL, "operation_access": {**OPERATIONS, "bake-image": image_access}}),
        ("POST", BAKE_ROUTE): _json(200, {"render_id": RENDER, "node_id": NODE, "path": SECRET, **DIMENSIONS}),
    })
    result = server.call_tool(APPLY, {"render_id": RENDER, "parent_id": PARENT, "strength": 0, "curve": 1, **options})
    assert not result["isError"]
    assert _payload(result) == {"render_id": RENDER, "parent_id": PARENT, "node_id": NODE, **DIMENSIONS}
    assert _native(calls) == [
        {"method": "GET", "path": CATALOG, "query": "", "body": None},
        {"method": "POST", "path": BAKE_ROUTE, "query": "", "body": {"parent_id": PARENT, **wire}},
    ]


@pytest.mark.parametrize("change", [
    {"render_id": "../other"}, {"parent_id": None}, {"pole": "east"},
    {"strength": -0.01}, {"strength": 1.01}, {"strength": True},
    {"curve": "2"}, {"curve": 0.99}, {"curve": float("inf")},
    {"radius": 0}, {"radius": 1.01}, {"output_format": None},
])
def test_depinch_refuses_invalid_arguments_before_native_io(change):
    server, _, calls = _server({})
    result = server.call_tool(APPLY, {**REQUEST, **change})
    assert result["isError"]
    assert _payload(result)["status_code"] == 422
    assert _native(calls) == []


@pytest.mark.parametrize("catalog,code", [
    (_json(404, {"detail": "Not Found"}), "depinch_update_required"),
    (_json(200, {"packages": []}), "depinch_update_required"),
    (_catalog(kind="external"), "depinch_update_required"),
    (_catalog(version="2"), "depinch_update_required"),
    (_catalog(host_api="/v2"), "depinch_update_required"),
    (_catalog(contributions=[TOOL, TOOL]), "depinch_update_required"),
    (_catalog({**TOOL, "enablement_setting": "edit_mirror_enabled"}), "depinch_update_required"),
    (_catalog({**TOOL, "native_adapter": "depinch.viewer.v2"}), "depinch_update_required"),
    (_catalog({**TOOL, "operation_access": {"bake": BAKE}}), "depinch_update_required"),
    (_catalog({**TOOL, "operation_access": {**OPERATIONS, "preview": BAKE}}), "depinch_update_required"),
    (_catalog({**TOOL, "operation_access": {**OPERATIONS, "bake-image": False}}), "depinch_update_required"),
    (_catalog({**TOOL, "operation_access": {**OPERATIONS, "bake": {**BAKE, "policy_state": "unknown"}}}),
     "depinch_update_required"),
    (_catalog(enabled=False), "plugin_operation_unavailable"),
    (_catalog({**TOOL, "available": False}), "plugin_operation_unavailable"),
    (_catalog({**TOOL, "operation_access": {**OPERATIONS, "bake": DISABLED_BAKE}}),
     "plugin_operation_unavailable"),
    (_catalog({**TOOL, "operation_access": {**OPERATIONS, "bake": OMITTED_BAKE}}),
     "plugin_operation_unavailable"),
    (_catalog({**TOOL, "operation_access": {**OPERATIONS, "bake": {**BAKE, "inventory_state": "legacy_uninventoried"}}}),
     "plugin_operation_unavailable"),
])
def test_depinch_refuses_old_malformed_or_unavailable_catalog_before_post(catalog, code):
    server, _, calls = _server({("GET", CATALOG): catalog})
    result = server.call_tool(APPLY, REQUEST)
    assert result["isError"]
    assert _payload(result)["code"] == code
    assert [call["path"] for call in _native(calls)] == [CATALOG]


@pytest.mark.parametrize("operation,verdict", [
    ("bake", {**DISABLED_BAKE, "available": True}),
    ("bake", {**BAKE, "reason": "disabled"}),
    ("bake", {**BAKE, "blockers": DISABLED_BAKE["blockers"]}),
    ("bake", {**BAKE, "inventory_state": "stale"}),
    ("bake-image", {key: value for key, value in BAKE.items() if key != "inventory_state"}),
    ("bake-image", {**DISABLED_BAKE, "reason": "inventory_unknown"}),
    ("bake-image", {**DISABLED_BAKE, "blockers": [{"code": "disabled"}]}),
    ("bake-image", {**BAKE, "snapshot_digest": "invalid"}),
])
def test_depinch_refuses_an_inconsistent_or_incomplete_native_verdict(operation, verdict):
    catalog = _catalog({**TOOL, "operation_access": {**OPERATIONS, operation: verdict}})
    server, _, calls = _server({
        ("GET", CATALOG): catalog,
        ("POST", BAKE_ROUTE): _json(200, {"render_id": RENDER, "node_id": NODE, **DIMENSIONS}),
    })
    result = server.call_tool(APPLY, REQUEST)
    assert result["isError"] and _payload(result)["code"] == "depinch_update_required"
    assert [call["path"] for call in _native(calls)] == [CATALOG]


def test_depinch_rechecks_catalog_after_a_successful_bake():
    responses = {
        ("GET", CATALOG): _catalog(),
        ("POST", BAKE_ROUTE): _json(200, {"render_id": RENDER, "node_id": NODE, **DIMENSIONS}),
    }
    server, _, calls = _server(responses)
    assert not server.call_tool(APPLY, REQUEST)["isError"]
    responses[("GET", CATALOG)] = _catalog(enabled=False)
    result = server.call_tool(APPLY, REQUEST)
    assert result["isError"] and _payload(result)["code"] == "plugin_operation_unavailable"
    assert [call["path"] for call in _native(calls)] == [CATALOG, BAKE_ROUTE, CATALOG]


@pytest.mark.parametrize("ack,code", [
    (_json(403, {"detail": {"code": "plugin_operation_unavailable", "message": SECRET}}), "plugin_operation_unavailable"),
    (_json(409, {"detail": SECRET}), "depinch_conflict"),
    (_json(500, {"detail": SECRET}), "depinch_outcome_unknown"),
    (_json(200, {"render_id": "other", "node_id": NODE, **DIMENSIONS}), "depinch_outcome_unknown"),
    ("down", "depinch_outcome_unknown"),
])
def test_depinch_never_replays_a_refused_or_uncertain_write(ack, code):
    server, _, calls = _server({("GET", CATALOG): _catalog(), ("POST", BAKE_ROUTE): ack})
    result = server.call_tool(APPLY, REQUEST)
    error = _payload(result)
    assert result["isError"] and error["code"] == code
    assert [call["path"] for call in _native(calls)] == [CATALOG, BAKE_ROUTE]
    assert SECRET not in result["content"][0]["text"]
    if code == "depinch_outcome_unknown":
        assert error["receipt"] == {
            "state": "unknown", "render_id": RENDER, "parent_id": PARENT, "reconcile": LIST,
        }


def test_depinch_recovery_pages_committed_nodes_without_discovery_or_private_lineage():
    assert _tool(LIST)["annotations"]["readOnlyHint"]
    original = {
        "id": NODE, "parent": PARENT, "op": "depinch", "status": "final", "path": SECRET,
        "created_at": "2026-12-03T19:00:00+00:00", "params": PARAMS, **DIMENSIONS,
    }
    promoted_id = "123456abcdec"
    server, _, calls = _server({("GET", GRAPH): _json(200, {"nodes": [
        {**original, "id": promoted_id, "parent": {"kind": "file", "ref": f"file:{SECRET}"}},
        {**original, "id": OTHER_NODE}, {**original, "id": "123456abcdef", "status": "draft"},
        {**original, "id": "123456abcded", "op": "mirror"}, original,
    ]})})
    query = {"render_id": RENDER, "parent_id": PARENT, "limit": 1}
    result = server.call_tool(LIST, query)
    assert not result["isError"]
    assert _payload(result) == {"render_id": RENDER, "depinches": [{
        "node_id": NODE, "parent_id": PARENT, "created_at": original["created_at"], **PARAMS, **DIMENSIONS,
    }], "next_after_node_id": NODE}
    page = _payload(server.call_tool(LIST, {**query, "after_node_id": NODE}))
    assert [row["node_id"] for row in page["depinches"]] == [OTHER_NODE]
    assert page["next_after_node_id"] is None
    exact = server.call_tool(LIST, {"render_id": RENDER, "node_id": promoted_id})
    assert not exact["isError"]
    assert _payload(exact)["depinches"][0]["parent_id"] is None
    assert SECRET not in exact["content"][0]["text"]
    assert all(call["path"] == GRAPH for call in _native(calls))


def test_depinch_reads_historical_statusless_commits_but_skips_explicit_nonfinal_nodes():
    historical = {
        "id": NODE, "op": "depinch", "parent": None, "path": f"{NODE}.png",
        "params": PARAMS, "created_at": "2026-06-20T22:35:38+00:00", **DIMENSIONS,
    }
    server, _, _ = _server({("GET", GRAPH): _json(200, {"nodes": [
        historical, {**historical, "id": OTHER_NODE, "status": "draft"},
        {**historical, "id": "123456abcdec", "status": None},
    ]})})
    for query in ({}, {"node_id": NODE}):
        result = server.call_tool(LIST, {"render_id": RENDER, **query})
        assert not result["isError"]
        assert [row["node_id"] for row in _payload(result)["depinches"]] == [NODE]


@pytest.mark.parametrize("parent", [PARENT, {"kind": "node", "node_id": PARENT}])
def test_depinch_normalizes_same_render_parent_for_exact_and_filtered_recovery(parent):
    saved = {
        "id": NODE, "op": "depinch", "parent": parent, "path": f"{NODE}.png",
        "params": PARAMS, "status": "final", "created_at": "2026-12-03T19:00:00+00:00", **DIMENSIONS,
    }
    server, _, _ = _server({("GET", GRAPH): _json(200, {"nodes": [saved]})})
    for query in ({"node_id": NODE}, {"parent_id": PARENT}):
        result = server.call_tool(LIST, {"render_id": RENDER, **query})
        assert not result["isError"]
        assert [(row["node_id"], row["parent_id"]) for row in _payload(result)["depinches"]] == [(NODE, PARENT)]


def test_depinch_reports_an_oversized_graph_instead_of_an_empty_page():
    oversized = b" " * (1024 * 1024) + b'{"nodes":[]}'
    server, _, _ = _server({("GET", GRAPH): (200, oversized)})
    result = server.call_tool(LIST, {"render_id": RENDER})
    assert result["isError"] and _payload(result)["code"] == "depinch_graph_too_large"


def test_depinch_preference_refuses_older_peers_and_checks_the_native_acknowledgement():
    old = _preferences()
    old.pop(PREFERENCE, None)
    change = {"changes": {PREFERENCE: True}}
    server, _, calls = _server({("GET", SETTINGS): _json(200, old)})
    assert PREFERENCE not in _payload(server.call_tool("get_app_preferences", {}))
    assert _payload(server.call_tool("update_app_preferences", change))["status_code"] == 501
    assert all(call["method"] == "GET" for call in _native(calls))

    current = {**old, PREFERENCE: False}
    for acknowledgement in (current, {**current, PREFERENCE: True}):
        server, _, calls = _server({
            ("GET", SETTINGS): _json(200, current), ("PATCH", SETTINGS): _json(200, acknowledgement),
        })
        result = _payload(server.call_tool("update_app_preferences", change))
        if acknowledgement[PREFERENCE]:
            assert result[PREFERENCE] is True
        else:
            assert result["kind"] == "settings_outcome_unknown"
        assert _native(calls)[-1]["body"] == change["changes"]
