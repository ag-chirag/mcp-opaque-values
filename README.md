# Opaque values in MCP tool results (prototype)

A server marks the values that a model only passes on (UUIDs, long URLs, upstream IDs).
The client shows the model a short alias and puts the real value back.

This repository is a prototype for a proposal to the MCP Core Primitives working group.
The texts are in [proposal/](./proposal/). Nothing here is part of MCP.
The issue in the working group: https://github.com/modelcontextprotocol/core-primitives-wg/issues/7

## What is in it

- `opaque_values/layer.py`: the client layer. `for_model` replaces marked values in a
  tool result with aliases. An alias is the name of the marked property and a counter
  per name: `id-1`, `id-2`, `placeUrl-1`. A value keeps its first alias for the whole
  conversation, under any property and from any server. `for_server` puts real values
  back into an argument whose whole value is an alias, and refuses an alias that was
  never given. `for_person` puts real values back into text for the person.
- `opaque_values/demo_servers.py`: two MCP servers made with the Python SDK. `tracker`
  marks its ticket IDs, user IDs and links with one line per field
  (`Field(json_schema_extra={"x-mcp-opaque": True})`). `browser` has no marks. All data
  is synthetic.
- `opaque_values/session.py`: one conversation over both servers, with or without the
  layer.
- `tests/`: 24 tests. They run the servers in process through the SDK client.
- `measure.py`: token counts with tiktoken. No model. `measure.py values` counts long
  IDs and URLs made to the format of real products.
- `fetch_public.py`: saves one answer of a public MCP server for `measure.py`.
- `error_eval.py`: a test for wrong identifiers with a real model. It has run only with
  `--fake`.

## Run

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
pytest -q
python measure.py demo 200
python measure.py values
python fetch_public.py https://learn.microsoft.com/api/mcp learn microsoft_docs_search '{"query": "durable functions timers"}'
python measure.py public learn.tools.json microsoft_docs_search learn.result.json contentUrl
python error_eval.py --fake
```

## Numbers (December 12, 2026, tiktoken o200k_base)

| Result | Tokens | With aliases |
| :--- | ---: | ---: |
| Microsoft Learn MCP, `microsoft_docs_search`, `contentUrl` marked | 5,409 | 5,217 (3.5% less) |
| Microsoft Learn MCP, `microsoft_code_sample_search`, `link` marked | 2,613 | 2,342 (10.4% less) |
| Synthetic tracker, 200 tickets, 3 marked fields | 26,950 | 12,059 (55.3% less) |
| Synthetic tracker, 5 `close_ticket` calls (model output) | 199 | 95 (52.3% less) |

The Microsoft Learn server does not set the mark. `measure.py` adds it to the named
field of the published output schema, as if the server had set it. Its URLs have a
readable path, so a careful server would probably not mark them; the two rows show the
share of URLs in a lean result. Both rows used the query `durable functions timers`.
The synthetic tracker is a best case: most of each record is identifiers.

### Long values

Identifiers and URLs are often long. `python measure.py values` makes 500 values of
each format below and counts them. The values are made to the public format of each
product with made-up content; they are not real records. Median, and the range in
brackets. One table gives all the aliases, so the second `fileUrl` is `fileUrl-2`.

| Format | Characters | Tokens of the value | Alias | Tokens of the alias |
| :--- | ---: | ---: | :--- | ---: |
| UUID | 36 | 23 (17-28) | `id-1` | 3 |
| AWS ARN (ECS task) | 90 | 41 (36-48) | `taskArn-1` | 4 |
| Azure resource ID | 135 | 45 (38-52) | `resourceId-1` | 4 |
| Google Drive file URL | 82 | 36 (31-41) | `fileUrl-1` | 4 |
| Google Maps place URL | 209 | 114 (106-122) | `placeUrl-1` | 4 |
| Notion page URL | 84 | 34 (29-40) | `pageUrl-1` | 4 |
| Slack message permalink | 105 | 45 (39-51) | `permalink-1` | 4 |
| Jira issue URL with query | 151 (150-151) | 48 (47-48) | `issueUrl-1` | 4 |
| SharePoint sharing link | 99 | 52 (46-59) | `shareUrl-1` | 4 |
| S3 presigned URL | 378 | 176 (165-187) | `downloadUrl-1` | 4 |
| Signed download URL with a JWT | 354 | 215 (200-227) | `fileUrl-2` | 4 |
| Pagination cursor (base64) | 200 | 137 (125-148) | `nextCursor-1` | 4 |

Tokens of aliases: `id-1` 3, `id-137` 3, `placeUrl-1` 4, `ticketUrl-42` 4.

## Not done

- No run with a real model: no error rates, no time to first token.
- Results that are text only are not changed. The layer needs `structuredContent` and
  an `outputSchema`.
- A real value that has the form of an alias that the layer gave (`id-3`) cannot be
  passed: the layer puts the other value in its place. A marked argument of the form
  `id-<n>` that the layer never gave is refused, when the layer has given aliases named
  `id`. Two aliases under one name can still be swapped (`id-13` for `id-31`).
- Values under 16 characters are never replaced.
- Tools are stored by name, so two servers with one tool name lose one schema.
- No approval prompt.
- No measurement on servers that need a sign-in (Notion, Linear, Jira).

## License

Apache License 2.0. See [LICENSE](./LICENSE).
