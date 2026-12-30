# Reading a short reply's token counters

For a single direct OpenAI call with 21,224 input and 5 output, a parent total of 21,229 is consistent. The output count covers model output, including any reasoning. Visible text alone cannot explain its exact size. Input includes instructions, projected memory, tool definitions and conversation state. Four seconds and a zero cache field cannot establish a miss. The original component sizes and actual upstream field presence are unrecoverable from that display.

## Verified path

References below use the [official Linux wheel](https://pypi.org/project/letta/0.34.12/) checked by SHA-256 in the workflow. Line numbers refer to the unpatched `letta_code/_payload/app/letta.js`. Server's OAuth login and error substitutions leave this accounting path unchanged.

1. Local `PiStreamAdapter` passes the conversation ID as session ID (117733). For the direct openai profile, pi-ai's `openai-responses` path uses `isChatGPTSignIn` and `buildParams4` (42131–42347). The default sends a bounded prompt cache key based on that session. Explicit retention options are omitted on sign-in. A stable key cannot guarantee reuse of a prefix. See [OpenAI's API guide](https://developers.openai.com/api/docs/guides/prompt-caching/) for the general mechanism. OAuth behavior needs separate observation.
2. In `processResponsesStream` (41587–41598), read R and write W come from `input_tokens_details.cached_tokens` and `.cache_write_tokens`. Letta's prompt P is max(0, input − R − W). Output O is `output_tokens`. Reasoning comes from `output_tokens_details.reasoning_tokens`, already within O. Total T is the provider's `total_tokens`. Missing details default to zero. With no usage at all the adapter starts with zero counts and no reasoning. An absent write detail says nothing about whether a cache was populated.
3. `createUsageStatisticsChunk` (117072, 117198) forwards P, O, T, R, W, reasoning once at provider completion, skipping undefined fields. `contextTokensFromLocalUsage` (116084) takes positive T first, then a positive P + O + R + W, then a request estimate is available as fallback. Context is the last reported gauge. It can include output and equal T. Multiple calls after tools can count the same prefix repeatedly in the turn total.
4. The listener adds usage deltas into zero-initialized buffers and replaces context (441894, 442509). The Pipe receives `stream_delta` with `usage_statistics`. The optional `turn_finished.usage` snapshot depends on execution settings (444297, 454581). The Pipe keeps those settings unchanged. It deduplicates event sequences and finished turn IDs, preferring terminal fields once per turn while protecting positive deltas from zero defaults. Missing details stay absent if never reported. A field reported on only some calls may be partial.
5. The first parent turn and subsequent notification turns (synthesis, possibly several) share one WebUI response. Their reported totals are shown separately when multiple turns finish. Missing phase totals mark the result partial. Background children have separate snapshot totals (223160). Child deltas are ignored. Reports sent back for synthesis can themselves cost parent input.
6. Registration loads code, without accounting. [WebUI functions.py](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/functions.py#L172) serializes the final dictionary as SSE. [Middleware](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/utils/middleware.py#L5640) uses [update_usage_snapshot](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/utils/response.py#L167), which recomputes T from canonical input and output. The Pipe supplies inclusive `input_tokens` when T = P + R + W + O confirms the split. It keeps raw `prompt_tokens` and avoids adding cache again if T = P + O. For conflicting totals or ambiguous positive cache without a total it moves P to `letta_prompt_tokens` and marks usage incomplete. The status caveat applies to raw zero details in native metadata too. Disable **Afficher les compteurs Letta** to suppress these reports.

## Offline evidence

Run the contract job's wheel commands in [.github/workflows/test.yml](.github/workflows/test.yml). The last run in tests/wheel.py uses a disposable home, synthetic provider metadata, a new agent and loopback WebSocket. tests/responses.js replaces the HTTP call in a temporary bundle and blocks fetch. It checks a stable key on three identical `Reply OK` messages. Only numeric component sizes are recorded in the temporary directory. No production instrumentation.

The provider counts below are **injected fixtures** independent of the size estimates. The write value exercises the field contract. It does not imply the profile returns that field. Before and after use the v0.14.1 streaming normalization functions.

| Injected details | P | R | W | O (reasoning) | WebUI total before | After |
|---|---:|---:|---:|---:|---:|---:|
| Absent | 21,224 | 0 | 0 | 5 (0) | 21,229 | 21,229 |
| Explicit zero | 21,224 | 0 | 0 | 5 (0) | 21,229 | 21,229 |
| Positive | 4,712 | 16,384 | 128 | 5 (3) | 4,717 | 21,229 |

The adapter collapses the first two cases. The fix changes accounting only. Requests, capabilities and memory are unchanged. No token saving or speedup measured.

One local run of the real request builder on a clean agent gave the following estimates. The reproducible wheel probe uses Letta's `estimateSerializedTokens` (ceiling of JS string length / 4). A separate in-memory cross-check used tiktoken `o200k_base` encode_ordinary on the same categories in another run. Neither models provider framing or guarantees the actual model tokenizer. Paths, reminders, tool discovery and versions can vary.

| Component | Letta proxy, turns 1 / 2 / 3 | o200k proxy, turns 1 / 2 / 3 |
|---|---:|---:|
| System text excluding core projection | 7,077 each | 5,695 each |
| New agent's synthetic core projection | 202 each | 178 each |
| Letta tool schemas | 15,427 each | 13,826 each |
| Three Pipe tool schemas | 449 each | 391 each |
| Earlier input items, including previous reminders | 0 / 380 / 428 | 0 / 457 / 504 |
| Current Letta reminder text | 303 / 0 / 0 | 371 / 0 / 0 |
| User text | 2 each | 2 each |
| Text added by Pipe | 0 each | 0 each |

Strings are counted directly. Tool groups and previous items use compact JSON arrays. The Pipe sends just the current text on ordinary continuation. Folder instructions on a new conversation, text branch replay and forced Web excerpts can add text. These fixtures use none. The large tool schemas explain why a tiny reply can have a large input. They cannot establish the breakdown of a private conversation.

## Manual OAuth check after rollout

In one new saved chat outside folders, keep the same profile and tools. Enable counters. Send the three messages in order, waiting for each reply without editing or regenerating.

1. `Reply only OK. 1`
2. `Reply only OK. 2`
3. `Reply only OK. 3`

Expand each status. Compare input (inclusive and raw when available), cache read/write, output, reasoning, parent total, last context if distinct and seconds. Exclude turns with tools or children from this simple comparison. A positive read confirms reported reuse. Three zeros or missing fields remain inconclusive. Keep only numbers. Do not collect payloads, logs or credentials. Keep dashboard-only quota mode for this direct profile. No quota request or plan conversion is needed.
