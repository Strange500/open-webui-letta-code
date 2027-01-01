# Personnel on Open WebUI

A single-owner Open WebUI Pipe with a local Letta Code adapter and an optional [ACP v1 adapter](ACP.md). Send `!aide` in a saved chat for local commands. Existing installations retain the five Letta profiles, agent and MemFS. The [project notebook](MEMORY.md) is separate from the model's own memory. [Text downloads](EXPORT.md) and [browser acceptance checks](E2E.md) work without changing the model configuration.

## Provider and harness selection

The operator selects external destinations. Chat parameters can only choose an advertised profile. The Pipe reads these service environment variables, which must contain **no credentials**.

| Variable | Default and meaning |
| --- | --- |
| `PERSONNEL_HARNESS` | `letta` keeps the existing backend. `acp` uses only the configured ACP socket for `personnel.default`. |
| `PERSONNEL_ACP_SOCKET` | Absent by default. In Letta mode an absolute path also enables `personnel.acp` for fresh text chats. |
| `PERSONNEL_ACP_LABEL` | A short public service label. Change it when changing the provider behind the socket. |
| `PERSONNEL_DEFAULT_HANDLE` | When set, the inherited Letta model must match this exact provider/model handle. Otherwise the legacy OpenAI GPT check applies. |
| `PERSONNEL_BUILTINS` | `1` publishes the four existing OpenAI overrides. Set to `0` to remove them and restrict child model selection to inheritance. |
| `PERSONNEL_MODELS` | JSON object of up to 24 extra Letta profiles, indexed by a stable local slug. Defaults to `{}`. |

Example with **synthetic** catalog values. Replace them using an independently configured Letta provider.

```json
{"local":{"label":"Personnel local","id":"opaque-v2","handle":"local/family/model-v2","effort":""}}
```

The catalog must confirm the unique ID and handle. The conversation update must then confirm the exact handle and effort before the user message is submitted. An empty effort means the backend reports no effort. Letta owns authentication, and a profile cannot add a provider to Letta. Alternative providers use inherited child models only. They do not receive ChatGPT quota calls. Images remain subject to the existing verified model list. Test every new route without private data before using it.

Changing harness or Letta provider requires a new chat. The route guard binds the saved chat to its owner, folder instructions and destination. ACP replays the approved text history on each turn and supports no client tools. It never falls back to Letta. Independent sessions can still share backend-specific memories. Configure separate agent homes to separate trust domains.

## Commands independent of the model

`!etat` displays the configured profile, local permissions, notebook scope, and counts of turns with and without a confirmed end. It makes no health or provider API call. A model selection is a configuration value, not evidence that inference is available.

`!github` lists public repositories configured for reads. For instance, send `!github Strange500/open-webui-letta-code pr 19` or `!github Strange500/nixos-config file main:flake.nix 1`. The current Web search setting must allow the query. Review the exact public request before it leaves WebUI. It uses the same restricted read routes as GitHubRead and renders paginated JSON without model interpretation. Use `!export lecture.json 1` to save a copy.

`!web` now also works on ACP text chats. The operator-approved search and the transmission of untrusted excerpts to the agent are separate actions. The search service receives only the query on the first line. Declining the second action cannot recall a completed search.

## Local commands

Local commands are omitted from subsequent model context, including quoted branch history. Open WebUI still stores them in the chat. The additional SQLite tables share the existing private state directory and backup lifetime. Deleting a chat does not delete the notebook, downloaded files, or backups. After a rollback to a version without local-command filtering, use fresh chats to avoid replaying local text.

- `!memo ajouter Atlas utilise NixOS.` saves a note after confirmation. `!memo liste` and `!memo export` show local notes. Follow the latter with `!export notes.json 1` to save a JSON copy. Use `!memo importer` with that JSON in a new project to restore it. Use `!export travail.zip` to collect code blocks as separate files.
- `!avec-memo Quel système utilise Atlas ?` previews matching notes. Only the question, project instructions and selected excerpts go to a fresh session. The response is also omitted from later prompts. The provider may retain both.
- `!lot` accepts a JSON array with one to three distinct public source files. Each item contains `path`, `old` and `new`. The user confirms the complete replacement set once. The isolated worker validates all occurrences, computes one combined diff, then runs the fixed test suite once. Use `!export correction.diff 1` to keep the diff. This requires the updated NixOS worker. A failed test can still produce a diff.
- `!pr` stays disabled. Installation does not publish to GitHub or change permissions.


## Nix package

Run `nix build` to install the Python modules and the research worker definition into `result/share/open-webui-letta-code/`. The derivation checks the installed modules with Python's bytecode compiler. Open WebUI provides the runtime, aiohttp, yarl, lxml, Pillow and Pydantic 2. Only the optional Linux PDF reader uses a separate packaged interpreter. Run `nix flake check -L` to test the installed Pipe and registration hook against a loopback WebSocket server.

Use `inputs.open-webui-letta-code.url = "github:Strange500/open-webui-letta-code";` and `inputs.open-webui-letta-code.inputs.nixpkgs.follows = "nixpkgs";` in a consuming flake. Reference `inputs.open-webui-letta-code.packages.${system}.default` for the package. Update just this input with `nix flake update open-webui-letta-code`. The flake exposes x86_64-linux and aarch64-linux outputs. CI exercises x86_64-linux, including the upstream Linux x86_64 wheel.

## Compatibility and installation

Tested protocol target [Letta Code 0.34.12](https://github.com/letta-ai/letta-code/tree/v0.34.12/src/websocket) and application target [Open WebUI 0.14.1](https://github.com/open-webui/open-webui/tree/v0.14.1/backend/open_webui). Review the contracts below before upgrading either component.

1. Run the existing Letta local backend on loopback port 4500 with capability-token authentication. Keep the provider OAuth login, agent and memory on the Letta side. Restrict the WebUI to its trusted owner. Every authorized chat shares this agent's knowledge and tools.
2. Run WebUI on Linux with Python 3.11+ and its existing aiohttp dependency. Pass the existing agent identifier and local capability via systemd LoadCredential under the names `agent-id` and `letta-token`. Keep DATA_DIR private and persistent. Never put those credentials in the Function source.
3. Set PERSONNEL_PIPE to the absolute path of pipe.py and PERSONNEL_NATIVE to 1. Call `await runpy.run_path(os.environ["PERSONNEL_REGISTER"])["register"]()` with PERSONNEL_REGISTER pointing at register.py during WebUI lifespan after migrations, outside safe mode, before plugin discovery. Use one worker. The application must already have an admin. For first bootstrap restart once after the admin exists.
4. Choose `personnel.default` as DEFAULT_MODELS and disable the compatible API in WebUI. Disable automatic model tasks. To revert set PERSONNEL_NATIVE to 0, restore legacy settings and restart with the registration hook still present. The hook disables only its managed function. No conversations or memory are deleted.

The hook uses models/functions.py insert_new_function and update_function_by_id. It leaves other Functions alone and rejects a conflicting ID. The bulk sync route could remove other Functions. Function source executes inside WebUI with the same privileges as the application. Always pin and review changes.

## Screenshot analysis

In a saved chat, choose one Personnel profile, attach one local PNG or JPEG with a question and check the confirmation before sending it to the indicated model. Crop private data first. Original files remain in WebUI even if you decline. Letta stores the cleaned copy in its local transcript after submission. Deleting the chat does not erase that transcript or backups. Text in the image and the answer may be sensitive. Use the existing OAuth-only installation with automatic tasks disabled and keep request body and debug tracing off.

* [WebUI 0.14.1](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/MessageInput.svelte) uploads a saved raster as a file with the file ID as its URL. [Chat.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/Chat.svelte) excludes it from retrieval files. [main.py](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/main.py) links it to the user turn. The Pipe checks author, chat, message, ChatFile and file ownership. It ignores middleware image_url blocks and accepts only WebUI local storage. Temporary chats, remote URLs, inline images, shared files, mixed uploads and reuse of a file ID linked only to an earlier turn are unsupported.
* Both input and cleaned output are limited to 4 MiB. Maximum input is 4,096 pixels per side and 8,388,608 pixels total. Pillow checks the actual format, applies orientation, composites on white and encodes a fresh static RGB image within 2,000 × 2,000. These bounds apply in the Pipe after WebUI upload and middleware processing.
* [Letta 0.34.12](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/types/protocol_v2.ts) lists profiles without modalities. The exact handles in IMAGE_MODELS are verified by the pinned Linux wheel test against the resolved model.input, ChatGPT sign-in path and Responses input_image. It mocks the provider call. It cannot verify the account, live model or an overridden catalog. Recheck on upgrades. No OCR, provider switch or text fallback.
* Each confirmed image gets a fresh strict parent conversation with quoted text ancestry, no external tools, an empty client tool allowlist and strict [image handling](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/utils/message-image-normalization.ts). The ledger verifies the attachment IDs, media type and text before allowing a follow-up. Use separate chats for screenshots and text files. Tool approvals remain disabled on attachment branches. Follow-ups quote the text including the answer into a new conversation and never reload previous pixels. Regenerating the image turn requires confirmation again. The same agent and Letta-managed memory remain in use.

## PDF page citations

In a saved chat, attach **one new local PDF** with a simple name and ask a question. Without a selector only the first three physical pages are inspected. To select up to six distinct pages, start the message with a list or inclusive ranges, then the question.

```text
!pdf 2,4-5 Compare les montants. Cite chaque valeur avec sa page.
```

Check the receipt before approving. Page 1 is the first sheet including any cover. Printed numbers, roman labels and table-of-contents numbers can differ. The receipt reports document length, pages yielding text, empty pages and truncated pages. The [Letta input](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/types/protocol_v2.ts) pairs each excerpt with its physical page and requests citations like [p. 2]. The model can still misquote a value. Compare with the original. A follow-up rechecks access without reopening the file. To inspect other pages attach a fresh copy. Use a separate chat for a different document to avoid ambiguous citations.

* Same saved-message access, integrity, sensitivity, confirmation, history and retention rules as text below. No mixing with other files in a message. The Pipe submits only extracted text and page metadata once. Letta can retain and reuse it in model context. No tool approvals or client tools on attachment turns.
* Maximum 4 MiB raw, 200 physical pages, 32 KiB of UTF-8 JSON shared across selected pages including metadata. Long pages retain a prefix. No OCR, decryption, image decoding for OCR, link following or action execution. Scans, damaged files, unsupported encodings and complex layouts may yield missing or out-of-order text. Export a smaller searchable PDF locally if needed. No automatic retry.
* Set PERSONNEL_PDF_WORKER to the absolute path of the packaged read-pdf executable. Without it the Pipe refuses PDFs. The [WebUI 0.14.1 upload handler](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/routers/files.py) can process documents **before** the Pipe. Use the raw upload path (process=false) and exclude those PDFs from retrieval on the host. The standard [PDFLoader](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/retrieval/loaders/pdf.py) loops over all pages with zero-based metadata. Do not rely on its flattened index for physical citations.
* Linux only. One reader per Pipe process at a time. The wrapper starts a minimal Python environment using nixpkgs pypdf. The reader sets 256 MiB address space, 4 CPU seconds, no core dumps or regular file output, and a default-deny libseccomp filter before accepting bytes on stdin. The parent allows 7 seconds and bounds stdout. No user paths, inherited service environment, network, shell commands from the document or persistent extraction cache. This shares the host kernel. Keep dependencies patched and use trusted documents. A document can contain deceptive text or prompt injections.

Run `nix flake check -L` for the packaged reader tests. For the standalone Python and wheel tests use the wrapper and dependencies in the CI workflow. PDF fixtures are synthetic and the Responses transport is mocked.

## Text attachments in saved chats

Attach up to **three fresh local uploads** to a question. Accepted extensions are `.nix`, `.md`, `.txt`, `.json`, `.yaml`, `.py` and `.log`. Use a simple name starting with a letter, digit or underscore. Use nonempty UTF-8 (optional BOM), at most **32 KiB combined** per message. The Pipe accepts the entire batch or refuses it. For larger inputs upload a short redacted extract. There is no silent truncation.

**Redact before uploading.** WebUI can already store, index and log uploads before the Pipe runs. The Pipe rejects some sensitive names, credential assignments and key markers. It cannot detect all secrets or distinguish every binary that happens to be valid printable UTF-8. Review the saved-chat dialog before agreeing. Each item is identified by its position, extension and byte count. The status shows complete reads. No filename, path or body is copied into Pipe events. Missing UI, timeout or anything except explicit approval prevents submission.

* [Chat.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/Chat.svelte) carries earlier uploads in the request. Only the current stored user message, matching the submitted selection, can add text. [WebUI](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/main.py) links uploads via [Chats](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/models/chats.py). Links allow shared reads and are unique per chat and file. The Pipe additionally requires the exact message and authenticated owner through [Files](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/models/files.py). Upload again to reuse a file on a different message.
* Only the [local provider](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/storage/provider.py) and the [original upload](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/routers/files.py) under the trusted WebUI upload directory are supported. The Pipe checks the UUID-prefixed basename, regular file, size, raw checksum and strict decoding. The checksum may originate from the client and grants no access. Indexed text edits have no effect. Inline data, URLs, machine paths, remote providers, notes and folder knowledge are unsupported.
* The approved snapshot goes into one user message as untrusted JSON. In that conversation the Pipe skips external tools and rejects tool approval requests, including Memory, delegation and commands. Use a separate plain chat for tools. These controls cover the Pipe. Letta still manages shared memory, may compact history and may include prior context again in provider requests. Answers may quote the input. Deleting a WebUI file does not erase Letta, model-side records or backups.
* After a restart a matching latest branch sends only the next question. The Pipe rechecks saved references, owners and chat links without reopening earlier file bodies. Maximum 128 distinct uploads per branch. It keeps IDs inside the branch digest and a file marker in the ledger. An edited history, lost reference, deleted upload or a branch requiring replay after file use needs a fresh chat. Regenerating a root with the original selection and a fresh reply ID reads and asks again. A repeated reply ID never resubmits. Unchanged plain-text chats retain their previous behavior.

To check after installation, attach `demo.nix` containing `{ services.demo.enable = true; }` and ask which option is enabled. Confirm the full read of item 1. Ask for the value in the next message without attaching anything. Expect no new file confirmation. The offline wheel test uses simulated WebUI APIs and reads back both inputs from the local Letta server across a restart.

## Folder instructions

Set the folder's system prompt in Open WebUI and start a **new saved text chat** in that folder. Each chat gets its own conversation. Each new Letta conversation, including a branch, receives the current instructions once as a labelled JSON block in the first user message, before any quoted history. A normal continuation sends just the new request (plus any explicitly requested search results). The status indicates when the block is added. A blank prompt or no folder adds nothing. Use at most 8,192 UTF-8 bytes. Invalid or oversized instructions stop the turn.

On each turn the Pipe reads the stored chat and its direct folder through [Chats](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/models/chats.py) and [Folders](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/models/folders.py), both by ID and authenticated owner. A missing or foreign folder stops the turn, even for an admin with shared access. Only literal `data.system_prompt` is used. No template expansion, parent folders, files, folder descriptions, sibling chats or client-supplied folder selection. [Middleware](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/utils/middleware.py) can combine system messages and attach knowledge before [functions.py](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/functions.py) passes the body and metadata to the Pipe. These are not sources of project text. Only references on the selected message ancestry are allowed in file metadata.

**Start a fresh chat after moving a chat or editing instructions.** WebUI changes the folder column while retaining message rows. Old answers may quote the previous project. SQLite binds the whole chat to a digest of folder ID and instructions with the first send intent. A mismatch stops before any search, replay or Letta connection, even on regeneration. Changes during a running turn are checked on the next request. Previously mapped chats from before this feature can continue outside folders. For an unmapped chat, only a new root with empty assistant slots is accepted. [Forks and clones](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/routers/chats.py) marked with `originalChatId` and copied histories with older branches require a fresh chat, even if you regenerate the root. Moving a chat preserves old records and may expose them to people with access to the destination. The Pipe checks current state on each request. It cannot detect a move or edit undone between requests.

Letta [compiles the agent system prompt](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/backend/local/local-backend.ts) separately. The block has user priority and grants no permissions. Search triggers and URL checks still use the current request alone. The instructions become part of the Letta transcript and can reach the model or appear in answers. Compaction may remove detail. The Pipe never writes them to MemFS. Letta's shared agent memory and existing tools still operate across conversations. This is not a confidentiality boundary between projects.

## Optional offline patch tests

Start a saved owner message with `!dev` and request **TestPatch** for public code. The marker is checked on the current message only. Without a configured worker and connected approval UI this request stops before dispatch. Across all presets, the Pipe accepts at most one correlated TestPatch per turn, asks for confirmation of the edit and revision in the [saved-chat tool dialog](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/Chat.svelte), and denies other approval requests except the optional confirmed GitHubRead. The Web valve can be off. Put the exact old and new public snippets on separate lines of this message. The dialog shows the allowlisted file, revision and references to these lines, or an explicit deletion. It never echoes either snippet. Missing or rewritten text, sensitive markers and URLs fail closed. Even legitimate public code can trigger a refusal. Each dialog has its own interaction ID. This is a parent-only [external tool](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/types/external-tool-protocol.ts). Never authorize a shell or put secrets or private context in a patch. The request and returned diff enter the conversation. Treat all repository content as untrusted.

The host provides isolation. Set `PERSONNEL_DEV_SOCKET` to an absolute, access-controlled Unix stream socket, `PERSONNEL_DEV_REVISION` to the pinned 40-hex commit and `PERSONNEL_DEV_FILES` to the space-separated allowlist. Omit these to disable. The worker must enforce the same policy independently. The Pipe sends one newline-terminated JSON object with `revision`, `path`, `old` (nonempty, unique) and `new` (each up to 1,200 printable characters including line breaks, no tabs). No command, user ID, source URL, credentials or runtime options are forwarded. The worker has 75 seconds to reply with a JSON line containing precisely `task` (32 lowercase hex), `revision`, `status` (passed, failed or timeout) and `diff` (single file, at most 16 KiB), or an error. The Pipe never retries. Exit status alone cannot establish the validity of untrusted tests.

The WebUI status shows the artifact name. Inspect the authoritative file under `$DATA_DIR/personnel/patches/<revision>-<task>.diff` (private directory, mode 0600 files). Model replies can abbreviate or misquote it. Keep only the artifacts you need. Remove individual files by exact name as the service operator. Chat deletion does not purge these or backups. Disconnects and service failures can prevent receipt and storage. The worker must clean its own workspace independently.

## Publication is disabled

In a **new saved owner chat** with web reads enabled, send `!pr` alone. Expect
“Publication désactivée” without a confirmation, model turn, worker job or
GitHub request. Start a different chat afterwards. The command is local to
WebUI. No Letta agent or child receives a publication tool. No preset, prompt,
environment setting or uploaded file can enable writes. Existing `!dev`
proposals and stored diffs do not authorize a PR.

### Offline contract

Run `PYTHONPATH=. python -B tests/test_publication.py -v` or the flake
contract check. Only the test harness injects a broker. The broker module
is excluded from the installed package and has no network client or
credentials. The tests use synthetic public text, a worker socket pair, a
temporary SQLite journal and a loopback HTTP GitHub double. No subscription,
GitHub account or live workflow is involved.

* The simulated command has three lines. The first is `!pr pipe.py`, followed
  by one old and one new public literal. A host policy fixes the repository,
  snapshot and file list. The public read list alone grants no writes.
* Review the isolated TestPatch request first. A passing process is required
  but cannot establish correctness. The second saved-chat dialog names the
  repository, base SHA, new branch, file and line, exact replacement by
  reference to the owner message, private diff file and SHA-256, test result,
  draft PR text and CI impact. Inspect the complete artifact as described
  above. Browser events can be logged, so this dialog contains no source text.
  Its bound is 1,200 characters of compact JSON. Other approvals retain 384.
* Only a fresh boolean approval within the existing deadline can proceed.
  The Pipe rechecks owner, chat, folder, request and diff bytes. The simulated
  broker independently matches a trusted single-use receipt and reconstructs
  the new file from a fixed LF-terminated regular Python file. Ambiguous diffs
  or different Git hunk formatting can be rejected. The digest covers the
  whole request. It cannot authenticate a caller.
* The contract uses [Git trees](https://docs.github.com/en/rest/git/trees),
  a single-parent [commit](https://docs.github.com/en/rest/git/commits),
  [ref creation](https://docs.github.com/en/rest/git/refs#create-a-reference)
  under `personnel/` and a [draft PR](https://docs.github.com/en/rest/pulls/pulls#create-a-pull-request)
  to the reviewed main. No ref updates, force, deletion, merge, deployments,
  protection changes or workflow writes. Creating a branch or draft PR can
  still trigger CI. Review workflows and the secrets exposed to their jobs
  before enabling any repository. Keep automatic deployment branches off limits.
* A fresh run after interruption reconciles the deterministic branch and all
  PR states against the journal. An existing matching open PR is returned.
  Unknown or changed heads, closed PRs and ambiguous missing writes require
  operator review. No automatic replay. On a real public PR use GitHubRead
  `pr` then `ci` with its exact head SHA and inspect all pages. Failed or
  incomplete checks never authorize another operation.

### Host requirements before any activation

The current worker only stages the pinned connector and returns a disposable
task result to WebUI. It lacks a separate authenticated receipt channel and
an isolated snapshot of the infrastructure repository. The simulator stands
in for these missing components. A reviewed host integration would need an
independent service outside WebUI, Letta and test sandboxes, a private durable
journal, authenticated one-use approval delivery and separate repository
policies (at most two). No write credential may enter those runtimes, the
Nix store or a checkout. Require current main and matching branch heads.
GitHub's ref and PR creation endpoints are separate and cannot atomically
lock the base and head. Recheck both and reconcile any uncertainty manually.
Until those prerequisites are met, keep the production broker absent.

## Permission presets

Open chat controls → Valves → Functions → Personnel. Save the user settings. WebUI injects them on the next request across all Personnel models and chats for that user. Chat messages and request body parameters cannot switch presets.

| Requests handled by the Pipe | Prudent | Standard (default) | Autonome |
| --- | --- | --- | --- |
| Scoped Memory read | Auto | Auto | Auto |
| Restricted research delegation, if enabled | Ask | Auto | Auto |
| web_search, reading a workspace note, exact letta model list | Ask | Auto | Auto |
| Exact pwd and date -u, additive Edit on workspace notes | Ask | Ask | Auto |
| Other supported actions including full workers, Write and simple shell commands | Ask | Ask | Ask |

All presets negotiate strict mode for the parent. They apply to control requests Letta sends. They cannot mediate server-internal actions, pre-existing Letta policy or independent CLI sessions. Unknown or ambiguous requests, remote workers and excess launches are denied.

Bash and exec_command automation accepts only the exact strings above and an optional description. Notes are direct files named with letters, digits, underscores or hyphens and a .md or .txt suffix in /data/workspace. An additive edit retains the matched text and adds content after it once. These are argument checks. The Pipe cannot resolve symlinks inside the container. Keep the notes directory trusted and free of links, or use Prudent. Web searches may send query data to a provider.

### One-time approvals in saved chats

[WebUI 0.14.1](https://github.com/open-webui/open-webui/blob/v0.14.1/backend/open_webui/socket/main.py#L2070-L2207) attaches the interaction ID and routes the callback to the owner's session. The Pipe sends `confirmation` with `data.tool_call`. [Chat.svelte](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/chat/Chat.svelte#L6838-L6859) queues these by interaction, displays the name and wraps the JSON fields in a [ConfirmDialog](https://github.com/open-webui/open-webui/blob/v0.14.1/src/lib/components/common/ConfirmDialog.svelte) slot. That path renders literal text. The ordinary dialog uses Markdown and a single callback. Temporary chats have a separate automatic approval path and are excluded by the saved-chat checks.

[Letta 0.34.12](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/websocket/listener/turn-approval.ts#L461-L526) sends `can_use_tool` with parsed input, tool call ID and request ID `perm-<tool_call_id>`. The Pipe checks the parent runtime, consumes each call ID once per turn and rechecks the envelope and request after waiting. Only boolean true within 60 seconds allows that call. A missing UI, late answer, unexpected reply or scope mismatch cannot grant permission. No suggested rule is saved. The existing automatic research rewrite is separate.

The browser can log events. Only short validated fields go in the dialog (384 characters of compact JSON at most). Status messages omit previews. Keep private data out of names, paths, public links and queries. The checks cannot identify an arbitrary secret disguised as an ordinary filename. No model description, file body, Letta diff, worker prompt or raw error is copied to the confirmation.

* **Shell.** Review the complete literal command, current directory and supplied options. The [exec_command wait](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/tools/impl/exec-command.ts) is for output only. A process can continue afterwards. The preview includes login and terminal defaults and the effective wait (10,000 ms by default, 250 ms minimum). An unavailable `exec_command` workdir can fall back to the displayed runtime directory. Supported commands include the fixed preset commands, `git status`, `git status --short`, `git diff --stat`, `ls`, `ls -la`, and simple workspace paths for listing, `cat`, `wc -l`, `touch` and `rm`. Complex shell syntax, custom launchers, unrecognized flags and unrepresentable directories are refused. This assumes trusted binaries, shell startup files and a trusted workspace.
* **Files.** Use a short absolute path under `/data/workspace` with simple ASCII names. Review whether the operation reads, replaces once or globally, overwrites the whole file or deletes it. A patch must describe one add, delete or contiguous replacement without moves or context. [Letta can relax whitespace and punctuation matching](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/tools/impl/apply-patch.ts#L685-L707) on a block update. Split other patches. The Pipe cannot verify the current filesystem, symlink resolution, or whether the target changes before execution.
* **Text.** Put the exact old and new text, search pattern or worker mission on separate lines in the current message. Manual previews identify these lines by number, size and final newline, up to 1,200 characters per block. For example, send “Replace the next two lines, old then new, in /data/workspace/demo.md” followed by the two literal lines. Expect lines 2 and 3. If the lines are unclear or the model rewrites them, decline or send a smaller request.
* **Workers.** One approval covers the launch and the worker's subsequent use of its tools. [Letta starts children unrestricted](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/agent/subagents/manager.ts#L219-L256). A fresh [general-purpose worker](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/agent/subagents/builtin/general-purpose.md) can run shell commands, use the network, read and change files, manage tasks, send messages and potentially [delegate again](https://github.com/letta-ai/letta-code/blob/v0.34.12/src/agent/subagents/subagent-depth.ts). Reserve the built-in type and the trusted research definition against overrides. The dialog shows the requested model. Resumes, existing agents, external CLIs and unknown rights are refused.

When Google Chrome is installed, the offline suite also checks a CSS replica of the tool slot at 320 × 568 and 375 × 667 for horizontal overflow, end-of-text scrolling and visible buttons. It does not mount Svelte. To check the mobile layout after a reviewed rollout, use a saved chat in Prudent at 320 px. Ask for exactly `pwd` with `exec_command`, inspect the command and directory, then decline. Repeat and approve once. A third request must ask again. Check that long fields wrap and both buttons remain reachable. Test with synthetic data only.

The local 0.34.12 wheel selected the Codex toolset for the OpenAI fixture (`exec_command` and `ApplyPatch`). The alternative default toolset exposed `Bash`, `Write` and `Edit`. A dialog authorizes a request. Execution still depends on the active toolset. The Pipe does not change it.

### Limited workers

Install personnel-research.md read-only as $HOME/.letta/agents/personnel-research.md in Letta. Reserve this type name, including in project definitions. Restart Letta to refresh its discovery cache. Set PERSONNEL_RESEARCH=1 in WebUI only with this trusted worker installed. Without this setting only a supported general-purpose launch can be confirmed. No changes to the main agent or its memory are needed.

Letta 0.34.12 starts children unrestricted. Automatic approvals use the native updated_input field to select the dedicated type for fresh general-purpose or personnel-research calls, preserving the prompt and requested model. Only inheritance and the four explicit Pipe profile IDs qualify. The child tool list allows web_search and fetch_webpage. Letta adds SendAgentMessage. No shell, file tools or nested Agent are requested. This is a tool filter, not an OS sandbox. Web tool availability depends on the local backend. Manually approving a broader worker can grant shell and write access without subsequent confirmation.

Set **Agents simultanés par chat** to 0 (default) to leave concurrency to Personnel and Letta. Each additional worker can consume quota and local resources. Positive values set a per-chat ceiling that includes approved launches awaiting their first snapshot. A matching tool_call_id moves a reservation to native state tracking. Missing snapshots conservatively retain the slot until the turn ends. Other chats and the CLI are independent. Switch off automatic delegation or select Prudent to require confirmation again.

## Usage and optional searches

- See [token accounting and offline measurements](USAGE.md) for cache semantics and the three-message manual test. The final status shows parent tokens and the last reported context size when available. Streaming responses include a native WebUI usage frame. Parent counters accumulate once per distinct finished turn, including synthesis. Worker duration and tokens appear separately in status history. Expand the status for reported input, output, cache and reasoning counters. Do not add these to the total. Letta can reuse total_tokens to estimate context. Equal values are displayed only once in the summary and preserved in native usage. Token counts cannot predict subscription consumption.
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

* Ask normally and the parent can call the scoped Letta external tool PublicSearch. WebUI prompts for editable public text. The field can reuse plain words from the latest user message. A link or a sensitive marker suppresses the suggestion. Otherwise type the public query yourself. Cancellation, missing UI and timeout prevent dispatch. The tool is not inherited by restricted children.
* Force an initial search with the example below. Only the first line after the marker (1–240 printable characters) goes to search after confirmation. The parent can follow up using PublicSearch or PublicFetch. A failed explicit search stops before Letta. Regeneration requires fresh consent.

```text
!web NixOS release notes
Compare the first three sources and cite their links.
```

By default the standalone Pipe uses the full WebUI DDGS integration. To use self-hosted SearXNG set PERSONNEL_SEARXNG_PORT in WebUI's service environment. It uses loopback HTTP POST /search with JSON enabled and no redirects or automatic fallback. Match the instance to the engines disclosed in the confirmation (DuckDuckGo, Brave, Bing, Yahoo). Those engines receive the approved query and may throttle or block it. Keep query logging disabled. The model receives up to five untrusted snippets with links per search. Check sources and decline unexpected actions. Letta's separate built-in web tools remain unavailable in the tested local worker.

### Reading sources with PublicFetch

The parent can read exact URLs in results from the current turn or standalone URLs in the current user message. It cannot invent new destinations. Prudent always asks. Standard reads returned results automatically and asks before reading a link supplied only by the user. Autonome reads both automatically. For manual approvals use simple public links without parameters, authentication routes or fragments. The dialog checks sensitive markers on both the original and normalized URL. Sites receive a GET from WebUI. Disable the Web valve to withhold both external tools. An explicit cancellation stops further external Web calls for this response. Empty fields, missing UI and engine errors do not count as user refusals.

The HTTP client checks numeric destinations at socket creation, accepts only public HTTP/HTTPS on default ports, uses no cookies or environment proxies and follows at most three same-host redirects without HTTPS downgrade. It accepts uncompressed HTML or plain text up to 2 MB. lxml removes common navigation, scripts and forms. The returned JSON includes the source URL, up to 12,000 characters and a truncation flag. No JavaScript, PDFs, authenticated pages or browser rendering. Text is untrusted, may include misleading instructions and is visible to Letta and its configured model. These controls apply only to the Pipe tools, not a separately approved shell.

## How a turn works

* functions.py injects user, metadata, emitter and caller. Only saved admin-owned chats with text questions are accepted. The Pipe checks the stored assistant placeholder and its user parent using Chats.get_chat_by_id_and_user_id. It walks the selected branch and ignores auxiliary tasks. A per-chat file lock covers the full turn. SQLite under DATA_DIR/personnel stores opaque chat keys, message and conversation IDs, profile and branch hashes. It stores no prompts or answers.
* The WebSocket uses bearer authentication on /ws. app_server_info reports protocol_version 1 for this server, while the scoped commands and envelopes are defined in types/protocol_v2.ts. runtime_start subscribes and returns state before the reply when wait_for_replay is set. The Pipe rejects default scope, foreign agents, occupied runtimes and any permission mode other than strict.
* Personnel inherits agent settings. Explicit profiles check list_models then require update_model to report conversation scope, expected handle and effort. A catalog entry does not guarantee subscription access. No provider fallback. Agent chooses its own worker models.
* The Pipe sends one create_message and checks input_accepted. Only parent assistant_message text reaches the assistant output. Status events use curated labels. Tool arguments, reasoning, child results and raw errors are excluded. As with other chat clients, public assistant text itself is trusted. Keep secrets out of requests.
* listener/process-services.ts routes snapshots and task notifications by parent scope. tools/impl/task.ts completes background agents and enqueues reports. The Pipe waits across turn_finished while children or notifications remain. Letta consumes its own queue and performs synthesis. No synthetic user follow-up, file polling or second inference by the Pipe. Silent memory work is excluded. Models are reported only when supplied in snapshots. Limits are 32 parent turns and 30 minutes. Prompt quality, provider access and tool availability still determine the answer.
* Browser disconnect leaves WebUI's main.py create_run task alive. utils/middleware.py saves final output through Chats.upsert_message_to_chat_by_id_and_message_id. Reload the same chat to read it. This requires the WebUI process to remain running. Browser approval uses confirmation with a 60-second timeout and explicit boolean consent. Other results deny. Stop requests send abort_message. This does not guarantee cancellation of independent child processes.
* Before submission connection loss is retried. After submission an intent prevents duplicate sends. For a simple completed reply the Pipe checks idle state, conversation_messages_list, user otid and the exact streamed prefix before appending missing text. Ambiguous, active or delegated interruptions fail closed. No durable live-stream replay after a service crash.
* Within a bound chat, edits, regenerations and switching from an override back to inherited settings start a new scoped conversation with quoted text ancestry once. More than 200,000 history characters and missing messages are rejected. File chats have stricter replay limits as described above. A missing mapped conversation produces a visible error. Start a new branch or chat. Deleting a WebUI chat does not delete Letta records. Protect backups of both stores.

## Interrupted turns

An accepted WebSocket input can still fail during inference. The Pipe reports known stop reasons and maps terminal error details to fixed, best-effort categories. It discards raw diagnostics. A generic failure does not establish a model entitlement problem. Compare a short prompt in a new chat with the same agent in a fresh CLI conversation. An offline credentials check cannot establish OAuth validity or available quota. Do not share raw provider logs or credentials.

## Verification

The loopback suite simulates WebUI models and captures WebSocket inputs. The wheel test reads back actual stored user messages with `conversation_messages_list` across a server restart. Two conversations receive RED, one BLUE, and two no instructions. After Letta's own device reminder, the first message contains the expected block if applicable and `ping-0`. The second contains only `ping-1`. No raw messages are printed.

Run the loopback tests with `PYTHONPATH=. python -B tests/test_pipe.py -v`. The workflow also verifies the official Linux wheel digest and runs `PYTHONPATH=. python -B tests/wheel.py letta_code/_payload`. Ten deterministic turns exercise the five profiles across a server restart. A separate disposable copy substitutes the deterministic executor with tests/delegate.js to exercise the real Agent tool, workers, queue and notification path. The test denies a manual unrestricted launch, then checks three automatic child processes for the restricted tool list and requested Luna ID, verifies that only SendAgentMessage reaches each local worker executor and requires all three reports for synthesis. No inference provider is contacted. The tests do not boot the WebUI frontend or establish live OAuth or Internet search availability.

### Reproduce the offline runtime on Linux x86_64

Run `nix build --no-update-lock-file --no-link -L .#checks.x86_64-linux.contract .#checks.x86_64-linux.runtime` with the Nix sandbox enabled. Nix fetches the locked inputs and verified Letta 0.34.12 distribution. The test itself needs only loopback, a temporary home and synthetic credentials. Use `--rebuild` to repeat an already cached run. No WebUI session is used.

The runtime check also uses the unmodified Letta MCP CLI with a separate temporary home and the stdio server in `tests/mcp_server.py`. It checks agent isolation, environment redaction, tool discovery, a successful lookup and an explicit denial. The server is never installed or enabled in Personnel. To exercise only the fixture protocol, run `python3 -B tests/test_mcp.py -v`.

The final restart switches the verified runtime from deterministic execution to its OpenAI-compatible adapter. A temporary HTTP server advertises a synthetic model and emits a fixed SSE stream on loopback. The test reopens SQLite, rejects reuse of the previous chat before inference and expects exactly one new request for a fresh chat. No live provider account is used. In the Nix check the loader and the interpreter of the generated MemFS Git hook point into the Nix store. The ordinary Linux job also exercises the original wheel without these path adjustments.

### Quick checks in Codex Cloud

On a Linux x86_64 workspace with Python 3.12 and libseccomp, run `python3 -B tests/offline.py` from the checkout. The command checks the five pinned Python versions, creates a temporary home and PDF reader launcher and runs the contract suites without fetching anything. Prepare a virtual environment using `python3 -m pip install -r tests/requirements.txt` where dependency downloads are available. With a preloaded Cloud image, a matching dependency directory can also be supplied via `PYTHONPATH`. If named Unix sockets are forbidden, the ACP tests report the use of connected socket pairs. The browser layout fixture needs Chrome.

With the official Linux wheel already downloaded and unzip available, use `python3 -B tests/offline.py --wheel /path/to/letta.whl`. This is the Actions entry point. It checks the SHA-256 of a private copy before extraction. No server, personal login or API key is required. The full Open WebUI frontend runs in the separate NixOS test VM.
