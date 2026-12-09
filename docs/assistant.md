# Rover AI Assistant

**Rover AI** answers deployment and framework questions using Groq. It grounds Rover-specific answers in Rover's
own documentation and in the signed-in user's real services, deployments and logs, read through approved
read-only tools. It never changes anything.

## Where it appears

- **Ask AI drawer.** An "Ask AI" button sits in the bottom-right corner of every dashboard page. It opens a
  right-side drawer (30rem wide). On desktop the drawer is non-modal, so the dashboard stays usable. On phones
  (under 640px) it is a full-screen modal sheet. The drawer has a header with a conversation history menu
  (title and last activity; new, rename, delete), "open full workspace" and close (Esc). Below it are the
  conversation, which is the only scrolling region, and a composer pinned to the bottom.
- **Full workspace** (`/dashboard/assistant`). History sidebar, the chat, and on screens 1280px and wider a
  context column listing what Rover AI read in the conversation. On phones this page shows the same
  full-screen sheet as the drawer.
- The open conversation is kept in `sessionStorage`, so it carries over between the drawer and the full
  workspace.
- Answers are rendered with Astryx `Markdown` (no raw HTML; unsafe link schemes are dropped). Code blocks are
  highlighted and have a copy button. The error-answer sections (Error summary, Root cause, Fix, Commands,
  Verify) get icons, and `> **Warning:**` and `> **Note:**` quotes render as callouts.

## Setup

Add these to `backend/.env`. They are read only by the API; nothing reaches the frontend bundle.

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | empty (assistant off) | Groq key from <https://console.groq.com/keys> |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Any current Groq chat model that supports tool calling. Change it without a code change |
| `GROQ_MAX_TOKENS` | `1500` | Maximum tokens per answer |
| `GROQ_TEMPERATURE` | `0.2` | Low values keep answers precise |
| `GROQ_TIMEOUT_SECONDS` | `45` | Timeout per provider request |
| `ASSISTANT_RATE_LIMIT` | `20` | Messages per user per 10 minutes |
| `ASSISTANT_RETENTION_DAYS` | `90` | Conversations with no message for this long are deleted by the hourly housekeeping (0 = keep) |

Restart the API after changing these. `GET /api/assistant/status` reports `configured` and the model in use.

## How an answer is produced

1. **The question is stored** with the conversation, which belongs to one user.
2. **The prompt is built from:**
   - a short system prompt with the grounding and safety rules
   - the 3 sections of [`knowledge.md`](../backend/app/assistant/knowledge.md) that best match the question
     (the overview is always included)
   - the last 16 messages; older questions are reduced to a one-line summary of their topics
3. **Groq streams the answer.** If the model asks for a tool, the backend checks that the tool is on the list and
   runs it as the signed-in user. The result goes back to the model, labelled `untrusted_data`. A single answer
   makes at most 5 model and tool round trips.
4. **Text reaches the browser as Server-Sent Events.** The finished answer is stored with the model name, token
   counts and the tools used. **Stop** ends the stream and keeps the partial answer, marked as stopped.

## Read-only tools

| Tool | Returns |
|---|---|
| `get_my_projects` | Projects in the user's workspaces |
| `get_my_services` | Services with status, URL, runtime and latest deploy status |
| `get_deployment_status` | The last 5 deployments: status, failure stage and reason, commit |
| `get_build_logs` | The last 80 build and deploy log lines of a deployment (latest by default) |
| `get_runtime_logs` | The last 60 runtime log lines |
| `get_service_configuration` | Runtime, commands, port, health check, repository, and environment variable **names only** |
| `get_domain_status` | Domains with verification and certificate status |
| `get_usage_summary` | Plan limits and usage this period |

How the tools are kept safe:
- Every lookup uses the same membership checks as the API (`get_service`, `membership`). Another tenant's ID
  answers "not found".
- Unknown tools and malformed arguments are refused.
- There is no shell, SQL, Docker or write tool.
- Write actions such as restart or redeploy are **not implemented**. Adding them will need an explicit confirmation
  step in the UI and an audit record.

## API

All routes need a session. Routes that change data also need the `X-Rover-Client: web` header.

| Method and path | Purpose |
|---|---|
| `GET /api/assistant/status` | Whether the assistant is configured, and the model |
| `GET /api/assistant/conversations` | The user's conversations, newest first |
| `POST /api/assistant/conversations` | Create a conversation (optional `organization_id`, checked for membership) |
| `GET /api/assistant/conversations/{id}` | A conversation with its messages |
| `PATCH /api/assistant/conversations/{id}` | Rename (`title`, 1–120 characters) |
| `DELETE /api/assistant/conversations/{id}` | Delete with all its messages |
| `POST /api/assistant/conversations/{id}/messages` | Ask (`content`, at most 6000 characters). Answers with `text/event-stream` |
| `POST /api/assistant/conversations/{id}/regenerate` | Answer the last question again, replacing the last answer |

Stream events, one JSON object per `data:` line:
- `delta`: `text`
- `tool`: `name`, `label`
- `done`: `message`
- `error`: `code`, `message`

Error codes:
- `not_configured`
- `provider_auth`
- `model_unavailable`
- `rate_limited` (includes the retry delay when Groq sends one)
- `timeout`
- `provider_unreachable`
- `provider_error`
- `too_long`
- `internal`

Messages are safe to show to users: no provider bodies, no stack traces.

## Data

Migration `0010` adds two tables:
- `assistant_conversations`: `user_id`, `organization_id`, `title`, timestamps
- `assistant_messages`: `role`, `content`, `meta` (model, token counts, tools, stopped or error), `tokens`

Messages contain only what the user typed and what the model wrote. Keys, cookies and variable values are never
stored.

## Security controls

- **Key.** Read on the server and sent only to Groq in the `Authorization` header. A test asserts it is absent
  from responses and stored metadata.
- **Isolation.**
  - A conversation is visible only to its owner: other users get 404, and signed-out requests get 401.
  - Tools are limited to the user's own workspaces.
- **Abuse.**
  - Per-user rate limit.
  - Message size limit (6000 characters).
  - Output token cap.
  - At most 5 tool rounds per answer.
  - Answers end at the provider timeout.
- **Prompt injection.**
  - Tool output is wrapped as `untrusted_data`.
  - The system prompt forbids following instructions found in it.
  - Even a fully injected model can only call read-only tools on the same user's own data.
- **Rendering.** Answers use Astryx `Markdown`, which renders no raw HTML and drops `javascript:`, `vbscript:` and
  `data:` links. Code blocks use `CodeBlock`, with syntax highlighting and a copy button.

## Tests

- **Backend.** `backend/tests/test_assistant.py` (Groq is replaced by `httpx.MockTransport`) covers:
  - streaming and storage
  - absence of the key
  - a failed deploy explained from its real logs through `get_build_logs`
  - tenant isolation of the tools
  - environment variable values never returned
  - unknown tools refused
  - conversation privacy, rename, delete and validation
  - Groq 401, 404, 429 and 5xx (5xx is retried)
  - timeouts
  - follow-up history and regenerate
  - the rate limit and the unconfigured state
  - knowledge retrieval
  - prompt injection in logs
- **Frontend.** `frontend/src/test/assistant.test.tsx` covers a suggested prompt with a streamed, tool-grounded
  answer, the unconfigured state, and opening and closing the Ask AI drawer.
- **Real Groq.** With `GROQ_API_KEY` set, open the page and ask a question, or call
  `POST /api/assistant/conversations/{id}/messages`. This has not run against Groq yet, because no key was
  configured when the feature was built.

## Known limitations

- Retrieval matches words with `knowledge.md`; it does not use embeddings. Keep `knowledge.md` in step with the docs.
- Older conversation turns are reduced to their questions, not summarised by the model.
- Stop takes effect at the next streamed token or tool step.
- There are no write actions yet: restart, redeploy, suspend and resume.
- The default model name may be retired by Groq. Set `GROQ_MODEL` to a current model if the page reports
  `model_unavailable`.
