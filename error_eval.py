"""
Does a model copy long identifiers correctly, and do aliases help?

Task: the tracker has N tickets. The model must close each blocked ticket of
one person. It runs two times, without the layer and with it, and the script
counts: correct closes, missed tickets, calls with an identifier that does not
exist, and input and output tokens as the provider reports them.

  python error_eval.py --fake                 # no model; checks the plumbing only
  OPENAI_API_KEY=... python error_eval.py --model <model> [--count 200] [--runs 3]
      [--base-url https://api.openai.com/v1]

The provider must speak the OpenAI chat completions format with tools.
This script was run only with --fake. No result with a real model exists yet.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import urllib.request
from typing import Any, Dict, List

from mcp import Client

from opaque_values import OpaqueLayer
from opaque_values.demo_servers import build_tracker, make_ticket
from opaque_values.session import Conversation

PERSON = "Chen"
PROMPT = (
    f"Close every ticket that is blocked and assigned to {PERSON}. "
    "List the tickets first. Close each one with close_ticket. "
    "When all are closed, answer with the word DONE."
)


def expected(count: int) -> List[str]:
    tickets = [make_ticket(n) for n in range(1, count + 1)]
    return [t.id for t in tickets if t.status == "blocked" and t.assignee == PERSON]


def chat(base_url: str, key: str, model: str, messages: list, tools: list) -> Dict[str, Any]:
    body = {"model": model, "messages": messages, "tools": tools}
    request = urllib.request.Request(
        f"{base_url}/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read())


def fake_chat(messages: list, tools: list) -> Dict[str, Any]:
    """A scripted model: lists, closes the right tickets, and invents one identifier."""
    tool_messages = [m for m in messages if m["role"] == "tool"]
    if not tool_messages:
        calls = [("list_tickets", {})]
    elif len(tool_messages) == 1:
        tickets = json.loads(tool_messages[0]["content"])["tickets"]
        ids = [t["id"] for t in tickets if t["status"] == "blocked" and t["assignee"] == PERSON]
        alias = ids and re.fullmatch(r"([A-Za-z0-9_]+)-\d+", ids[0])
        invented = f"{alias.group(1)}-99999" if alias else ids[0][:-1] + "x"
        calls = [("close_ticket", {"ticket_id": i}) for i in ids[1:] + [invented]]
    else:
        return {"choices": [{"message": {"role": "assistant", "content": "DONE"}}], "usage": {}}
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": f"c{n}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                        for n, (name, args) in enumerate(calls)
                    ],
                }
            }
        ],
        "usage": {},
    }


async def run_once(args: argparse.Namespace, use_layer: bool) -> Dict[str, Any]:
    tracker = build_tracker(args.count)
    async with Client(tracker) as client:
        conversation = Conversation([client], OpaqueLayer() if use_layer else None)
        await conversation.start()
        tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t["inputSchema"],
                },
            }
            for t in conversation.tools
        ]
        messages: list = [{"role": "user", "content": PROMPT}]
        stats = {"calls": 0, "bad_id": 0, "input_tokens": 0, "output_tokens": 0}
        for _ in range(args.max_turns):
            if args.fake:
                reply = fake_chat(messages, tools)
            else:
                reply = await asyncio.to_thread(
                    chat, args.base_url, os.environ["OPENAI_API_KEY"], args.model, messages, tools
                )
            usage = reply.get("usage") or {}
            stats["input_tokens"] += usage.get("prompt_tokens", 0)
            stats["output_tokens"] += usage.get("completion_tokens", 0)
            message = reply["choices"][0]["message"]
            messages.append(message)
            calls = message.get("tool_calls") or []
            if not calls:
                break
            for call in calls:
                name = call["function"]["name"]
                try:
                    arguments = json.loads(call["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                text = await conversation.call(name, arguments)
                if name == "close_ticket":
                    stats["calls"] += 1
                    if text.startswith("Error") or "No ticket with id" in text:
                        stats["bad_id"] += 1
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
    want = set(expected(args.count))
    closed = set(tracker.closed)  # type: ignore[attr-defined]
    stats.update(
        expected=len(want),
        correct=len(want & closed),
        missed=len(want - closed),
        wrong_ticket=len(closed - want),
    )
    return stats


async def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--model", default="")
    parser.add_argument("--base-url", default="https://api.openai.com/v1")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--max-turns", type=int, default=40)
    args = parser.parse_args()
    if not args.fake and not (args.model and os.environ.get("OPENAI_API_KEY")):
        parser.error("give --fake, or --model and OPENAI_API_KEY")
    for use_layer in (False, True):
        for run in range(args.runs):
            stats = await run_once(args, use_layer)
            print(("aliases" if use_layer else "plain  "), f"run {run + 1}", json.dumps(stats))


if __name__ == "__main__":
    asyncio.run(main())
