# agent-runtime

An agent served over HTTP. You send it a message; it answers straight away when it can, proposes a plan when the request needs tools, runs the tools once you approve, checks its own answer, and streams the reply back as server-sent events.

<p align="center">
  <img src="docs/agent-runtime-harness.svg" alt="agent-runtime as a harnessed LLM agent: the harness (routing table, guard, plan approval, review and retry, step limit, summarizing, a span per step) around models, memory and protocols (SSE and REST to you, MCP to its tools, A2A to other agents, OTLP to the platform), and the route of one turn" width="900">
</p>

One runtime, many agents: a folder `agents/<name>/` (its name, skills, tool scope, the routes its turns may take, its system prompts) turns the runtime into that agent, and each agent runs in its own process (`AGENT=<name>`). The supervisor answers what needs no data itself, and hands the parts that need the homelab's data or tools to the others over A2A, several at once when the parts are independent. See [Agents](#agents).

The model only answers. Everything around it is the harness: a routing table picks each step, a guard screens plans, you approve them, a reviewer checks the answer, a step limit pauses long runs, and every step is traced. It runs on six model roles, keeps its conversations and A2A tasks in PostgreSQL, accepts only callers with a Keycloak token, and talks SSE to you, MCP to its tools, A2A to other agents and OTLP to the platform. [How it answers](#how-it-answers) explains each part.

| Section | For whom | What's in it |
|---|---|---|
| **[Using agent-runtime](#using-agent-runtime)** | You run it or call it | Run, the agents, models, sign in, call, read the reply, conversations, A2A, configure, logs, how it answers |
| **[Working on agent-runtime](#working-on-agent-runtime)** | You change it | Architecture, layout, the routing table, making changes, tests, deploying |

```text
                ┌──────────────────────────────────────────┐
  your app ────►│  agent-runtime                           │──── OIDC ─────────► Keycloak
  (homelab-ui)  │  checks the caller's Bearer token        │                    (signing keys, its own token)
       ▲        │                                          │
       │        │  understand ─► plan ─► act ─► review     │──── OpenAI API ───► LLM gateway
       │        │                         │                │
       │        │                         └─► run tools ───│──── MCP ──────────► agent-toolbox
       │        │                                          │                    (or any MCP server)
       └────────│  SSE: status · progress · token · final  │──── SQL ──────────► PostgreSQL
                │  REST: conversations · agents · activity │                    (conversations, A2A tasks)
  other agents◄►│  A2A: card · tasks · delegate_tasks      │──── agents/<name>/ ► which agent it is
                └──────────────────────────────────────────┘
```

---

## Using agent-runtime

### Run it

You need:

- Python 3.14 and [uv](https://docs.astral.sh/uv/)
- an OpenAI-compatible LLM gateway that serves the models by name, such as [agent-llm](https://github.com/s-toufik/agent-llm), and the key it gives this agent
- a PostgreSQL database for conversations and A2A tasks: the agent refuses to start without it
- a Keycloak realm whose access tokens it accepts, and a client of that realm for the agent itself (see [Sign in](#sign-in))
- optionally, an MCP server for tools (the agent starts without one)

```bash
uv sync --group dev
cp .env.example .env      # fill in the gateway, the toolbox, the database and the realm
make migrate              # uv run pycraftcore-migrate migrations
make run                  # uv run granian … --host 127.0.0.1 --port 8001
```

`make migrate` applies `migrations/` to the database of `DATABASE_URL`: the `conversation` schema of the transcripts. LangGraph's checkpoint tables and the A2A task tables are created by the agent at boot.

| | Endpoint | Token |
|---|---|---|
| Chat (SSE) | `POST http://<host>:<port>/v1/api2a` (the agent's `routes.api2a`) | yes |
| Conversations | `GET http://<host>:<port>/v1/conversations`, `GET` and `DELETE /v1/conversations/<id>` (see [Conversations](#conversations)) | yes |
| Agents | `GET http://<host>:<port>/v1/agents`: this agent and the agents it can call | yes |
| Activity | `GET http://<host>:<port>/v1/activity`: the turns running now, and the tasks handed to each peer and not answered yet | yes |
| A2A (JSON-RPC, other agents) | `POST http://<host>:<port>/a2a` (the agent's `routes.a2a`) | yes |
| Agent card | `GET http://<host>:<port>/.well-known/agent-card.json` | no |
| Health | `GET http://<host>:<port>/actuator/health` (also `/health/liveness`, `/health/readiness`) | no |
| Version | `GET http://<host>:<port>/actuator/info` | no |
| API documentation | `http://<host>:<port>/docs` (Swagger UI) and `/docs/openapi.json`, with `WEB_DOCS=true` | no |

`/health/readiness` answers `503` until the agent has booted, then `200`; it doesn't wait for the MCP servers. The boot stops, and the log says `PostgreSQL '<operation>' unavailable`, when the database can't be reached. The boot log lists the tools found on each MCP server. A server that is down at boot, or goes down later, is retried in the background (after 5 s, then 10, 20, 40, and every 60 s), and its tools join as soon as it answers, with no restart. Servers that work are re-read every 60 s, so new tools of a new toolbox appear within a minute; a model that asks for a tool the agent doesn't know makes it re-read at once. Each server has its own loop and its own numbers: the `refresh` block of its connector in `config/<APP_ENV>/connector/mcp.yml` (`interval`, `retry_delay`, `max_retry_delay`), which `MCP_REFRESH_INTERVAL`, `MCP_RETRY_DELAY` and `MCP_MAX_RETRY_DELAY` override. Leave a variable unset rather than empty, or the configuration fails to load.

With Docker, `make image` (`docker build -f devops/docker/Dockerfile -t agent-runtime:local .`) builds the image (see [Deploying](#deploying)).

### Agents

Every agent is this runtime started with `AGENT=<name>` (default `supervisor`); it reads `agents/<name>/` (`AGENTS_DIR`, default `./agents`) and becomes that agent:

```text
agents/<name>/
  agent.yml           the agent (root file; ${oc.env:…} works, like config/)
  skills/*.yml        optional: skills merged in, referenced from agent.yml as ${skills}
  prompts/<step>.md   optional: its system prompt for a step (understand, plan, act, review, screen, summarize)
```

| Field of `agent.yml` | Meaning |
|---|---|
| `name`, `description` | The agent card's name and description; the description is also `{identity}` in the prompts |
| `skills` | The A2A skills its card advertises (`id`, `name`, `description`, `tags`, `examples`) |
| `tool_scope` | The toolbox scope it connects to (`TOOLBOX_URL` + `/<scope>`); `all` for every tool, `none` for no toolbox |
| `turns` | The routes its turns may take: `direct` (answer without a plan), `clarify` (ask back), `plan` (plan, then run tools), `review` (check the answer). At least `direct` or `plan` |
| `peers` | The agents it may hand tasks to (`delegate_tasks`), each reached through the connector `agent_<peer>` |
| `routes` | Where its endpoints are: `a2a` (default `/a2a`) and `api2a` (default `/v1/api2a`) |
| `guardrail` | `true` (the default) screens every plan before it runs and refuses unsafe ones; `false` runs approved plans unscreened. Every agent of the repository says it explicitly |

| Agent | turns | tool_scope | Prompts of its own |
|---|---|---|---|
| `supervisor` | direct, clarify, plan, review | `none`; `peers`: the six others | `plan`, `act` |
| `observation`, `analysis`, `coding`, `security`, `kitchen`, `travel` | direct, clarify, plan, review | their own scope | none (the generic prompts, with their identity) |

- **Prompts.** `adapter/outbound/llm/langchain/prompts/` keeps a generic system prompt per step; an agent's `prompts/<step>.md` replaces it for that step. At boot each one is checked: it may only use the step's `{placeholders}` (plus `{identity}`; plan and act also offer `{agents}`, the agents it can hand tasks to, empty without peers), and must use the ones the step can't work without (`{output_format}` where the answer is parsed, `{tools}` for plan, `{mode}` for act). Write a literal brace as `{{` or `}}`.
- **Turns.** The routing table keeps only the rows of the allowed routes, and the graph only the steps they reach. Without `direct`, a direct question or a rework is planned; without `plan`, a task is answered directly and the agent is never offered `request_plan`; without `clarify`, an ambiguous message takes the best reading; without `review`, an answer is final.
- **Peers.** An agent with `peers` reads their cards at boot and every minute after (an agent that comes up joins without a restart) and gets one tool, `delegate_tasks`: a list of `{agent, task}` sent at once, every answer coming back marked `answered`, `needs_input`, `refused`, `failed` or `unreachable`. The agents found, with the description and skills their cards give, are listed in its plan and act prompts (`{agents}`), so it knows whom to ask for what and can say so when asked; the tool's description stays short. Its plan puts independent parts in one step (parallel) and dependent parts in later steps (serial). Your approval of its plan covers the agents it calls: they run with `autoApprove` and the model of your turn (the tool gets the turn's conversation and model, `ToolContext`), each in its own part of the conversation: a `contextId` that is a UUID made from the conversation and the peer's name, the same one every time, within the 36 characters the A2A task table allows. It asks them with `SendStreamingMessage` and passes on, as its own `progress` events, everything they report while they work (see [Read the reply](#read-the-reply)), so a person sees each agent it asked, that agent's plan and its tool calls, and several agents working at once. While it waits on a task, it also counts it in the metric `agent.delegations.active` (`peer` = the agent; `agent_delegations_active` in Prometheus, with the asking agent's `job`), so a dashboard can draw who is asking whom right now. When it stops following a task before that task ends (the person stopped the answer or left, or the agent's stream closed early), it sends `CancelTask` for that task, since an A2A server keeps running a task after the stream that started it closes; the agents asked stop too. It does so however the stop reaches it: a stopped web stream or a `CancelTask` on its own A2A task. A stop that comes before an agent's first reply waits up to 5 s for that reply, which names the task, then cancels it. The log says what happened to each task: `Agent '<name>' cancelled task <id>`, `kept task <id>: <reason>` (the cancel failed), or `named no task within 5s` (the agent never replied). With several replicas of an agent, a cancel can land on a replica that is not running the task. That replica marks the task cancelled in the shared store. The replica running it stops at its next update (a step or a tool call starting) and cancels, in turn, the tasks it asked.
- **Guardrail.** Each agent's `guardrail` decides whether its plans are screened. It matters most for the agents the supervisor calls: they run auto-approved, so their own screening is the only check of the concrete steps before they run.
- **One agent per process, named once.** Everything per agent comes from its name: its A2A tasks table `tasks_<name>` (`{agent}` in `operation/database.yml`, a `-` becoming `_`), its service name `agent-<name>`, and the connector to each peer, built from `peers` and the template `agent_peer` in `connector/a2a.yml`, at the address in `AGENT_<PEER>_URL`. Its database is the one `DATABASE_*` names; in the homelab each agent has its own.

To add an agent: a folder `agents/<name>/`, and `<name>` in the supervisor's `peers` (it then reaches it at `AGENT_<NAME>_URL`, with a token whose client has the role `agent:<name>`). Nothing in `config/` changes.

### Models and thinking

The agent keeps no model list: the LLM gateway owns the models, their names, the default and the fallbacks, and lists them at its own `GET /v1/models`. Each turn names a model and how hard it thinks, or takes the agent's defaults:

| Choice | From the request | Default |
|---|---|---|
| Model | `model_name`, or the A2A key `<extension uri>/model` | the `llm` operation's `model`: `default`, the gateway's first model |
| Thinking | `thinking`, or the A2A key `<extension uri>/thinking`: `none`, `low`, `medium` or `high` | the `llm` operation's `reasoning_effort`: `none` |

- Every step of the turn uses that model and level, and so do the agents it hands tasks to.
- The level goes to the gateway as the standard `reasoning_effort`. agent-llm turns it into what the chosen provider understands, for the fallbacks too.
- A model the gateway refuses ends the turn with an `error` event that quotes the gateway's reason.

### Sign in

The agent is a resource server: every route under `/v1`, the chat route and the A2A route need `Authorization: Bearer <token>`, a Keycloak access token that it checks itself.

```text
  caller ── Bearer token ──► agent-runtime checks   signature  (keys of OIDC_JWKS_URL)
                                   │                issuer     (OIDC_ISSUER)
                                   │                audience   (OIDC_AUDIENCE)
                                   │                role       (APP_REQUIRED_ROLE, a realm role)
                                   │
                                   ├─ no token, or a bad one ──► 401
                                   ├─ the role is missing ─────► 403
                                   └─ valid ───────────────────► the route; the token's sub owns the conversation
```

| The caller | Gets its token |
|---|---|
| A person, through an app such as homelab-ui | The app signs them in and sends the token it holds |
| A script or `curl` | A token of the same realm and audience, from an account or a client with the role; keep it in a variable, `TOKEN='<access-token>'` |
| Another agent | Its own client token (below) |

- `APP_REQUIRED_ROLE` empty: any valid token of the realm and audience passes. In the homelab it is `agent:<name>`.
- The agent card, `/actuator/*` and `/docs` need no token.

**The agent's own token.** When it calls its toolbox or another agent, the agent sends a token of its own: client credentials of `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` at `OIDC_TOKEN_URL`, fetched and renewed by itself. Its client needs the roles those calls ask for: `tool:use` for the toolbox, `agent:<peer>` for each peer. An `external_mcp_*` server gets only what its own connector's `auth` sends.

### Send a message

```bash
curl -N http://<host>:<port>/v1/api2a \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"message": "how many users signed up today?", "model_name": "groq/gpt-oss-20b", "thinking": "low", "request_id": "my-conversation"}'
```

| Field | Meaning |
|---|---|
| `message` | What you say (non-empty) |
| `model_name` | Optional: a model the LLM gateway serves; empty: the agent's default |
| `thinking` | Optional: `none`, `low`, `medium` or `high`; absent: the agent's default. Another value is refused with `422` |
| `request_id` | The conversation id: the same value for every message of one conversation; a new value starts an empty one. An id another account's conversation already uses answers `404` |
| `auto_approve` | Optional, default `false`. `true` runs a plan as soon as it is written instead of waiting for your "yes" |

### Read the reply

The reply is a server-sent event stream: each frame is `event: <type>` + `data: <json>`.

| Event | What to do with it |
|---|---|
| `status` | Progress ("Comprehending the request", "Formulating a plan", "Running file_reader", "Handing tasks to other agents"…): show it as an indicator |
| `progress` | What the agent, or an agent it handed a task to, is doing: `content` is JSON (below) |
| `token` | A piece of the answer as it is written (only for answers that need no review, with `AGENT_ANSWER_DELIVERY=stream`): append the pieces |
| `final` | The complete answer: show it, replacing any `token` pieces |
| `error` | The request failed. An expected failure is one short sentence: the LLM gateway is down or too slow, it rejected the request (wrong address or key), or the model is unknown. Anything else comes with its full trace |
| `complete` | Always last |

A `progress` event's `content` is one JSON object:

| Field | Meaning |
|---|---|
| `kind` | `plan`, `tool` or `agent` |
| `path` | The agents between this one and the one doing the work: `[]` for this agent, `["observation"]` for what the observation agent does on a task this agent gave it, and so on down |
| `steps` | `plan` only: every step of the plan as `{number, action, tool, state}`, `state` being `done`, `current` or `todo`. Sent again whenever a step ends, and once more when the plan is complete |
| `callId`, `name`, `state`, `detail` | `tool`: the call, the tool, `running` then `done` or `failed`, its arguments on one line of at most 160 characters while it runs, then, if it failed, its whole error with its line breaks (up to 4,000 characters). `agent`: the agent handed a task (`name`), `working` with the task in `detail`, then `answered`, `needs_input`, `refused`, `failed` or `unreachable` |

```json
{"kind": "agent", "path": [], "name": "observation", "state": "working", "detail": "Show caddy's last logs"}
{"kind": "plan", "path": ["observation"], "steps": [{"number": 1, "action": "Read caddy's logs", "tool": "loki_query", "state": "current"}]}
{"kind": "tool", "path": ["observation"], "callId": "c1", "name": "loki_query", "state": "running", "detail": "{\"query\": \"{app=\\\"caddy\\\"}\"}"}
```

During a long model call, the stream sends a `: heartbeat` comment every 15 seconds so proxies keep it open; SSE clients ignore it.

`final.metadata` describes the answer:

| Field | Meaning |
|---|---|
| `outcome` | What kind of reply it is (below) |
| `iteration`, `max_iteration` | Steps used, and the step budget |
| `model` | The model that answered |
| `elapsed_time`, `input_tokens`, `output_tokens` | When known |
| `tools` | The tools used, comma-separated |
| `resumable` | `"true"` when a plan was paused at the step limit and "continue" resumes it |

| `outcome` | What it means | What you can do |
|---|---|---|
| `answered` | A normal answer: it passed the agent's own review, or needed none | Read it |
| `awaiting_approval` | The reply is a plan that needs tools | Reply **yes** to run it, **Drop plan** to cancel it, or say what to change |
| `clarification` | The reply is a question: the request was too vague | Answer the question |
| `best_effort` | No answer the agent was satisfied with: the review rejected every rewrite, no answer was produced, or no plan could be written | Check the answer, or rephrase |
| `budget_exhausted` | The agent used all its steps (`max_iterations`). For a plan, the reply shows which steps ran, and the plan is paused, even when every step ran but its work (a loop, say) was not finished | Say **continue** to resume it, narrow it, or drop it |
| `refused` | The guardrail blocked the plan before anything ran: `[SCREEN]: <reason>` | Change the request |

New events, fields and outcomes may be added: ignore the ones you don't know, and treat an unknown `outcome` like `answered`. Why a message gets a given outcome: see [How it answers](#how-it-answers).

### Conversations

Each conversation started on `/v1/api2a` belongs to the account of the token that started it (its `sub`), and only that account sees it. The agent keeps two things per conversation in PostgreSQL:

| Kept | What it holds | Read by |
|---|---|---|
| The memory (LangGraph checkpoints) | History, summary, pending plan | The agent, on the next message |
| The transcript (schema `conversation`) | Title (the first line of the first message), each exchange with the events the client saw | `GET /v1/conversations…`, to show it again |

| Route | Answers |
|---|---|
| `GET /v1/conversations` | The caller's conversations, latest first: `id`, `title`, `created_at`, `updated_at`, `outcome` of the last exchange |
| `GET /v1/conversations/<id>` | The same, plus `exchanges`: each `request`, `asked_at`, `stopped` (the turn was cancelled before it ended) and its `events`, the `progress`, `final` and `error` frames as the stream sent them |
| `DELETE /v1/conversations/<id>` | `204`: the memory and the transcript are gone |

An id that doesn't exist or belongs to another account answers `404`. A conversation idle for `CONVERSATION_TTL` (a week) is deleted, memory and transcript, by a job that runs every hour. Conversations started over A2A have no account and no transcript: their memory is kept for the same time.

### Talk to it as an A2A agent

Other agents reach it with the [A2A protocol](https://a2a-protocol.org/latest/specification/) 1.0, JSON-RPC binding, served by the official [`a2a-sdk`](https://pypi.org/project/a2a-sdk/). The agent card says how:

```bash
curl http://<host>:<port>/.well-known/agent-card.json
```

Send a message (`SendMessage` waits for the answer; `SendStreamingMessage` streams the same as server-sent events):

```bash
curl http://<host>:<port>/a2a \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -H 'A2A-Version: 1.0' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": {
        "messageId": "m1", "role": "ROLE_USER", "parts": [{"text": "how many users signed up today?"}]}}}'
```

The reply is a task. Its `contextId` is the conversation (it becomes `request_id`): send it again to continue the conversation in a new task.

| Task state | The agent's `outcome` | What to do |
|---|---|---|
| `TASK_STATE_COMPLETED` | `answered`, `best_effort`, `budget_exhausted` without a paused plan | Read the `answer` artifact |
| `TASK_STATE_INPUT_REQUIRED` | `awaiting_approval`, `clarification`, `budget_exhausted` with a paused plan | Read `status.message`, then reply in the same task (`message.taskId`): **yes**, **continue**, an answer, or a change |
| `TASK_STATE_REJECTED` | `refused` | Change the request |
| `TASK_STATE_FAILED` | an `error` | Read `status.message` |
| `TASK_STATE_CANCELED` | | `CancelTask` was called |

| Method | Supported |
|---|---|
| `SendMessage` | Yes. `configuration.returnImmediately: true` answers at once with the task; follow it with `GetTask` or `SubscribeToTask` |
| `SendStreamingMessage` | Yes: the task, a `statusUpdate` per step, a `working` `statusUpdate` with no message and `metadata.progress` (the same JSON as the SSE `progress` event) for each step of the plan and each tool call, the `answer` `artifactUpdate`, the last `statusUpdate`. Closing the stream does not stop the task: it keeps running until it ends or `CancelTask` stops it |
| `GetTask`, `CancelTask`, `ListTasks`, `SubscribeToTask` | Yes, for the tasks of the last `A2A_TASK_TTL` (a week), kept in PostgreSQL; they survive a restart. Any replica answers: `CancelTask` stops the task on the replica running it, and `SubscribeToTask` on another replica follows it (read every 0.5 s) |
| Push notifications, extended card | No: `PushNotificationNotSupportedError` (`-32003`) or `UnsupportedOperationError` (`-32004`) |

- Only text parts are read: a message without text is `TASK_STATE_REJECTED`. The answer is text or Markdown.
- The card's `capabilities.extensions` offers the agent's own options as the extension `https://github.com/s-toufik/agent-runtime/a2a/turn-options/v1` (not required); its description names the keys it reads. A client can name it in an `A2A-Extensions` header; the agent reads the options either way.
- `message.metadata["<extension uri>/model"]` picks the model and `["<extension uri>/thinking"]` the thinking level (`none`, `low`, `medium`, `high`); otherwise the agent's defaults (see [Models and thinking](#models-and-thinking)).
- `message.metadata["<extension uri>/autoApprove"]: true` runs a plan without waiting, like `auto_approve`.
- Only the extension's keys are read (the short `model` and `autoApprove` of 1.x are gone). They can also go in the request's `metadata`; the message's win. A value of the wrong type or an unknown level (a number for the model, `"true"` for autoApprove, `"max"` for thinking) is ignored.
- Send `A2A-Version: 1.0`. Without it the SDK takes the call as A2A 0.3 (`message/send`, `kind: "text"`), which it also understands.
- A new task when `MAX_CONCURRENT_STREAMS` turns are already running ends `TASK_STATE_FAILED` with "Server is at capacity, please retry."
- A task not updated for `A2A_TASK_TTL` is deleted with its versions and events (checked every hour) and then answers `TaskNotFoundError` (`-32001`). Keep it equal to `CONVERSATION_TTL`, so a task and its conversation expire together.
- `/a2a` takes the same Bearer token as `/v1/api2a` (see [Sign in](#sign-in)); the agent card needs none.

### Configure it

**Environment variables.** `.env.example` is the reference; the main ones:

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `debug` | Which `config/<APP_ENV>/` folder is read |
| `CONFIGURATION_DIR` | `./config` | Where `config/` is |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |
| `DEPLOYMENT_ENVIRONMENT` | `unknown` | Label shown by `/actuator/info`; telemetry's `deployment.environment` comes from `APP_ENV` |
| `AGENT` | `supervisor` | Which agent this process is: the folder `agents/<AGENT>/` |
| `AGENTS_DIR` | `./agents` | Where the agent folders are |
| `AGENT_<NAME>_URL` | empty | Where the agent `<name>` answers (its root, e.g. `http://agent-observation:8000`), for an agent that calls it; empty: not called |
| `MAX_CONCURRENT_STREAMS` | `200` | Open streams accepted at once; above it the API answers `503` |
| `WEB_BASE_PATH` | empty | A prefix for every route, e.g. `/agent-runtime` → `/agent-runtime/v1/api2a`. Use it when the gateway keeps the prefix. Starts with `/`, no trailing `/` |
| `APP_ROOT_PATH` | empty | The path a gateway serves the agent under while it strips it, e.g. `/api/agents/supervisor`, so links and the API documentation carry it; in the homelab the `app` chart sets it from the registry |
| `WEB_DOCS` | `false` | `true` serves the API documentation at `<base path>/docs` |
| `AGENT_ANSWER_DELIVERY` | `stream` | `stream`: answers that need no review arrive as `token` events, then `final`. `whole`: only `final` |
| `A2A_URL` | empty | The A2A endpoint the agent card announces, e.g. behind a gateway; empty: the address the card was read from, plus `/a2a` (the SDK then logs a warning at start that the card has no URL) |
| `A2A_TASK_TTL` | `604800` (a week) | How long an A2A task is kept after its last update, in seconds. Keep it equal to `CONVERSATION_TTL` |
| `LLM_GATEWAY_URL`, `LLM_GATEWAY_API_KEY` | required | The LLM gateway's OpenAI-compatible URL, e.g. `http://<host>:<port>/v1`, and the key it gives this agent |
| `TOOLBOX_URL` | required | The MCP server, e.g. `http://<toolbox-host>:<port>/mcp`; the agent adds `/<tool_scope>` and sends its own token |
| `DATABASE_HOST` / `_PORT` / `_NAME` / `_USER` / `_PASSWORD` | `localhost`, `5432`, `agent_runtime`, empty, empty | The agent's PostgreSQL database: conversations and A2A tasks. Unreachable: the agent refuses to start |
| `DATABASE_URL` | needed by `make migrate` | The same database as one URL, `postgresql://<user>:<password>@<host>:<port>/<name>`, read by the migrations only |
| `CONVERSATION_TTL` | `604800` (a week) | How long a conversation is kept after its last exchange, in seconds |
| `OIDC_ISSUER`, `OIDC_JWKS_URL` | required | Which tokens the agent accepts: the realm's issuer, e.g. `https://<keycloak-host>/realms/<realm>`, and the URL of its signing keys |
| `OIDC_AUDIENCE` | `homelab-api` | The audience a token must carry |
| `APP_REQUIRED_ROLE` | empty | The realm role a caller needs, `agent:<name>` in the homelab; empty: any valid token |
| `OIDC_TOKEN_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | required | The agent's own client, whose token it sends to the toolbox and to its peers |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | empty | Where OTLP goes (gRPC), such as Grafana Alloy's receiver, `http://<host>:4317`; empty turns telemetry off |
| `OTEL_METRIC_EXPORT_INTERVAL` | `60000` | Milliseconds between metric exports; the Helm values set `5000` so live views (homelab-ui's Agents map) follow within seconds |

"Required" variables must exist; an empty value is fine when the feature is unused.

`LOG_LEVEL`, `WEB_BASE_PATH`, `APP_ROOT_PATH`, `WEB_DOCS`, `MAX_CONCURRENT_STREAMS`, `AGENT_ANSWER_DELIVERY`, `OIDC_AUDIENCE`, `APP_REQUIRED_ROLE`, `A2A_URL`, `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_NAME`, `CONVERSATION_TTL` and `A2A_TASK_TTL` have their defaults in the YAML (`root.yml`, `server/asgi.yml`, `connector/a2a.yml`, `connector/database.yml`, `operation/database.yml`). In a deployment, never pass one empty (e.g. Compose's `${WEB_DOCS}` with nothing set): an empty variable overrides the YAML default, and the agent refuses to start.

**Configuration files.** `config/root.yml` lists what exists; `config/<APP_ENV>/` defines it:

| File | What you set there |
|---|---|
| `connector/api.yml` | The LLM gateway, `llm_gateway`: `timeout` (seconds one model call may wait) and `retry` (retries after a 5xx, a 429 or a connection failure; a silent model is not retried) |
| `connector/mcp.yml` | The MCP servers; `toolbox` is sent the agent's own token, an `external_mcp_*` server what its `auth` says |
| `connector/database.yml` | How to reach PostgreSQL, `postgresql`: host, port, credentials, `timeout` and `pool`; nothing about what's stored |
| `operation/database.yml` | What each use stores where, in the database `DATABASE_NAME`. `conversation_postgresql`: LangGraph's checkpoint tables (created at boot) and the `conversation` schema of the transcripts (created by `make migrate`), `ttl` from `CONVERSATION_TTL`. `a2a_tasks_postgresql`: the table `tasks_{agent}`, `ttl` from `A2A_TASK_TTL`; the A2A SDK adds two tables next to it, shared by the agents of that database, `task_versions` (a version per task, so two replicas never overwrite each other) and `task_events` (each task's updates, read by `SubscribeToTask` on another replica). `{agent}` is replaced by the agent's name. Every hour a job deletes what has been idle longer than its `ttl`; an operation without `ttl` keeps its data |
| `connector/a2a.yml` | `a2a_self`, the A2A endpoint the card announces (`base_url` from `A2A_URL`; empty: the address the card was read from) and its binding, `JSONRPC`, the only one served; `agent_peer`, the template of the connector to each agent in `peers` (timeout, binding), whose address comes from `AGENT_<PEER>_URL`; every call to a peer carries the agent's own token |
| `operation/a2a.yml` | `a2a`: the A2A endpoint this agent serves (`a2a_self`) |
| `connector/telemetry.yml` | The OTLP receiver (Grafana Alloy in the homelab) |
| `operation/llm.yml` | The turn's defaults: model, thinking, sampling and budget |
| `server/asgi.yml` | How the API is served: `base_path`, `root_path`, `docs`, `cors_origins`, and `parameters`: `max_concurrent_streams`, `answer_delivery`, `resource_server` (which tokens are accepted: `issuer`, `jwks_url`, `audience`, `required_role`) and `client` (the agent's own credentials: `token_url`, `client_id`, `client_secret`) |

**The `llm` operation** (`operation/llm.yml`):

| Parameter                | Meaning                                                                                                              | Default |
|--------------------------|----------------------------------------------------------------------------------------------------------------------|---------|
| `model`                  | The model of a turn that names none; `default` is the gateway's first model                                         | required |
| `reasoning_effort`       | The thinking of a turn that names none: `none`, or `low` / `medium` / `high` to think first (slower, needs a larger `max_output_tokens`) | `none` |
| `temperature`            | Sampling temperature                                                                                                 | `0.0`   |
| `max_output_tokens`      | Longest reply                                                                                                        | `8000`  |
| `max_context_tokens`     | The context window the agent fills; keep it within the smallest window of the models people pick                    | `8000`  |
| `max_iterations`         | Step budget per message                                                                                              | `10`    |
| `max_reflection_retries` | How many times a rejected answer is rewritten                                                                        | `2`     |

**One gateway.** Every model call goes to `LLM_GATEWAY_URL` through one HTTP client, with its retries and its circuit breaker (`llm-llm_gateway`), and one chat client per model and thinking level. Choosing the provider, falling back and leaving a failing one aside is the gateway's job.

**How a request fits the window.** Before each model call, the agent sizes the request to `max_context_tokens`:
- The planner sees every tool as a typed signature, its inputs with their types and defaults and what it returns, then the first sentence of its description, so it can pick the tool by what goes in and comes out. How to use a tool (for heavy work, which tool keeps large results out of the context) is in that tool's description, not in the generic prompts. The act step's prompt lists each tool in one line (name, first sentence, argument names), and full definitions go only with the tools the model may call: none for a direct answer (just the plan request), and only the plan's tools in a plan step. With the homelab's 55 tools: about 4k tokens to plan, 2.5k for a direct answer, 4–10k for a plan step.
- It keeps room for the answer (`max_output_tokens`, at most half the window) and for the tool definitions it sends, and counts only 85 % of the rest, since its token count is an estimate.
- This turn's tool results come first. When they don't fit, each is cut to a quarter of the room, then the older ones to a few lines, and the latest last. A cut result ends with a note telling the model to ask the tool for less, e.g. with a filter or a limit.
- The conversation history gets what is left, newest first. After the reply, SUMMARIZE folds the oldest messages into a summary once they pass half the window.

To add a model, add it to the gateway's catalog (agent-llm's `config/catalog.yml`): the agents can use it at once, and Open WebUI's model menu lists it at its next sync.

**More MCP servers:** add a connector whose name starts with `external_mcp_` in `connector/mcp.yml`, list it under `mcp:` in `config/root.yml`, and restart. Its tools join the same catalogue:

```yaml
connector:
  external_mcp_analytics:
    name: external_mcp_analytics
    type: mcp
    base_url: https://<analytics-host>/mcp
    timeout: 30
    transport: streamable_http
    auth:
      type: token
      key_name: Authorization
      key_value: ${oc.env:ANALYTICS_MCP_TOKEN,''}
```

A server that wants more headers gets them from an `mcp` operation on its connector, in `config/<APP_ENV>/operation/` and listed under `operation:` in `config/root.yml`:

```yaml
operation:
  external_mcp_analytics_calls:
    name: external_mcp_analytics_calls
    type: mcp
    connector: ${connector.external_mcp_analytics}
    headers:
      X-Tenant: homelab
```

### Logs

One format for every line; the third column is the request id (the conversation id on `/v1/api2a`, the `contextId` on `/a2a`), `-` outside a request:

```text
2026-09-27 10:47:47.785 | INFO     | my-conversation | stream_agent_controller:execute:45 - stream request accepted
2026-09-27 10:47:52.310 | INFO     | my-conversation | handle_message:handle:42 - turn finished: answered, 1/20 steps in 4.5s
```

Every message ends with a `turn finished` line (outcome, steps, duration), or a `turn cancelled after …` warning when the client left first. With `OTEL_EXPORTER_OTLP_ENDPOINT` set, the same lines also go over OTLP to that endpoint, with `request_id` as an attribute, under the service name `agent-<name>` (`AGENT`), so each agent's logs and traces are apart in Grafana: `{service_name="agent-observation"}`. Metrics go the same way: the HTTP requests in flight (`http_server_active_requests`), the turns running (`agent_turns_active`) and the tasks handed to other agents (`agent_delegations_active`), the last two being what `GET /v1/activity` answers. agent-runtime registers its meter provider as OpenTelemetry's global one at boot, since pycraftcore registers only its tracer provider, so the FastAPI instrumentation's metrics are exported too.

### Traces

With `OTEL_EXPORTER_OTLP_ENDPOINT` set, each message is one trace:

```text
POST /v1/api2a                      the request, until the stream ends (continues the caller's traceparent)
├─ agent understand                  one span per step, with agent.step and agent.steps_taken
│  └─ http.request                   the model call
├─ agent plan …
├─ agent run_tools
│  └─ MCP send tools/call <tool>     the tool call; the MCP SDK passes the trace in the request's _meta
│     └─ tools/call <tool>           the toolbox's span, in the same trace
└─ agent finish …
```

Health checks (`/actuator`) are not traced. Log lines written during a span carry its `trace_id`, so a log line leads to its trace.

### How it answers

How the agent handles a message. Every message goes through **understand** first: what the agent understood decides the route, then what the model produces decides each next step. These are today's rules; they all live in one table, `TurnPolicy` (see [The routing table](#the-routing-table)), and this section follows it.

#### The big picture

Every step, and every way between them:

```text
  message ──► UNDERSTAND ─┬─► CLARIFY ──────────────────────────────┐
                          │                                         │
                          ├─► PLAN ──► SCREEN¹ ─┬───────────────────┤
                          │    ▲                │                   │
                          │    │                ▼                   │
                          └────┼─────────────► ACT ◄──► RUN TOOLS   │
                               │               │ ▲                  │
                               └───────────────┼─┤                  │
                                               │ └── FEEDBACK ◄─┐   │
                                               │                │   │
                                               ├──► REVIEW ─────┴───┤
                                               │                    │
                                               └────────────────────┤
                                                                    ▼
                                                                 FINISH ──► SUMMARIZE ──► reply

  ¹ only with guardrail: true in agent.yml; without it, PLAN goes straight on and nothing is blocked.
```

| Step | What it does |
|---|---|
| UNDERSTAND | Works out what the message is, from the conversation and any pending plan: a new task, a change to the plan, a "yes" or "drop plan", a question it can answer straight away, a rework of the last answer ("shorter"), or too vague to act on |
| CLARIFY | Sends back a question |
| PLAN | Writes the steps, each naming the one tool it runs |
| SCREEN | Checks the plan before anything runs, and refuses it if it breaks a rule |
| ACT | The model answers, or calls the tools of the plan's current step |
| RUN TOOLS | Runs the tool calls and hands the results back to ACT |
| REVIEW | The model checks the answer against the request |
| FEEDBACK | Hands the review's critique back to ACT for another attempt |
| FINISH | Settles the reply and its `outcome`, settles the plan (done, or paused if stopped by the step limit), and saves the exchange |
| SUMMARIZE | Folds old messages into a summary when the history is long |

#### Every route

Each fork is read top to bottom: the first branch that holds is taken.

```text
                         ┌─ a task, or a change to the plan ─► PLAN
  message ──► UNDERSTAND ┼─ too vague ───────────────────────► CLARIFY ──► FINISH: a question
                         └─ anything else ───────────────────► ACT
                            a question, "shorter", "drop plan",
                            "yes" or "continue" to the pending plan

  PLAN ──► SCREEN¹ ─┬─ no plan could be written ──► FINISH: "I could not write a plan"
                    ├─ the guardrail blocks it ───► FINISH: refused, the plan is dropped
                    ├─ auto-approve, or no tools ─► ACT
                    └─ otherwise ─────────────────► FINISH: the plan, waiting for "yes"

  ACT ─┬─ needs tools, has no plan ───► PLAN
       ├─ more work, no steps left ───► FINISH: step limit; the plan is paused
       ├─ calls tools ────────────────► RUN TOOLS ──► ACT
       ├─ plan step still open ───────► ACT: "now do step N"
       ├─ plain direct answer ────────► FINISH: no check needed
       └─ otherwise ──────────────────► REVIEW ─┬─ rejected, can retry ───► FEEDBACK ─► ACT
                                                └─ accepted, or no retry ─► FINISH

  FINISH ──► SUMMARIZE: folds old messages away when the history is long ──► reply sent

  ¹ only with guardrail: true in agent.yml; without it, PLAN goes straight on and nothing is blocked.
```

"No steps left" means `max_iterations` is used up; "can retry" means rewrites (`max_reflection_retries`) and steps are both left.

#### Plans

A plan is a list of steps, each naming the one tool it calls. The agent carries it out one step at a time:

- a step is done only when its tool succeeds, so the agent cannot answer while a step is still open;
- a reply that only describes a step sends the agent back to run it;
- the tools it ran stay in the conversation, so later messages reuse their results instead of running them again;
- when the step limit stops the work, the plan is paused, whether a step is still open or every step ran but the work they describe is not finished (a step like "repeat steps 1–2 until the counter reaches 30").

A plan is **pending** while it waits for your "yes", or after it was paused at the step limit. Your next message decides what happens to it:

| You send | The pending plan |
|---|---|
| "yes", "go on", "continue" | Runs, and stays pending until the run ends. A paused plan resumes where it stopped, with the tool calls it already made, so it does not redo their work |
| A change: "only last month", "skip step 2" | Is rewritten (for a paused plan, only the steps left), then handled like any new plan |
| Something unclear | Stays pending while the agent asks a question |
| "Drop plan" | Is dropped |
| Anything else | Is dropped, and the message is handled on its own |

With no plan pending, "yes" or "continue" is an ordinary message. The pending plan is stored with the conversation, apart from the chat history, so summarizing the history never loses it.

How the end of a run settles the plan:

| The run | The plan |
|---|---|
| Finishes the work | Is done: nothing is pending any more |
| Stops at the step limit | Is paused again, from where this run stopped |
| Is interrupted: you close the page, the model server fails, the agent restarts | Stays pending as it was before this run. "continue" starts again from there, so what ran during the interrupted run may run again |

A paused plan remembers its last 20 tool calls, and how many ran before them. Resuming a long loop many times therefore never fills the model's context: the agent sees where the work stands (the latest calls) and how much was done before.

#### Typical journeys

| You send | Route | Reply |
|---|---|---|
| "What can you do?" | understand → act → finish | `answered`, straight away |
| "shorter" after an answer | understand → act → review → finish | `answered`, reworked from the conversation |
| "and the other one?" with nothing to refer to | understand → clarify → finish | `clarification`: a question back |
| "Explain report.md" read as a plain question | understand → act → plan → … | The agent notices it needs a tool and plans after all |
| "How many users signed up today?" | understand → plan → finish | `awaiting_approval`: the plan |
| "only count verified users" while the plan waits | understand → plan → finish | `awaiting_approval`: the revised plan |
| "yes" | understand → act → run tools → act → review → finish | `answered`, from the tool results |
| "Drop plan" | understand → act → review → finish | `answered`: the plan is dropped |
| The same task with `auto_approve: true` | understand → plan → act → run tools → act → review → finish | `answered`, in one go |
| "yes" to a plan longer than the step limit | understand → act → run tools → act → … → finish | `budget_exhausted`, `resumable`: the plan is paused |
| "continue" after that | understand → act → run tools → … → finish | The plan resumes where it stopped; no new plan |
| "yes" to a loop ("increment the counter 30 times") that outlasts the step limit | understand → act → run tools → act → … → finish | `budget_exhausted`, `resumable`: every step ran, the loop is not done, the plan is paused; "continue" carries on the loop |
| A plan the guardrail blocks | understand → plan → screen → finish | `refused`: `[SCREEN]: <reason>` |
| A request no plan can be written for | understand → plan → finish | `best_effort`: "I could not write a plan…" |
| An answer the review rejects | … → act → review → feedback → act → review → finish | `answered`, or `best_effort` when the rewrites run out |

With `guardrail: true` (in `agent.yml`), screen comes right after plan in each of these routes.

---

## Working on agent-runtime

### Architecture

Hexagonal: the rules in the middle know nothing about HTTP, LangChain, LangGraph or MCP. The import-linter contracts in `.importlinter`, at the project's root fail the build if an import crosses a boundary: `make imports` (`uv run lint-imports .importlinter`) runs them, and so do `make check`, pre-commit and CI. A new rule is one more `[importlinter:contract:<id>]` section in that file.

MCP is reached the way the web framework is: through pycraftcore. `McpTool` and `McpToolProvider` speak to pycraftcore's `McpClient` port (`pycraftcore.mcp`), and only `ToolsDI` builds the implementation, `SdkMcpClient` from `pycraftcore.mcp_sdk` (the official SDK: transport, retries, auth and request-id headers). Nothing under `src/agent_runtime/` imports `mcp` or `pycraftcore.mcp_sdk`, and a contract checks it; changing the MCP library changes that one line of wiring.

```text
  ┌─ bootstrap ──────────────────────────────────────────────────────────────┐
  │  configuration, dependency wiring (bootstrap/di/), the FastAPI API       │
  │  ┌─ adapter ──────────────────────────────────────────────────────────┐  │
  │  │  inbound:  SSE stream controller, A2A executor (a2a-sdk)           │  │
  │  │  outbound: LangChain models, MCP tools, LangGraph runtime, events  │  │
  │  │  ┌─ application ────────────────────────────────────────────────┐  │  │
  │  │  │  HandleMessage, RunA2aTask, one handler per step, ports      │  │  │
  │  │  │  ┌─ domain ───────────────────────────────────────────────┐  │  │  │
  │  │  │  │  Conversation, Turn, Plan, Answer, TurnPolicy, a2a     │  │  │  │
  │  │  │  │  plain dataclasses, no framework                       │  │  │  │
  │  │  │  └────────────────────────────────────────────────────────┘  │  │  │
  │  │  └──────────────────────────────────────────────────────────────┘  │  │
  │  └────────────────────────────────────────────────────────────────────┘  │
  └──────────────────────────────────────────────────────────────────────────┘
```

### Project layout

| Path | What it holds |
|---|---|
| `src/agent_runtime/domain/` | `Conversation` (history, summary, pending plan), `Turn` (one message and its work), value objects, `TurnPolicy` (the routing table) |
| `src/agent_runtime/application/` | `HandleMessage`, the step handlers (`*_step.py`), `tool/` (`ToolRegistry`, `ToolCatalogRefresher`), `turn/` (`RunningTurn`: a turn started in the background; `stop()` cancels it once and waits for it to clean up, whatever cancels the caller), and the ports they call (`Actor`, `Planner`, `ToolExecutor`, `ToolProviderPort`, `WorkflowRunner`…) |
| `src/agent_runtime/adapter/inbound/web/` | `StreamAgentController` and `SsePresenter`: one stream per request, whatever web framework serves it |
| `src/agent_runtime/domain/agent/` | `Agent` (name, description, `AgentSkill`s, `ToolScope`, `TurnShape`, peers, `AgentRoutes`, `AgentPrompts`), `PeerAgent`, `PeerRequest`, `PeerReply` |
| `src/agent_runtime/domain/a2a/` | `TaskState` (and the rule from an `Outcome` to a task state), `TaskUpdate`, `A2aTaskRequest`, `TurnOptions` and the turn-options extension's keys. Plain Python: the SDK never reaches the domain |
| `src/agent_runtime/application/agent/` | `DelegateTasksTool` (the `delegate_tasks` tool: one call, several agents at once, each reporting its progress) and its provider, `PeerDirectory` (the agents last found, which the plan and act steps pass to the model as `{agents}`, rendered by `prompts/agent_roster.py`); `ListAgents` is in `use_case/` |
| `src/agent_runtime/adapter/outbound/agent/a2a/` | `A2aPeerAgents`: one `SdkA2aClient` (pycraftcore `a2a`) per peer, which reads its card, streams the task asked of it and cancels it on the peer when the asker stops following it before it ends. `peer_outcome` maps the task's final state to a `PeerOutcome`, `peer_progress` reads the peer's progress from its status updates. `close()` lets the cancellations in flight finish |
| `src/agent_runtime/application/use_case/run_a2a_task.py` | `RunA2aTask`, behind `RunA2aTaskPort`: passes the asked model and thinking on, runs `HandleMessage` in the task's conversation, and reports each event as a `TaskUpdate` |
| `src/agent_runtime/adapter/inbound/a2a/` | The only code that knows the SDK: `A2aAgentExecutor` (the SDK's `AgentExecutor`, calls `RunA2aTask`), `A2aTaskPresenter` (a `TaskUpdate` → `TaskUpdater` calls), `agent_card` (an `AgentProfile` → the SDK's `AgentCard`; the served card adds the turn-options extension), `turn_options_extension` (the extension's URI, its card entry, and reading its metadata keys), `DelegatingTaskStore` and `DelegatingTaskEventStream` (the versioned task store and the event stream chosen at boot, behind the handler built before them), `TaskRetention` (deletes the tasks of the store's table older than the `ttl` of the chosen operation, with their versions and events). The SDK does JSON-RPC, the task store, streaming and cancel |
| `src/agent_runtime/adapter/inbound/exception/`, `turn_status.py` | What every inbound adapter shares: `ServerAtCapacityException` (503) and the step labels. Inbound adapters never import each other, and a contract checks it |
| `src/agent_runtime/adapter/outbound/llm/` | One LangChain adapter per model role, `ChatModels` (one chat client per model and thinking level, all on the gateway's connection), and `langchain/prompts/`: the generic system prompts and `PromptBook` (each step's prompt: the agent's, else the generic one, checked at boot) |
| `src/agent_runtime/adapter/outbound/tool/` | `Toolbox` (the tools the steps see) and `mcp/` (discovery and calls through pycraftcore's `McpClient`, and the scope's toolbox endpoint) |
| `src/agent_runtime/adapter/outbound/langgraph/` | The graph: one node per step, edges built from `TurnPolicy`, state codec, checkpointer, and `LangGraphConversationMemory` (the conversations idle since a date, and forgetting one) |
| `src/agent_runtime/domain/conversation/transcript.py` | `Transcript` (a conversation as its account sees it: owner, title, outcome, `Exchange`s) and the rule that only its owner reads it |
| `src/agent_runtime/application/conversation/`, `use_case/*_conversation*.py` | `TranscriptLog` (records each exchange of a turn that has an owner), `OpenConversation`, `ListConversations`, `GetConversation`, `DeleteConversation` and `PurgeConversations`, behind the `TranscriptRepository` and `ConversationMemory` ports |
| `src/agent_runtime/adapter/outbound/conversation/` | `SqlTranscriptRepository` (the `conversation` schema) and `TurnEventCodec` (the events kept with each exchange) |
| `src/agent_runtime/adapter/inbound/conversation/` | `ConversationRetention`: runs `PurgeConversations` every hour |
| `src/agent_runtime/application/agent/activity_tracker.py`, `adapter/inbound/telemetry/` | `ActivityTracker` (the turns running and the tasks handed to each peer), read by `GetActivity` and by `ActivityGauges`, its OpenTelemetry gauges |
| `src/bootstrap/` | Settings, the agent definition (`configuration/agent_definition.py`, read with pycraftcore's `OmegaTreeReader`), the wiring (`di/`), the container, `create_agent_application`, which Granian calls, and `application/application_metadata.py` (name, version and authors, read from the installed package) |
| `agents/` | One folder per agent (see [Agents](#agents)) |
| `src/bootstrap/di/` | One wiring class per kind, each given what it needs: `ToolsDI` (MCP tools and peers, with the agent's own token), `LlmGatewayDI` (the gateway's connection, the turn defaults and `ChatModels`), `StorageDI` (in PostgreSQL: the conversation checkpointer, memory and transcripts, and the A2A task database; a `StorageUnavailableException` stops the boot when it can't be reached), `WorkflowDI` (steps and graph), `A2aDI` (card, request handler, task store, event stream, cleanup). `AgentDI` composes them, builds the token verifier (`JwksTokenVerifier`) and the agent's own token provider (`ClientCredentialsTokenProvider`, both from `pycraftcore.oidc`), and builds the use cases |
| `src/bootstrap/application/fastapi/` | The API: `router/` (the agent, conversation and activity routes under `/v1`; the A2A card route and the SDK's JSON-RPC route; `token_identity.py`, the caller's `sub` as `CurrentOwner`), `schema/` (request and response bodies, pydantic), `fastapi_api.py` (the app, built with `pycraftcore.web_fastapi`, guarded by pycraftcore's `BearerTokenMiddleware`, traced with the OpenTelemetry FastAPI instrumentation) |
| `migrations/` | The SQL migrations, applied by `make migrate` and, in the homelab, by the chart's migrations job |
| `config/` | YAML configuration |
| `tests/` | Unit and scenario tests |

### A turn in the code

1. `BearerTokenMiddleware` has checked the token; the route passes its `sub` on as the request's owner. `StreamAgentController` checks with `OpenConversation` that the conversation is the owner's, starts `HandleMessage` in the background as a `RunningTurn` and returns the SSE response at once. When the client leaves, the web server cancels the response again and again while it closes; the controller stops the turn once and none of those cancels reach it, so the turn cleans up (its peers' tasks included). The admission slot is freed when the turn has ended, not when the response closed.
2. `HandleMessage` builds a `Turn` (the message, the model's budget, the user's options) and asks the `WorkflowRunner` to run it on the conversation `request_id`.
3. `LangGraphWorkflowRunner` loads the stored `Conversation` and runs the graph. Each node decodes the state, runs its step handler and saves the state; the checkpointer keeps the conversation between messages.
4. After each step, `TurnPolicy.next(step, turn)` picks the next one. Each node emits a `TurnEvent`, which `SsePresenter` turns into SSE frames.
5. `finish` settles the answer, then `Conversation.close` settles the plan the turn carried out (paused again when `Turn.is_resumable`, otherwise done) and appends the exchange to the history; a plan stays pending until then, so an interrupted run leaves it as it was; `summarize` compacts it when it grows past half the context.

### The routing table

`domain/workflow/turn_policy.py` is an ordered list of transitions: after a step, the first row whose condition holds wins. The table below is the full shape (every route allowed); an agent's `turns` keeps only its rows (see [Agents](#agents)), and a test checks every shape leaves no step without a way out. The LangGraph edges are generated from it, and `test_agent_graph.py` checks they match. What each route means for a user: [How it answers](#how-it-answers).

| After | Condition | Next |
|---|---|---|
| understand | `needs_plan` (task, plan revision, or no intent) | plan |
| understand | `is_ambiguous` | clarify |
| understand | always (direct, rework, plan approval or rejection) | act |
| plan | `has_approved_plan` (auto-approved, or a plan that needs no tool) | act |
| plan | always (the plan waits for approval, or none was written) | finish |
| clarify | always | finish |
| act | `asks_for_plan_without_one` | plan |
| act | `ran_out_of_steps` (tool calls or an open plan step, no steps left) | finish |
| act | `asks_for_tools` | run_tools |
| act | `leaves_plan_unfinished` (an approved plan has a step whose tool has not succeeded) | act |
| act | `is_plain_direct_answer` | finish |
| act | always | review |
| run_tools, feedback | always | act |
| review | `retry_allowed` | feedback |
| review | always | finish |
| finish | always | summarize |
| summarize | always | end |

With `guardrail: true` in the agent's `agent.yml`, `TurnPolicy(screen=True)` replaces the two `plan` rows: plan → screen (always), screen → act (`has_approved_plan`), screen → finish (always).

### Making changes

| To change | Edit |
|---|---|
| When a step follows another | `TurnPolicy` (and a condition in `conditions.py`); the graph follows |
| What a step does | Its handler in `application/step/` |
| What a model is told | `adapter/outbound/llm/langchain/prompts/` |
| What the client sees for a step | `adapter/inbound/web/stream/sse_presenter.py` |
| Which task state an outcome gives | `TaskState.of` in `domain/a2a/task_state.py` |
| What an A2A client sees for a task update | `adapter/inbound/a2a/a2a_task_presenter.py` |
| What the agent card says | `AgentProfile` in `domain/a2a/agent_profile.py` |
| A LangGraph-only feature for one step (interrupt, subgraph) | Override `work` in that step's node in `adapter/outbound/langgraph/node/` |
| A new request option | `AgentRequestSchema` (`bootstrap/application/fastapi/schema/`) → `AgentRequest` → `TurnOptions`, read in the domain |
| A new route | A function in a router of `bootstrap/application/fastapi/router/`, listed in `fastapi_api.py`. A service it needs comes in as a provider (`Callable[[], Service]`) given by the container in `create_agent_application`. A path under `/v1` needs a token; `CurrentOwner` gives it the caller |
| A new step | A `Step` value, a handler in `application/step/`, a node class in `langgraph/node/` listed in `NODE_TYPES`, the handler in `WorkflowDI.steps`, and its rows in `TurnPolicy` |
| A new model role | A LangChain adapter behind the step's port, given `ChatModels` in `WorkflowDI`, that calls `for_model(turn.model)` |
| A new source of tools | A connector in `connector/mcp.yml` (see [More MCP servers](#configure-it)); a non-MCP source is a new adapter behind the `ToolCatalog` and `ToolExecutor` ports |

### Tests and checks

```bash
make check        # ruff + import contracts + ty + pytest
make imports      # the import-linter contracts in .importlinter
make test         # unit and scenario tests: never calls a model
make lint / make format / make typecheck
```

`tests/agent_runtime/scenarios/` runs whole turns on two runners, LangGraph and a plain in-memory loop over the same steps and policy, and requires the same answers, events and stored conversation from both. Scripted models make every route reachable, including the rare ones (a review rejection, a plan request from act, running out of steps).

Pre-commit hooks:

```bash
make hooks        # uv run pre-commit install --hook-type pre-commit --hook-type pre-push
```

### Evaluating the agent

The evaluation lives in its own repository, [agent-evaluation](https://github.com/s-toufik/agent-evaluation): it tests a **running** agent from the outside, over `/v1/api2a`, the endpoint a client uses, and grades the answers with a judge model. Start the toolbox and the agent, point its control panel at the agent, and run `make evaluate` there.

### Deploying

`make image` (`docker build -f devops/docker/Dockerfile -t agent-runtime:local .`) builds `agent-runtime:local`. The image listens on port 8000, reads its configuration from `/app/config`, keeps the migrations in `/app/migrations`, and takes the [environment variables](#configure-it) above.

On the homelab it runs as a Helm release of the `app` chart: [`devops/helm/values.yml`](devops/helm/values.yml) is how it runs there (env variables, port, resources, and `migrations`, the job that runs `pycraftcore-migrate /app/migrations` before each install or upgrade). homelab-infra's apps registry adds each agent's own choices:

| Registry key | Gives the agent |
|---|---|
| `values.env.AGENT` | Which agent it is |
| `path`, `role` | Where the portal serves it (`APP_ROOT_PATH`) and the role its callers need (`APP_REQUIRED_ROLE`, `agent:<name>`) |
| `database: true` | Its own PostgreSQL database and user (`DATABASE_*`, `DATABASE_URL`) |
| `client.roles` | Its Keycloak client (`OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`) with the roles it calls with: `tool:use`, `agent:<peer>` |
| `secrets: llm-client` | Its key to the LLM gateway (`LLM_GATEWAY_API_KEY`) |

The `app` chart sets what every app shares: the realm (`OIDC_ISSUER`, `OIDC_JWKS_URL`, `OIDC_TOKEN_URL`, `OIDC_AUDIENCE`) and the OTLP endpoint (`OTEL_EXPORTER_OTLP_ENDPOINT`).

**More than one replica.** An agent can run as several replicas behind one Service. They share its database, so any replica continues a conversation, lists and deletes it, and answers `GetTask`, `ListTasks`, `CancelTask` and `SubscribeToTask`. Each replica counts only its own turns and streams: `MAX_CONCURRENT_STREAMS`, `GET /v1/activity` and the activity gauges are per replica. A cancel that reaches another replica takes effect when the replica running the task saves its next update: at most one model call or one tool call later.

#### Git flow: what each branch and tag publishes

```text
 feature/…  ──PR──►  develop  ──PR──►  main
                        │                  │
                        └─ tag             └─ tag vX.Y.Z               a release
                           vX.Y.Z-rc.N        image toufik142/agent-runtime:X.Y.Z and :latest
                           image :X.Y.Z-rc.N  chart oci://ghcr.io/s-toufik/charts/agent-runtime:X.Y.Z
                           and :dev           deployed once homelab-infra's versions.yaml says X.Y.Z
                           (never deployed)
```

| Event | CI ([`.github/workflows/cicd.yml`](.github/workflows/cicd.yml)) | Publishes | On the homelab |
|---|---|---|---|
| Pull request to `develop` or `main` | LINT, TYPECHECK, TEST, BUILD | nothing | nothing changes |
| Push to `develop` or `main` | the same | nothing | nothing changes |
| Tag `vX.Y.Z-rc.N` on a commit only on `develop` | the same + RELEASE TARGET + PUBLISH | image `:X.Y.Z-rc.N` and `:dev` | nothing changes |
| Tag `vX.Y.Z` on a commit of `main` | the same + RELEASE TARGET + PUBLISH + CHART | image `:X.Y.Z` and `:latest`, chart `agent-runtime:X.Y.Z` | nothing yet: deployed once homelab-infra asks for `X.Y.Z` |

- Only tags publish: `:dev` is the last pre-release, `:latest` the last release. Only tags on `main` reach the homelab; to try a pre-release there, homelab-infra's Q&A, *How do I deploy a dev image of the agent?*
- RELEASE TARGET finds the branch the tag is on, the same job in every repository with this pipeline (pycraftcore and homelab-ui too). A commit on both branches counts as `main`. It refuses a tag on neither branch, a pre-release on `main` and a final version only on `develop`, and then nothing is published.

#### What is deployed

The homelab runs the version in homelab-infra's [`environments/versions.yaml`](https://github.com/s-toufik/homelab-infra/blob/develop/environments/versions.yaml), `apps.agentRuntime`. On the server:

```bash
helm -n homelab list --filter '^agent-runtime$'      # CHART agent-runtime-X.Y.Z, APP VERSION X.Y.Z
kubectl -n homelab get deploy agent-runtime -o jsonpath='{.spec.template.spec.containers[0].image}'; echo
```

#### Release a version

1. Merge `develop` into `main` (pull request); CI is green.
2. Tag `main`:
   ```bash
   git switch main && git pull
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
3. **Actions**: PUBLISH and CHART are green.
4. In homelab-infra: `apps.agentRuntime: X.Y.Z` in `environments/versions.yaml`, commit, push.
5. On the server, in homelab-infra: `git pull`, `make diff G=apps`, `make apply G=apps` (raw: `helmfile -l group=apps apply`): every agent, `agent-<name>`, gets the new version.
6. Check: the `helm list` above shows `X.Y.Z` for each `agent-<name>`; `make logs R=agent-supervisor`.

Roll back: set the previous version in `versions.yaml` and `make apply G=apps`, or right away, one agent at a time, `make rollback R=agent-<name>` (raw: `helm -n homelab rollback agent-<name>`). The step-by-step version is homelab-infra's DevOps guide, **Release an app** and **Roll back**.

It is served by [Granian](https://github.com/emmett-framework/granian), configured with `GRANIAN_*` variables in `devops/docker/Dockerfile`. Set any other Granian option the same way in your deployment, without rebuilding:

| Variable | Effect |
|---|---|
| `GRANIAN_WORKERS=2` | Two worker processes, each with its own app and container |
| `GRANIAN_WORKERS_MAX_RSS=1024` | Restarts a worker that grows above 1 GiB |

Granian's own start and stop lines keep Granian's format; everything the worker logs uses the service's format.
