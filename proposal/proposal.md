# Proposal: Opaque Values in Tool Schemas

**Contributors:** @ag-chirag  
**Last Updated:** Dec 12, 2026  
**Status:** Sketch for working group discussion. Not an SEP.  
**Problem statement:** [problem-statement.md](./problem-statement.md)

## Summary

Add one schema keyword, `x-mcp-opaque`, that a server puts on a string property in a
tool's `outputSchema` or `inputSchema`. It says: the model does not need to read this
value, it only passes it on. The server keeps sending the real value. A client that
understands the keyword may show the model a short alias instead and must put the real
value back wherever the value is used. A client that does not understand it changes
nothing.

The name is a placeholder. The nearest precedent is `x-mcp-header`, a server
declaration on a property of `inputSchema`. There is no keyword on `outputSchema` today.

## Who can do this without the protocol

**The server alone** can shorten a handle that it makes itself and that only returns to
it. It cannot shorten a value that the person or a different server has to use. For
upstream IDs it could keep short aliases per caller, at the cost of a table that grows
with every answer and has no end-of-conversation signal.

**The client alone** can replace anything that looks like a URL or a UUID. It cannot
know whether the model needs to read the value, and it cannot know which arguments must
come from an earlier result.

So the server says which values are opaque, and the client does the rest.

## Proposed Design

### Declaration

```json
{
  "name": "list_tickets",
  "outputSchema": {
    "type": "object",
    "properties": {
      "tickets": {
        "type": "array",
        "items": {
          "type": "object",
          "properties": {
            "id": { "type": "string", "x-mcp-opaque": true },
            "title": { "type": "string" },
            "url": { "type": "string", "x-mcp-opaque": true }
          }
        }
      }
    }
  }
}
```

```json
{
  "name": "close_ticket",
  "inputSchema": {
    "type": "object",
    "properties": {
      "ticket_id": { "type": "string", "x-mcp-opaque": true }
    },
    "required": ["ticket_id"]
  }
}
```

- `x-mcp-opaque` **MUST** be `true` and **MUST** only be applied to properties of type
  `string` (or a union of `string` and `null`).
- A server **SHOULD NOT** mark a value that the model has to read to do its work.
- The keyword does not change what the server sends or accepts. `structuredContent`
  and `arguments` carry real values.

### Client behaviour

A client **MAY** ignore the keyword. A client that uses it:

1. **MUST** keep one alias table per conversation, shared by all servers in that
   conversation.
2. **MUST** give the same value the same alias for as long as the conversation lasts.
3. When it builds the tool result for the model, **MAY** replace a marked value with
   its alias, in the structured result and where the same string is repeated in a text
   block. It **SHOULD NOT** replace a short value (the prototype skips values under 16
   characters): the gain is small and the string can be part of ordinary text.
4. **MUST** put the real value back when the whole value of a tool call argument is an
   alias, for every server, whether or not the argument is marked. It **MUST NOT**
   replace an alias inside a longer argument string.
5. **MUST** show real values to the person, in the model's text and in a prompt that
   asks the person to approve a tool call.
6. **SHOULD** refuse a call when a marked argument has the form of an alias and is not
   in the table, and tell the model, without calling the server.
7. **MUST** pass a marked argument through unchanged when it does not have the form of
   an alias. The person may have typed a real ID.

Rules 4 to 7 depend on the form of an alias, which this draft does not fix. The
prototype uses the name of the marked property and a counter: `id-1`, `id-2`,
`placeUrl-1`. The model can see what kind of value an alias stands for, and an alias is
3 to 4 tokens for a value of any length. The cost: a real value that is equal to a
given alias cannot be passed, and text for the person that contains `id-1` for another
reason is changed. SEP-1626 left inline resolution out for this reason. The draft needs
a fixed alias form, or an escape, before it is more than a sketch.

### What the model sees

Server sends:

```json
{ "tickets": [ { "id": "4f86a989-1d5d-52d5-8a9d-6e32321efc60", "title": "Billing problem 1",
  "url": "https://tracker.example.com/workspaces/acme-support/tickets/4f86a989-1d5d-52d5-8a9d-6e32321efc60?view=detail" } ] }
```

Model reads:

```json
{ "tickets": [ { "id": "id-1", "title": "Billing problem 1", "url": "url-1" } ] }
```

Model calls `close_ticket` with `{"ticket_id": "id-1"}`. The server receives
`{"ticket_id": "4f86a989-1d5d-52d5-8a9d-6e32321efc60"}`.

## Backward Compatibility

No capability and no negotiation: a server that adds the keyword sends the same bytes
to every client. JSON Schema 2020-12 says unknown keywords SHOULD be treated as
annotations, but not every validator does that by default (Ajv in strict mode fails to
compile such a schema), and a client that forwards `inputSchema` to a model provider
passes the keyword on. I have not tested either case.

## Security Considerations

- The alias table holds real values, so it has the same sensitivity as the tool
  results it came from.
- Putting real values back into a call to a different server exposes nothing new: the
  model could copy the real value there today. It does mean an approval prompt has to
  show the real value, which rule 5 requires.
- An alias is not an authorization. The server still validates every value it gets.
- A wrong alias is a valid alias. The model can pick `id-13` for `id-31` and the
  client cannot see it. A changed URL fails at the server; a swapped alias does not.
  The field name in the alias prevents only a swap between two kinds of value.

## Open Questions

Listed in the [problem statement](./problem-statement.md#open-questions): text-only
results, the form of an alias, partly meaningful values, programmatic tool calling, and
the relation to secure parameters. Also: this draft is written against
`structuredContent`; under the
[typed tool results proposal](https://github.com/modelcontextprotocol/core-primitives-wg/pull/3)
it would apply to `result`.

## Prototype

https://github.com/ag-chirag/mcp-opaque-values . It has a server that sets the keyword
through the Python SDK (one line per field with Pydantic), the client layer for rules 1
to 4, 6 and 7, 24 tests, the token counts in the problem statement, and an error test
that has not been run with a model yet. It has no approval prompt.
