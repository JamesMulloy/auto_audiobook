"""Print Folio's MCP discovery data without connecting to a desktop library."""

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]


async def discover(home: Path, *, unattended: bool = False) -> dict:
    args = [str(ROOT / "folio_mcp.py")]
    if unattended:
        args.append("--unattended")
    server = StdioServerParameters(
        command=sys.executable,
        args=args,
        cwd=home,
        env={"AUTOBOOK_HOME": str(home)},
    )
    async with Client(server) as client:
        tools = await client.list_tools()
        prompts = await client.list_prompts()
        return {
            "protocolVersion": client.protocol_version,
            "serverInfo": client.server_info.model_dump(mode="json", by_alias=True, exclude_none=True),
            "instructions": client.instructions,
            "tools": [
                tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in tools.tools
            ],
            "prompts": [
                p.model_dump(mode="json", by_alias=True, exclude_none=True) for p in prompts.prompts
            ],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unattended", action="store_true", help="Inspect the unattended instructions")
    parser.add_argument("--tool", help="Show one tool definition by name, e.g. read_passage")
    parser.add_argument("--output", type=Path, help="Write UTF-8 JSON to this file")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        data = asyncio.run(discover(Path(folder), unattended=args.unattended))
    if args.tool:
        by_name = {t["name"]: t for t in data["tools"]}
        if args.tool not in by_name:
            parser.error("Choose a tool from " + ", ".join(by_name))
        data = by_name[args.tool]
    result = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        sys.stdout.buffer.write(result.encode("utf-8"))


if __name__ == "__main__":
    main()
