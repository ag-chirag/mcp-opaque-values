"""
Two small MCP servers for the prototype. All data is synthetic.

``tracker`` stands for a server in front of an issue tracker that it does not
own: the ticket ids, the user ids and the links come from the tracker. It
marks them with ``x-mcp-opaque``. ``browser`` is a second server with no
marks; it shows that a value reaches a different server as the real value.
"""

from __future__ import annotations

import uuid
from typing import Annotated, List

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from opaque_values.layer import MARK

Opaque = Annotated[str, Field(json_schema_extra={MARK: True})]

_NS = uuid.UUID("6f1d2c3a-0000-4000-8000-000000000000")
STATUSES = ("open", "blocked", "done")
PEOPLE = ("Ana", "Bo", "Chen", "Dee")
TOPICS = ("login", "billing", "search", "export", "sync")


def ticket_id(n: int) -> str:
    return str(uuid.uuid5(_NS, f"ticket-{n}"))


def user_id(name: str) -> str:
    return str(uuid.uuid5(_NS, f"user-{name}"))


class Ticket(BaseModel):
    id: Opaque
    title: str
    status: str
    assignee: str
    assignee_id: Opaque
    url: Opaque


class TicketList(BaseModel):
    tickets: List[Ticket]


class Closed(BaseModel):
    id: Opaque
    status: str


def make_ticket(n: int) -> Ticket:
    person = PEOPLE[(n * 7) % len(PEOPLE)]
    tid = ticket_id(n)
    return Ticket(
        id=tid,
        title=f"{TOPICS[n % len(TOPICS)].capitalize()} problem {n}",
        status=STATUSES[(n * 5) % len(STATUSES)],
        assignee=person,
        assignee_id=user_id(person),
        url=f"https://tracker.example.com/workspaces/acme-support/tickets/{tid}?view=detail",
    )


def build_tracker(count: int = 20) -> MCPServer:
    server = MCPServer("tracker")
    tickets = {t.id: t for t in (make_ticket(n) for n in range(1, count + 1))}
    server.closed = []  # type: ignore[attr-defined]

    @server.tool()
    def list_tickets() -> TicketList:
        """List the tickets of the workspace."""
        return TicketList(tickets=list(tickets.values()))

    @server.tool()
    def close_ticket(ticket_id: Opaque) -> Closed:
        """Close one ticket."""
        if ticket_id not in tickets:
            raise ToolError(f"No ticket with id {ticket_id}")
        server.closed.append(ticket_id)  # type: ignore[attr-defined]
        return Closed(id=ticket_id, status="done")

    return server


def build_browser() -> MCPServer:
    server = MCPServer("browser")
    server.fetched = []  # type: ignore[attr-defined]

    @server.tool()
    def fetch(url: str) -> str:
        """Fetch a page."""
        server.fetched.append(url)  # type: ignore[attr-defined]
        return f"Fetched {url}"

    return server
