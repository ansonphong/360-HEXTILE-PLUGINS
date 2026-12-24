"""look_at_library_items and rename_library_items against fixture HTTP."""
import base64
import json

import jsonschema
import pytest

from test_app_settings_storage_mcp import _native, _payload, _server, _tool

JPEG = b"\xff\xd8jpeg\xff\xd9"
B64 = base64.b64encode(JPEG).decode()
CONFIG = {"prompt": {"global": "a  lantern-lit\nharbor", "styles": [
    {"text": "ink wash"}, {"text": "off", "enabled": False}]}}


def _ok(payload):
    return (200, json.dumps(payload).encode())


def _render(name="seed_01.png"):
    return {
        ("GET", "/api/renders/r1"): _ok({"name": name, "pipeline": "sdxl"}),
        ("GET", "/api/renders/r1/config"): _ok(CONFIG),
        ("POST", "/api/renders/r1/look"): _ok({"images": [B64]}),
        ("PATCH", "/api/renders/r1/name"): _ok({"message": "ok"}),
    }


def _sequence(**extra):
    return {("GET", "/api/sequences/s1"): _ok({"name": "frames", "total_frames": 10, "kind": "frames", **extra}),
            ("PATCH", "/api/sequences/s1/name"): _ok({"sequence_id": "s1", "name": "x"})}


R, S = {"kind": "render", "id": "r1"}, {"kind": "sequence", "id": "s1"}


def test_look_gives_a_labelled_picture_and_the_words_for_both_kinds():
    server, _, calls = _server({**_render(), **_sequence(),
                                ("GET", "/api/sequences/s1/frame-thumbnail/5"): (200, JPEG)})
    result = server.call_tool("look_at_library_items", {"items": [R, S]})
    content = result["content"]
    assert [c["type"] for c in content] == ["image", "text", "image", "text", "text"]
    assert content[0]["data"] == content[2]["data"] == B64
    assert [content[1]["text"], content[3]["text"]] == ["render r1: seed_01.png", "sequence s1: frames"]
    render, sequence = json.loads(content[4]["text"])["items"]
    assert render == {**R, "name": "seed_01.png", "pipeline": "sdxl",
                      "prompt": "a lantern-lit harbor", "styles": ["ink wash"]}
    assert sequence == {**S, "name": "frames", "total_frames": 10}
    assert not any(c["method"] == "PATCH" for c in _native(calls))


def test_sequence_picture_prefers_the_cover_then_falls_back_to_the_first_frame():
    server, _, _ = _server({**_sequence(cover_rev=7), ("GET", "/api/sequences/s1/cover"): (200, JPEG)})
    assert server.call_tool("look_at_library_items", {"items": [S]})["content"][0]["type"] == "image"
    server, _, _ = _server({**_sequence(), ("GET", "/api/sequences/s1/frame-thumbnail/5"): (404, b"{}"),
                            ("GET", "/api/sequences/s1/frame-thumbnail/0"): (200, JPEG)})
    assert server.call_tool("look_at_library_items", {"items": [S]})["content"][0]["type"] == "image"


def test_look_without_pictures_or_with_broken_items_still_answers():
    server, _, calls = _server(_render())
    row = _payload(server.call_tool("look_at_library_items", {"items": [R], "pictures": False}))["items"][0]
    assert row["prompt"] == "a lantern-lit harbor"
    assert not any(c["path"].endswith("/look") for c in _native(calls))

    routes = {**_render(), ("GET", "/api/renders/r1/config"): (404, b"{}"),
              ("POST", "/api/renders/r1/look"): (404, b"{}"), ("GET", "/api/renders/gone"): (404, b"{}")}
    server, _, _ = _server(routes)
    first, gone = _payload(server.call_tool(
        "look_at_library_items", {"items": [R, {"kind": "render", "id": "gone"}]}))["items"]
    assert first["name"] == "seed_01.png" and "unavailable" in first["picture"]
    assert "error" in gone and "name" not in gone


def test_rename_reports_previous_names_and_skips_equal_ones():
    server, _, calls = _server({**_render(), **_sequence()})
    reply = _payload(server.call_tool("rename_library_items", {"items": [
        {**R, "name": "  Lantern Harbor "}, {**S, "name": "frames"}]}))
    assert (reply["renamed"], reply["failed"]) == (1, 0)
    assert reply["items"][0] == {**R, "name": "Lantern Harbor", "previous_name": "seed_01.png", "result": "renamed"}
    assert reply["items"][1]["result"] == "unchanged"
    assert [(c["path"], c["body"]) for c in _native(calls) if c["method"] == "PATCH"] == [
        ("/api/renders/r1/name", {"name": "Lantern Harbor"})]


def test_one_failure_does_not_stop_the_rest_but_a_closed_app_does():
    gone = {"kind": "render", "id": "gone", "name": "A"}
    server, _, _ = _server({**_render(), ("GET", "/api/renders/gone"): (404, b"{}")})
    reply = _payload(server.call_tool("rename_library_items", {"items": [gone, {**R, "name": "B"}]}))
    assert [row["result"] for row in reply["items"]] == ["failed", "renamed"] and reply["next_step"]

    server, _, calls = _server({**_render(), ("PATCH", "/api/renders/r1/name"): "down"})
    reply = _payload(server.call_tool("rename_library_items", {"items": [{**R, "name": "B"}, gone]}))
    assert [row["result"] for row in reply["items"]] == ["failed", "failed"]
    assert reply["items"][0]["previous_name"] == "seed_01.png"
    assert not any(c["path"].endswith("/gone") for c in _native(calls))


@pytest.mark.parametrize("bad", [
    [], [{**R, "name": " "}], [{**R, "name": "x" * 121}], [{**R, "name": "a/b"}], [{**R, "name": "a\nb"}],
    [{**R, "name": "A"}, {**R, "name": "B"}], [R], [{"kind": "shader", "id": "r1", "name": "A"}],
    [{"kind": "render", "id": "../x", "name": "A"}], [{**R, "name": "A"}] * 51, "r1",
])
def test_a_bad_list_is_refused_before_anything_is_read_or_renamed(bad):
    server, _, calls = _server({})
    assert server.call_tool("rename_library_items", {"items": bad})["isError"] is True
    assert _native(calls) == []


def test_schemas():
    look, rename = _tool("look_at_library_items"), _tool("rename_library_items")
    assert look["annotations"]["readOnlyHint"] is True and rename["annotations"]["readOnlyHint"] is False
    jsonschema.validate({"items": [R, S]}, look["inputSchema"])
    jsonschema.validate({"items": [{**R, "name": "A"}]}, rename["inputSchema"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"items": [R]}, rename["inputSchema"])
