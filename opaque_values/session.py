"""One conversation over several MCP servers, with or without the layer."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from mcp import Client

from opaque_values.layer import OpaqueLayer, UnknownAlias, model_text


def dump(obj: Any) -> Dict[str, Any]:
    return obj.model_dump(by_alias=True, exclude_none=True, mode="json")


class Conversation:
    """
    Routes tool calls of the model to the servers.

    With ``layer`` set, the model reads aliases and the servers get real
    values. With ``layer=None`` the model reads what the servers send.
    """

    def __init__(self, clients: List[Client], layer: Optional[OpaqueLayer]) -> None:
        self._clients = clients
        self.layer = layer
        self._owner: Dict[str, Client] = {}
        self.tools: List[Dict[str, Any]] = []

    async def start(self) -> None:
        for client in self._clients:
            listed = await client.list_tools()
            for tool in listed.tools:
                definition = dump(tool)
                self._owner[tool.name] = client
                self.tools.append(definition)
        if self.layer is not None:
            self.layer.add_tools(self.tools)

    async def call(self, name: str, arguments: Dict[str, Any]) -> str:
        """Call a tool for the model and return the text that the model reads."""
        if self.layer is not None:
            try:
                arguments = self.layer.for_server(name, arguments)
            except UnknownAlias as exc:
                return (
                    f"Error: {exc} is not a value from this conversation. "
                    "Use an alias exactly as a tool result gave it."
                )
        result = dump(await self._owner[name].call_tool(name, arguments))
        if self.layer is not None:
            result = self.layer.for_model(name, result)
        return model_text(result)

    def say(self, text: str) -> str:
        """Return the text of the model as the person reads it."""
        return self.layer.for_person(text) if self.layer is not None else text
