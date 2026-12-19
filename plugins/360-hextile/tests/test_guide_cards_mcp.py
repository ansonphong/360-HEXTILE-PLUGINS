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
