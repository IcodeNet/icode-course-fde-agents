# Results the agent can read

## Concept

Step 1.1's tools take narrow, typed arguments. What they give back is still loose: `bay_plan` returns lines of text that a model reads well and a program reads badly, and only the two mistakes `propose_move` checks for become useful errors. Everything else the yard can do wrong (a depot closed for the night, a database that does not answer) is unhandled. Step 0.2 showed the two ways that goes wrong: the demo server put the database's own error, connection string and password, into the result; and the SDK, when an exception escapes a tool, sends only "Error executing tool bay_plan", which tells the model nothing it can act on.

This step fixes both ends of a tool: results in a shape the client can check, and errors written for the model.

## Theory

**A first release.** This step's server is version 1.0.0: the first release that agents and the supervisors' screen use. Step 1.1's 0.1.0 promised nothing; from 1.0.0 on, every release keeps step 1.5's rules, so a change that breaks a client needs a new major version.

**Structured results.** When a tool function's return type is a Pydantic model, `MCPServer` builds an **output schema** from it and lists it with the tool, beside the input schema. Each result then carries the value twice: as `structured_content`, a dictionary that matches the schema, and as a text block of the same JSON, for clients that only read text. `mcp.Client` checks `structured_content` against the output schema before it hands the result over, so a server that breaks its own promise is caught at the client.

```python
class BayPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    depot: str
    bookings: list[BookingView]
    free_bays: list[int]
```

One shape now serves the model and the supervisor's screen. The screen reads `free_bays` as a list, with no parsing of sentences. Course 2's [Module 2](https://github.com/IcodeNet/icode-course-fde-models/blob/main/course/exercises/20/README.md) asks a model for output in a schema; here the server makes the same promise about its own output.

**The least data, in the type.** `BookingView` has no `driver` field, and `extra="forbid"` refuses one. Choosing the fields in a type, not in the code that fills it, means a later change to the yard cannot add personal data to every answer by accident. The output schema shows a reviewer exactly what leaves the server.

**Three kinds of failure, three messages.** The yard's exceptions carry messages written for its own logs: a `SELECT` with a table name, a row number, a connection string. None of that is for a model.

| The yard raises | The model reads | Why |
|---|---|---|
| `BookingNotFound` | "No booking BK-MID-099 today. Call bay_plan to see the depot's bookings." | The model's mistake: it says how to correct it |
| `DepotClosed` | "DEP-NW is closed until 05:00. Ask again after 05:00." | A fact about the world: it says when to try again |
| `YardUnavailable`, or anything else | "The dock schedule cannot answer right now. Tell the supervisor; do not call this tool again for a while." | Our failure: no detail, and a next step that does not loop |

`to_tool_error(error)` builds each `ToolError` from the exception's **fields** (`booking_id`, `depot`, `opens`), never from its message. The tool raises it `from None`, so the original exception is not attached as its cause. The detail of our own failures belongs in the server's log, with a reference a supervisor can quote; Module 2 adds that log.

**What the SDK does with each.** A `ToolError` raised in a tool reaches the client as an error result (`is_error` true) whose text is "Error executing tool <name>: <your message>". Any other exception that escapes reaches it as only "Error executing tool <name>", with its message dropped. That is safe, and useless to a model, which is why every tool here catches the yard's errors and turns them itself. [LangChain lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md) shows the client's side: a tool error comes back to the model as a message, and the model tries again. A message that says how to correct the call, or why not to retry, is what makes that useful.

## Check questions

```question
id: why-output-schema
prompt: The supervisor's screen shows each depot's free bays. What does the output schema give it that text lines do not?
options:
  - Nothing, because the model can describe the bays in words
  - A list of numbers in a field named free_bays, checked against the schema by the client, with no sentences to parse
answer: A list of numbers in a field named free_bays, checked against the schema by the client, with no sentences to parse
explanation: >-
  structured_content matches the BayPlan schema, and mcp.Client checks it before it returns the result. A program
  reads the field directly; text would need parsing that breaks when the wording changes.
```

```question
id: fields-not-message
prompt: Why does to_tool_error build its message from the exception's fields and not from str(error)?
options:
  - Because str(error) is slower
  - Because the yard's own message is written for its logs and can hold a query, a row number or a connection string
answer: Because the yard's own message is written for its logs and can hold a query, a row number or a connection string
explanation: >-
  YardUnavailable's message holds the database URL with its password, as the demo server's error did in step 0.2.
  Reading only booking_id, depot and opens keeps everything else inside the server.
```

```question
id: dont-retry
prompt: Why does the message for an offline yard say "do not call this tool again for a while"?
options:
  - To save tokens
  - Because a model that gets an error usually tries again, and calling a system that is down again and again helps nobody
answer: Because a model that gets an error usually tries again, and calling a system that is down again and again helps nobody
explanation: >-
  An agent's loop treats an error as something to correct. For our own failure there is nothing to correct, so the
  message gives a different next step: tell the supervisor.
```

```question
id: no-driver-in-type
prompt: In your own words, why is "no driver" a rule of the BookingView type rather than of the code in plan_for?
answer: >-
  The type is the one place every result goes through, and the output schema shows it to anyone who reviews the
  server. If the rule lived in plan_for, a new tool or a change to the yard could return the driver without anyone
  noticing; with extra="forbid" the type refuses it.
explanation: >-
  Put a data rule where every path passes and where a reviewer can see it.
```

## Hands-on

`yard.py` is given: the yard, and the ways it fails (`BookingNotFound`, `DepotClosed`, `YardUnavailable`, and `closed` and `offline` to make them happen). `main.py` gives the argument types and annotations of step 1.1, the result types `BookingView`, `BayPlan` and `ProposalView`, and `UNEXPECTED`. Write three functions, and read `test_main.py` first:

- `plan_for(yard, depot)`: one depot's `BayPlan`, letting the yard's errors through.
- `to_tool_error(error)`: the `ToolError` the model sees for each kind of failure.
- `make_dock_server(yard)`: `bay_plan`, `free_bays` and `propose_move` with structured results, every failure turned by `to_tool_error`.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/12   # this step's folder: 12 is step 1.2
python main.py
```

It prints the Midlands hub's free bays from the structured result, the message for a closed depot, and the message for a yard that is offline.

## Recap and next

Each tool now promises the shape of its result in an output schema, keeps personal data out by its type, and turns every failure into a message that tells the model what to do next, with nothing internal in it. **Next:** step 1.3 separates what the agent reads from what it does: each depot's configuration as a resource, and a prompt a supervisor picks.
