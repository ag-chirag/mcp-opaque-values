# Opaque Values Problem Statement

**Contributors:** @ag-chirag  
**Last Updated:** Dec 12, 2026  
**Status:** Draft, not discussed in the working group yet

## TL;DR

Tool results carry long values that the model never reads and only gives back: URLs,
IDs of an upstream system, cursors. These values have no size limit. The model pays for each of them in tokens, three
times (when it reads the result, on every later turn, and when it writes the value into
the next call), and it can change a character on the way. A client could give the model
a short alias and put the real value back, but it cannot know which values are safe to
replace. Only the server knows that, and it has no way to say it.

## Problem

The tools page says it directly, in the
[Stateful Tools](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/draft/server/tools.mdx#stateful-tools)
guidance: "from the wire's perspective a handle is an ordinary string in a tool result
and an ordinary argument to subsequent tool calls", and "The model is responsible for
carrying `basket_id` forward".

That is fine for `bsk_a1b2c3`. It is expensive for the values that servers return in
practice:

- An identifier or a URL can have any length, and the ones that servers pass on from
  an upstream system are usually long. I built values to the public formats of nine
  kinds and counted them (o200k_base, 500 samples each, median). They are made to the
  format and are not real records:

  | Value | Characters | Tokens | Alias | Alias tokens |
  | :--- | ---: | ---: | :--- | ---: |
  | UUID | 36 | 23 | `id-1` | 3 |
  | AWS ARN (ECS task) | 90 | 41 | `taskArn-1` | 4 |
  | Azure resource ID | 135 | 45 | `resourceId-1` | 4 |
  | Jira issue URL with a query | 151 | 48 | `issueUrl-1` | 4 |
  | SharePoint sharing link | 99 | 52 | `shareUrl-1` | 4 |
  | Google Maps place URL | 209 | 114 | `placeUrl-1` | 4 |
  | Pagination cursor (base64) | 200 | 137 | `nextCursor-1` | 4 |
  | S3 presigned URL | 378 | 176 | `downloadUrl-1` | 4 |
  | Signed download URL with a JWT | 354 | 215 | `fileUrl-1` | 4 |

  The UUID is the small end. A server in front of an issue tracker, a document store
  or a CRM returns several such values for each record, and they are not its own.
- The model does not read these values. It hands them to the person, to the same
  server, or to a tool of a different server.
- The model has to write the value again, character for character, to use it.
  [SEP-1626](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/1626)
  described what happens when it does not: dropped characters, "corrected" spelling,
  shortened query strings.

Three counts of full tool results, all with tiktoken and no model:

| Result | Tokens | With aliases for the marked fields |
| :--- | ---: | ---: |
| Microsoft Learn MCP, `microsoft_docs_search`, one query (`contentUrl`) | 5,409 | 5,217 (3.5% less) |
| Microsoft Learn MCP, `microsoft_code_sample_search`, one query (`link`) | 2,613 | 2,342 (10.4% less) |
| Synthetic tracker, 200 tickets, three marked fields in each | 26,950 | 12,059 (55% less) |

The first two rows are real answers of a public server. Its URLs have a readable
path, so its authors would probably not mark them; the two rows show the share of URLs
in a lean result. The third row is a test tracker whose records are mostly identifiers
and links of an upstream system, as an issue tracker or a document store returns them.

The next measurement is the error rate with a model. A changed URL fails loudly, but
`id-13` written for `id-31` is a valid alias and points at a different record. An alias
that takes its name from the field (`id-1`, `placeUrl-1`) tells the model what kind of
value it holds, as SEP-1626 preferred, but it does not stop a swap under one name. The
test for both kinds of error is in the prototype and has not run with a model yet.

## Why the server cannot do this alone

A maintainer asked this on SEP-1626: "Can't - and shouldn't - this be managed by the
MCP Server providing the Tool - therefore not requiring any protocol changes?" The
author answered with name conflicts between servers, and the thread ended there.

For a handle that the server makes for itself and that only comes back to the same
server, yes. The server can make it short. That case is out of scope here.

For a value that leaves the server, no:

- **The real value has to reach other places.** The person opens the link. A fetch tool
  of a different server gets the URL. If the server sends only an alias, nobody but
  that server can use it.
- **The server does not see conversations.** "MCP has no protocol-level session". A
  server with sign-in can keep short aliases per caller, but it then stores a table
  from alias to upstream ID for every answer it gives, with nothing that tells it when
  to drop an entry. A server without sign-in is told to use "sufficient entropy (e.g.,
  a UUIDv4)", which is the long value again.

## Why the client cannot do this alone

A client can find URLs and UUIDs with a pattern, or look for `format: uri` in the
output schema, and replace them without any protocol change. What it cannot tell is
whether the model needs to read the value. `format` describes syntax. A documentation
URL whose path names the topic is information; a signed download URL is not. A wrong
guess hides something from the model, and the client has no way to notice.

A pattern also says nothing about arguments. Only the server knows that `ticket_id`
must be a value that an earlier result gave, so only a declaration from the server lets
the client refuse an invented one before the call is made.

## Requirements for a Solution

- The server declares, per property, that a value is opaque to the model. It still
  sends the real value. Nothing else changes on the wire.
- A client that ignores the declaration works exactly as today.
- A client that honours it gives the model an alias, and puts the real value back in
  a tool call (to any server), in text shown to the person, and in any approval
  prompt.
- An alias must not be confused with ordinary text, in either direction.
- The same value keeps the same alias for the whole conversation, so earlier turns do
  not change and a prompt cache stays valid.
- No server state and no new request.
- A declared argument that holds an alias the client never gave is refused by the
  client.

## Open Questions

- Results that are text only have no schema to mark. Is a mark on a content block
  enough, or is this limited to structured results?
- What should an alias look like? The prototype uses the name of the field and a
  counter (`id-7`, `placeUrl-2`), 3 to 4 tokens. A real value can have the same form,
  and two aliases under one name can be swapped.
- Some values are partly meaningful (a URL with a readable path). Is one boolean enough,
  or does the server need to say "opaque, but show the host"?
- In programmatic tool calling the value stays in the sandbox and the model may never
  see it, so the gain is only for direct calls. Is that enough?
- How does this relate to
  [secure parameters](https://github.com/modelcontextprotocol/core-primitives-wg/pull/5)?
  Those are values the model must not control. These are values the model chooses
  among but does not need to read.

## Related Artifacts

- [Tools, draft specification](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/draft/server/tools.mdx):
  Stateful Tools guidance (non-normative), `outputSchema`, and `x-mcp-header`, an
  existing keyword that a server puts on a property of `inputSchema`.
- [SEP-1626: LLM Friendly Identifiers](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/1626):
  closed in June 2026 without a sponsor. There the host issued each alias on request
  from the server, nothing was declared in the schema, and aliases inside prose were
  left out on purpose.
- [Tool result shape problem statement](https://github.com/modelcontextprotocol/core-primitives-wg/pull/2)
  and [unified typed tool results](https://github.com/modelcontextprotocol/core-primitives-wg/pull/3):
  the second one requires an `outputSchema` on every tool, which gives typed tools a
  place for the declaration. It also replaces `structuredContent` with `result`, so
  the wording here would follow whichever result contract the group settles on.
- Prototype (server mark through the Python SDK, client layer, token count, error
  test): https://github.com/ag-chirag/mcp-opaque-values
