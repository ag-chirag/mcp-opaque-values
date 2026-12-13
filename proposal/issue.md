Posted as https://github.com/modelcontextprotocol/core-primitives-wg/issues/7 on December 12, 2026.

Hi all,

This may not belong in the tool result work, and I don't see it in the roadmap, so I thought I'd ask.

Much of the data returned by a tool will not actually be inspected by the model, but merely parroted in a later tool call. For example, URLs, IDs from some upstream system, cursors. The [Stateful Tools section](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/draft/server/tools.mdx#stateful-tools) says "a handle is an ordinary string in a tool result and an ordinary argument to subsequent tool calls", and the model is the one that carries it forward. There doesn't seem to be any upper bound on their length; many are quite long. I built some values to the public formats and counted, and find, for example, that a Google Maps URL for a place takes around 114 tokens, a pre-signed S3 URL around 176 and a 200 char cursor around 137. All of this token cost is incurred at each step of the conversation, plus the risk that the model won't parrot it accurately.

Presumably the client could substitute something like `placeUrl-1` (4 tokens), substituting the full string into subsequent requests, to the user, and to other servers. However, there's nothing to tell it which of possibly many strings in the result the model may wish to inspect. The server knows that, it just can't say it anywhere.

So I would suggest one keyword (similar to `x-mcp-header`) on a schema property, saying the value is opaque to the model. The server would of course return the actual value. Unaware clients would be unaffected. The alias gets the property name as a prefix, to give some indication of what it refers to, for example, `id-1`.

I've done a quick proof of concept. On a test tracker I set up with 200 tickets, the vast majority of the data in each being various IDs and URLs to external systems, I get a reduction from roughly 27,000 to 12,000 tokens, that is, a little over 55%. I'd next be interested to see relative error rates choosing one of several aliases versus reproducing the original.

I believe [SEP-1626](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/1626) addressed at least part of this. It was queried why the server couldn't make the substitution, and closed, apparently for lack of a sponsor. There are a number of reasons (the main one being it needs to pass the actual value to the user and other servers), which I've set out more fully in a problem statement.

Would this fall under the tool result work? If appropriate, I'm happy to raise a PR to add the problem statement under `proposals/opaque-values/`.

Thanks,
Chirag
