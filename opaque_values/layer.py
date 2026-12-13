"""
Client layer for opaque values.

A server marks a string property in a tool's ``outputSchema`` or
``inputSchema`` with ``"x-mcp-opaque": true``. The mark says: the model does
not need to read this value, it only gives it back.

The layer sits between an MCP client and the model:

- ``for_model`` replaces each marked value in a tool result with a short
  alias before the model reads it. An alias is the name of the marked
  property and a counter: ``id-1``, ``id-2``, ``placeUrl-1``.
- ``for_server`` puts the real value back when the whole value of an argument
  is an alias. A marked argument that has the form of an alias under a name
  that the layer used, but that the layer never gave, is refused.
- ``for_person`` puts the real values back into text for the person.

One ``AliasTable`` lives for one conversation and is shared by all servers.
The same value always gets the same alias, so text that the model already
read does not change (this keeps a prompt cache valid).
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, Iterator, List, Optional

MARK = "x-mcp-opaque"

#: An alias stands alone: not inside a longer word, number, path, mail
#: address or host name (``grid-12``, ``id-12``, ``a/id-1``, ``id-1.example``).
_ALIAS = re.compile(r"(?<![A-Za-z0-9_@\-./])[A-Za-z0-9_]+-\d+(?![A-Za-z0-9_@]|[-./][A-Za-z0-9_])")

#: A shorter value is not replaced: the gain is small and a short string can
#: be part of ordinary text.
MIN_LENGTH = 16
_WHOLE_ALIAS = re.compile(r"([A-Za-z0-9_]+)-\d+\Z")
_NOT_WORD = re.compile(r"[^A-Za-z0-9_]+")

#: The name of an alias when no property name is known.
DEFAULT_NAME = "value"


def alias_name(name: Optional[str]) -> str:
    """Return ``name`` as one plain word: letters, digits and underscore."""
    word = _NOT_WORD.sub("_", name or "")
    return word if word.strip("_") else DEFAULT_NAME


class UnknownAlias(ValueError):
    """The model used an alias that this conversation never gave."""


class AliasTable:
    """The aliases of one conversation."""

    def __init__(self) -> None:
        self._alias_of: Dict[str, str] = {}
        self._value_of: Dict[str, str] = {}
        self._count: Dict[str, int] = {}

    def __len__(self) -> int:
        return len(self._alias_of)

    def alias_for(self, value: str, name: Optional[str] = None) -> str:
        """
        Return the alias of ``value``, and make one if it has none.

        A new alias is ``<name>-<n>``. ``n`` counts the values first seen
        under that name. A value keeps its first alias, also under a
        different name. A new alias is never equal to a value or an alias
        that is already in the table.
        """
        alias = self._alias_of.get(value)
        if alias is None:
            word = alias_name(name)
            n = self._count.get(word, 0)
            while True:
                n += 1
                alias = f"{word}-{n}"
                if alias not in self._value_of and alias not in self._alias_of:
                    break
            self._count[word] = n
            self._alias_of[value] = alias
            self._value_of[alias] = value
        return alias

    def value_for(self, alias: str) -> str:
        try:
            return self._value_of[alias]
        except KeyError:
            raise UnknownAlias(alias) from None

    def knows(self, alias: str) -> bool:
        return alias in self._value_of

    def looks_given(self, value: str) -> bool:
        """True if ``value`` has the form of an alias under a name in use."""
        match = _WHOLE_ALIAS.fullmatch(value)
        return match is not None and match.group(1) in self._count

    def restore_whole(self, value: str) -> str:
        """Return the real value if ``value`` is exactly one known alias."""
        return self._value_of.get(value, value)

    def restore_inline(self, text: str) -> str:
        """Replace each known alias that stands alone in ``text``."""
        return _ALIAS.sub(lambda m: self._value_of.get(m.group(0), m.group(0)), text)

    def shorten_inline(self, text: str) -> str:
        """Replace each real value that is already in the table with its alias."""
        for value in sorted(self._alias_of, key=len, reverse=True):
            text = text.replace(value, self._alias_of[value])
        return text


def _resolve(schema: Any, root: Dict[str, Any]) -> Any:
    """Follow local ``$ref`` pointers (``#/$defs/Name``)."""
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema and seen < 20:
        ref = schema["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/"):
            return schema
        target: Any = root
        for part in ref[2:].split("/"):
            if not isinstance(target, dict) or part not in target:
                return schema
            target = target[part]
        schema = target
        seen += 1
    return schema


def _branches(schema: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
    yield schema
    for key in ("anyOf", "oneOf", "allOf"):
        for branch in schema.get(key, []) or []:
            if isinstance(branch, dict):
                yield branch


def _map_marked(
    value: Any,
    schema: Any,
    root: Dict[str, Any],
    fn: Callable[[str, Optional[str]], str],
    name: Optional[str] = None,
) -> Any:
    """
    Return ``value`` with ``fn`` applied to each string that the schema marks.

    ``fn`` gets the string and the name of the property that holds it. For
    the items of an array, that is the name of the property of the array.
    """
    schema = _resolve(schema, root)
    if not isinstance(schema, dict):
        return value
    options = [_resolve(b, root) for b in _branches(schema)]
    options = [o for o in options if isinstance(o, dict)]
    if isinstance(value, str):
        if any(o.get(MARK) is True for o in options):
            return fn(value, name)
        return value
    if isinstance(value, list):
        for option in options:
            if "items" in option:
                return [_map_marked(v, option["items"], root, fn, name) for v in value]
        return value
    if isinstance(value, dict):
        out = dict(value)
        for option in options:
            props = option.get("properties") or {}
            for key, sub in props.items():
                if key in out:
                    out[key] = _map_marked(out[key], sub, root, fn, key)
            extra = option.get("additionalProperties")
            if isinstance(extra, dict):
                for key in out:
                    if key not in props:
                        out[key] = _map_marked(out[key], extra, root, fn, key)
        return out
    return value


def has_mark(schema: Any) -> bool:
    """True if the schema marks a property anywhere."""
    if isinstance(schema, dict):
        return schema.get(MARK) is True or any(has_mark(v) for v in schema.values())
    if isinstance(schema, list):
        return any(has_mark(v) for v in schema)
    return False


class OpaqueLayer:
    """Aliases for the marked values of the tools of one or more servers."""

    def __init__(self, table: Optional[AliasTable] = None) -> None:
        self.table = table if table is not None else AliasTable()
        self._tools: Dict[str, Dict[str, Any]] = {}

    def add_tools(self, tools: List[Dict[str, Any]]) -> None:
        """Register tool definitions (the ``tools`` list of ``tools/list``)."""
        for tool in tools:
            self._tools[tool["name"]] = tool

    def for_model(self, tool_name: str, result: Dict[str, Any]) -> Dict[str, Any]:
        """
        Return the tool result with each marked value replaced by its alias.

        The marked values are found in ``structuredContent`` with the tool's
        ``outputSchema``. The same strings are then replaced in the text
        blocks, because a server usually repeats the structured data there.
        A result with no ``structuredContent``, or a tool with no marks,
        is returned as it is.
        """
        if result.get("isError"):
            # An error can name a value that the model knows only as an alias.
            return _map_text(result, self.table.shorten_inline)
        schema = (self._tools.get(tool_name) or {}).get("outputSchema")
        structured = result.get("structuredContent")
        if structured is None or not has_mark(schema):
            return result
        found: List[str] = []

        def take(value: str, name: Optional[str]) -> str:
            if len(value) < MIN_LENGTH or self.table.knows(value):
                return value
            found.append(value)
            return self.table.alias_for(value, name)

        out = dict(result)
        out["structuredContent"] = _map_marked(structured, schema, schema, take)
        # Longest first, so that a value that contains another one is
        # replaced as a whole.
        values = sorted(set(found), key=len, reverse=True)

        def shorten(text: str) -> str:
            # A server usually repeats the structured data in a text block.
            # Only values of MIN_LENGTH or more are replaced, so a plain
            # string replace does not touch ordinary words or numbers.
            for value in values:
                alias = self.table.alias_for(value)  # already in the table
                text = text.replace(value, alias)
                escaped = json.dumps(value)[1:-1]
                if escaped != value:
                    text = text.replace(escaped, alias)
            return text

        return _map_text(out, shorten)

    def for_server(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """
        Return the arguments of a tool call with the real values put back.

        An argument whose whole value is an alias gets the real value, marked
        or not, so that a tool of a different server gets it too. An alias
        inside a longer string is not touched: it can be ordinary text. A marked
        argument that has the form of an alias under a name that the table
        uses (``id-9`` when the table has ``id-1``), and that is not in the
        table, raises ``UnknownAlias``; the client then tells the model, and
        the server is not called. Any other marked value passes as it is, so
        a real ``PROJ-123`` still reaches the server.
        """
        schema = (self._tools.get(tool_name) or {}).get("inputSchema")

        def check(value: str, name: Optional[str]) -> str:
            if self.table.looks_given(value) and not self.table.knows(value):
                raise UnknownAlias(value)
            return value

        if has_mark(schema):
            _map_marked(arguments, schema, schema, check)
        return _map_strings(arguments, self.table.restore_whole)

    def for_person(self, text: str) -> str:
        """Return the text of the model with the real values put back."""
        return self.table.restore_inline(text)


def _map_text(result: Dict[str, Any], fn: Callable[[str], str]) -> Dict[str, Any]:
    """Return the result with ``fn`` applied to each text block."""
    if "content" not in result:
        return result
    blocks = []
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            block = {**block, "text": fn(block.get("text", ""))}
        blocks.append(block)
    return {**result, "content": blocks}


def _map_strings(value: Any, fn: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, list):
        return [_map_strings(v, fn) for v in value]
    if isinstance(value, dict):
        return {k: _map_strings(v, fn) for k, v in value.items()}
    return value


def model_text(result: Dict[str, Any]) -> str:
    """The text that a client gives the model for a tool result."""
    parts: List[str] = [
        b.get("text", "")
        for b in result.get("content") or []
        if isinstance(b, dict) and b.get("type") == "text"
    ]
    if not parts and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"]))
    return "\n".join(parts)
