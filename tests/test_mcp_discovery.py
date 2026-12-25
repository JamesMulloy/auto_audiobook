"""Inspect the public MCP definition with no desktop, books or session key."""

import asyncio
import json

from studio import assistant
from tools.inspect_mcp import discover


def test_discovery_lists_the_actual_commands_without_creating_a_library(tmp_path):
    report = asyncio.run(discover(tmp_path))
    tools = {tool["name"]: tool for tool in report["tools"]}
    assert tools.keys() == assistant.COMMANDS.keys()
    assert report["instructions"] and report["serverInfo"]["name"] == "Folio"
    assert [prompt["name"] for prompt in report["prompts"]] == ["create_audiobook"]
    assert "line" in tools["read_passage"]["inputSchema"]["properties"]
    assert {
        name for name, tool in tools.items() if tool["annotations"]["readOnlyHint"]
    } == assistant.READ_ONLY
    assert not (tmp_path / "library.sqlite3").exists()
    assert not (tmp_path / "assistant.session").exists()
    assert str(tmp_path) not in json.dumps(report)


def test_unattended_discovery_changes_instructions_without_starting_the_worker(tmp_path):
    report = asyncio.run(discover(tmp_path, unattended=True))
    assert "without desktop prompts" in report["instructions"]
    assert {t["name"] for t in report["tools"]} == assistant.COMMANDS.keys()
    assert not any(tmp_path.glob("*.session"))
    assert not (tmp_path / "library.sqlite3").exists()
