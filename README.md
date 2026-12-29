# MCP servers and agent skills for customer systems

An agent on a laptop calls tools that live in its own program, over data you made up. At a customer, the tools are the customer's own systems: other teams own them, every call needs a sign-in, and a wrong change moves a real lorry to a real bay. This course teaches the work of a forward deployed engineer between an agent and those systems: what to expose, to whom, with which rights, and with which person approving each change.

**The goal:** expose a customer's systems to AI agents the way production teams do, in Python: [MCP](https://modelcontextprotocol.io/docs/2026-07-28/getting-started/intro) servers (Model Context Protocol, the open standard for giving agents tools) with narrow, typed tools and results that are safe to show a model; reached over HTTP only by callers who have signed in, each with the scopes its job needs; every change proposed by the agent and approved by a named person; driven by a LangGraph agent or by the [Claude Agent SDK](https://pypi.org/project/claude-agent-sdk/), with sub-agents for narrow jobs and agent skills for the customer's procedures.

**What you build:** a review of the customer's demo server, then the depot's dock schedule server, secured and tested; a client that signs in to the customer's identity provider; approval that the server enforces, with escalation when nobody answers; and, in the capstone, the depot and fleet coordinator for Acme Freight: two MCP servers (lorry positions and the dock schedule), an agent with a delay-analysis sub-agent and a bay re-plan skill, a supervisor's approval before any booking moves with escalation after 15 minutes, 30 recorded runs measured against the customer's success criteria, and a written handover. It is the first version of [Logistics 2, icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator) in iCode's logistics portfolio.

**Why:** a depot moves lorries between bays by phone and spreadsheet, and an agent can help only if it can never make a change nobody approved. At the end you can show an employer or a customer MCP servers that are secured, approved and tested like production systems.

**Who it is for:** people who have finished [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) (its lessons 5 to 12: agents, middleware, persistence, human approval, supervisors and MCP tools) and [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python), or who already work that way. This course links to those lessons rather than teaching them again.

**Free and offline.** There is no account, no API key and no charge. In every test the MCP servers run inside the test, connected to their client in memory, and the model is played by recorded replies, so the tests run offline, give the same answer every time and cost nothing; CI never calls a provider. Trying a real model is optional: free with [Ollama](https://ollama.com/) on your own computer, or with your own key in a step marked **paid-optional**, read from the environment and never committed. Every example follows Acme Freight, part of acme-freight, an invented UK haulier with a Midlands hub and a North West hub: every depot, booking, lorry and person is made up. `npm run setup` installs the packages the lessons use into the course's own Python environment, at the versions pinned in [`pyproject.toml`](pyproject.toml) and [`requirements.lock`](requirements.lock).

Every lesson connects a concept, the theory with links to official sources, check questions with explained answers, and a coding task with tests, in [Icode Workshop](https://github.com/IcodeNet/Icode-workshop), the course engine. The plan of the whole course is [`docs/course-plan.md`](docs/course-plan.md).

## The lessons

| # | Lesson | The idea | You build | Status |
|---|---|---|---|---|
| 0.1 | Start here | The goal, the main terms and the path, and why the course needs no key | An access map: the least set of scopes the depot coordinator needs, and a check of the grant the customer's IT team made | Written |
| 0.2 | The demo server the depot already has | A model uses a customer's demo server exactly as offered: it deletes bookings, moves one when only asked a question, and reads another depot's plan | A review through the protocol that finds every problem and names the module that fixes it | Written |
| 0.3 | Recap | What Module 0 solved | | Written |
| 1.1 | Tools an agent can use safely | Narrow tools in tiers (read and draft), arguments typed so the schema carries the rule, honest annotations, descriptions that steer the model | The dock schedule server's three tools, in place of `run_sql` | Written |
| 1.2 | Results the agent can read | Output schemas and structured results; personal data kept out by the type; errors that say what to do next, with nothing internal | Structured `bay_plan` and `propose_move`, and three kinds of failure, three messages | Written |
| 1.3 | Resources and prompts | What the model calls, what the application reads, what a person picks; typed prompt arguments against prompt injection | Depot configuration as a resource template, and a late-lorry prompt | Written |
| 1.4 | Wrapping a system you don't own | Pages and a cursor, fields and outside text kept back, the API's answers turned into next steps, idempotency keys | The dock server over the dock system's HTTP API | Written |
| 1.5 | The listing is a contract | What a client depends on, which changes break it, and the version a release needs | A contract check that finds today's server dropping a field | Written |
| 1.6 | Recap | What Module 1 solved | | Written |
| 2.1 | Over HTTP | Streamable HTTP and sessions; the Host header against DNS rebinding, the Origin header against other web pages, a size limit; tested in-process | The dock server over HTTP, under its own name only | Written |
| 2.2 | Signed-in callers only | The server as a resource server: a JWT checked for signature, algorithm, issuer, audience, expiry and claims; 401 with where to sign in, 403 for a missing scope | A token verifier and the server's settings | Written |
| 2.3 | Scopes per tool, one depot per caller | Each tool checks its own scope and the depot in the token, before it looks at the yard; defence in depth | Tools that refuse clearly, and proposals that record who asked | Written |
| 2.4 | An audit trail and limits per caller | One line per call with its outcome, never the token or free text; a sliding-window rate limit per caller | One guard around every tool | Written |
| 2.5 | Recap | What Module 2 solved | | Written |
| 3.1 | Whose rights | The agent's own identity (a service account) or the user's, per job, with the reason a security team reads | A decision per job, and the findings in the grant IT proposes | Written |
| 3.2 | Tokens from the identity provider | The client credentials grant with the secret from the environment; a token cached until shortly before it expires and fetched again once on a 401; nothing secret in a log | `fetch_token`, `still_good` and `call`, against a fake identity provider | Written |
| 3.3 | Acting for a user | Token exchange (RFC 8693): the person's token in, a narrower token for one system out, naming the person and the agent; the client checks what comes back | `exchange`, which refuses a token that is not what it asked for | Written |
| 3.4 | An MCP client that signs in | Discovery from the server's 401 and its protected resource metadata; a preflight check before any secret is sent; a token per server with the MCP SDK's client credentials support | `ask_all`, which signs in to each server it trusts and to none it does not | Written |
| 3.5 | Recap | What Module 3 solved | | Written |
| 4.1 | Proposals, not actions | The act tier the safe way: the agent proposes, a named supervisor of the depot who did not propose decides, once, and the server carries it out | `decide`, behind `dock:approve` and the four-eyes rule | Written |
| 4.2 | An approval bound to one exact change | A fingerprint of the change with the booking's version; optimistic concurrency; expiry and single use | Approvals that fail when the yard has moved | Written |
| 4.3 | Asking through the protocol | MCP elicitation: a yes-or-no form from facts only, asked only of a person who may decide; a closed form is no answer | `confirm_move`, tested with a person played by a callback | Written |
| 4.4 | Nobody answers | A LangGraph pause per proposal with a deadline; a scheduled check that escalates after 15 minutes and expires after 30; a pause that survives a restart | `build_graph`, `answer` and `deadline_check` | Written |
| 4.5 | Recap | What Module 4 solved | | Written |
| 5.1 | The agent loop as a library | Claude Code's loop from Python: options with no built-in tools and no settings files, a turn limit and a budget, the messages a run yields, and one log line per run; tested by playing a recorded session through the SDK's own transport | `coordinator_options`, `run_agent` and `summary_line` | Written |
| 5.2 | Your tools and your server | An in-process tool with `@tool`, the depot's MCP server, tool names as the model sees them, only the read and draft tools allowed, and a remote server's token kept off the command line | The coordinator on the telematics feed and the dock server | Written |
| 5.3 | Permissions and hooks | `can_use_tool` and a `PreToolUse` hook that refuses the act tier whatever the permission mode and fails closed; the agent's own log from `PostToolUse` and `PostToolUseFailure` | The coordinator's rules in code, and one line per tool call | Written |
| 5.4 | LangGraph or the Agent SDK | The same task as a graph on the same recorded replies: the same calls and the same effect; control, testing, cost, models and where each runs | `build_graph`, two traces and a cost | Written |
| 5.5 | Recap | What Module 5 solved | | Written |
| 6.1 | Sub-agents | A narrow helper defined with `AgentDefinition`: when to use it, its own brief, read-only tools, its own turn limit and its own context; Claude Code's own sub-agents refused by rule; what it returns to the main agent, as data | A delay analyst, and what it did read from the messages | Written |
| 6.2 | Agent skills | A `SKILL.md` with a valid YAML front matter whose description says when to use it, in a plugin folder, turned on by its plugin-qualified name with no settings file read; the arithmetic in code served as a tool, not worked out by the model | The depot's bay re-plan skill and its planning tool | Written |
| 6.3 | Testing a skill | A check of every skill folder (valid YAML, name, description, no key that grants tools, no shell command, every backticked span that looks like a file path, inside its folder, and the tools it names) and of the plugin's parts, the code tested with known cases and a property, and recorded sessions of when the skill is chosen | `check_skill`, `check_plugin` and `chosen_skills` | Written |
| 6.4 | Recap | What Module 6 solved | | Written |
| 7.1 | The brief and the success criteria | The capstone starts from the customer's brief: needs a test can check, the bookings at risk from the booked and expected times, and success criteria with metrics, a slice of cases and a bar in whole cases, every case for what must never happen | `at_risk`, seven criteria and a check of them | Written |
| 7.2 | Two servers | A read-only telematics server beside the dock server, each with its own scope, depot check and audit line; the scope checked before the feed; a resource that reports a refusal in the same words; listings a security team can read | The telematics server, the facts for a re-plan through both, and `listing_findings` | Written |
| 7.3 | The coordinator | One Agent SDK coordinator with the delay analyst, the bay re-plan skill and its planning tool, signed in as itself; a 15-minute clock on each proposal; a deadline check that escalates to the regional transport manager, then expires | The coordinator's options, `open_proposals`, `deadline_check` and `outcome_of` | Written |
| 7.4 | Tested end to end, and handed over | 30 recorded runs in course 5's case and output shape, measured through the coordinator's adapter; live replays that give the recorded lines; the audit trail checked against each run; the criteria counted, with schema failures apart | `metrics`, `output_line`, `audit_findings`, `gate` and the written handover | Written |
| 7.5 | Recap | What Module 7 solved | | Written |

The # column is the step number that the workshop shows: the module, a dot, and the step's place in the module.

## Where this course fits

It is course 3 of the **forward deployed AI engineer** track. A forward deployed engineer works inside a customer's organisation: they find the problem, build a working AI system, take it into production and stay until the customer's team has adopted it.

1. [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python): the engineering under every AI system.
2. [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models): calling hosted models safely.
3. **This course:** giving agents safe access to a customer's systems. Its capstone builds the first version of the depot and fleet coordinator, [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), a project in iCode's logistics portfolio.
4. [Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval).
5. [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals).
6. [Data pipelines for AI](https://github.com/IcodeNet/icode-course-fde-data).
7. [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship).
8. [The field engagement capstone](https://github.com/IcodeNet/icode-course-fde-capstone).

On the track, [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) comes just before this course, and [RAG and semantic search](https://github.com/IcodeNet/icode-course-rag-search) comes after it, then course 4.

## What you need

- **Python 3.12 or later**, from [python.org](https://www.python.org/downloads/).
- **Node.js 22.13 or later**, with npm. You write Python; Node.js runs Icode Workshop.
- **Git.**
- **Optional: [Ollama](https://ollama.com/download)**, to try a real model for free. `npm run local-model` checks it and prepares the course's model. No test needs it.

## Start

```sh
git clone https://github.com/IcodeNet/icode-course-fde-agents.git
cd icode-course-fde-agents/course
npm run help     # shows the set-up step by step; it only looks, so run it whenever you are unsure
npm run setup    # installs the course engine and a private Python environment in course/.venv
npm run doctor   # checks the engine, Node.js, Python, the packages, and whether Ollama runs (optional)
npm start        # opens the workshop at http://127.0.0.1:5173
```

Run every `npm` command in the `course` folder. `npm run setup` installs the exact package versions from `requirements.lock` into a virtual environment, a private folder of Python packages, so nothing is installed system-wide. It then checks that the installed versions are the ones the lock pins (`icode/lock_check.py`); pip checks a package's hash, its fingerprint in the lock, only when it downloads it, so to reinstall everything from the lock, delete `course/.venv` and run `npm run setup` again. Run it again after you pull: each module adds the packages it uses.

Pick a lesson, edit **Your code**, then choose **Run tests**. Your work is saved in `course/.workshop/`, which git ignores. **Reset your code to the starter** brings the starter back and keeps a backup.

Each lesson has commands to run yourself, in the step's own folder:

```sh
cd course
source .venv/bin/activate                          # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/02          # the step's folder: 02 for step 0.2
python main.py
```

The folder is the step's ID; [`docs/authoring.md`](docs/authoring.md#reserved-ids) lists every ID with its step number.

### Run it in the cloud (GitHub Codespaces)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/IcodeNet/icode-course-fde-agents)

The dev container comes with Node.js 22, Python 3.12 and Git. When the codespace is created it runs `cd course && npm run setup`; each time a client attaches, the workshop starts and opens in a browser tab (port 5173). Keep the forwarded ports private, the default. A codespace runs under your own GitHub account and uses its monthly allowance ([how Codespaces use is measured](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)). Stop it when you take a break. Your progress in `course/.workshop/` lives in the codespace, not in git, so pushing does not save it, and deleting the codespace deletes your progress. Before you delete it, download that folder or copy the files you want to keep.

## Course commands

From `course/`:

| Command | What it does |
|---|---|
| `npm run help` | A set-up tutorial in the terminal: shows what is done, explains each step and gives the next command. It changes nothing |
| `npm run setup` | Installs the engine and the Python environment, with the MCP Python SDK, Pydantic, pytest, uv, ruff and mypy |
| `npm run doctor` | Checks the engine, Node.js, Python, the packages and the uv, ruff and mypy commands, and says whether Ollama runs |
| `npm run local-model` | Optional: checks Ollama, starts it, and downloads the course's free model, llama3.2. It installs no program itself |
| `npm start` | Starts the workshop |
| `npm run validate` | Checks the course structure and the check questions |
| `npm run typecheck` | mypy in strict mode on each solution's code, then `ruff check` and `ruff format --check` |
| `npm test` | Checks that every starter fails, every solution passes, and the learner journey works. Each step runs within its own time limit, the one a learner gets: 15 seconds, or the `testTimeoutSeconds` in its `lab.json` |
| `npm run test:tools` | Unit tests for the course's runner scripts, then the repository's own tests |
| `npm run test:browser` | The learner journey in the real workshop, in a headless browser (`npx playwright install chromium` once first) |
| `npm run certificate -- --name "Your name"` | Issues a certificate once every coding task passes |

The repository's own tests, in [`tests/`](tests/), check that the pins agree, that every step has the same tests and given files in its starter and solution, that no file holds anything that looks like a key, a token or a real password, that the MCP SDK behaves as the lessons say, and that each lesson's tests catch the bugs planted in copies of its solution.

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push and pull request: the link checker's unit tests and a JSON check of the manifests (`verify`), then set-up, the doctor, `typecheck`, the tooling and repository tests, `validate`, the engine acceptance and the browser acceptance (`course`). No step needs provider access, an API key or Ollama. Set-up and the browser install (`npx playwright install --with-deps chromium`) download packages, so they need the network; the tests after them do not. [`.github/workflows/links.yml`](.github/workflows/links.yml) checks external links in changed Markdown files on pull requests, and every link every night.

## Reporting a problem

In the workshop, the flag in each step header (**Report a problem with this step**) opens a new issue with the step and versions filled in. You can also open one from [Issues](https://github.com/IcodeNet/icode-course-fde-agents/issues/new/choose). Never include keys, tokens or personal data.

## Licence

[MIT](LICENSE), copyright iCode.net Limited.
