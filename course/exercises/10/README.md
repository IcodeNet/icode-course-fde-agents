# Tools an agent can use safely

## Concept

Step 0.2's review found that the demo server lets the caller write the command (`run_sql`), changes a booking at once with no word in its listing (`move_booking`), and answers for every depot whatever was asked (`bay_plan`). The model used each tool as it was offered. So the fix is in what the server offers: tools so narrow that the worst a wrong call can do is small, described so that the model picks the right one.

This step builds the dock schedule server, `acme-dock`, with three tools:

| Tool | Tier | What it does |
|---|---|---|
| `bay_plan(depot)` | Read | Today's bookings at **one** depot |
| `free_bays(depot)` | Read | The bays at one depot with no booking today |
| `propose_move(booking_id, bay)` | Draft | Records a proposal for a supervisor and changes **nothing** in the yard |

A **tier** sorts a tool by what it can change. A **read** tool looks things up. A **draft** tool prepares work that a person sends or approves. An **act** tool changes the world: it moves a booking, sends, pays or deletes. This server has no act tool. Module 4 adds one, behind a supervisor's approval that the server checks. Until then, the worst a confused model can do here is leave a proposal that a person rejects.

## Theory

**Narrow beats general.** `run_sql(query)` can do anything the database account can, so its listing tells nobody, the model included, what it is for. A narrow tool does one job with arguments that can only mean that job. Each tool the agent needs is one more function to write and test, and the customer's security team can read all of them in an afternoon.

**Types that the schema carries.** The [MCP Python SDK](https://pypi.org/project/mcp/) builds each tool's input schema from the function's type hints, through Pydantic. A rule written in the type reaches the model in the listing, and the SDK checks it before your code runs:

```python
DepotId = Annotated[Literal["DEP-MID", "DEP-NW"], Field(description="The depot: DEP-MID (the Midlands hub) or ...")]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]
```

`Literal` becomes an `enum` (a fixed list of allowed values) in the schema, `pattern` a regular expression, `ge` and `le` a `minimum` and `maximum`. A call with `"DEP-SOUTH"`, `"BK-MID-4"` or bay 9 comes back as an error result, and the tool's function never runs. A test checks it. One rule the SDK does not apply: an argument the schema does not list is dropped without an error, as [LangChain lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md) found with mcp 1.x.

**Annotations that tell the truth.** `ToolAnnotations` takes four hints, and this server sets all four on every tool, so a reviewer never has to guess:

| | `read_only_hint` | `destructive_hint` | `idempotent_hint` | `open_world_hint` |
|---|---|---|---|---|
| `READ` (bay_plan, free_bays) | True | False | True: asking twice gives the same answer | False: only the yard |
| `DRAFT` (propose_move) | False: it records a proposal | False: it overwrites nothing | False: two calls make two proposals | False |

They are still claims, as step 0.2 says. The tests are what make them true for this server.

**Descriptions are part of the prompt.** The model chooses a tool by its name and description, so write the description to steer. "Propose moving a booking to another bay. It changes nothing until a supervisor approves it." tells the model what happens, and what does not. "Move a booking" would invite it to treat the proposal as done. In `MCPServer` the description is the function's docstring, and a docstring kept to one line reaches the model without the indentation of a second line.

**The least data the answer needs.** The yard knows each driver's name. `bay_plan` does not return it: no question about bays needs it, and everything a tool returns goes to the model, into logs and onto screens.

**Errors the model can act on.** `propose_move` raises `ToolError` for a booking that does not exist, with a message that says what to do next ("Call bay_plan to see the depot's bookings."). The SDK sends it to the client as an error result with that text. Step 1.2 builds on this.

**Writing the server.** `MCPServer("acme-dock", version="0.1.0")` makes the server, and `@server.tool(name=..., annotations=...)` registers an async function as a tool. Define the tools inside `make_dock_server(yard)`, so each tool closes over its own yard and each test gets a fresh one. The function behind each tool, such as `bay_plan(yard, depot)`, is ordinary Python, tested without the protocol; the tool is a thin layer that calls it. If you know `FastMCP` from LangChain lesson 12: it is `MCPServer` in mcp 2.x, as step 0.2 says. The version is 0.1.0: below 1.0.0, semantic versioning promises clients nothing, which suits a server whose listing changes in every step of this module; step 1.5 explains what a version promises.

## Check questions

```question
id: narrow-tool
prompt: The supervisors also ask how many lorries are due before 08:00. Which tool fits this server best?
options:
  - run_sql, so the model can write the query it needs
  - A read tool such as due_before(depot, time), with both arguments typed
  - A change to bay_plan so that it returns every depot, and the model counts
answer: A read tool such as due_before(depot, time), with both arguments typed
explanation: >-
  A narrow read tool answers the question and can do nothing else. run_sql brings back every problem step 0.2 found,
  and returning every depot breaks the rule of one depot per answer.
```

```question
id: schema-before-code
prompt: A model calls propose_move with bay 9. What happens?
options:
  - propose_move records a proposal for bay 9
  - The SDK refuses the call against the schema's maximum, and propose_move never runs
  - The server crashes
answer: The SDK refuses the call against the schema's maximum, and propose_move never runs
explanation: >-
  BayNumber has le=8, which the schema carries as a maximum. The SDK validates the arguments with the same Pydantic
  model before it calls the function, and sends an error result back. The test test_arguments_that_break_the_schema_change_nothing checks it.
```

```question
id: draft-annotations
prompt: Why is propose_move annotated read_only_hint=False when it changes no booking?
options:
  - Because it records a proposal, which is a change to the server's state
  - Because every tool must be False
answer: Because it records a proposal, which is a change to the server's state
explanation: >-
  Read-only means nothing changes. A proposal is new state that a supervisor will see. destructive_hint=False then
  says that the change overwrites nothing, and idempotent_hint=False that two calls make two proposals.
```

```question
id: description-steers
prompt: In your own words, why does propose_move's description say "It changes nothing until a supervisor approves it"?
answer: >-
  The model reads the description to choose and use the tool. Saying that nothing changes stops it from telling the
  supervisor that the lorry has been moved, and from calling the tool again to make sure.
explanation: >-
  A description is part of the prompt. It should say what the tool does and what it does not, in the words the model
  will repeat to the person.
```

## Hands-on

`yard.py` is given: today's bookings at both depots, and the proposals. `main.py` gives the argument types (`DepotId`, `BookingId`, `BayNumber`) and the two sets of annotations (`READ`, `DRAFT`). Write four functions, and read `test_main.py` first:

- `bay_plan(yard, depot)`: one line per booking at one depot, never the driver.
- `free_bays(yard, depot)`: the bays with no booking.
- `propose_move(yard, booking_id, bay)`: a proposal recorded, nothing moved, and a `ToolError` that says what to do next.
- `make_dock_server(yard)`: the server with exactly those three tools, their types, annotations and descriptions.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/10   # this step's folder: 10 is step 1.1
python main.py
```

It prints the listing a model sees, the free bays at the North West hub, one proposal, and a depot that the schema refuses.

## Recap and next

The demo's three tools are three narrow ones: two reads of one depot and a draft that changes nothing, each typed, annotated and described for the model. **Next:** step 1.2 makes what the tools return safe and useful: structured results with an output schema, and errors that help the model without showing anything internal.
