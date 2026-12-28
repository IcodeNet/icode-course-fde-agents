# Start here: the goal, the terms and the path

## Concept

An agent on a laptop calls tools that live in the same program, over data that you made up. At a customer, the tools are the customer's own systems: the dock schedule of a depot, the tracker in every lorry, the system that knows what each load carries. Other teams own them, every call needs a sign-in, and a wrong change moves a real lorry to a real bay. A forward deployed engineer's job is to give an agent access to those systems that is narrow enough to be safe, clear enough for a model to use, and checked enough that the customer's security team says yes. This course teaches that work.

**The goal.** By the end of this course, you expose a customer's systems to AI agents the way production teams do: as MCP servers with narrow, typed tools; reached over HTTP only by callers who have signed in, each with the scopes its job needs and nothing more; with every change proposed by the agent and approved by a named person; driven by a LangGraph agent or by the Claude Agent SDK, with sub-agents for narrow jobs and agent skills for the customer's procedures. Every test runs offline, with the servers inside the test and the model played by recorded replies, at no cost. The capstone puts it all into a depot and fleet coordinator for a synthetic haulier, the first version of [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator). Why: an agent may touch a customer's real systems only if every change is approved by a person; at the end you can show servers and an agent built to that rule.

**Who it is for.** You have finished [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course), or you can already build an agent with tools, middleware, human approval and a supervisor, and connect it to an MCP server's tools: that course's lessons 5 to 12 teach exactly this, and this course links to them rather than teaching them again. You also write Python the way [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python) teaches (uv, typed Pydantic, pytest with fakes, async calls with timeouts, a FastAPI service), and you call hosted models the way [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models) teaches. You need no API key.

**How it runs.** Every example follows Acme Freight, part of acme-freight, an invented UK haulier with two depots: the Midlands hub (`DEP-MID`) and the North West hub (`DEP-NW`). Every depot, bay, booking, lorry and person is made up. `npm run setup` installs the MCP Python SDK, Pydantic, pytest and the tools of course 1 into the course's own Python environment. In every test an MCP server runs **inside the test**, connected to its client in memory, and the model is played by **recorded replies**: answers in the exact shape a provider sends, saved as JSON and played back, so the tests run offline, give the same answer every time and cost nothing.

```text
Module 0   start here: the goal, the terms, and the demo server the depot already has
Module 1   an MCP server for the customer's system: narrow tools, safe results, resources, limits, a stable contract
Module 2   securing the server: over HTTP, access tokens, scopes per tool, one depot's data per caller, an audit trail
Module 3   signing in to the customer's systems: whose rights, tokens from the identity provider, acting for a user
Module 4   human approval: proposals, an approval bound to one exact change, asking through the protocol, escalation
Module 5   the Claude Agent SDK: the agent loop, your tools and servers, permissions and hooks, and when to use LangGraph
Module 6   sub-agents and agent skills: narrow helpers, the customer's procedures as skills, and how to test both
Module 7   capstone (advanced): the depot and fleet coordinator, from the brief to the handover
```

Every module is written. The capstone, Module 7, starts from the customer's brief and ends with the coordinator tested on 30 recorded runs and handed over; its solution is where [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator) starts. Each module starts with what the module before it leaves unsolved.

**New to Icode Workshop?** Watch how it works before you go on: the [short video](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-90s.mp4) (1 minute 24 seconds) or the [full tour](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-3min.mp4) (3 minutes 20 seconds). Both show how to read a lesson, run the tests, reset your code and compare it with the solution. They are filmed in another iCode course, so the lessons look different and the buttons are the same. The voice is AI-generated, and [captions](https://github.com/IcodeNet/Icode-workshop/tree/main/docs/video) are available.

## Theory

**The main terms.** These come up in every module.

| Term | What it means | At Acme Freight |
|---|---|---|
| MCP server | A program that offers tools, resources and prompts (templates a person picks) through the Model Context Protocol (MCP), the open standard for connecting agents to systems. Any MCP client can use any MCP server. [LangChain lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md) uses one; this course builds them | The dock schedule server, in front of the yard database |
| Tool | One action a server offers: a name, a description the model reads, an input schema (the arguments, as JSON Schema) and code that runs | `bay_plan(depot)` returns today's bookings at one depot |
| Resource | Read-only data a server offers by address (a URI), for the agent or the person to read, rather than an action to call | `depot://DEP-MID/config`, the depot's bays and opening hours |
| Transport | The channel that carries MCP's messages: standard input and output of a child process (stdio), or HTTP for a server that runs elsewhere. Tests in this course connect in memory | The servers run over HTTP inside the customer's network |
| Scope | One named right in an access token, such as `dock:read`. A server checks it before a tool runs | The coordinator may read the dock schedule, not change it |
| Access token | A short-lived proof, issued by the customer's identity provider (the system that signs people and programs in), of who is calling and with which scopes | Each call to the dock schedule server carries one |
| Least privilege | Give each caller only the rights its job needs, so a mistake or an attack can do as little as possible | Step 0.1's access map |
| Human approval | A named person accepts or rejects a change before it happens. The agent proposes; the system records who approved what, and when | A supervisor approves a booking moved to another bay |
| Claude Agent SDK | Anthropic's Python library that runs the agent loop of Claude Code for your program, with its tools, permissions, hooks, sub-agents and skills | Module 5 drives the depot's servers with it |
| Sub-agent | A narrow agent that a main agent hands one job to, with its own instructions, tools and context, and that returns only its result | A delay analyst that reads lorry positions and nothing else |
| Agent skill | A folder of instructions, and scripts if needed, that an agent loads only when a task needs it, described by a `SKILL.md` file | The depot's procedure for re-planning bays when a lorry is late |
| Recorded reply | A reply in the provider's exact shape, saved as JSON and played back in a test, so a test needs no network, no key and no money | Step 0.2's three replies, one of which deletes bookings |

How they differ:

- A **tool** is something the agent **does**; a **resource** is something it **reads**. A tool can change a system; a resource never does.
- A **scope** says what a caller **may** do; **human approval** says that a person **agreed** to one particular change. A caller with the scope to propose a change still needs a person's approval for it.
- An **access token** proves who is calling; **least privilege** decides how much that caller gets.
- A **sub-agent** is a helper with **its own context** that the main agent calls for one job; a **skill** is knowledge that the agent **loads into its own context** when it needs it.
- [LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) gives you the agent's graph to build yourself. The **Claude Agent SDK** gives you Claude Code's finished loop, and you shape it with options, permissions and hooks. Module 5 compares them on the same task.

**Where this course fits.** It is course 3 of the **forward deployed AI engineer** track: engineers who build AI systems inside a customer's organisation and stay until the customer's team runs them. Courses 1 and 2 build the engineering and the model calls; this course connects agents to the customer's systems.

| Course | What it adds | Status |
|---|---|---|
| 1. [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python) | Projects, checks, validation, tests, calls to other systems and a service | Written |
| 2. [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models) | Calling hosted models safely: shapes, tools, streams, failures, cost and a switch of provider | Written |
| **3. MCP servers and agent skills for customer systems (this course)** | Giving agents safe access to a customer's systems | Written |
| 4. [Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval) | Finding the right passage in a customer's own documents, for the people allowed to see it | Modules 0 to 4 written; [its plan](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/docs/course-plan.md) |
| 5. [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals) | Measuring an AI system before release, and watching it after | Written |
| 6. [Data pipelines for AI](https://github.com/IcodeNet/icode-course-fde-data) | Moving and preparing a customer's data for AI | Modules 0 to 4 written; [its plan](https://github.com/IcodeNet/icode-course-fde-data/blob/main/docs/course-plan.md) |
| 7. [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship) | Containers and deployment where the customer runs things | Modules 0 to 5 written; [its plan](https://github.com/IcodeNet/icode-course-fde-ship/blob/main/docs/course-plan.md) |
| 8. [The field engagement capstone](https://github.com/IcodeNet/icode-course-fde-capstone) | A whole engagement, from first meeting to handover | Written |

On the track, [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) comes just before this course: it teaches agents, tools, middleware, memory, human approval with interrupts, supervisors and using an MCP server's tools. This course takes each of those into a customer's environment and adds what that course leaves out: building and securing the server, signing in, approval that the server enforces, the Claude Agent SDK, sub-agents and skills. [RAG and semantic search](https://github.com/IcodeNet/icode-course-rag-search) comes next on the track, then course 4.

**What it costs: nothing.** No step needs an API key. A step that *can* use one, for a learner who wants to see a paid model drive the agent, is marked **paid-optional**: its lesson says what a call costs, its tests still run without a key, and it reads the key from the environment, never from a file in the repository. Never commit a key; `.env` files are ignored by git here.

**Try a real model for free (optional).** [Ollama](https://ollama.com/download) is a free program that runs open models on your own computer. No test needs it. To drive the LangGraph agent of the later modules with a real model at no cost, install it, then run `npm run local-model` in the `course` folder: it checks that Ollama runs, starts it if it is installed and stopped, and downloads the course's model, llama3.2 (about 2 GB, once). If Ollama is missing, it prints how to install it, and installs nothing itself. No step of Module 0 uses it.

**A step.** Each step is a folder with a lesson (this page), a starter (`problem/`, shown as **Starter**), tests and a reference solution (`solution/`, shown as **Solution**). You edit your own copy of the starter in **Your code**, and the tests run with **Run tests**. A starter fails with `Not implemented: <function>` until you write the function. The tests are the specification: read them before you write code. [Step 0.1 of course 1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/01/README.md) explains the workshop's buttons in full.

## Check questions

```question
id: tool-or-resource
prompt: The coordinator needs each depot's bays and opening hours, which change once a season. Should the server offer them as a tool or as a resource?
options:
  - A tool, because the agent asks for it
  - A resource, because it is data to read by address, and reading it changes nothing
  - Neither, because the model already knows the depot
answer: A resource, because it is data to read by address, and reading it changes nothing
explanation: >-
  A resource is read-only data with an address, such as depot://DEP-MID/config. A tool is an action, and an action may
  change a system, so a client treats it with more care. Module 1 builds both.
```

```question
id: scope-or-approval
prompt: The coordinator's token holds dock:propose. Can it move a booking to another bay on its own?
options:
  - Yes, because the scope lets it change bookings
  - No, because dock:propose only lets it suggest a change, and a named person approves each one
answer: No, because dock:propose only lets it suggest a change, and a named person approves each one
explanation: >-
  A scope says what a caller may do. dock:propose lets the agent record a proposal; the change happens only when a
  person approves that proposal. Module 4 makes the server enforce it, so no prompt can get round it.
```

```question
id: subagent-or-skill
prompt: The depot has a written procedure for re-planning bays when a lorry is late. The agent needs it only on such days. Which fits?
options:
  - A sub-agent, because the procedure is long
  - An agent skill, because it is knowledge the agent loads into its own context when the task needs it
  - A bigger system prompt, so the agent always has it
answer: An agent skill, because it is knowledge the agent loads into its own context when the task needs it
explanation: >-
  A skill's short description is always visible, and its full instructions load only when a task matches. A sub-agent
  is a separate agent with its own context for a separate job, such as working out which lorries are late. Module 6
  builds both.
```

```question
id: least-privilege-why
prompt: In your own words, why does the coordinator get dock:propose and not dock:write, even though the customer's IT team offers dock:write?
answer: >-
  The agent's job is to suggest new bays, not to move bookings. With only the rights its job needs, a wrong reply from
  the model, or text that tricks it, can at worst create a proposal that a person rejects; it cannot move a real lorry.
explanation: >-
  Least privilege limits the harm of every mistake and every attack to what the job needs. It is also what a customer's
  security team asks first, so the access map of step 0.1 is the first thing to agree with them.
```

## Hands-on

Before any server, agree what the agent may do. `main.py` holds `SCOPES`, the rights that Acme Freight's identity provider can grant; `CHANGES`, the scopes that change a system directly; `JOBS`, what the depot coordinator does and the scopes each job needs; and `DEMO_GRANT`, the rights the customer's IT team gave the demo before anyone asked. Write two functions, and read `test_main.py` first:

- `scopes_for(jobs)` returns the least set of scopes that the jobs need, once each, in alphabetical order, and refuses a job it does not know.
- `check_grant(granted, needed)` returns one line per problem with a grant: a scope the identity provider does not define, a scope the jobs need and the grant lacks, a scope that changes a system (never for an agent), and a scope no job needs. Each line says why it matters, in words a customer's security team reads.

Press **Run tests**. Red at the start is normal.

**Then run it.** Leave the terminal that runs `npm start` open. Open a second one, go to the `course` folder in it, and run:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/01   # this step's folder: 01 is step 0.1
python main.py
```

On Windows, activate with `.venv\Scripts\activate`. It prints what the coordinator needs and four problems with the demo grant: an unknown scope, a missing one, and two that let the agent change a system with no person in between.

## Recap and next

You know the goal of the course, its main terms and how they differ, where it sits on the forward deployed AI engineer track, that it costs nothing, and the least set of rights the depot coordinator needs. **Next:** step 0.2, the MCP server that the customer's own developer already wrote, what a model does with it, and a review that finds every problem.
