"""Focus, sequence fields and film-shaped look_at_render (no live APP)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import hextile_mcp  # noqa: E402
from hextile_client import Client, HextileClientError  # noqa: E402
from hextile_mcp import HextileMcpServer, _CLOSED_ARGUMENT_KEYS, _look_text  # noqa: E402


def _tools():
    return {tool["name"]: tool for tool in hextile_mcp._AGENT_EDIT_TOOLS}


def test_closed_keys_accept_new_look_args():
    keys = _CLOSED_ARGUMENT_KEYS["look_at_render"]
    assert {"roll", "projection", "aspect", "width"} <= keys
    assert "bogus" not in keys
    props = _tools()["look_at_render"]["inputSchema"]["properties"]
    assert {"roll", "projection", "aspect", "width"} <= set(props)


def _server(captured):
    class FakeClient:
        def look_at_render(self, render_id, body):
            captured.append(body)
            return {"node_id": "n1", "width": 10, "height": 5, "versions": [], "views": []}

    srv = HextileMcpServer.__new__(HextileMcpServer)
    srv.client = FakeClient()
    return srv


def _look(args, captured):
    srv = _server(captured)
    orig = hextile_mcp._look_pictures
    hextile_mcp._look_pictures = lambda reply, labels: []
    try:
        return srv._look_at_render(args)
    finally:
        hextile_mcp._look_pictures = orig


def test_forwarding_sends_exactly_given():
    sent = []
    views = [{"yaw": 0, "pitch": 0, "fov": 60}]
    _look({"render_id": "r", "views": views, "roll": 5, "aspect": [16, 9]}, sent)
    assert sent[0] == {"views": views, "roll": 5, "aspect": [16, 9]}


def test_legacy_body_unchanged():
    sent = []
    views = [{"yaw": 0, "pitch": 0, "fov": 60}]
    _look({"render_id": "r", "views": views, "size": 800}, sent)
    assert sent[0] == {"views": views, "size": 800}


def test_look_text_sharpest_fov():
    base = {"node_id": "n1", "width": 10, "height": 5, "versions": []}
    plain = _look_text(base)
    assert "sharpest" not in plain
    text = _look_text({**base, "sharpest_fov_deg": [None, 72.74], "film_width": 1920})
    assert "sharpest FOV at 1920 px: 72.7" in text
    assert _look_text({**base, "film_width": 1920}) == plain


@pytest.mark.parametrize("data,expected", [
    ({"kind": "frames", "format": "equirectangular", "duration_s": 4.5},
     {"kind": "frames", "format": "equirectangular", "duration_s": 4.5}),
    ({"kind": "video", "format": "flat", "duration_s": 12, "layout": "video"},
     {"kind": "video", "format": "flat", "duration_s": 12, "layout": "video"}),
    ({"kind": "animated", "format": "fulldome", "animated": {"kind": "zoom"}, "source_available": False},
     {"kind": "animated", "format": "fulldome", "animated": {"kind": "zoom"}, "source_available": False}),
])
def test_sequence_fields_kept(data, expected):
    out = Client._sequence_public_fields({"sequence_id": "seq_1", **data})
    for key, value in expected.items():
        assert out[key] == value


def test_sequence_fields_dropped_when_ill_shaped():
    out = Client._sequence_public_fields({
        "sequence_id": "seq_1", "kind": "other", "format": "", "duration_s": float("inf"),
        "layout": "", "animated": "x", "source_available": "yes"})
    for key in ("kind", "format", "duration_s", "layout", "animated", "source_available"):
        assert key not in out
    out = Client._sequence_public_fields({"sequence_id": "seq_1", "duration_s": 0, "layout": 3, "animated": []})
    assert not {"duration_s", "layout", "animated"} & set(out)


def test_sequence_fields_real_app_shape():
    out = Client._sequence_public_fields({
        "sequence_id": "seq_1", "kind": "animated", "animated_kind": "reframe",
        "storage": {"layout": "animated"},
        "animated": {"kind": "reframe", "source": {"render_id": "r1", "node_id": "n1"},
                     "request_id": "secret", "request_digest": "d", "poster": "p.jpg", "poster_revision": 3}})
    assert out["layout"] == "animated"
    assert out["animated_kind"] == "reframe"
    assert out["animated"] == {"kind": "reframe", "source": {"render_id": "r1", "node_id": "n1"}}


def test_a_rendered_sequence_never_reads_as_a_film():
    out = Client._sequence_public_fields({
        "sequence_id": "seq_1", "name": "film", "producer": "film", "pipeline": "film", "kind": "video", "format": "flat"})
    assert out == {"sequence_id": "seq_1", "name": "film", "kind": "video", "format": "flat"}


def test_descriptions():
    listed = {t["name"]: t["description"] for t in hextile_mcp.TOOLS}
    assert "can_key" in listed["get_live_context"]
    for name in ("list_sequences", "get_sequence"):
        for word in ("kind", "format", "duration_s"):
            assert word in listed[name]
    video = listed["create_video_sequence"]
    assert "flat" in video and "fulldome" in video and "cubemap_cross" in video


def test_client_accepts_the_apps_source_formats():
    c = Client.__new__(Client)
    c.post_json = lambda path, body, timeout=None: body
    for source_format in ("flat", "fulldome_angular", "cubemap_cross"):
        assert c.create_video_sequence("/a.mp4", None, source_format)["source_format"] == source_format
    with pytest.raises(HextileClientError):
        c.create_video_sequence("/a.mp4", None, "cylindrical")
