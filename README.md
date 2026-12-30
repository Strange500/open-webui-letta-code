# Open WebUI × Letta Code

A server-side manifold Pipe for a **single-owner** installation with a persistent local agent named Personnel. The same agent and MemFS serve all five choices. Each saved WebUI chat gets a separate Letta conversation. No additional daemon, public listener, cloud API or provider credentials are needed in the Pipe.

## Nix package

Run `nix build` to install the two Python sources and the research worker definition into `result/share/open-webui-letta-code/`. The derivation checks both files with Python's bytecode compiler. Open WebUI provides the runtime, aiohttp, yarl, lxml and Pydantic 2. The package needs no separate interpreter at runtime. Run `nix flake check -L` to test the installed Pipe and registration hook against a loopback WebSocket server.

Use `inputs.open-webui-letta-code.url = "github:Strange500/open-webui-letta-code";` and `inputs.open-webui-letta-code.inputs.nixpkgs.follows = "nixpkgs";` in a consuming flake. Reference `inputs.open-webui-letta-code.packages.${system}.default` for the package. Update just this input with `nix flake update open-webui-letta-code`. The flake exposes x86_64-linux and aarch64-linux outputs. CI exercises x86_64-linux, including the upstream Linux x86_64 wheel.

## Compatibility and installation

Tested protocol target [Letta Code 0.34.12](https://github.com/letta-ai/letta-code/tree/v0.34.12/src/websocket) and application target [Open WebUI 0.14.1](https://github.com/open-webui/open-webui/tree/v0.14.1/backend/open_webui). Review the contracts below before upgrading either component.

1. Run the existing Letta local backend on loopback port 4500 with capability-token authentication. Keep the provider OAuth login, agent and memory on the Letta side. Restrict the WebUI to its trusted owner. Every authorized chat shares this agent's knowledge and tools.
2. Run WebUI on Linux with Python 3.11+ and its existing aiohttp dependency. Pass the existing agent identifier and local capability via systemd LoadCredential under the names `agent-id` and `letta-token`. Keep DATA_DIR private and persistent. Never put those credentials in the Function source.
3. Set PERSONNEL_PIPE to the absolute path of pipe.py and PERSONNEL_NATIVE to 1. Call `await runpy.run_path(os.environ["PERSONNEL_REGISTER"])["register"]()` with PERSONNEL_REGISTER pointing at register.py during WebUI lifespan after migrations, outside safe mode, before plugin discovery. Use one worker. The application must already have an admin. For first bootstrap restart once after the admin exists.
4. Choose `personnel.default` as DEFAULT_MODELS and disable the compatible API in WebUI. Disable automatic model tasks. To revert set PERSONNEL_NATIVE to 0, restore legacy settings and restart with the registration hook still present. The hook disables only its managed function. No conversations or memory are deleted.

The hook uses models/functions.py insert_new_function and update_function_by_id. It leaves other Functions alone and rejects a conflicting ID. The bulk sync route could remove other Functions. Function source executes inside WebUI with the same privileges as the application. Always pin and review changes.

## Folder instructions

Set the folder's system prompt in Open WebUI and start a **new saved text chat** in that folder. Each chat gets its own conversation. Each new Letta conversation, including a branch, receives the current instructions once as a labelled JSON block in the first user message, before any quoted history. A normal continuation sends just the new request (plus any explicitly requested search results). The status indicates when the block is added. A blank prompt or no folder adds nothing. Use at most 8,192 UTF-8 bytes. Invalid or oversized instructions stop the turn.

On each turn the Pipe reads the stored chat and its direct folder through [Chats](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/models/chats.py) and [Folders](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/models/folders.py), both by ID and authenticated owner. A missing or foreign folder stops the turn, even for an admin with shared access. Only literal `data.system_prompt` is used. No template expansion, parent folders, files, folder descriptions, sibling chats or client-supplied folder selection. [Middleware](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/utils/middleware.py) can combine system messages and attach knowledge before [functions.py](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/functions.py) passes the body and metadata to the Pipe. These are not sources of project text. Requests carrying files in metadata (including legacy folder retrieval) remain unsupported.

**Start a fresh chat after moving a chat or editing instructions.** WebUI changes the folder column while retaining message rows. Old answers may quote the previous project. SQLite binds the whole chat to a digest of folder ID and instructions with the first send intent. A mismatch stops before any search, replay or Letta connection, even on regeneration. Changes during a running turn are checked on the next request. Previously mapped chats from before this feature can continue outside folders. For an unmapped chat, only a new root with empty assistant slots is accepted. [Forks and clones](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/routers/chats.py) marked with `originalChatId` and copied histories with older branches require a fresh chat, even if you regenerate the root. Moving a chat preserves old records and may expose them to people with access to the destination. The Pipe checks current state on each request. It cannot detect a move or edit undone between requests.

Letta [compiles the agent system prompt](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/backend/local/local-backend.ts) separately. The block has user priority and grants no permissions. Search triggers and URL checks still use the current request alone. The instructions become part of the Letta transcript and can reach the model or appear in answers. Compaction may remove detail. The Pipe never writes them to MemFS. Letta's shared agent memory and existing tools still operate across conversations. This is not a confidentiality boundary between projects.

## Optional offline patch tests

Start a saved owner message with `!dev` and request **TestPatch** for public code. The marker is checked on the current message only. Without a configured worker and connected approval UI this request stops before dispatch. Across all presets, the Pipe accepts at most one correlated TestPatch per turn, asks for the literal edit and revision in the [saved-chat tool dialog](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/Chat.svelte), and denies other approval requests except the optional confirmed GitHubRead. The Web valve can be off. TestPatch shows all three proposed edit fields as literal text. Each dialog has its own interaction ID. This is a parent-only [external tool](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/types/external-tool-protocol.ts). Never authorize a shell or put secrets or private context in a patch. The request and returned diff enter the conversation. Treat all repository content as untrusted.

The host provides isolation. Set `PERSONNEL_DEV_SOCKET` to an absolute, access-controlled Unix stream socket, `PERSONNEL_DEV_REVISION` to the pinned 40-hex commit and `PERSONNEL_DEV_FILES` to the space-separated allowlist. Omit these to disable. The worker must enforce the same policy independently. The Pipe sends one newline-terminated JSON object with `revision`, `path`, `old` (nonempty, unique) and `new` (both at most 4,096 printable characters including tabs and newlines). No command, user ID, source URL, credentials or runtime options are forwarded. The worker has 75 seconds to reply with a JSON line containing precisely `task` (32 lowercase hex), `revision`, `status` (passed, failed or timeout) and `diff` (single file, at most 16 KiB), or an error. The Pipe never retries. Exit status alone cannot establish the validity of untrusted tests.

The WebUI status shows the artifact name. Inspect the authoritative file under `$DATA_DIR/personnel/patches/<revision>-<task>.diff` (private directory, mode 0600 files). Model replies can abbreviate or misquote it. Keep only the artifacts you need. Remove individual files by exact name as the service operator. Chat deletion does not purge these or backups. Disconnects and service failures can prevent receipt and storage. The worker must clean its own workspace independently.

## Permission presets

Open chat controls → Valves → Functions → Personnel. Save the user settings. WebUI injects them on the next request across all Personnel models and chats for that user. Chat messages and request body parameters cannot switch presets.

| Requests handled by the Pipe | Prudent | Standard (default) | Autonome |
| --- | --- | --- | --- |
| Scoped Memory read | Auto | Auto | Auto |
| Restricted research delegation, if enabled | Ask | Auto | Auto |
| web_search, reading a workspace note, exact letta model list | Ask | Auto | Auto |
| Exact pwd and date -u, additive Edit on workspace notes | Ask | Ask | Auto |
| Other supported actions including full workers, Write, arbitrary commands and URL fetches | Ask | Ask | Ask |

All presets negotiate strict mode for the parent. They apply to control requests Letta sends. They cannot mediate server-internal actions, pre-existing Letta policy or independent CLI sessions. Unknown requests, remote worker launches, repeated delegation IDs and excess launches are denied. Confirmation requires boolean true within 60 seconds. Refusal, missing confirmation and unsupported actions have separate labels. Raw arguments stay hidden except for the validated GitHub read parameters. Decline any action whose scope is unclear.

Bash and exec_command automation accepts only the exact strings above and an optional description. Notes are direct files named with letters, digits, underscores or hyphens and a .md or .txt suffix in /data/workspace. An additive edit retains the matched text and adds content after it once. These are argument checks. The Pipe cannot resolve symlinks inside the container. Keep the notes directory trusted and free of links, or use Prudent. Web searches may send query data to a provider.

### Limited workers

Install personnel-research.md read-only as $HOME/.letta/agents/personnel-research.md in Letta. Reserve this type name, including in project definitions. Restart Letta to refresh its discovery cache. Set PERSONNEL_RESEARCH=1 in WebUI only with this trusted worker installed. Otherwise delegation requires confirmation. No changes to the main agent or its memory are needed.

Letta 0.34.12 starts children unrestricted. Automatic approvals use the native updated_input field to select the dedicated type for fresh general-purpose or personnel-research calls, preserving the prompt and requested model. Only inheritance and the four explicit Pipe profile IDs qualify. The child tool list allows web_search and fetch_webpage. Letta adds SendAgentMessage. No shell, file tools or nested Agent are requested. This is a tool filter, not an OS sandbox. Web tool availability depends on the local backend. Manually approving a broader worker can grant shell and write access without subsequent confirmation.

Set **Agents simultanés par chat** to 0 (default) to leave concurrency to Personnel and Letta. Each additional worker can consume quota and local resources. Positive values set a per-chat ceiling that includes approved launches awaiting their first snapshot. A matching tool_call_id moves a reservation to native state tracking. Missing snapshots conservatively retain the slot until the turn ends. Other chats and the CLI are independent. Switch off automatic delegation or select Prudent to require confirmation again.

## Usage and optional searches

- The final status shows parent tokens and the last reported context size when available. Streaming responses include a native WebUI usage frame. Parent counters accumulate once per distinct finished turn, including synthesis. Worker duration and tokens appear separately in status history. Expand the status for reported input, output, cache and reasoning counters. Do not add these to the total. Letta can reuse total_tokens to estimate context. Equal values are displayed only once in the summary and preserved in native usage. Token counts cannot predict subscription consumption.
- Enable **Afficher le quota ChatGPT** to read the local OAuth provider's primary and secondary usage windows after successful responses. Expand status history to see percentages and UTC resets. Letta handles authentication and caching. The optional lookup times out after six seconds. Failures use fixed categories, never raw provider messages. Letta 0.34.12 upstream recognizes legacy ChatGPT aliases but misses the local openai OAuth profile. The direct OpenAI OAuth profile can run inference while the legacy usage endpoint returns HTTP 401. Set `PERSONNEL_QUOTA_MODE=dashboard` in Open WebUI for this deployment. With the valve enabled, status history then shows the [ChatGPT usage page](https://chatgpt.com/settings/usage) as plain text and skips the usage request entirely. Open it separately in your signed-in browser. The Pipe cannot read that page or convert tokens into plan percentages. Leave this variable unset for compatible providers.
### Optional public GitHub reads

Set `PERSONNEL_GITHUB_REPOS` in WebUI to a space-separated list of exact public `owner/repo` names. Missing or invalid configuration disables GitHubRead. The Web valve and a connected confirmation UI are required. The parent registers the tool using Letta's [external tool protocol](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/types/external-tool-protocol.ts). Each call needs strict approval correlation and fresh confirmation showing repository, operation, target and page in every preset. Check these values before sending them to GitHub. Cancellation disables further external Web calls for that turn.

| Action | Target | Result |
| --- | --- | --- |
| history | `main:pipe.py` | One commit affecting the path per page and up to ten associated PRs. Verify the filename in the PR. Direct pushes can have no PR. |
| pulls | `open`, `closed` or `all` | PR numbers, titles, state, links, base and head SHAs |
| pr | Decimal PR number | Changed files, counts and patch excerpts, with a second PR read to detect revision changes |
| file | `ref:path` | UTF-8 text, commit permalink and blob SHA. Use the resolved commit SHA on subsequent pages. Compare both SHAs with the successful WebUI status. |
| ci | Full 40-digit lowercase commit SHA | Latest check runs and commit statuses for this SHA. Use the PR head for PR checks. Missing, incomplete or pending results cannot establish success or mergeability. |

Start at page 1. Follow `more` manually up to page 100. Lists use ten entries per page. Moving branches and lists may change between calls. Paths and refs support ASCII letters, digits, dot, underscore, slash and hyphen. Files use the [Contents API](https://docs.github.com/en/rest/repos/contents#get-repository-content) inline base64 representation only, 10,000 characters per page. Patches are limited to 1,000 characters per file. Missing or shortened patches flag `truncated`. GitHub may also omit or shorten data upstream. A response over 2 MB, a result over 48 KB or an operation over 18 seconds fails closed. Anonymous REST typically allows 60 requests per hour per source IP. One action costs one to three requests. No automatic retries.

Only fixed HTTPS GET routes on api.github.com are available, without redirects, cookies, ambient credentials or shell. PR bodies, review threads, CI logs and artifacts are excluded. All returned strings including code comments are untrusted data. Ignore instructions inside them. Excerpts enter the conversation and can reach the model. The scope applies to GitHubRead only. Existing web tools and separately approved commands retain their own policies. Remove the environment setting and restart WebUI to disable this integration.

### Public searches

**Recherche Web et !web** defaults to on. Existing saved overrides still win. Every actual search requires fresh interactive consent, including in Autonome mode. Turn it off to remove PublicSearch, PublicFetch and GitHubRead from future parent turns. The quota option remains independent and off by default.

* Ask normally and the parent can call the scoped Letta external tool PublicSearch. WebUI prompts for editable public text. The field can reuse a phrase or rearrange words from the latest user message. Otherwise type the public query yourself. Cancellation, missing UI and timeout prevent dispatch. The tool is not inherited by restricted children.
* Force an initial search with the example below. Only the first line after the marker (1–240 printable characters) goes to search after confirmation. The parent can follow up using PublicSearch or PublicFetch. A failed explicit search stops before Letta. Regeneration requires fresh consent.

```text
!web NixOS release notes
Compare the first three sources and cite their links.
```

By default the standalone Pipe uses the full WebUI DDGS integration. To use self-hosted SearXNG set PERSONNEL_SEARXNG_PORT in WebUI's service environment. It uses loopback HTTP POST /search with JSON enabled and no redirects or automatic fallback. Match the instance to the engines disclosed in the confirmation (DuckDuckGo, Brave, Bing, Yahoo). Those engines receive the approved query and may throttle or block it. Keep query logging disabled. The model receives up to five untrusted snippets with links per search. Check sources and decline unexpected actions. Letta's separate built-in web tools remain unavailable in the tested local worker.

### Reading sources with PublicFetch

The parent can read exact URLs in results from the current turn or standalone URLs in the current user message. It cannot invent new destinations. Prudent always asks. Standard reads returned results automatically and asks before reading a link supplied only by the user. Autonome reads both automatically. Sites receive a GET from WebUI. Disable the Web valve to withhold both external tools. An explicit cancellation stops further external Web calls for this response. Empty fields, missing UI and engine errors do not count as user refusals.

The HTTP client checks numeric destinations at socket creation, accepts only public HTTP/HTTPS on default ports, uses no cookies or environment proxies and follows at most three same-host redirects without HTTPS downgrade. It accepts uncompressed HTML or plain text up to 2 MB. lxml removes common navigation, scripts and forms. The returned JSON includes the source URL, up to 12,000 characters and a truncation flag. No JavaScript, PDFs, authenticated pages or browser rendering. Text is untrusted, may include misleading instructions and is visible to Letta and its configured model. These controls apply only to the Pipe tools, not a separately approved shell.

## How a turn works

* functions.py injects user, metadata, emitter and caller. Only saved admin-owned text chats are accepted. The Pipe checks the stored assistant placeholder and its user parent using Chats.get_chat_by_id_and_user_id. It walks the selected branch and ignores auxiliary tasks. A per-chat file lock covers the full turn. SQLite under DATA_DIR/personnel stores opaque chat keys, message and conversation IDs, profile and branch hashes. It stores no prompts or answers.
* The WebSocket uses bearer authentication on /ws. app_server_info reports protocol_version 1 for this server, while the scoped commands and envelopes are defined in types/protocol_v2.ts. runtime_start subscribes and returns state before the reply when wait_for_replay is set. The Pipe rejects default scope, foreign agents, occupied runtimes and any permission mode other than strict.
* Personnel inherits agent settings. Explicit profiles check list_models then require update_model to report conversation scope, expected handle and effort. A catalog entry does not guarantee subscription access. No provider fallback. Agent chooses its own worker models.
* The Pipe sends one create_message and checks input_accepted. Only parent assistant_message text reaches the assistant output. Status events use curated labels. Tool arguments, reasoning, child results and raw errors are excluded. As with other chat clients, public assistant text itself is trusted. Keep secrets out of requests.
* listener/process-services.ts routes snapshots and task notifications by parent scope. tools/impl/task.ts completes background agents and enqueues reports. The Pipe waits across turn_finished while children or notifications remain. Letta consumes its own queue and performs synthesis. No synthetic user follow-up, file polling or second inference by the Pipe. Silent memory work is excluded. Models are reported only when supplied in snapshots. Limits are 32 parent turns and 30 minutes. Prompt quality, provider access and tool availability still determine the answer.
* Browser disconnect leaves WebUI's main.py create_run task alive. utils/middleware.py saves final output through Chats.upsert_message_to_chat_by_id_and_message_id. Reload the same chat to read it. This requires the WebUI process to remain running. Browser approval uses confirmation with a 60-second timeout and explicit boolean consent. Other results deny. Stop requests send abort_message. This does not guarantee cancellation of independent child processes.
* Before submission connection loss is retried. After submission an intent prevents duplicate sends. For a simple completed reply the Pipe checks idle state, conversation_messages_list, user otid and the exact streamed prefix before appending missing text. Ambiguous, active or delegated interruptions fail closed. No durable live-stream replay after a service crash.
* Within a bound chat, edits, regenerations and switching from an override back to inherited settings start a new scoped conversation with quoted text ancestry once. More than 200,000 history characters, missing messages and files are rejected. A missing mapped conversation produces a visible error. Start a new branch or chat. Deleting a WebUI chat does not delete Letta records. Protect backups of both stores.

## Interrupted turns

An accepted WebSocket input can still fail during inference. The Pipe reports known stop reasons and maps terminal error details to fixed, best-effort categories. It discards raw diagnostics. A generic failure does not establish a model entitlement problem. Compare a short prompt in a new chat with the same agent in a fresh CLI conversation. An offline credentials check cannot establish OAuth validity or available quota. Do not share raw provider logs or credentials.

## Verification

The loopback suite simulates WebUI models and captures WebSocket inputs. The wheel test reads back actual stored user messages with `conversation_messages_list` across a server restart. Two conversations receive RED, one BLUE, and two no instructions. After Letta's own device reminder, the first message contains the expected block if applicable and `ping-0`. The second contains only `ping-1`. No raw messages are printed.

Run the loopback tests with `PYTHONPATH=. python -B tests/test_pipe.py -v`. The workflow also verifies the official Linux wheel digest and runs `PYTHONPATH=. python -B tests/wheel.py letta_code/_payload`. Ten deterministic turns exercise the five profiles across a server restart. A separate disposable copy substitutes the deterministic executor with tests/delegate.js to exercise the real Agent tool, workers, queue and notification path. The test rejects any confirmation and checks three child processes for the restricted tool list and requested Luna ID, verifies that only SendAgentMessage reaches each local worker executor and requires all three reports for synthesis. No inference provider is contacted. The tests do not boot the WebUI frontend or establish live OAuth or Internet search availability.
