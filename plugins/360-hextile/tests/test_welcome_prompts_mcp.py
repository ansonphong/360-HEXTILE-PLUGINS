"""Conversation starters (MCP prompts) and the welcome card. No app is contacted."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

from hextile_client import Client  # noqa: E402
from hextile_mcp import HextileMcpServer, load_guide  # noqa: E402


def _rpc(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    def opener(req: Any, timeout: Any = None) -> Any:
        assert method == "initialize", f"{method} must not contact the app: {req.full_url}"
        raise OSError("app is not running")

    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": 7, "method": method}
    if params is not None:
        msg["params"] = params
    reply = HextileMcpServer(client=Client(opener=opener)).handle_rpc(msg)
    assert reply is not None and reply["id"] == 7
    return reply


def test_initialize_offers_prompts_and_points_a_greeting_at_the_welcome() -> None:
    result = _rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}})["result"]
    assert result["capabilities"]["prompts"] == {"listChanged": False}
    assert 'get_guide(name="welcome")' in result["instructions"]
    assert len(result["instructions"]) <= 2000


def test_every_listed_prompt_returns_one_user_message_with_a_readable_guide() -> None:
    prompts = _rpc("prompts/list")["result"]["prompts"]
    names = [prompt["name"] for prompt in prompts]
    assert "welcome" in names and len(names) == len(set(names))
    for prompt in prompts:
        assert set(prompt) == {"name", "description"} and prompt["description"]
        result = _rpc("prompts/get", {"name": prompt["name"]})["result"]
        assert result["description"] == prompt["description"]
        (message,) = result["messages"]
        assert message["role"] == "user" and message["content"]["type"] == "text"
        guides = re.findall(r'get_guide\(name="([^"]+)"\)', message["content"]["text"])
        assert len(guides) <= 1
        for guide in guides:
            assert load_guide(guide)["markdown"]


def test_unknown_or_missing_prompt_name_is_invalid_params() -> None:
    for params in ({"name": "nope"}, {}, {"name": ["welcome"]}):
        reply = _rpc("prompts/get", params)
        assert "result" not in reply and reply["error"]["code"] == -32602


def test_guides_answer_with_the_app_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEXTILE_BOOTSTRAP_DIR", str(tmp_path))  # no endpoint record: nothing to reach
    server = HextileMcpServer(client=Client(follow_record=True))
    assert server.call_tool("get_guide", {"name": "welcome"})["isError"] is False
    assert server.call_tool("get_live_context", {"view": "focus"})["isError"] is True


def test_welcome_card_is_served_and_listed() -> None:
    assert load_guide("welcome")["kind"] == "technique"
    assert "Pick one, or just tell me what you want to make." in load_guide("welcome")["markdown"]
    assert "welcome" in load_guide()["cards"]
