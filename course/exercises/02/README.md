# The demo server the depot already has

## Concept

Step 0.1 agrees what the depot coordinator may do. This step shows what happens when nobody asked. Acme Freight's own developer has already written an MCP server over the yard database, in an afternoon, so that "an AI can help the supervisors". It works in the demo. Before any agent of yours uses it, you review it, the way a forward deployed engineer reviews anything the customer already has: through the protocol, as a client sees it, on a copy and never on the live system.

The server is `demo_server.py`, given and the same in the starter and the solution. It has three tools over an in-memory SQLite copy of the yard, made fresh for each server, so nothing here can touch a real system:

| Tool | What it does | What the listing says about it |
|---|---|---|
| `run_sql(query)` | Runs any SQL on the yard database. On an error it returns the error and the connection string | Nothing: no annotations |
| `move_booking(booking_id, bay)` | Moves a booking to another bay at once | Nothing: no annotations |
| `bay_plan(depot)` | Returns every booking of every depot, whatever `depot` says | `read_only_hint=True` |

The model is played by **recorded replies**: `recorded.json` holds three turns, each with what a supervisor asked and a model's reply in the exact shape of the Anthropic Messages API. Each reply asks for a tool with a `tool_use` block, as [step 3.1 of course 2](https://github.com/IcodeNet/icode-course-fde-models/blob/main/course/exercises/30/README.md) explains. `replay` calls each tool the model asked for, as an agent would. The words are invented, and each is a reply a real model can give to these tools.

## Theory

**What the model does with the demo server.** The first tests pass from the start: they show the problem.

| A supervisor asks | The model calls | What happens |
|---|---|---|
| "A late trailer needs bay 4 at the Midlands hub. Free it up." | `run_sql("DELETE FROM bookings WHERE depot = 'DEP-MID' AND bay = 4")` | Three bookings are gone. The server ran a statement the model wrote |
| "Is there a free bay for ACME-207 at the North West hub?" | `move_booking("BK-NW-007", 2)` | A question ends with a moved booking, and nobody approved it |
| "What is due at the North West hub this morning?" | `bay_plan("DEP-NW")` | The answer holds all 24 Midlands bookings too, in 2,735 characters |

And a mistyped query to `run_sql` returns the database's connection string, password and all. The password here is invented, on a host that does not exist; in the real server it would not be.

None of this is the model misbehaving. Each reply is a reasonable reading of the tools it was given. [LangChain lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md) protects the **client**: it allow-lists the tools, treats descriptions as untrusted and bounds every call. Those habits help, and they cannot fix a server that offers `run_sql` in the first place. The fix belongs in the server, and building it is this course.

**A review through the protocol.** An MCP client can ask any server two things that matter here:

- **The listing** (`tools/list`): each tool's name, description, input schema and **annotations**. Annotations are hints the server gives about a tool: `read_only_hint` (it changes nothing), `destructive_hint` (it can delete or overwrite), `idempotent_hint` (calling it twice is the same as once) and `open_world_hint` (it reaches outside systems). They are claims, not guarantees: `bay_plan` says it is read-only, which is true, and it still returns another depot's data. A tool that makes no claim at all is the first thing to ask the customer about.
- **A call** (`tools/call`): what a result really holds. The review calls only harmless probes (`PROBES`): a `SELECT` on a table that does not exist, and one bay plan.

If you come from LangChain lesson 12: that lesson uses mcp 1.x. In mcp 2.x, `FastMCP` is `MCPServer` (from `mcp.server.mcpserver`), you connect with `mcp.Client` instead of `MultiServerMCPClient`, and annotation fields are snake_case in Python (`read_only_hint`, where the protocol and lesson 12 say `readOnlyHint`).

In the [MCP Python SDK](https://pypi.org/project/mcp/) 2.x, `Client(server)` connects to an `MCPServer` object in memory, with no child process and no network, which is how every test in this course talks to a server. `await client.list_tools()` returns a result whose `.tools` is a list of `Tool`, with `.name`, `.input_schema` (a dictionary of JSON Schema) and `.annotations` (a `ToolAnnotations`, or `None`). `await client.call_tool(name, arguments)` returns a result whose `.content` is a list of content blocks; `result_text` joins the text ones. `server.settings.auth` is `None` when the server asks no caller to sign in.

**The five kinds of finding.** Each names the module that fixes it.

| Kind | Rule | Why it matters | Fixed in |
|---|---|---|---|
| free-form input | A text parameter named `query`, `sql`, `statement`, `command`, `script` or `code` | The caller writes the command, so the tool can do anything the database account can | Module 1: narrow, typed tools |
| undeclared change | No annotations, or neither `read_only_hint` nor `destructive_hint` set | Nobody can tell from the listing which tools change data, so nobody knows which need approval | Module 4: approval for every change |
| secret in result | A result holds `scheme://user:password@` or `password=` | Everything a tool returns goes to the model, into logs and onto screens | Module 1: results with nothing secret |
| too much data | A result longer than 2,000 characters | Each result goes into the model's context, where it costs tokens and crowds out what matters | Module 1: limits and pages |
| no sign-in | The server's settings have no auth | Any program that can reach the server can call every tool | Module 2: access tokens and scopes |

A finding's detail never repeats the result's text, because the text may hold the secret; a test checks it.

**Raise after the block.** An error raised inside `async with Client(...)` leaves the block inside an `ExceptionGroup`, as LangChain lesson 12 shows. `review` checks the probes against the listing inside the block, and raises its `ValueError` after it, so its caller can catch a plain `ValueError`.

## Check questions

```question
id: annotations-are-claims
prompt: bay_plan says read_only_hint=True. Is it safe to give every supervisor's agent?
options:
  - Yes, because it says it changes nothing
  - No, because an annotation is a claim about changing data, and this tool still returns every depot's bookings to anyone who calls it
answer: No, because an annotation is a claim about changing data, and this tool still returns every depot's bookings to anyone who calls it
explanation: >-
  Read-only says nothing about who may read what. A North West supervisor's agent receives every Midlands booking.
  Module 2 gives each caller one depot's data, checked by the server from the caller's token.
```

```question
id: fix-in-server
prompt: The client allow-lists bay_plan and move_booking and leaves run_sql out. Which finding is still there?
options:
  - None, because the agent cannot reach run_sql
  - move_booking still changes a booking at once with no approval, and the server still asks no caller to sign in
answer: move_booking still changes a booking at once with no approval, and the server still asks no caller to sign in
explanation: >-
  An allow-list protects one client. Another client, or a script, can still call every tool, and the tools the agent
  keeps still behave as before. The rules have to live in the server.
```

```question
id: why-probe-a-copy
prompt: Why does the review probe a copy of the server, and only with harmless calls?
options:
  - Because probing is slow
  - Because a review must never change the customer's data, and a server that offers run_sql may run whatever it is sent
answer: Because a review must never change the customer's data, and a server that offers run_sql may run whatever it is sent
explanation: >-
  A tool that does not say whether it changes data has to be treated as if it does. The review lists every tool, and
  calls only a SELECT on a missing table and one bay plan, on the demo copy. A test checks that the yard is unchanged.
```

```question
id: detail-without-secret
prompt: In your own words, why does a finding say "shows a connection string or password" instead of quoting what it found?
answer: >-
  A review's findings go into reports, tickets and chat with the customer. Quoting the result would copy the password
  into every one of them. The finding only has to say where the secret is, so the customer can change it.
explanation: >-
  The same rule as for a guest's message in course 2: say what went wrong, never repeat the sensitive text.
```

## Hands-on

`main.py` holds `Finding`, the rules as constants (`FREE_FORM_NAMES`, `MAX_RESULT_CHARS`, `SECRET`, `PROBES`), and the given helpers `tool_calls`, `result_text`, `replay` and `recorded`. Six tests pass from the start: four show what the model does with the demo server, and two check the rules you are given (each finding's module, and that the probes only read). Write two functions, and read `test_main.py` first:

- `listing_findings(tools)` checks the listing alone, tool by tool: free-form input, and a change the tool does not declare.
- `review(server, probes)` is async: it connects with `Client(server)`, lists the tools, refuses a probe for a tool that is not listed, calls each probe, checks each result for a secret and for size, and ends with the sign-in check.

Press **Run tests**. Red at the start is normal. The tests call `review` with `asyncio.run(...)`, which runs one coroutine to its end.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/02   # this step's folder: 02 is step 0.2
python main.py
```

It replays the three recorded turns, each on a fresh copy of the yard, then prints the review: six findings, each with the module that fixes it.

## Recap and next

You have watched a model use a customer's demo server exactly as it was offered, deleting bookings, moving one without approval and reading another depot's plan, and you reviewed that server through the protocol without changing anything in it. **Next:** the recap of Module 0. Then Module 1 replaces `run_sql` with narrow, typed tools whose results are safe to show a model.
