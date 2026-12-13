"""
Save tools/list and one tools/call answer of a public MCP server (Streamable HTTP, no sign-in).

  python fetch_public.py <server url> <out prefix> <tool name> '<arguments json>'

Writes <out prefix>.tools.json and <out prefix>.result.json. Example:

  python fetch_public.py https://learn.microsoft.com/api/mcp learn \
      microsoft_docs_search '{"query": "durable functions timers"}'
"""

from __future__ import annotations

import json
import sys
import urllib.request

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2025-06-18",
}


def post(url: str, body: dict, session: str | None):
    headers = dict(HEADERS)
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        text = response.read().decode()
        session = response.headers.get("Mcp-Session-Id") or session
    payload = None
    for row in text.splitlines():
        row = row[6:] if row.startswith("data: ") else row
        if row.startswith("{"):
            payload = json.loads(row)
    return payload, session


def main(url: str, prefix: str, tool: str, arguments: str) -> None:
    _, session = post(
        url,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "token-count", "version": "0.1"},
            },
        },
        None,
    )
    if session:
        try:
            post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
        except Exception:
            pass
    tools, _ = post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session)
    result, _ = post(
        url,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": tool, "arguments": json.loads(arguments)},
        },
        session,
    )
    json.dump(tools, open(f"{prefix}.tools.json", "w"))
    json.dump(result, open(f"{prefix}.result.json", "w"))
    print(f"saved {prefix}.tools.json and {prefix}.result.json")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
