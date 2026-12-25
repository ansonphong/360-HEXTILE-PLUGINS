"""Effects tools: catalog, stack read/edit/commit, made ids, refusals, lost answers.

Fixture HTTP only. Every operation is sent twice through the real MCP dispatch
and a small stateful stack stand-in that follows the wire's idempotent rules.
"""

from __future__ import annotations

import copy
import io
import json
import os
import re
import sys
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

from hextile_client import Client  # noqa: E402
from hextile_mcp import (  # noqa: E402
    TOOLS,
    HextileMcpServer,
    _DESTRUCTIVE,
    _MUTATING,
    _READ_ONLY,
    _look_text,
)

RENDER = "render-fx"
OTHER_RENDER = "render-other"
CATALOG = "/api/effects/catalog"
STACK = f"/api/renders/{RENDER}/effects"
LOAD = f"{STACK}/load"
COMMIT = f"{STACK}/commit"
GRAPH = f"/api/renders/{RENDER}/graph"
NODE = "bakednode0001"
PARENT = "sourcepad0001"

FX_A = f"fx_{'a' * 20}"
FX_B = f"fx_{'b' * 20}"
FX_C = f"fx_{'c' * 20}"
FX_D = f"fx_{'d' * 20}"
FX_RE = re.compile(r"^fx_[0-9a-f]{20}$")

INITIAL = [
    {"id": FX_A, "effect": "hextile.colour/levels", "version": [1, 0], "seed": 1},
    {"id": FX_B, "effect": "hextile.colour/brightness_contrast", "version": [1, 0], "seed": 2,
     "params": {"brightness": {"value": 0.25}}},
    {"id": FX_C, "effect": "hextile.colour/lut", "version": [1, 0], "seed": 3, "off": True},
]

OPS = {
    "add": {"op": "add", "effect": "hextile.colour/levels"},
    "remove": {"op": "remove", "id": FX_B},
    "move": {"op": "move", "id": FX_B, "before": FX_A},
    "set_off": {"op": "set_off", "id": FX_A, "off": True},
    "set_value": {"op": "set_value", "address": f"fx/{FX_A}/gamma", "value": 1.4},
    "set_asset": {"op": "set_asset", "id": FX_B, "slot": "lut",
                  "lut": {"name": "teal", "category": "bundled"}},
    "duplicate": {"op": "duplicate", "id": FX_A},
    "paste": {"op": "paste",
              "effects": [{"effect": "hextile.colour/levels", "version": [1, 0], "seed": 9}],
              "before": FX_B},
    "replace_on": {"op": "replace_on",
                   "effects": [{"effect": "hextile.colour/levels", "version": [1, 0], "seed": 5}]},
}


class _Response:
    def __init__(self, raw: bytes, status: int = 200) -> None:
        self.raw = raw
        self.status = status
        self.headers = {}

    def read(self, amt: int = -1) -> bytes:
        if amt is None or amt < 0:
            return self.raw
        return self.raw[:amt]

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


def _json(status: int, value: Any) -> tuple[int, bytes]:
    return status, json.dumps(value).encode()


def _server(payloads: dict) -> tuple[HextileMcpServer, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []

    def opener(req: Any, timeout: Any = None) -> _Response:
        target = urllib.parse.urlsplit(req.full_url)
        method = req.get_method()
        headers = {key.lower(): value for key, value in req.header_items()}
        assert headers["x-hextile-agent"] == "mcp"
        raw_body = req.data
        body = None if raw_body is None else json.loads(raw_body.decode("utf-8"))
        calls.append({
            "method": method,
            "path": target.path,
            "query": target.query,
            "body": body,
        })
        if target.path == "/api/agent/events":
            return _Response(b"{}")
        spec = payloads.get((method, target.path, target.query))
        if spec is None:
            spec = payloads.get((method, target.path))
        if spec is None:
            raise AssertionError(f"unexpected {method} {target.path}?{target.query}")
        if callable(spec):
            spec = spec(body)
        if spec == "down":
            raise urllib.error.URLError("timed out")
        status, raw = spec
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "native", {}, io.BytesIO(raw))
        return _Response(raw, status)

    client = Client(opener=opener)
    return HextileMcpServer(client=client), calls


def _native(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in calls if item["path"] != "/api/agent/events"]


def _tool(name: str) -> dict[str, Any]:
    return next(row for row in TOOLS if row["name"] == name)


def _payload(result: dict[str, Any]) -> Any:
    return json.loads(result["content"][0]["text"])


def _index(rows: list[dict[str, Any]], ident: Any) -> int | None:
    for index, row in enumerate(rows):
        if row.get("id") == ident:
            return index
    return None


class _FakeStack:
    """The wire's idempotent stack rules, enough for the nine Render operations."""

    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = copy.deepcopy(INITIAL if rows is None else rows)
        self.counter = 0
        self.boot = "boot-1"

    def state(self) -> dict[str, Any]:
        return {
            "effects": {"stack": copy.deepcopy(self.rows)},
            "effects_counter": self.counter,
            "effects_boot": self.boot,
        }

    def apply(self, op: dict[str, Any]) -> None:
        before = copy.deepcopy(self.rows)
        name = op["op"]
        if name == "add":
            if _index(self.rows, op["id"]) is None:
                row: dict[str, Any] = {
                    "id": op["id"], "effect": op["effect"],
                    "version": copy.deepcopy(op.get("version", [1, 0])), "seed": 11,
                }
                for key in ("off", "params"):
                    if key in op:
                        row[key] = copy.deepcopy(op[key])
                if "lut" in op:
                    row["assets"] = {"lut": copy.deepcopy(op["lut"])}
                before_id = op.get("before")
                at = len(self.rows) if before_id is None else _index(self.rows, before_id)
                self.rows.insert(at, row)
        elif name == "remove":
            at = _index(self.rows, op["id"])
            if at is not None:
                self.rows.pop(at)
        elif name == "move":
            at = _index(self.rows, op["id"])
            row = self.rows.pop(at)
            before_id = op.get("before")
            if before_id is None:
                self.rows.append(row)
            else:
                self.rows.insert(_index(self.rows, before_id), row)
        elif name == "set_off":
            at = _index(self.rows, op["id"])
            if op["off"]:
                self.rows[at]["off"] = True
            else:
                self.rows[at].pop("off", None)
        elif name == "set_value":
            _, ident, param = op["address"].split("/")
            at = _index(self.rows, ident)
            self.rows[at].setdefault("params", {})[param] = {"value": copy.deepcopy(op["value"])}
        elif name == "set_asset":
            at = _index(self.rows, op["id"])
            self.rows[at].setdefault("assets", {})[op["slot"]] = copy.deepcopy(op["lut"])
        elif name == "duplicate":
            if _index(self.rows, op["new_id"]) is None:
                at = _index(self.rows, op["id"])
                twin = copy.deepcopy(self.rows[at])
                twin["id"] = op["new_id"]
                self.rows.insert(at + 1, twin)
        elif name == "paste":
            ids = [row["id"] for row in op["effects"]]
            if ids and not all(_index(self.rows, ident) is not None for ident in ids):
                before_id = op.get("before")
                at = len(self.rows) if before_id is None else _index(self.rows, before_id)
                for offset, row in enumerate(op["effects"]):
                    self.rows.insert(at + offset, copy.deepcopy(row))
        elif name == "replace_on":
            ids = [row["id"] for row in op["effects"]]
            if ids and not all(_index(self.rows, ident) is not None for ident in ids):
                kept = [row for row in self.rows if row.get("off") is True]
                self.rows[:] = [copy.deepcopy(row) for row in op["effects"]] + kept
        if self.rows != before:
            self.counter += 1


# ------------------------------------------------------------------ descriptors

def test_descriptors_schemas_and_annotations() -> None:
    for name in ("list_effects", "get_render_effects"):
        assert _tool(name)["annotations"] == {"readOnlyHint": True, "destructiveHint": False}
    for name in ("edit_render_effects", "commit_render_effects"):
        assert _tool(name)["annotations"] == {"readOnlyHint": False, "destructiveHint": False}
    assert {"list_effects", "get_render_effects"} <= _READ_ONLY
    assert {"edit_render_effects", "commit_render_effects"} <= _MUTATING
    assert not ({"edit_render_effects", "commit_render_effects"} & _DESTRUCTIVE)
    assert set(_tool("list_effects")["inputSchema"]["properties"]) == {"effect"}
    assert _tool("get_render_effects")["inputSchema"]["required"] == ["render_id"]
    assert _tool("edit_render_effects")["inputSchema"]["required"] == ["render_id", "ops"]
    assert _tool("commit_render_effects")["inputSchema"]["required"] == [
        "render_id", "node_id", "effects_counter", "effects_boot"]
    ops_schema = _tool("edit_render_effects")["inputSchema"]["properties"]["ops"]
    assert set(ops_schema["items"]["properties"]["op"]["enum"]) == {
        "add", "remove", "move", "set_off", "set_value", "set_asset", "duplicate",
        "paste", "replace_on", "load_from_node",
    }


def test_export_and_look_texts_cover_effects() -> None:
    for name in ("preflight_file_export", "export_render_file"):
        text = _tool(name)["description"].lower()
        assert "effects" in text and "needs_gpu" in text and "effect_unavailable" in text
    for name in ("preflight_unreal_export", "export_to_unreal_project"):
        assert "effects" in _tool(name)["description"].lower()
    look = _tool("look_at_render")["description"]
    assert "effects_drawn" in look and "effects_reason" in look
    drawn = _look_text({"node_id": NODE, "width": 64, "height": 32, "versions": [],
                        "effects_drawn": True, "effects": ["Levels"], "effects_reason": None})
    assert "Effects drawn: Levels" in drawn
    not_drawn = _look_text({"node_id": NODE, "width": 64, "height": 32, "versions": [],
                            "effects_drawn": False, "effects": ["Levels"],
                            "effects_reason": "graphics card is busy"})
    assert "Effects not drawn (Levels): graphics card is busy" in not_drawn
    none_on = _look_text({"node_id": NODE, "width": 64, "height": 32, "versions": [],
                          "effects_drawn": False, "effects": [], "effects_reason": None})
    assert "Effects: none on" in none_on


# ----------------------------------------------------------------------- reads

def test_list_effects_reads_the_catalog() -> None:
    catalog = {"effects": [{
        "id": "hextile.colour/levels", "version": [1, 0], "name": "Levels",
        "group": "Colour", "unit_range": [0, 1],
        "parameters": [{"id": "gamma", "type": "float", "default": 1.0, "min": 0.1, "max": 4.0}],
        "form": {}, "renders": True,
    }]}
    server, calls = _server({("GET", CATALOG): _json(200, catalog)})
    result = server.call_tool("list_effects", {})
    assert not result["isError"]
    answer = _payload(result)
    listed = {key: value for key, value in catalog["effects"][0].items() if key != "form"}
    assert answer["effects"] == [listed]
    assert answer["next_step"]
    assert _native(calls) == [{"method": "GET", "path": CATALOG, "query": "", "body": None}]
    one = server.call_tool("list_effects", {"effect": "hextile.colour/levels"})
    assert _payload(one)["effects"] == [listed]
    unknown = server.call_tool("list_effects", {"effect": "hextile.colour/nope"})
    assert unknown["isError"] and "hextile.colour/levels" in _payload(unknown)["next_step"]


def test_a_bad_export_folder_is_named_with_its_cause(tmp_path: Path) -> None:
    server, calls = _server({})
    args = {"render_id": RENDER, "source_node_id": NODE, "output_name": "a.png",
            "projection": "equirectangular", "encoding": "png"}
    missing = str(tmp_path / "nope")
    for folder, cause in ((missing, "does not exist"), ("exports", "must be an absolute path")):
        result = server.call_tool("preflight_file_export", {**args, "folder_path": folder})
        message = result["content"][0]["text"]
        assert result["isError"] and cause in message and folder.split(os.sep)[-1] in message
    assert _native(calls) == []


def test_get_render_effects_returns_the_block_and_unavailable_reasons() -> None:
    stack = {"effects": {"stack": [
        {"id": FX_A, "effect": "hextile.colour/levels", "version": [1, 0], "seed": 1},
        {"id": FX_C, "effect": "hextile.colour/gone", "version": [1, 0], "seed": 2,
         "available": False, "reason": "effect package 'hextile.colour/gone' 1 is not available"},
    ]}, "effects_counter": 7, "effects_boot": "boot-1"}
    server, calls = _server({("GET", STACK): _json(200, stack)})
    result = server.call_tool("get_render_effects", {"render_id": RENDER})
    assert not result["isError"]
    answer = _payload(result)
    assert answer["effects"] == stack["effects"]
    assert answer["effects_counter"] == 7 and answer["effects_boot"] == "boot-1"
    assert answer["unavailable"] == [{
        "id": FX_C, "effect": "hextile.colour/gone",
        "reason": "effect package 'hextile.colour/gone' 1 is not available"}]
    assert "edit_render_effects" in answer["next_step"]
    assert _native(calls) == [{"method": "GET", "path": STACK, "query": "", "body": None}]


# ---------------------------------------------------------------------- edits

@pytest.mark.parametrize("name", list(OPS))
def test_a_lost_answer_returns_ops_that_change_nothing_when_sent_again(name: str) -> None:
    stack = _FakeStack()
    lost = [True]

    def post(body: dict[str, Any]) -> Any:
        for op in body["ops"]:
            stack.apply(op)
        return "down" if lost and lost.pop() else _json(200, stack.state())

    server, calls = _server({("POST", STACK): post})
    args = {"render_id": RENDER, "ops": [copy.deepcopy(OPS[name])]}
    dropped = server.call_tool("edit_render_effects", args)
    assert dropped["isError"], dropped
    error = _payload(dropped)
    assert error["code"] == "outcome_unknown" and "ops returned here" in error["next_step"]
    once = stack.state()
    assert once["effects"]["stack"] != INITIAL, name
    assert stack.counter == 1

    first = server.call_tool("edit_render_effects", {"render_id": RENDER, "ops": error["ops"]})
    assert not first["isError"], first
    assert _payload(first)["effects"] == once["effects"]
    assert _payload(first)["unavailable"] == []
    assert _payload(first)["next_step"]
    assert stack.state() == once
    assert stack.counter == 1, name

    posts = [call for call in _native(calls) if call["method"] == "POST"]
    assert len(posts) == 2 and posts[0]["body"] == posts[1]["body"]
    wire_op = posts[0]["body"]["ops"][0]
    if name == "add":
        assert FX_RE.fullmatch(wire_op["id"])
        assert _payload(first)["effects"]["stack"][-1]["id"] == wire_op["id"]
    elif name == "duplicate":
        assert FX_RE.fullmatch(wire_op["new_id"])
    elif name in ("paste", "replace_on"):
        assert [row["id"] for row in wire_op["effects"]] == [
            row["id"] for row in _payload(first)["effects"]["stack"]
            if row["id"] not in (FX_A, FX_B, FX_C)
        ]


def test_set_asset_lut_null_is_allowed_and_sent_through() -> None:
    op = {"op": "set_asset", "id": FX_C, "slot": "lut", "lut": None}
    args = {"render_id": RENDER, "ops": [op]}
    jsonschema.validate(args, _tool("edit_render_effects")["inputSchema"])
    server, calls = _server({("POST", STACK): _json(200, _FakeStack().state())})
    assert not server.call_tool("edit_render_effects", args)["isError"]
    assert _native(calls)[0]["body"] == {"ops": [op]}


def test_asking_for_the_same_effect_twice_adds_two() -> None:
    stack = _FakeStack()

    def post(body: dict[str, Any]) -> tuple[int, bytes]:
        for op in body["ops"]:
            stack.apply(op)
        return _json(200, stack.state())

    server, _calls = _server({("POST", STACK): post})
    args = {"render_id": RENDER, "ops": [{"op": "add", "effect": "hextile.colour/levels"}]}
    before = len(stack.state()["effects"]["stack"])
    for _ in range(2):
        assert not server.call_tool("edit_render_effects", args)["isError"]
    rows = stack.state()["effects"]["stack"]
    assert len(rows) == before + 2 and rows[-1]["id"] != rows[-2]["id"]


def test_supplied_ids_are_kept_and_missing_ids_are_made() -> None:
    stack = _FakeStack()

    def post(body: dict[str, Any]) -> tuple[int, bytes]:
        for op in body["ops"]:
            stack.apply(op)
        return _json(200, stack.state())

    server, calls = _server({("POST", STACK): post})
    supplied = FX_D
    mine = f"fx_{'e' * 20}"
    result = server.call_tool("edit_render_effects", {
        "render_id": RENDER,
        "ops": [
            {"op": "add", "id": supplied, "effect": "hextile.colour/levels"},
            {"op": "duplicate", "id": FX_A, "new_id": mine},
            {"op": "paste", "effects": [
                {"id": supplied, "effect": "hextile.colour/levels", "version": [1, 0], "seed": 4},
            ]},
        ],
    })
    assert not result["isError"], result
    wire = [call for call in _native(calls) if call["method"] == "POST"][0]["body"]["ops"]
    assert wire[0]["id"] == supplied
    assert wire[1]["new_id"] == mine
    assert wire[2]["effects"][0]["id"] == supplied


def test_bad_operation_is_refused_with_the_field_named() -> None:
    for ops, path in [
        ([{"op": "add", "effect": "hextile.colour/levels", "bogus": 1}], "ops[0].bogus"),
        ([{"op": "nope"}], "ops[0].op"),
        ([{"op": "set_value", "address": f"fx/{FX_A}/gamma"}], "ops[0].value"),
        ([{"op": "paste", "effects": [7]}], "ops[0].effects[0]"),
        ([], "ops"),
    ]:
        server, calls = _server({})
        result = server.call_tool("edit_render_effects", {"render_id": RENDER, "ops": ops})
        assert result["isError"]
        error = _payload(result)
        assert error["code"] == "effect_refused"
        assert error["path"] == path
        assert error["next_step"]
        assert _native(calls) == []


def test_app_refusal_keeps_its_path_message_and_whole_block() -> None:
    detail = {
        "code": "effect_refused",
        "message": "effect 'fx_bad' is not in the stack",
        "path": "ops[0].before",
    }
    server, calls = _server({
        ("POST", STACK): _json(400, {"detail": detail}),
    })
    result = server.call_tool("edit_render_effects", {
        "render_id": RENDER,
        "ops": [{"op": "move", "id": FX_A, "before": "fx_" + "0" * 20}],
    })
    assert result["isError"]
    error = _payload(result)
    assert error["code"] == "effect_refused"
    assert error["path"] == "ops[0].before"
    assert error["message"] == detail["message"]
    assert error["next_step"]
    assert len([call for call in _native(calls) if call["method"] == "POST"]) == 1


def test_unknown_top_level_argument_is_refused_before_any_request() -> None:
    server, calls = _server({})
    result = server.call_tool("edit_render_effects", {
        "render_id": RENDER, "ops": [copy.deepcopy(OPS["add"])], "extra": 1,
    })
    assert result["isError"]
    error = _payload(result)
    assert error["code"] == "invalid_arguments"
    assert "extra" in error["error"]
    assert _native(calls) == []


# ------------------------------------------------------------- load from node

def _load_payloads():
    graph = {"nodes": [
        {"id": NODE, "params": {"effects": {"stack": [
            {"id": FX_A, "effect": "hextile.colour/levels", "version": [1, 0], "seed": 1},
            {"id": FX_B, "effect": "hextile.colour/levels", "version": [1, 0], "seed": 2},
        ]}}},
    ]}
    calls: dict[str, Any] = {"bodies": []}

    def load(body: dict[str, Any]) -> tuple[int, bytes]:
        calls["bodies"].append(copy.deepcopy(body))
        if body["check"]:
            return _json(200, {"ok": True, "replaces": ["Levels"], "from_node": PARENT})
        return _json(200, {
            "effects": {"stack": [
                {"id": body["ids"][0], "effect": "hextile.colour/levels", "version": [1, 0], "seed": 1},
                {"id": body["ids"][1], "effect": "hextile.colour/levels", "version": [1, 0], "seed": 2},
                {"id": FX_C, "effect": "hextile.colour/lut", "version": [1, 0], "seed": 3, "off": True},
            ]},
            "effects_counter": 3, "effects_boot": "boot-1", "head": PARENT,
            "headline_refreshed": True,
        })

    return graph, load, calls


def test_load_from_node_is_one_operation_that_makes_its_ids() -> None:
    graph, load, saved = _load_payloads()
    server, calls = _server({
        ("GET", GRAPH): _json(200, graph),
        ("POST", LOAD): load,
    })
    op = {"op": "load_from_node", "node_id": NODE, "effects_counter": 2, "effects_boot": "boot-1"}
    first = server.call_tool("edit_render_effects", {"render_id": RENDER, "ops": [op]})
    assert not first["isError"], first
    body = saved["bodies"][-1]
    assert body["node_id"] == NODE and body["effects_counter"] == 2
    assert body["effects_boot"] == "boot-1" and body["check"] is False
    assert len(body["ids"]) == 2 and all(FX_RE.fullmatch(item) for item in body["ids"])
    answer = _payload(first)
    assert answer["head"] == PARENT and answer["headline_refreshed"] is True
    assert answer["unavailable"] == [] and answer["next_step"]

    checked = server.call_tool("edit_render_effects", {
        "render_id": RENDER, "ops": [{**op, "check": True}]})
    assert not checked["isError"], checked
    assert len(saved["bodies"][-1]["ids"]) == 2 and saved["bodies"][-1]["check"] is True
    check_answer = _payload(checked)
    assert check_answer["ok"] is True
    assert check_answer["replaces"] == ["Levels"]
    assert check_answer["from_node"] == PARENT
    assert check_answer["next_step"]

    explicit = [f"fx_{'1' * 20}", f"fx_{'2' * 20}"]
    before = len(_native(calls))
    provided = server.call_tool("edit_render_effects", {
        "render_id": RENDER, "ops": [{**op, "ids": explicit}]})
    assert not provided["isError"], provided
    new_calls = _native(calls)[before:]
    assert [call["method"] for call in new_calls] == ["POST"]
    assert saved["bodies"][-1]["ids"] == explicit


def test_load_from_node_refusals_and_mixed_ops() -> None:
    server, calls = _server({})
    mixed = server.call_tool("edit_render_effects", {
        "render_id": RENDER,
        "ops": [
            {"op": "load_from_node", "node_id": NODE, "effects_counter": 0, "effects_boot": "b"},
            {"op": "remove", "id": FX_A},
        ],
    })
    assert mixed["isError"]
    assert _payload(mixed)["path"] == "ops[0].op"
    assert _native(calls) == []

    graph, load, _ = _load_payloads()
    refused = _server({
        ("GET", GRAPH): _json(200, graph),
        ("POST", LOAD): _json(409, {"detail": {
            "code": "parent_gone", "message": "The node this effect was baked from is gone"}}),
    })
    result = refused[0].call_tool("edit_render_effects", {
        "render_id": RENDER,
        "ops": [{"op": "load_from_node", "node_id": NODE, "effects_counter": 0,
                 "effects_boot": "b"}]})
    assert result["isError"]
    error = _payload(result)
    assert error["code"] == "parent_gone" and error["next_step"]


# --------------------------------------------------------------------- commit

def test_commit_returns_the_block_node_and_next_step() -> None:
    body_seen = []

    def commit(body: dict[str, Any]) -> tuple[int, bytes]:
        body_seen.append(body)
        return _json(200, {
            "effects": {"stack": []}, "effects_counter": 4, "effects_boot": "boot-1",
            "node": {"id": "newnode00001", "op": "postprocess", "params": {"effects": {"stack": []}}},
            "headline_refreshed": True,
        })

    server, calls = _server({("POST", COMMIT): commit})
    result = server.call_tool("commit_render_effects", {
        "render_id": RENDER, "node_id": NODE, "effects_counter": 3, "effects_boot": "boot-1"})
    assert not result["isError"], result
    assert body_seen == [{"node_id": NODE, "effects_counter": 3, "effects_boot": "boot-1"}]
    answer = _payload(result)
    assert answer["effects"] == {"stack": []}
    assert answer["node"]["id"] == "newnode00001"
    assert answer["unavailable"] == [] and answer["next_step"]
    assert _native(calls) == [{
        "method": "POST", "path": COMMIT, "query": "",
        "body": {"node_id": NODE, "effects_counter": 3, "effects_boot": "boot-1"},
    }]


def test_commit_gpu_busy_names_the_holder_and_when_to_try() -> None:
    server, _ = _server({("POST", COMMIT): _json(409, {"detail": {
        "code": "gpu_busy", "message": "The graphics card is busy", "held_by": "render job 42"}})})
    result = server.call_tool("commit_render_effects", {
        "render_id": RENDER, "node_id": NODE, "effects_counter": 3, "effects_boot": "boot-1"})
    assert result["isError"]
    error = _payload(result)
    assert error["code"] == "gpu_busy"
    assert error["held_by"] == "render job 42"
    assert "try again when it is done" in error["next_step"]


def test_commit_after_lost_answer_reads_the_stack_then_says_nothing_is_on() -> None:
    attempts = {"commit": 0}

    def commit(_body: dict[str, Any]) -> Any:
        attempts["commit"] += 1
        if attempts["commit"] == 1:
            return "down"
        return _json(409, {"detail": {"code": "nothing_on", "message": "No effect is on"}})

    server, calls = _server({
        ("POST", COMMIT): commit,
        ("GET", STACK): _json(200, {"effects": {"stack": []}, "effects_counter": 5,
                                    "effects_boot": "boot-1"}),
    })
    args = {"render_id": RENDER, "node_id": NODE, "effects_counter": 3, "effects_boot": "boot-1"}
    lost = server.call_tool("commit_render_effects", args)
    assert lost["isError"]
    error = _payload(lost)
    assert error["kind"] == "app_down" and error["code"] == "outcome_unknown"
    assert "get_render_effects" in error["next_step"]

    read = server.call_tool("get_render_effects", {"render_id": RENDER})
    assert not read["isError"]
    seen = _payload(read)
    assert seen["effects"] == {"stack": []}
    assert seen["effects_counter"] == 5

    again = server.call_tool("commit_render_effects", {
        "render_id": RENDER, "node_id": NODE, "effects_counter": 5, "effects_boot": "boot-1"})
    assert again["isError"]
    assert _payload(again)["code"] == "nothing_on"
    assert "edit_render_effects" in _payload(again)["next_step"]


def test_commit_refusal_carries_the_changed_block_and_invalid_arguments_send_nothing() -> None:
    changed = {
        "code": "effects_changed_meanwhile", "message": "The effects were changed meanwhile",
        "effects": {"stack": INITIAL}, "effects_counter": 9, "effects_boot": "boot-1",
    }
    server, calls = _server({("POST", COMMIT): _json(409, {"detail": changed})})
    result = server.call_tool("commit_render_effects", {
        "render_id": RENDER, "node_id": NODE, "effects_counter": 3, "effects_boot": "boot-1"})
    assert result["isError"]
    error = _payload(result)
    assert error["code"] == "effects_changed_meanwhile"
    assert error["effects"] == changed["effects"]
    assert error["effects_counter"] == 9 and error["effects_boot"] == "boot-1"
    assert "get_render_effects" in error["next_step"]

    empty, empty_calls = _server({})
    bad = empty.call_tool("commit_render_effects", {
        "render_id": RENDER, "node_id": NODE, "effects_counter": -1, "effects_boot": "boot-1"})
    assert bad["isError"]
    assert _payload(bad)["code"] == "invalid_arguments"
    assert _native(empty_calls) == []
