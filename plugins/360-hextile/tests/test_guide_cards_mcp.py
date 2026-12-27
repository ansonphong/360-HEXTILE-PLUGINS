"""Tool cards served by get_guide: listing, lookup, bounds and manifest rules."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

import hextile_mcp  # noqa: E402
from hextile_client import HextileClientError  # noqa: E402
from hextile_mcp import (  # noqa: E402
    GUIDE_NAMES,
    TOOL_NAMES,
    _GUIDE_INDEX,
    load_guide,
)

_MANIFEST_PREFIX = "skills/360-hextile/references/cards"


@pytest.fixture
def card_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    cards_dir = tmp_path / "cards"
    manifest = tmp_path / "manifest.json"
    monkeypatch.setattr(hextile_mcp, "_CARD_ROOT", cards_dir)
    monkeypatch.setattr(hextile_mcp, "_CARD_MANIFEST", manifest)
    return cards_dir, manifest


def _card_text(card_id: str, kind: str = "tool", synopsis: str = "Does a thing", body: str = "Body text.\n") -> str:
    return f"# {card_id}\nkind: {kind}\nsynopsis: {synopsis}\n\n{body}"


def _write_card(
    folder: Path,
    card_id: str,
    kind: str = "tool",
    synopsis: str = "Does a thing",
    body: str = "Body text.\n",
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{card_id}.md"
    path.write_bytes(_card_text(card_id, kind, synopsis, body).encode("utf-8"))
    return path


def _manifest_entry(path: Path) -> tuple[str, str]:
    key = f"{_MANIFEST_PREFIX}/{path.stem}.md"
    return key, hashlib.sha256(path.read_bytes()).hexdigest()


def test_valid_card_is_listed_under_kind_and_returned_whole(card_env: tuple[Path, Path]) -> None:
    cards_dir, _manifest = card_env
    tool_path = _write_card(
        cards_dir, "shader-save", kind="tool", synopsis="Saves one Shader.",
        body="First body line.\nSecond body line with `shader_edit()` call.\n",
    )
    _write_card(cards_dir, "alpha-example", kind="example", synopsis="Shows a saved Shader.")
    _write_card(cards_dir, "beta-technique", kind="technique", synopsis="Lists a technique.")

    listed = load_guide("")
    assert listed["cards"] == ["alpha-example", "beta-technique", "shader-save"]
    assert listed["guides"] == list(GUIDE_NAMES)
    assert listed["hint"] == "Call get_guide with name= one of these titles."
    markdown = listed["markdown"]
    assert markdown.startswith(_GUIDE_INDEX + "\n\n")
    assert "## Tools\n- Saves one Shader. → get_guide(name=\"shader-save\")" in markdown
    assert "## Worked examples\n- Shows a saved Shader. → get_guide(name=\"alpha-example\")" in markdown
    assert "## Techniques\n- Lists a technique. → get_guide(name=\"beta-technique\")" in markdown
    assert markdown.index("## Tools") < markdown.index("## Worked examples") < markdown.index("## Techniques")

    card = load_guide("shader-save")
    assert card == {
        "name": "shader-save",
        "kind": "tool",
        "path": str(tool_path),
        "markdown": tool_path.read_text(encoding="utf-8"),
    }
    assert load_guide("alpha-example")["kind"] == "example"
    assert load_guide("beta-technique")["kind"] == "technique"

    # A heading with no cards is omitted.
    (cards_dir / "alpha-example.md").unlink()
    (cards_dir / "beta-technique.md").unlink()
    only_tool = load_guide("index")["markdown"]
    assert "## Tools\n- Saves one Shader. → get_guide(name=\"shader-save\")" in only_tool
    assert "## Worked examples" not in only_tool
    assert "## Techniques" not in only_tool


def test_invalid_or_shadowing_cards_are_not_listed_or_served(card_env: tuple[Path, Path]) -> None:
    cards_dir, _manifest = card_env
    cards_dir.mkdir(parents=True, exist_ok=True)
    # Bad file name: upper case and underscore fail the id rule.
    (cards_dir / "Bad_Card.md").write_text(_card_text("Bad_Card"), encoding="utf-8")
    # Bad head: wrong kind.
    (cards_dir / "bad-kind.md").write_text("# bad-kind\nkind: guide\nsynopsis: Nope.\n\nBody.\n", encoding="utf-8")
    # Bad head: missing synopsis / wrong first line.
    (cards_dir / "bad-head.md").write_text("# wrong-id\nkind: tool\nsynopsis: Nope.\n", encoding="utf-8")
    (cards_dir / "no-synopsis.md").write_text("# no-synopsis\nkind: tool\n\nBody.\n", encoding="utf-8")
    # Shadows a guide name, index, and list.
    (cards_dir / "recipes.md").write_text(_card_text("recipes"), encoding="utf-8")
    (cards_dir / "index.md").write_text(_card_text("index"), encoding="utf-8")
    (cards_dir / "list.md").write_text(_card_text("list"), encoding="utf-8")

    assert load_guide("")["cards"] == []
    for bad_id in ("bad-kind", "bad-head", "no-synopsis", "bad_card"):
        with pytest.raises(HextileClientError) as exc:
            load_guide(bad_id)
        assert exc.value.status_code is None
        assert exc.value.kind == "other"
        message = str(exc.value)
        assert message.startswith(f"Unknown guide {bad_id!r}. Available: ")
        assert message.endswith(" Card ids are listed by get_guide() with no name.")

    recipes = load_guide("recipes")
    assert recipes["name"] == "recipes"
    assert "kind" not in recipes
    assert "shader.json" in recipes["markdown"]
    index = load_guide("index")
    assert index["guides"] == list(GUIDE_NAMES)
    assert index["cards"] == []


def test_no_cards_folder_keeps_old_index_unchanged(card_env: tuple[Path, Path]) -> None:
    cards_dir, _manifest = card_env
    assert not cards_dir.exists()
    for name in ("", "index", "list"):
        listed = load_guide(name)
        assert listed["cards"] == []
        assert listed["guides"] == list(GUIDE_NAMES)
        assert listed["hint"] == "Call get_guide with name= one of these titles."
        assert listed["markdown"] == _GUIDE_INDEX
    cards_dir.mkdir(parents=True)
    for name in ("", "index", "list"):
        assert load_guide(name)["cards"] == []
        assert load_guide(name)["markdown"] == _GUIDE_INDEX


def test_oversize_card_is_refused(card_env: tuple[Path, Path]) -> None:
    cards_dir, _manifest = card_env
    limit = hextile_mcp._CARD_MAX_BYTES
    assert limit == 12 * 1024
    head = _card_text("too-big", synopsis="Too big.")
    oversized = head + "x" * (limit - len(head.encode("utf-8")) + 1)
    (cards_dir).mkdir(parents=True, exist_ok=True)
    (cards_dir / "too-big.md").write_bytes(oversized.encode("utf-8"))
    assert (cards_dir / "too-big.md").stat().st_size > limit

    assert "too-big" not in load_guide("")["cards"]
    with pytest.raises(HextileClientError) as exc:
        load_guide("too-big")
    assert exc.value.status_code is None
    assert exc.value.kind == "other"

    # Exactly at the cap is still served.
    at_head = _card_text("at-limit", synopsis="At the cap.")
    at_limit = at_head + "x" * (limit - len(at_head.encode("utf-8")))
    (cards_dir / "at-limit.md").write_bytes(at_limit.encode("utf-8"))
    assert (cards_dir / "at-limit.md").stat().st_size == limit
    assert "at-limit" in load_guide("")["cards"]
    assert load_guide("at-limit")["markdown"] == at_limit


def test_manifest_limits_listed_and_served_cards(card_env: tuple[Path, Path]) -> None:
    cards_dir, manifest = card_env
    named = _write_card(cards_dir, "named", synopsis="Named in the manifest.")
    changed = _write_card(cards_dir, "changed", synopsis="Bytes differ from the manifest.")
    _write_card(cards_dir, "unnamed", synopsis="Missing from the manifest.")
    key, digest = _manifest_entry(named)
    manifest.write_text(
        json.dumps({"files": {
            key: digest,
            f"{_MANIFEST_PREFIX}/changed.md": "0" * 64,
        }}),
        encoding="utf-8",
    )

    listed = load_guide("")
    assert listed["cards"] == ["named"]
    assert "named" in listed["markdown"]
    assert "unnamed" not in listed["markdown"]
    assert "changed" not in listed["markdown"]
    assert load_guide("named")["markdown"] == named.read_text(encoding="utf-8")
    for blocked in ("unnamed", "changed"):
        with pytest.raises(HextileClientError) as exc:
            load_guide(blocked)
        assert exc.value.status_code is None
        assert exc.value.kind == "other"

    # A manifest that does not parse as an object with a dict under "files" does not count.
    manifest.write_text("[]", encoding="utf-8")
    assert sorted(load_guide("")["cards"]) == ["changed", "named", "unnamed"]
    manifest.write_text(json.dumps({"files": []}), encoding="utf-8")
    assert sorted(load_guide("")["cards"]) == ["changed", "named", "unnamed"]



def test_shader_media_card_covers_clips_range_time_and_mistakes() -> None:
    card = load_guide("shader-media")
    text = card["markdown"]
    assert len(text.encode("utf-8")) <= hextile_mcp._CARD_MAX_BYTES
    for phrase in (
        "register_sequence_folder()",
        "sequence is always linked",
        "copy_bytes",
        'copy: "status"',
        '{"op":"range"',
        '{"op":"time"',
        "the first is 0 and both",
        "ends are included",
        "seconds, never 0 to 1",
        "two different times",
        "sequence_sample",
        "mix(hxSampleInput1(hx.uv), hxSampleInput2(hx.uv), amount)",
        'get_guide(name="shader-cookbook")',
        # Time: backwards, parameter, seconds from in, driver and keys.
        '"speed":-0.5',
        '"mode":"param"',
        '"driver":true',
        "seconds from `in`",
        "Keys win over a driver",
        "one undo",
        "returns the input to Play",
        # Proxies.
        "lighter file for playing and scrubbing",
        "Final renders use the original when it is there",
        '"proxy":"half"',
        '"proxy":1080',
        # Start at 10 seconds.
        "Start it at 10",
        "first\npicture shown is the one 10 seconds into the clip",
        "loop returns",
        "unclear which",
        # New clip keeps the old range; all of it.
        "keeps the old range when it fits",
        "all of it plays",
        "`in` null and `out`",
        "makes one for a driver, with no keys",
        "value, keys, drivers and range stay",
        "a bass hit",
        # Sharing.
        "- `originals`: exact, can be large",
        "- `proxy`: one small video per clip",
        "- `link`: Link only",
        "`inputs_from_proxy`",
        '"cancel":true',
        "tell them the size",
    ):
        assert phrase in text, phrase
    for code in ("clip_unreadable", "not_a_clip", "outside_clip", "outside_range",
                 "range_order", "no_modes", "no_space", "copy_unknown", "use_windows_path",
                 "parameter_missing", "parameter_unfit", "keys_hide_driver",
                 "code_control_needed", "copied_frames", "export_blocked", "proxy_failed", "source_changed",
                 "interrupted", "destination_exists", "bundle_unavailable", "operation_unknown"):
        assert f"`{code}`" in text, code
    assert "needs_step_3" not in text
    assert "clips_not_ready" not in text


def test_cookbook_mixing_example_and_recipes_validate() -> None:
    import jsonschema
    from hextile_mcp import SHADER_EXTENSION_TOOLS, TOOLS

    cookbook = load_guide("shader-cookbook", detail=True)["markdown"]
    assert "## Using clips in a shader" in cookbook
    assert "mix(hxSampleInput1(hx.uv), hxSampleInput2(hx.uv), amount)" in cookbook
    assert "person's choice" in cookbook
    recipes = load_guide("recipes")["markdown"]
    for phrase in ("Put this video in the Shader", "Use frames 100 to 400 of my Ink Flow sequence",
                   "Use this folder of JPGs", "Start it at 10 seconds", "Render it to a finished sequence",
                   "Play it backwards at half speed", "Scrub the video with the bass",
                   "Key the video time so it slows to a stop at 10 seconds",
                   "Blend my two clips with a slider", '"speed":-0.5', '"param":"new:clip time"',
                   '"driver":true', "Final renders use the original"):
        assert phrase in recipes, phrase
    assert "not there yet" not in recipes
    detail = load_guide("recipes-detail")["markdown"]
    for phrase in ("### 5. Put this video in the Shader",
                   "### 6. Use frames 100 to 400 of my Ink Flow sequence and loop it",
                   "### 7. Start it at 10 seconds",
                   "### 8. Play it backwards at half speed",
                   "### 9. Scrub the video with the bass",
                   "### 10. Key the video time so it slows to a stop at 10 seconds",
                   "### 11. Blend my two clips with a slider",
                   "### 12. Render it to a finished sequence",
                   "### 13. Why does it say offline?",
                   "### 14. Export this Shader with its clips, small",
                   "### 15. Import this Shader and render it",
                   "clip_unreadable", "parameter_missing", "parameter_unfit", "keys_hide_driver",
                   "code_control_needed", "copied_frames", "- Proxies →", "Final renders use the original"):
        assert phrase in detail, phrase
    assert "needs_step_3" not in detail
    assert "clips_not_ready" not in detail
    schemas = {tool["name"]: tool["inputSchema"] for tool in (*TOOLS, *SHADER_EXTENSION_TOOLS)}
    import json, re
    section = detail.split("## Shader images", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith('{"request_id"')]
    assert len(lines) == 16
    card = load_guide("shader-media")["markdown"]
    blocks = re.findall(r"```json\n(.*?)```", card, re.S)
    lines = [line for block in blocks for line in block.splitlines() if line.strip()]
    assert len(lines) >= 8
    base = json.dumps({"kind": "saved", "working_revision": 1, "document_hash": "sha256:" + "a" * 64,
                       "source_hash": "sha256:" + "a" * 64})
    lines += re.findall(r'`(\{"op":[^`]*\})`', card)
    for line in lines:
        payload = json.loads(line.replace("<base>", base).replace("<version id>", "node-1234abcd"))
        if "tool" in payload:
            jsonschema.validate(payload["arguments"], schemas[payload["tool"]])
        elif "copy" in payload:
            jsonschema.validate(payload, schemas["shader_edit_input"])
        else:
            jsonschema.validate({"request_id": "7e720fa5-192b-47da-a705-ab3b5ddc979e",
                                 "shader": {"origin": "user", "shaderId": "aurora"},
                                 "edits": [payload]}, schemas["shader_edit_input"])
    checked, shared = 0, set()
    letters = {"S": '{"origin":"user","shaderId":"aurora"}', "W": '"w"', "B": base,
               "U": '"7e720fa5-192b-47da-a705-ab3b5ddc979e"'}
    calls = re.findall(r"`([a-z_]+) (\{[^`]*\})`", section + recipes.split("## Shader images", 1)[1].split("\n## ", 1)[0])
    for tool, payload in calls:
        payload = re.sub(r'(?<=":)([SWBU])(?=[,}])', lambda found: letters[found[1]], payload)
        if tool not in schemas or "<" in payload:
            continue
        try:
            obj = json.loads(payload)
        except ValueError:
            continue
        jsonschema.validate(obj, schemas[tool])
        checked += 1
        shared.add(tool)
    assert checked >= 30
    assert shared >= {"shader_export_bundle", "shader_export_to_project", "shader_import_bundle", "shader_get_operation"}


def test_real_cards_are_well_formed() -> None:
    root = hextile_mcp._CARD_ROOT
    if not root.is_dir():
        return
    tool_names = set(TOOL_NAMES)
    call_re = re.compile(r"`([a-z_0-9]+)\(\)`")
    ref_re = re.compile(r'get_guide\(name="([^"]+)"\)')
    allowed_refs = set(GUIDE_NAMES) | {"", "index", "list"}
    for path in sorted(root.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) >= 3, path.name
        assert lines[0] == f"# {path.stem}", path.name
        assert lines[1].startswith("kind: "), path.name
        kind = lines[1].split(":", 1)[1].strip()
        assert kind in ("tool", "example", "technique"), path.name
        assert lines[2].startswith("synopsis: "), path.name
        synopsis = lines[2].split(":", 1)[1].strip()
        assert 0 < len(synopsis) <= 240, path.name
        for call in call_re.findall(text):
            assert call in tool_names, f"{path.name}: unknown tool {call}"
        if kind == "tool":
            for target in ref_re.findall(text):
                if target == path.stem or target in allowed_refs:
                    continue
                raise AssertionError(f"{path.name}: tool card references card {target!r}")
