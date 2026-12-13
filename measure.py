"""
Count the tokens that the model reads, with and without aliases.

  python measure.py demo [count]
      The synthetic tracker server of this repository, through the layer.

  python measure.py public <tools-list.json> <tool name> <result.json> <field,field>
      A saved answer of a real MCP server. The named fields of its output
      schema are marked here, as if the server had marked them. Save the two
      files with fetch_public.py.

  python measure.py values
      Long identifiers and URLs as servers return them, and their aliases.
      The values are made to the public format of each product, with made-up
      content. They are not real records.

Counter: tiktoken o200k_base. No model is called.
"""

from __future__ import annotations

import asyncio
import base64
import json
import random
import statistics
import sys
import uuid

import tiktoken
from mcp import Client

from opaque_values import MARK, OpaqueLayer
from opaque_values.demo_servers import build_tracker
from opaque_values.layer import AliasTable, model_text
from opaque_values.session import Conversation

ENC = tiktoken.get_encoding("o200k_base")


def tokens(text: str) -> int:
    return len(ENC.encode(text))


def line(label: str, before: int, after: int) -> str:
    return f"{label}: {before} -> {after} tokens ({100 * (before - after) / before:.1f}% less)"


async def demo(count: int) -> None:
    out = {}
    for name, layer in (("plain", None), ("aliases", OpaqueLayer())):
        async with Client(build_tracker(count)) as client:
            conversation = Conversation([client], layer)
            await conversation.start()
            listing = await conversation.call("list_tickets", {})
            ids = [t["id"] for t in json.loads(listing)["tickets"][:5]]
            calls = [
                json.dumps({"name": "close_ticket", "arguments": {"ticket_id": i}}) for i in ids
            ]
            answers = [await conversation.call("close_ticket", {"ticket_id": i}) for i in ids]
            out[name] = (tokens(listing), sum(map(tokens, calls)), sum(map(tokens, answers)))
    print(f"Synthetic tracker, {count} tickets, 3 marked fields in each ticket")
    print(line("  list_tickets result", out["plain"][0], out["aliases"][0]))
    print(line("  5 close_ticket calls (model output)", out["plain"][1], out["aliases"][1]))
    print(line("  5 close_ticket results", out["plain"][2], out["aliases"][2]))


# Made to the public format of each product. The content is made up: random
# parts come from a fixed seed, names are examples (acme).
SAMPLES = 500
_HEX = "0123456789abcdef"
_B64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_UPPER_DIGITS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _pick(rng: random.Random, chars: str, n: int) -> str:
    return "".join(rng.choice(chars) for _ in range(n))


def _uuid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _jwt(rng: random.Random) -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    issued = 1796000000 + rng.randrange(10**6)
    claims = {
        "sub": _uuid(rng),
        "file": _uuid(rng),
        "scope": "download",
        "iat": issued,
        "exp": issued + 900,
    }
    payload = _b64url(json.dumps(claims, separators=(",", ":")).encode())
    return f"{header}.{payload}.{_b64url(rng.randbytes(32))}"


def _maps_place(rng: random.Random) -> str:
    lat = 37.7 + rng.random() / 10
    lng = -122.5 + rng.random() / 10
    feature = f"0x{_pick(rng, _HEX, 16)}:0x{_pick(rng, _HEX, 16)}"
    return (
        f"https://www.google.com/maps/place/Acme+Coffee+Roasters/@{lat:.7f},{lng:.7f},17z/"
        f"data=!3m1!4b1!4m6!3m5!1s{feature}!8m2!3d{lat:.7f}!4d{lng:.7f}"
        f"!16s%2Fg%2F11{_pick(rng, 'abcdefghijklmnopqrstuvwxyz0123456789', 9)}?entry=ttu"
    )


def _s3_presigned(rng: random.Random) -> str:
    return (
        f"https://acme-reports.s3.us-east-1.amazonaws.com/exports/2026/12/report-{_uuid(rng)}.csv"
        "?X-Amz-Algorithm=AWS4-HMAC-SHA256"
        "&X-Amz-Credential=AKIAIOSFODNN7EXAMPLE%2F20261212%2Fus-east-1%2Fs3%2Faws4_request"
        "&X-Amz-Date=20261212T101500Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host"
        f"&X-Amz-Signature={_pick(rng, _HEX, 64)}"
    )


def _slack(rng: random.Random) -> str:
    channel = "C" + _pick(rng, _UPPER_DIGITS, 10)
    ts = 1796000000 + rng.randrange(10**6)
    reply, parent = f"{ts}{rng.randrange(10**6):06d}", f"{ts - 600}.{rng.randrange(10**6):06d}"
    return f"https://acme.slack.com/archives/{channel}/p{reply}?thread_ts={parent}&cid={channel}"


def _jira(rng: random.Random) -> str:
    comment = rng.randrange(10000, 100000)
    return (
        f"https://acme.atlassian.net/browse/OPS-{rng.randrange(100, 10000)}"
        f"?focusedCommentId={comment}"
        "&page=com.atlassian.jira.plugin.system.issuetabpanels%3Acomment-tabpanel"
        f"#comment-{comment}"
    )


#: (format, property name of the alias, maker)
LONG_VALUES = [
    ("UUID", "id", _uuid),
    (
        "AWS ARN (ECS task)",
        "taskArn",
        lambda r: (
            f"arn:aws:ecs:us-east-1:{r.randrange(10**11, 10**12)}"
            f":task/acme-prod-cluster/{_pick(r, _HEX, 32)}"
        ),
    ),
    (
        "Azure resource ID",
        "resourceId",
        lambda r: (
            f"/subscriptions/{_uuid(r)}/resourceGroups/acme-prod-rg"
            "/providers/Microsoft.Compute/virtualMachines/acme-web-01"
        ),
    ),
    (
        "Google Drive file URL",
        "fileUrl",
        lambda r: f"https://drive.google.com/file/d/1{_pick(r, _B64URL, 32)}/view?usp=sharing",
    ),
    ("Google Maps place URL", "placeUrl", _maps_place),
    (
        "Notion page URL",
        "pageUrl",
        lambda r: f"https://www.notion.so/acme/Quarterly-planning-notes-{_pick(r, _HEX, 32)}",
    ),
    ("Slack message permalink", "permalink", _slack),
    ("Jira issue URL with query", "issueUrl", _jira),
    (
        "SharePoint sharing link",
        "shareUrl",
        lambda r: (
            f"https://acme.sharepoint.com/:w:/s/Marketing/E{_pick(r, _B64URL, 45)}"
            f"?e={_pick(r, _B64URL[:62], 6)}"
        ),
    ),
    ("S3 presigned URL", "downloadUrl", _s3_presigned),
    (
        "Signed download URL with a JWT",
        "fileUrl",
        lambda r: f"https://files.acme.example/download/{_uuid(r)}?token={_jwt(r)}",
    ),
    (
        "Pagination cursor (base64)",
        "nextCursor",
        lambda r: base64.b64encode(r.randbytes(150)).decode(),
    ),
]


def _spread(numbers: list) -> str:
    low, mid, high = min(numbers), int(statistics.median(numbers)), max(numbers)
    return f"{mid}" if low == high else f"{mid} ({low}-{high})"


def values() -> None:
    rng = random.Random(20261212)
    table = AliasTable()
    print(f"Long values, made to the format, not real records ({SAMPLES} samples each).")
    print("Median, and the range in brackets. Counter: tiktoken o200k_base.")
    print()
    print("| Format | Characters | Tokens of the value | Alias | Tokens of the alias |")
    print("| :--- | ---: | ---: | :--- | ---: |")
    for label, name, make in LONG_VALUES:
        sample = [make(rng) for _ in range(SAMPLES)]
        alias = table.alias_for(sample[0], name)
        print(
            f"| {label} | {_spread([len(v) for v in sample])} "
            f"| {_spread([tokens(v) for v in sample])} | `{alias}` | {tokens(alias)} |"
        )
    print()
    examples = ("id-1", "id-137", "placeUrl-1", "ticketUrl-42")
    print("Tokens of aliases: " + ", ".join(f"{a} = {tokens(a)}" for a in examples))


def mark_fields(schema, names):
    if isinstance(schema, dict):
        for key, sub in (schema.get("properties") or {}).items():
            if key in names and isinstance(sub, dict):
                sub[MARK] = True
        for value in schema.values():
            mark_fields(value, names)
    elif isinstance(schema, list):
        for value in schema:
            mark_fields(value, names)


def public(tools_file: str, tool_name: str, result_file: str, fields: str) -> None:
    tools = json.load(open(tools_file))["result"]["tools"]
    tool = next(t for t in tools if t["name"] == tool_name)
    if not tool.get("outputSchema"):
        sys.exit(f"{tool_name} has no outputSchema, so a server has no place for the mark.")
    mark_fields(tool["outputSchema"], set(fields.split(",")))
    result = json.load(open(result_file))["result"]
    layer = OpaqueLayer()
    layer.add_tools([tool])
    before = model_text(result)
    after = model_text(layer.for_model(tool_name, result))
    print(
        line(
            f"{tool_name}, marked {fields} ({len(layer.table)} values)",
            tokens(before),
            tokens(after),
        )
    )


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "demo":
        asyncio.run(demo(int(sys.argv[2]) if len(sys.argv) > 2 else 20))
    elif len(sys.argv) == 2 and sys.argv[1] == "values":
        values()
    elif len(sys.argv) == 6 and sys.argv[1] == "public":
        public(*sys.argv[2:])
    else:
        sys.exit(__doc__)
