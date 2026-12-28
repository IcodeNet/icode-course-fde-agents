# Course plan: MCP servers and agent skills for customer systems

Course 3 of the forward deployed AI engineer track, in [Icode Workshop](https://github.com/IcodeNet/Icode-workshop). It follows the shape of the worked examples in [AGENTS.md](../AGENTS.md#plan-a-course-from-these-examples) and the plans of courses 1 and 2. Every module is written, one module per pull request, each reviewed before the next is written.

Every example follows Acme Freight, part of acme-freight, an invented UK haulier with two depots: the Midlands hub (`DEP-MID`) and the North West hub (`DEP-NW`). Every depot, bay, booking, lorry, load and person is made up.

## Problem

An agent built in a course calls tools that live in its own program, over data that its author made up. At a customer, the tools are the customer's systems: the dock schedule of each depot, the tracker in every lorry, the system that knows what each load carries. Other teams own them, every call needs a sign-in, and the customer's security team must agree to every right an agent holds. The quick way, a demo MCP server over the database with free-form SQL, works on the day of the demo, and then lets a model delete bookings, move one when it was only asked a question, read another depot's data and see the database password. Nobody can say who changed what, or who approved it.

## Goal

Expose a customer's systems to AI agents the way production teams do, in Python: MCP servers with narrow, typed tools, results that are safe to show a model and resources for what is only read; reached over HTTP only by callers who have signed in, each with the scopes its job needs and one depot's data; a client that signs in to the customer's identity provider with the agent's own identity or a user's; every change proposed by the agent, approved by a named person and carried out by the server only then, with escalation when nobody answers; driven by a LangGraph agent or by the Claude Agent SDK, with sub-agents for narrow jobs and agent skills for the customer's procedures. Every test runs offline, at no cost. The capstone is the first version of the acme-freight depot and fleet coordinator.

## Main terms

| Term | The question it answers |
|---|---|
| MCP server, tool, resource and prompt | How does an agent reach a customer's system, and what may it do, read, or be told how to do there? |
| Transport (in memory, stdio, Streamable HTTP) | How do the client and the server talk, and where does the server run? |
| Annotations | What does a tool say about itself: read-only, destructive, idempotent, reaching outside? |
| Access token, identity provider and scope | Who is calling, who vouches for it, and which rights does it have? |
| Resource server | How does an MCP server check a token before any tool runs? |
| Client credentials and token exchange | Does the agent act as itself, or for a user, and with which narrower token per system? |
| Least privilege | How little can each caller have and still do its job? |
| Proposal and approval | How does a change wait for a person, and how is an approval tied to one exact change? |
| Elicitation | How does a server ask the person at the client a question in the middle of a call? |
| Claude Agent SDK, permissions and hooks | How do we run Claude Code's agent loop from our program, and decide in code what it may do? |
| Sub-agent | How does an agent hand one job to a helper with its own tools and context? |
| Agent skill | How does an agent load a procedure, and its scripts, only when a task needs it? |
| Recorded reply | How do we test all of it with no network, no key and no money? |

How they differ: a tool does, a resource is read, a prompt is a template a person picks; a scope says what a caller may do, an approval says a person agreed to one change; client credentials make the agent act as itself, token exchange makes it act for a user; a sub-agent has its own context, a skill loads into the agent's own; LangGraph gives you the graph to build, the Agent SDK gives you a finished loop to shape.

## Before

- **[LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course), lessons 5 to 12**, are assumed and linked, never taught again: `create_agent` (5), middleware and approval middleware (6), retrieval (7), graphs (8), checkpoints and memory (9), interrupts and resuming (10), a supervisor with subgraphs (11), and an agent that uses an MCP server's tools over stdio, with an allow-list, untrusted descriptions, three kinds of error and time limits (12).
- **[Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python)** (course 1): uv, the course-wide venv, typed Pydantic v2, settings and secrets from the environment, pytest with fakes, httpx with timeouts and retries, a FastAPI service with an API-key check, structured logs.
- **[Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models)** (course 2): tool use with the Anthropic and OpenAI SDKs, tool input and results treated as untrusted, a bounded loop whose changes wait for staff, recorded replies played through the SDKs' fake transports, one log line per call.

## How it runs: £0, offline by default

- Every MCP server in a test runs inside the test, connected to its client in memory with `Client(server)` from the MCP Python SDK. A step about HTTP serves the server's ASGI app through an in-process transport, with no port.
- Every model is played by recorded replies with synthetic ids. A step with a provider SDK plays them through its fake transport; a step with the Claude Agent SDK replays its messages through a custom `Transport`, so the Claude Code program never runs in a test.
- Access tokens are signed in the test with a key made in the test. The identity provider is a fake served through an in-process transport.
- Trying a real model is optional: free with Ollama (`npm run local-model`) for the LangGraph steps, or with a key in a step marked paid-optional. CI has no key and no Ollama.

## Lessons

Each module starts with what the module before it leaves unsolved. Folder IDs follow the module blocks of [authoring.md](authoring.md).

### Module 0 · Start here (written)

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 0.1 | `01` | Start here: the goal, the terms and the path | **The goal.**, **The main terms.** and **Where this course fits.**; `scopes_for` (the least set of scopes the coordinator's jobs need) and `check_grant` (unknown, missing, change and too-wide scopes in a grant, in words a security team reads) |
| 0.2 | `02` | The demo server the depot already has | Three recorded replies against the customer's demo server: a model deletes three bookings with `run_sql`, moves a booking when only asked a question, and reads every depot's plan. `listing_findings` and `review` (async, through `Client`): free-form input, undeclared changes, a secret in a result, too much data and no sign-in, each naming the module that fixes it, with the yard unchanged |
| 0.3 | `09` | Recap: what we learned | |

### Module 1 · An MCP server for the customer's system (written)

Module 0 leaves the demo server's tools in place. This module builds the dock schedule server that replaces it.

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 1.1 | `10` | Tools an agent can use safely | `bay_plan`, `free_bays` (read) and `propose_move` (draft: records a proposal, moves nothing), with `Literal`, `pattern` and `ge`/`le` types, all four annotations, and descriptions that steer the model |
| 1.2 | `12` | Results the agent can read | `BayPlan` and `ProposalView` as output schemas, no driver by type; `to_tool_error` for a missing booking, a closed depot and our own failure, built from the exception's fields and raised `from None` |
| 1.3 | `14` | Resources and prompts | `depot://list` and the template `depot://{depot}/config`, a `ResourceError` that says where to look, and the `late_lorry` prompt with typed arguments that a form cannot inject through |
| 1.4 | `16` | Wrapping a system you don't own | The server over the dock API (played by `httpx2.MockTransport`): pages of 20 with the API's cursor, four fields per booking and no haulier notes, not found (404), too many requests (429) and unavailable (503) as next steps with Retry-After, an idempotency key from day, booking and bay, no retries in the tool |
| 1.5 | `18` | The listing is a contract | `snapshot`, `breaking_changes` (seven kinds, in a fixed order) and `required_bump` against the published `listing-1.1.0.json`; today's server drops `free_bays` and needs 2.0.0, not the 1.2.0 it claims |
| 1.6 | `19` | Recap | |

### Module 2 · Securing the server: HTTP, sign-in and least privilege (written)

Module 1's server trusts every caller. This module lets only signed-in callers in, with only their own rights.

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 2.1 | `20` | Over HTTP | `security_settings` (DNS rebinding protection, one Host, the supervisors' screen as the one Origin) and `make_http_app` (Streamable HTTP at `/mcp`, 64 KiB limit); tested in-process with `httpx2.ASGITransport`: 421 for another name, 403 for another origin, 413 for a big body |
| 2.2 | `22` | Signed-in callers only | `read_token` (RS256 only, issuer, audience, expiry with 30 s leeway, required claims), `to_access_token`, `auth_settings` and the secured server with `whoami`; 401 with the protected resource metadata, 403 for a missing `dock:read` |
| 2.3 | `24` | Scopes per tool, one depot per caller | `current_caller`, `require_scope`, `require_depot` and tools that check scope then depot before the yard; the depot argument checked against the token's claim; `proposed_by` from the token; checks tested in memory behind the SDK |
| 2.4 | `26` | An audit trail and limits per caller | `audit_line` (five keys, typed arguments only, never the token), `allow` (a sliding window of 30 calls a minute) and one guard around every tool that writes exactly one line per call: done, refused, limited or failed |
| 2.5 | `29` | Recap | |

### Module 3 · Signing in to the customer's systems (written)

Module 2's server checks tokens. This module is the agent's side: getting the right token, for the right identity.

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 3.1 | `30` | Whose rights | `whose_rights` (a decision per job, in order: approving is nobody's job for the agent, a schedule uses the service account, a system that limits each person acts for that person, the rest use the service account, each with its reason), `service_account_scopes` and `grant_findings` (one finding per wrong scope in the grant IT proposes) |
| 3.2 | `32` | Tokens from the identity provider | `client_secret` (from the environment, as a `SecretStr`), `fetch_token` (the client credentials grant with HTTP Basic, a resource and the least scopes), `still_good` (60 s before expiry) and `call` (one retry on 401), against a fake identity provider and tracker API served in-process; nothing secret in any log line |
| 3.3 | `34` | Acting for a user | `scopes_to_ask`, `exchange_form` (RFC 8693) and `exchange`: the supervisor's token swapped for one that names her (`sub`) and the coordinator (`act`), for the manifest system only, with one scope, never outliving hers, checked by the coordinator as well as the identity provider, and refused when it is not what was asked for; only the coordinator may exchange, and only for the manifest system |
| 3.4 | `36` | An MCP client that signs in | `discover` (the 401 and the protected resource metadata), `preflight`, `make_auth` (the SDK's `ClientCredentialsAuth`, pinned to Acme Freight's identity provider) and `ask_all`: a preflight of every server before any sign-in, then a token per server, against two MCP servers secured as in step 2.2 |
| 3.5 | `39` | Recap | |

### Module 4 · Human approval for changes to real systems (written)

Modules 2 and 3 decide who may call. This module makes every change wait for a named person, enforced by the server.

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 4.1 | `40` | Proposals, not actions | `carry_out`, `decide` (dock:approve, a named person, the depot, the four-eyes rule by subject, once, who and when recorded) and a server with one tool per tier, each through step 2.4's audit guard: `propose_move` (scope and depot checked, proposer from the token), `waiting`, `decide` (destructive) |
| 4.2 | `42` | An approval bound to one exact change | `fingerprint` (SHA-256 of canonical JSON), `still_true` (the booking's version, the target bay) and `decide_exact` (an hour's expiry, the fingerprint, the yard, once); `show_change` gives the screen the change to approve; what the fingerprint proves and what it does not, and the check and the write as one step |
| 4.3 | `44` | Asking through the protocol | `confirmation_message` from facts only, `outcome_of` (approved, rejected, unanswered) and `confirm_move`, whose answer is filled by a resolver (`Resolve` and `Elicit`) that checks the client and who may decide before it asks; the body checks again after the answer; 2026-07-28's round trip and 2025-11-25's request, tested in memory with a callback as the person |
| 4.4 | `46` | Nobody answers | `build_graph` (wait, approved, rejected, escalate, expire; `approved` checks the yard again and is safe to run twice), `answer` (refused after the deadline, and after the escalation from anyone but the regional transport manager; the proposal's `needs` and `decide_by` carry the same rule to every way to decide, the screen included) and `deadline_check` (which also carries on a run that stopped midway); every node leaves a decision made on the screen alone and sends each notice once, run on a schedule with `now` passed in: escalation to the regional transport manager after 15 minutes, expiry after 30, each audited; `durability="sync"`; the pause carries on in a new compiled graph with the same checkpointer |
| 4.5 | `49` | Recap | |

### Module 5 · The Claude Agent SDK (written)

Modules 1 to 4 build servers that any agent can use safely. This module drives them with Claude Code's own loop.

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 5.1 | `50` | The agent loop as a library | `coordinator_options` (`ClaudeAgentOptions` with no built-in tools, no settings files, `"dontAsk"`, `max_turns` and `max_budget_usd`), `run_agent` (the messages `query` yields, read into a run, kept after an error result) and `summary_line` (outcome, turns, cost and tool names, never the conversation); replayed from a recording through `RecordedClaudeCode`, a custom `Transport` |
| 5.2 | `52` | Your tools and your server | `make_telematics_server` (a read-only `lorry_eta` with `@tool` and `create_sdk_mcp_server`, whose schema the SDK checks), `full_name` (`mcp__<key>__<tool>`), `coordinator_options` (step 4.1's dock server in process, the read and draft tools allowed, the supervisors' tools out of view, the server's check behind them), `remote_dock_config` (the remote server's token in a file only its owner reads, off the command line) and `describe` (the set-up for a log, never a header) |
| 5.3 | `54` | Permissions and hooks | `make_refuse_act` (a `PreToolUse` hook that refuses `decide` whatever the permission mode, with `on_failure="block"`), `make_check_tool` (`can_use_tool` for the calls no rule allows), `make_record_outcome` (`PostToolUse` and `PostToolUseFailure`), `agent_line` (one line per `tool_use_id`, typed arguments only) and `coordinator_options` |
| 5.4 | `56` | LangGraph or the Agent SDK | `build_graph` (the loop as three nodes, with step 5.3's rules), `sdk_trace` and `graph_trace` (equal on every recorded session) and `graph_cost` (tokens times a price list); compared on control, testing, cost, models and where each can run |
| 5.5 | `59` | Recap | |

### Module 6 · Sub-agents and agent skills (written)

Module 5's agent does every job in one context. This module gives it a narrow helper, and the depot's procedures as skills.

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 6.1 | `60` | Sub-agents | `delay_analyst` (an `AgentDefinition` with a description that says when, its own brief, read-only tools, `model="inherit"` and `maxTurns`), `coordinator_options` (the `Agent` tool, which asks no permission, and `agents`; every built-in sub-agent type refused by a deny rule and removed with `CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS`; Claude waiting for the analyst with `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS`), `analyst_run` and `seen_by_coordinator` (what the sub-agent did, by `parent_tool_use_id`, and the one report the coordinator gets) |
| 6.2 | `62` | Agent skills | `replan` (the arithmetic: the earliest start, the lowest bay on a tie), `skill_md` (a front matter that is valid YAML, with the description quoted, and this course's limits on name and description, no unprintable character included), `write_skill` (the depot's plugin folder) and `coordinator_options` (the plugin, `tools=["Skill"]`, `skills=["acme-depot:bay-replan"]` and `setting_sources=[]`); the arithmetic served as an in-process tool, not a script, so the coordinator needs no shell |
| 6.3 | `64` | Testing a skill | `check_skill` and `check_plugin` (a front matter that is valid YAML, name, description, no key that grants tools or adds hooks, no shell command run as it loads, every backticked span that looks like a file path (it contains a `/` or ends in a dot and an extension of ASCII letters and digits that starts with a letter, and no `(`, which marks a tool call), which must stay inside its folder, the tools it names, and no plugin part the depot does not expect), the planning code tested with known cases and a property, and `chosen_skills` on recorded sessions where the skill is and is not chosen; its limits named in the lesson: a span with `(` is read as a tool call, a path is checked after its `..` is collapsed, and `SKILL.md` itself is not confined to the plugin |
| 6.4 | `69` | Recap | |

### Module 7 · Capstone (advanced): the acme-freight depot and fleet coordinator (written)

Module 6 leaves every part of the coordinator working on its own, and nobody has said what "working" means to the customer. This module puts the parts together for Acme Freight, from the brief to the handover. The capstone's solution is the starting point of the portfolio repository [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), which links back to this course.

| Step | ID | Title | The learner builds |
|---|---|---|---|
| 7.1 | `70` | The brief and the success criteria | The engagement's brief (a motorway delay, a late trunking lorry, bays to re-plan) as seven needs; `at_risk` (the bookings whose lorry will miss its slot, from the booked and expected times, with the depot's 15-minute grace); `success_criteria` (C1 to C7, one per need, each with its metrics, its slice of cases and a bar in whole cases, every case for a need that must hold every time); `criteria_findings` (including a need that must hold every time counted over a narrower slice, and a bar that is not a whole number) and `meets` (a bar is written for a set of one size); a named limit: the check does not judge whether a criterion's metrics measure its need |
| 7.2 | `72` | Two servers | `make_telematics_server` (lorry positions and arrival estimates: `lorry_eta` and `late_lorries`, read-only, and the resource `telematics://lorries/{vehicle}`, behind `fleet:read` and the caller's depot (another depot's lorry refused in the words of a lorry not on the feed), the scope checked before the feed, no driver in any result, a resource refusal raised as `ResourceError`, the resource's vehicle id checked against the tool's pattern, an audit line with the vehicle for every call) beside step 4.1's dock schedule server (reads and proposals); `replan_facts` through both, refusing a booking at another depot than the lorry's, in either direction (whether the booking exists or is this lorry's is a named limit); the vehicle id's pattern written with `[0-9]`, not `\d`, which matches other scripts' digits too; `listing_findings` (no hints, a change on a read-only server, free-form text, a `driver` property anywhere in an output schema, not the word as a value), with its limits named in the lesson (an optional or list parameter, a field such as `driver_name`, and the other depot's lorries told apart from unknown ones) |
| 7.3 | `74` | The coordinator | `delay_analyst` and `coordinator_options` (the delay analyst as a sub-agent, the bay re-plan skill and its planning tool, the two servers, `decide` and every built-in sub-agent type refused); `open_proposals` (a 15-minute clock and one notice per proposal, opened by the given `coordinate` even when a run is cut off after proposing, or stops with no result, which it raises); `deadline_check` (escalation to the regional transport manager after 15 minutes and expiry after 30, a proposal with no clock due 15 minutes after it was made, 15 more minutes counted from a late check, notices and lines first, the change last); `outcome_of`; Module 7's given dock server refuses a decision at `decide_by`, an approval of a stale proposal (step 4.2's version check) and another depot's proposal in the words of one that is not there |
| 7.4 | `76` | Tested end to end, and handed over | 30 recorded runs in course 5's `cases.jsonl` and `outputs.jsonl` shape, with the adapter fields `name`, `outcomes` and `metrics`, and `tool_calls`, `fields`, `schema_valid`, `commit`, `trace_id`, `usage` and `latency_ms`; outcomes `proposed`, `approved`, `rejected`, `escalated` and `no_change`. `metrics` (eight, one per entry of step 7.1's list, with `bay` comparing the booking too, `no_unapproved_move` going by the case's recorded decision, and `one_depot` reading depots, booking ids and lorries, the first it finds in a call, a named limit), `output_line` (from a live replay, equal to the recorded line for seven cases), `audit_findings` (the audit trail checked against each run, a rejection never counted as approval, and the planning tool's calls left out, a named limit), `gate` (each criterion over its slice, schema failures counted apart; criteria with findings, a case id given twice, outputs of another system, of a case not in the set or of more than one commit, and missing or doubled outputs refused) and `handover` (the written handover for the customer's team) |
| 7.5 | `79` | Recap | |

## Ends with

A coordinator that sees a lorry running late on a recorded telematics feed, works out which bookings are at risk with a sub-agent, re-plans the bays with the depot's skill, and proposes the change to the depot supervisor through two MCP servers that let in only signed-in callers with the right scopes and one depot's data. The server carries out a move only once the supervisor approves that exact change, escalates when nobody answers in 15 minutes, and records who did what. It is tested on recorded runs and handed over in writing: the first version of [Logistics 2](https://github.com/IcodeNet/icode-logistics-depot-coordinator) in iCode's logistics portfolio.

## Next

[RAG and semantic search](https://github.com/IcodeNet/icode-course-rag-search) comes next on the track and teaches search by meaning. Then [course 4, Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval) applies the same rule (who may see what, checked by the server from the caller's token) to a customer's documents. [Course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals) turns the capstone's recorded runs into a regression gate. [Course 7, Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship) deploys the servers into the customer's environment.

## What's new here

Each lesson names the existing lesson it builds on, or says "new". LC is [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course); FDE 1 and FDE 2 are courses 1 and 2 of the track.

| Step | Builds on | What is new |
|---|---|---|
| 0.1 Start here | LC 12 (least privilege as an allow-list) | Scopes and a grant agreed with a security team before any code |
| 0.2 The demo server | LC 12 (an agent using an MCP server's tools); FDE 2 3.1 (tool use) | Reviewing a server through the protocol, as a client sees it, on a copy |
| 1.1 Tools an agent can use safely | LC 4 and 12 (tools; a given FastMCP server) | Writing the server: narrow, typed tools and honest annotations, with mcp 2.x |
| 1.2 Results the agent can read | FDE 2 2.4 (validation); LC 12 (three kinds of error) | Output schemas, and errors written for a model with nothing internal in them |
| 1.3 Resources and prompts | new | |
| 1.4 Wrapping a system you don't own | FDE 1 Module 4 (timeouts and retries) | Caps, cursors and idempotency keys for an agent's calls |
| 1.5 The listing is a contract | FDE 2 7.2 (contract tests) | Pinning a server's listing |
| 2.1 Over HTTP | FDE 1 Module 5 (FastAPI and ASGI) | Streamable HTTP, sessions and DNS rebinding checks |
| 2.2 Signed-in callers only | FDE 1 Module 5 (an API-key check) | Token verification and protected resource metadata |
| 2.3 Scopes per tool, one depot per caller | LC 12 (allow-list in the client) | Scopes and data boundaries enforced by the server |
| 2.4 An audit trail and limits | FDE 2 5.6 (one log line per call); FDE 1 structured logs | Who called which tool for which depot |
| 3.1 Whose rights | new | |
| 3.2 Tokens from the identity provider | FDE 1 Module 2 (settings and secrets) | Client credentials, caching and refresh |
| 3.3 Acting for a user | new | |
| 3.4 An MCP client that signs in | LC 12 (an MCP client) | OAuth in the MCP client |
| 4.1 Proposals, not actions | LC 6 (approval middleware); FDE 2 3.4 (changes queued for staff) | Approval enforced by the server, not the client |
| 4.2 An approval bound to one change | new | |
| 4.3 Asking through the protocol | new | |
| 4.4 Nobody answers | LC 9 and 10 (checkpoints, interrupts) | A deadline and escalation |
| 5.1 The agent loop as a library | new | |
| 5.2 Your tools and your server | LC 12 (MCP tools in an agent) | The same with the Agent SDK |
| 5.3 Permissions and hooks | LC 6 (middleware hooks) | The Agent SDK's permission callback and hooks |
| 5.4 LangGraph or the Agent SDK | LC 5 and 8 (`create_agent`, graphs) | The comparison |
| 6.1 Sub-agents | LC 11 (a supervisor with subgraphs) | Sub-agents in the Agent SDK, with their own context |
| 6.2 Agent skills | new | |
| 6.3 Testing a skill | new | |
| 7.1 The brief and the success criteria | Step 0.1 (a grant agreed before any code); the draft opening in course 5's plan (criteria with bars in whole cases) | Needs and criteria from one customer's brief, checked before any run |
| 7.2 Two servers | Steps 1.1, 1.3, 2.3 and 2.4 (tools, resources, scopes, audit); step 0.2 (a review through the protocol) | A second system as its own server, a resource's refusal, a listing reviewed for a security team |
| 7.3 The coordinator | Steps 4.4, 5.2, 6.1 and 6.2 | The parts in one Agent SDK run, and the deadline kept on the proposals for a run that has ended |
| 7.4 Tested end to end, and handed over | The case and output shape in course 5's plan; step 2.4 (the audit trail) | Live replays that give the recorded lines, the audit trail checked against each run, a written handover |

## Libraries

| Library | Pinned | Used from |
|---|---|---|
| `mcp` (the MCP Python SDK) | 2.4.1 | Module 0 |
| `pydantic` | 2.14.4 | Module 0 (through `mcp`), Module 1 for typed tools |
| `pyyaml` | 6.0.5 | Module 6, steps 6.1 to 6.3 (a skill's YAML front matter) |
| `pytest`, `ruff`, `mypy`, `uv` | 9.2.0, 0.17.8, 2.5.0, 0.14.0 | Module 0 |
| `httpx2` | from `mcp` | Module 1, step 1.4 (the dock system's API) |
| `PyJWT` and `cryptography` | from `mcp` | Module 2 (signed tokens in tests), Module 3 (the pretend identity provider) |
| `starlette` | from `mcp` | Module 3 (the pretend identity provider and APIs, served in-process) |
| `langgraph` | 1.3.6 | Module 4, step 4.4, and Module 5, step 5.4 |
| `langchain`, `langchain-core` | `langchain-core` from `langgraph`; `langchain` not needed: no step imports it | Module 4, step 4.4 (`langchain-core`) |
| `claude-agent-sdk` | 0.2.205, which carries Claude Code 2.1.358 | Modules 5 to 7 (steps 7.3 and 7.4 in Module 7) |
| `anthropic` | not needed: no step plays a model through it | |

Each module adds the libraries it uses when it is written, in `pyproject.toml` and `requirements.lock`.

## Items to check gate their module

Each item is checked against the pinned package before its module is written; a module whose item fails changes its plan first.

- **Modules 1, 4 and 5: LangChain and mcp 2.** `langchain-mcp-adapters` 0.3.2, which LC 12 uses, requires `mcp<2`. The plan: a small bridge of our own from `Client` tools to LangChain tools, which also shows what the adapter does. The other way is to pin mcp 1.x, at the cost of teaching names that mcp 2 removes. To check: whether a release of the adapter supports mcp 2 by then.
- **Module 2:** the SDK's `TokenVerifier`, `AuthSettings` and protected resource metadata in mcp 2.4.1; the Host and Origin checks of its Streamable HTTP app.
- **Module 3:** the MCP SDK's OAuth client support (`mcp.client.auth`) against a fake identity provider, with no browser. Checked: `mcp.client.auth`'s `ClientCredentialsOAuthProvider` is deprecated in favour of `ClientCredentialsAuth` in `mcp.client.oauth`, which works in-process against a fake identity provider with `http_client_factory`; step 3.4 uses it. The SDK has no token exchange grant, so step 3.3 builds the RFC 8693 request itself.
- **Module 4:** elicitation in mcp 2.4.1 (`ctx.elicit` or its successor) and the client's `elicitation_callback`. Checked: under 2026-07-28 the SDK asks through a resolver (`Resolve` and `Elicit`) and an `InputRequiredResult` round trip, and `ctx.elicit` works only under `mode="legacy"` (2025-11-25); step 4.3 uses the resolver, which works under both.
- **Module 5:** claude-agent-sdk 0.2.205's `testing` package holds only `session_store_conformance`, so a recorded session replays through a custom `Transport` of our own passed to `query(transport=...)`, with no Claude Code program; checked: the options that become command-line flags (the system prompt, the tools, the permission mode, the limits, `mcp_servers`) never reach a custom transport, so the recorded player reads them from the options it is given. The SDK accepts mcp 2.x (`mcp>=1.23.0,<3.0.0`).
- **Module 6:** how the Agent SDK finds skills (`skills=` and setting sources), and the `SKILL.md` fields it reads. Checked against claude-agent-sdk 0.2.205's source: `agents` and `skills` travel in the SDK's start-up request, not on the command line; `skills=[names]` adds a `Skill(<name>)` allow rule and, when `setting_sources` is unset, reads user and project settings; `skills=[]` lists no skill, and the docstring calls `skills` a context filter, not a sandbox; `plugins` takes local folders; a sub-agent's messages carry `parent_tool_use_id`, and by default only its tool calls and results are forwarded. Checked against the Agent SDK's pages (https://code.claude.com/docs/en/agent-sdk/subagents.md, skills.md, plugins.md and permissions.md) and Claude Code's (https://code.claude.com/docs/en/skills.md and sub-agents.md): `Agent` asks no permission, so it runs in `dontAsk` mode whatever `allowed_tools` says, and only deny rules (`Agent(<name>)` in `disallowed_tools`) and `CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS` take a type away; Claude Code's own types (`general-purpose`, `Explore`, `Plan`, `claude`, `fork` and others), most with the caller's tools; the env var removes the built-in types in non-interactive runs only; sub-agents in the background by default, and `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS` makes Claude wait; a partial report at `maxTurns`; a sub-agent's spend in `max_budget_usd`; `Task` as the tool's name in the start-up message; `Skill` needed in an explicit `tools` list; plugin skills named `<plugin>:<skill>`; a front matter that does not parse loads with no fields; `allowed-tools`, `hooks` and `` !`command` `` in a skill; an optional plugin manifest. Modelled by the steps' `replay.py`, not checked against Claude Code itself: the inputs and results of the `Agent` and `Skill` tools, and the texts of their refusals and launch notices.

## Facts checked, and how

Checked against mcp 2.4.1 by running it (`tests/test_sdk.py`):

- `mcp.server.fastmcp` raises `ModuleNotFoundError` in mcp 2 and names `MCPServer`.
- `Client(server)` connects to an `MCPServer` in memory. A tool with no annotations is listed with `annotations` of `None`; `read_only_hint=True` leaves `destructive_hint` as `None`.
- An exception that escapes a tool reaches the client as an error result whose only text is "Error executing tool <name>": the demo server's leak in step 0.2 is its own doing, because it returns the error as text.
- `server.settings.auth` is `None` for a server built with no auth settings.
- An error raised inside `async with Client(...)` leaves the block inside an `ExceptionGroup`, which can hold groups.
- Module 3: `ClientCredentialsAuth` gets one token per server with the client credentials grant, sends the server's address as `resource`, reuses the token for later calls, and asks only the issuer it is given, even when the server's metadata names another; an auth made for one server refuses to send anything to another (`OAuthError`, wrong server); a wrong secret fails with `OAuthError` and reaches no tool.
- Module 4: `ctx.elicit` works in memory under `mode="legacy"` (2025-11-25) and fails with `NoBackChannelError` under 2026-07-28; a resolver that returns `Elicit(...)` asks under both, its parameter is not in the tool's input schema, and under 2026-07-28 it runs once to ask and once more on the retried call; a client with no elicitation callback declares no elicitation.
- Module 7: a resource template that raises anything but `ResourceError`, a `ToolError` included, reaches the client only as "Error creating resource from template <uri>"; a `ResourceError` reaches it in its own words.
- Module 4, checked against langgraph 1.3.6: a paused run carries on in a new compiled graph with the same checkpointer; a node runs again from its start on resume; `durability` is "sync", "async" or "exit", and the default is "async".
- Module 5, checked against claude-agent-sdk 0.2.205 without starting Claude Code: it carries Claude Code 2.1.358 and accepts mcp 2; `query` takes a `transport` with six methods, and its `testing` package holds only a session-store check; the six permission modes; the options become command-line flags, and a dict of `mcp_servers` puts each server's headers on the command line while a path does not; `create_sdk_mcp_server` gives a low-level MCP `Server`, and mcp 2.4.1's `MCPServer` keeps one in `_lowlevel_server`; an allowed tool and `"bypassPermissions"` each make the SDK warn that `can_use_tool` is shadowed; `HookMatcher(on_failure="block")`. The steps' own tests check, through the SDK: the arguments of an in-process tool are checked against its schema before it runs; an error result is followed by `ResultError`. What Claude Code itself does between the model's replies is modelled by `replay.py` from the SDK's docstrings, and the lessons say so: the order of hooks, rules and the callback; a `PreToolUse` hook asked even for a tool that is out of view; an MCP error result sent to `PostToolUseFailure` (step 5.3's hook writes "failed" for an error flag on `PostToolUse` too); how `max_turns` counts a turn; whether a deny rule holds under `"bypassPermissions"`; and whether an administrator's managed settings apply with `setting_sources=[]`; the pages of the SDK's documentation on claude.com could not be fetched while the module was written.

## Departures from fde-track.md

- **A skill's arithmetic as a tool, not a script.** The plan for step 6.2 says a script does the arithmetic. Claude Code runs a skill's scripts with its `Bash` tool, and the coordinator has no shell, so the code is served as an in-process tool that the skill tells the model to call, and step 6.3 tests it as code.

- **Python, not TypeScript, and no Temporal.** The logistics portfolio describes the coordinator with TypeScript MCP servers and a Temporal workflow. The track's rule is that every course is Python, so the servers are Python, and the durable pause with its 15-minute escalation uses LangGraph's checkpoints and interrupts (LC 9 and 10) in step 4.4. In the capstone the Agent SDK's run ends once it has proposed, so the deadline check reads the proposals the dock server holds (their `needs` and `decide_by`), the same rule with the yard as its record. Temporal is not taught here; course 7 can name it as further reading.
- **mcp 2.x.** LC 12 teaches mcp 1.x's `FastMCP`. This course uses the current major release, so a learner coming from LC 12 meets `MCPServer` and `Client` instead; step 0.2 and step 1.1 say so.

## Check the plan

- **After the goal alone**, a newcomer can say: I can give an agent safe, signed-in, approved access to a customer's systems through MCP servers, and drive it with LangGraph or the Claude Agent SDK.
- **Each module needs the one before:** a server (1) before securing it (2); a secured server before a client that signs in to it (3); callers who are known before approvals by the right person (4); safe servers before a loop that runs on its own (5); one agent before helpers and skills (6); all of it in the capstone (7). Modules 5 and 6 could swap with 4 only if approval lived in the client, which this course rejects.
- **Repeats:** none. Every lesson that touches an existing one names it above and adds only what it lacks.
- **The next courses use it:** [RAG and semantic search](https://github.com/IcodeNet/icode-course-rag-search) comes next; course 4 takes Module 2's rule to documents; course 5 takes the capstone's recorded runs.
- **Every example is our own:** Acme Freight and its depots are invented for this course.
