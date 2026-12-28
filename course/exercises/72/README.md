# Two servers

## Concept

Step 7.1 says what the coordinator must do. To do it, the coordinator reads two of Acme Freight's systems, owned by different teams. The dock schedule already has its server: step 4.1's, with reads, proposals and decisions, each checked against the caller's scopes and depot. The telematics feed, the tracker in every lorry, does not. Steps 5.2 and 6.1 gave the coordinator a small in-process `lorry_eta` tool that anyone in the program could call, for every lorry of both depots, with no scope, no depot check and no audit line. At a customer, the fleet team would not let that near their feed.

This step builds the **telematics server** the same way as the dock server: read-only, for callers with their own scope and only at their own depot, with an audit line for every call. Then it reads what a re-plan needs through both servers, and checks both listings the way the customer's security team would, before they agree to connect anything.

## Theory

**A server per system, a scope per server.** The two servers belong to two teams, so each has its own name, its own scopes and its own audit trail: `acme-telematics` checks `fleet:read`, "see where your depot's lorries are and when they are expected", added to `access.py`'s `SCOPES`; `acme-dock` checks the `dock:` scopes of Module 2. The coordinator's grant on the two is `COORDINATOR_SCOPES`, `fleet:read dock:read dock:propose`, and nothing more: it can read both systems and propose, and a test shows it refused `waiting` and `decide`, which need `dock:approve`. That is step 0.1's least privilege, checked by the two servers that hold the data, not by the agent ([LangChain lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md) keeps an allow-list in the client; here the servers decide).

**The telematics server.** `make_telematics_server` builds an `MCPServer` (step 1.1) with two tools and one resource, all read-only (`READ` annotations, step 1.1), each through step 2.4's audit guard:

| Name | What it gives | Checks, in order |
|---|---|---|
| `lorry_eta(vehicle)` | One lorry: its road, depot, expected time and minutes late, as a `LorryView` with no driver | `fleet:read`; the lorry is on the feed; it heads for the caller's depot |
| `late_lorries(depot)` | The lorries heading for a depot that will miss their slot, by expected time | `fleet:read`; the caller's depot |
| `telematics://lorries/{vehicle}` | The same view as `lorry_eta`, as a **resource** (step 1.3): something a client reads, not a tool the model calls | The same as `lorry_eta` |

The scope comes first, so a caller with no right to the fleet learns nothing, not even which vehicle ids exist. `LorryView` forbids extra fields and has no `driver`, so a driver's name cannot reach a result even by mistake. `VehicleId` narrows the tool's vehicle id with a pattern, `ACME-` and three digits, so the model cannot pass free text. The pattern writes the digits as `[0-9]`, not `\d`, because in Python and in Pydantic `\d` also matches the digits of other scripts, such as ACME-104 written in Arabic-Indic digits. A resource's parameter is plain text, so the resource checks the same pattern itself, before the audit guard, and a test reads `telematics://lorries/ACME-1%0Afoo` (`%0A` is a new line, as a URL writes it) and expects the refusal with no audit line. And `audit.py` logs the `vehicle` of every call, so the audit trail says which lorry each caller looked at.

**The feed's own count, here.** Step 7.1 works out how late a lorry is from the booked time and the expected time, because the feed's own count can be against an older booking. The telematics server has no bookings, so `late_lorries` can only report the feed's count; the coordinator checks the lorry against the yard (step 7.1's `at_risk`) before it re-plans.

**A resource reports a refusal differently.** A tool that raises `ToolError` (and `Refused` is one) gives the client a result with `is_error` and the error's words, as since step 1.2. A resource is read, not called: the MCP Python SDK wraps any exception from a resource template in an unexpected error, logs its traceback and gives the client only "Error creating resource from template ...". So the resource catches the refusal and raises `ResourceError` with the same words; the SDK sends those to the client as an MCP error, and logs one line. A test reads the other depot's lorry as a resource and expects "No lorry ACME-207 on the feed for your depot. Check the vehicle id on the booking."

**Reading through both.** `replan_facts` is what the coordinator's analyst does by hand: `lorry_eta` from the telematics server, then `free_bays` from the dock server at the lorry's own depot, each through its own `Client` (step 0.2), as the signed-in caller. A booking at another depot than the lorry's is refused before the dock server is asked, so the facts never mix one depot's booking with another's bays. A refused call stops there, so the dock server is not asked about a lorry the caller may not see, and its error is raised after both clients close, as the authoring guide's rule for errors in a client block says.

**A listing a security team can read.** Before the customer connects an agent, their security team reads each server's listing: the tools, what each says about itself, what it takes and what it returns. `listing_findings` reads it through `Client(server)`, as step 0.2 reviews the demo server, and questions four things: a tool that does not say whether it changes anything (no read-only or destructive hint), a tool that can change something on a server that should only read, a parameter that takes any text (a string with no pattern, enum, const or format), and an output that has a `driver` field anywhere in it. Both servers have no findings; a careless server made in a test has one of each. The dock server is not a read-only server, and the check says so when asked to treat it as one.

**The other depot's lorry gets the words of a lorry that is not there.** A caller at DEP-MID who asks for ACME-207, a lorry heading for DEP-NW, is told "No lorry ACME-207 on the feed for your depot. Check the vehicle id on the booking.", the same words as for a vehicle id that is not on the feed. Otherwise the refusal would tell the caller that the lorry exists and where it is heading, which is the other depot's data (CWE-204, a response that differs, in [MITRE's list](https://cwe.mitre.org/data/definitions/204.html)). The given dock server does the same for a proposal of the other depot: "No proposal PR-0001 at your depot." The audit trail still tells the two apart, "refused" and "failed", for the customer's own auditors.

**What these checks do not do.** `listing_findings` reads a parameter's own `type` only: an optional text (`str | None`, written as `anyOf` in the schema), a list of texts, or a pattern such as `.*` that allows anything pass it. It looks for a property named exactly `driver` anywhere in the output schema, through the given `property_names`, so `driver_name` or `Driver` pass it too. The word as a value, such as a `role` that may be `"driver"`, is no finding, because a value is not a field that holds a name. It is a first reading for a reviewer, not the review. `replan_facts` checks only that the booking's depot is the lorry's: it does not check that the booking exists or is this lorry's, so `BK-MID-001` (another lorry's booking) with ACME-104 still returns facts. The dock server refuses a booking that does not exist when the coordinator proposes a move, but not one for another lorry.

## Check questions

```question
id: scope-first
prompt: Why does lorry_eta check the fleet scope before it looks the lorry up?
options:
  - Because looking a lorry up is slow
  - So a caller with no right to the fleet learns nothing, not even whether a vehicle id exists
  - Because the MCP SDK requires the scope to be checked first
answer: So a caller with no right to the fleet learns nothing, not even whether a vehicle id exists
explanation: >-
  "No lorry ACME-999 on the feed" is information too. Checking the right first means a caller without it gets only
  the refusal.
```

```question
id: resource-error
prompt: The telematics resource refuses a lorry at another depot. Why does it raise ResourceError instead of letting the Refused through?
options:
  - Because Refused cannot be raised in a resource
  - Because the SDK hides any other exception from a resource template behind "Error creating resource from template", so the client would not see why it was refused
  - Because a ResourceError is not written in the audit trail
answer: Because the SDK hides any other exception from a resource template behind "Error creating resource from template", so the client would not see why it was refused
explanation: >-
  A tool's ToolError reaches the client in its own words; a resource's needs ResourceError. The audit line is written
  by the guard either way.
```

```question
id: two-teams
prompt: Why are the telematics feed and the dock schedule two servers with their own scopes, not one server with every tool?
options:
  - Because an MCP server can hold only three tools
  - Because two teams own the two systems, and each team decides who may read its data, with its own scope and its own audit trail
  - Because the Agent SDK can connect only to one tool per server
answer: Because two teams own the two systems, and each team decides who may read its data, with its own scope and its own audit trail
explanation: >-
  One server per system keeps each owner's rule where the data is. The coordinator's grant is the sum of what it
  needs from each.
```

```question
id: listing-review
prompt: In your own words, what does listing_findings look for, and why is the listing the right thing to review?
answer: >-
  A tool that does not say whether it changes anything, a tool that can change something on a server that should
  only read, a parameter that takes any text, and an output that can carry a driver's name. The listing is what every
  client and model sees of the server, so it is the contract the security team agrees to before any agent connects.
explanation: >-
  Step 1.5 pins a listing so it does not change by surprise; this check reads it for what a reviewer would question.
```

## Hands-on

`telematics.py` (the morning's feed), step 4.1's dock server in `dock_server.py`, with `dock.py`, `access.py` (with the `fleet:read` scope) and `audit.py` (which logs the vehicle too), and `replay.py` are given. `main.py` gives `LATE_AFTER`, `COORDINATOR_SCOPES`, `LORRY`, `VehicleId`, `LorryView`, `ReplanFacts`, `text_of` and `free_form`. Write four functions, and read `test_main.py` first:

- `lorry_view(position)`: a lorry as a tool shows it.
- `make_telematics_server(feed, audit, now)`: the read-only telematics server.
- `replan_facts(telematics, dock, booking_id, vehicle)`: what a re-plan needs, through both servers.
- `listing_findings(server, read_only)`: what a security team would question in a listing.

Mistakes the tests catch: the other depot's lorry let through, or refused in words that say it exists, the feed looked at before the scope is checked, late lorries at another depot or without the fleet scope let through, a lorry exactly at the grace counted as late, late lorries out of order, a resource refusal hidden from the client, any text taken as the resource's vehicle id, a booking at another depot than the lorry's read, in either direction, a vehicle id in the digits of another script taken, a refused dock read not raised, and a tool with no hints, a tool that changes something on a read-only server, a free-form parameter or a driver in an output not reported, or the word driver as a value reported, or tools reviewed out of order.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/72   # this step's folder: 72 is step 7.2
python main.py
```

It prints both listings with no findings, the facts for re-planning BK-MID-004, the late lorries at DEP-MID, the refusal for ACME-207 at the other depot, and the audit trail of those calls.

## Recap and next

The coordinator's two systems are two servers, each with its own scope, depot check and audit trail, and listings a security team can read. **Next:** [step 7.3](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/74/README.md) builds the coordinator on top of them.
