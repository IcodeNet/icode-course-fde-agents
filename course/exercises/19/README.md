# Recap: what we learned

Module 1 replaces the demo server of step 0.2 with the dock schedule server: narrow tools, safe results, resources and a prompt, a careful client of the dock system, and a listing that a test holds to its promise. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 1.1 · Tools an agent can use safely

- **The problem.** The demo server offers `run_sql`, a tool that changes bookings without saying so, and a plan of every depot.
- **Our approach.** Three narrow tools in two tiers: `bay_plan` and `free_bays` read one depot, and `propose_move` drafts a proposal that changes nothing. Arguments typed so the schema carries the rule (`Literal`, `pattern`, `ge` and `le`), all four annotations set, and descriptions that steer the model.
- **In production?** Yes. Expect more tools, each as narrow, and a review of every description, since the model reads them. The act tier waits for Module 4's approval.

### 1.2 · Results the agent can read

- **The problem.** Text results that programs parse badly, errors that either leak the yard's own message or say nothing.
- **Our approach.** Pydantic return types, so each tool has an output schema and a structured result that the client checks; personal data kept out by the type; three kinds of failure, three messages, built from the exception's fields and raised `from None`.
- **In production?** Yes, with the detail of our own failures written to the server's log with a reference the supervisor can quote. Module 2 adds that log.

### 1.3 · Resources and prompts

- **The problem.** Everything was a tool, so the model had to decide even to read a depot's opening hours, and every supervisor started the late-lorry job in their own words.
- **Our approach.** Data the agent reads as resources (`depot://list`, the template `depot://{depot}/config`), the supervisors' routine as a prompt with typed arguments, so a form cannot carry instructions into the prompt.
- **In production?** Yes. Clients differ in how they show resources and prompts, so the tools still work without them.

### 1.4 · Wrapping a system you don't own

- **The problem.** The dock API returns 50 items with every field, free text written by hauliers among them, is sometimes busy, and makes a new proposal on every call.
- **Our approach.** Pages of 20 with the API's cursor passed back and checked by type; four fields per booking; the API's answers turned into next steps, with Retry-After read; an idempotency key from the day, booking and bay, so a repeated call makes one proposal; no retries inside the tool.
- **In production?** Yes. Agree the key's parts with the team that owns the API, and record its rate limits in the handover.

### 1.5 · The listing is a contract

- **The problem.** Each step changed the listing, and agents written against an older one break silently: a missing field is read as "nothing there".
- **Our approach.** A snapshot of what clients depend on, a list of every breaking change against the published listing, and the version the release needs. Today's server drops `free_bays` and calls itself 1.2.0; it needs 2.0.0.
- **In production?** Yes, run in CI on every pull request, with the snapshot saved at each release.

## Check questions

```question
id: recap-where-rules-live
prompt: Which of these rules does the dock server enforce in code, whatever the model does?
options:
  - That the model mentions a supervisor
  - That a depot is DEP-MID or DEP-NW, that propose_move changes no booking, and that no result holds a driver's name
answer: That a depot is DEP-MID or DEP-NW, that propose_move changes no booking, and that no result holds a driver's name
explanation: >-
  The types, the draft tool and the result types are code. What the model says is shaped by descriptions and the
  prompt, which are requests.
```

```question
id: recap-repeat
prompt: An agent calls propose_move twice for the same booking and bay, because the first answer was slow. How many proposals does the dock system hold?
options:
  - "1"
  - "2"
answer: "1"
explanation: >-
  Both calls send the same idempotency key, built from the day, the booking and the bay, so the dock system returns
  the first proposal to the second call.
```

```question
id: recap-still-missing
prompt: In your own words, what does the dock server still not know about a caller, and which module adds it?
answer: >-
  It does not know who is calling, or which depot they may see: any program that reaches it can call every tool for
  either depot. Module 2 makes it check an access token, its scopes and its depot on every call.
explanation: >-
  Step 0.2's last finding, no sign-in, is the one Module 1 leaves open on purpose.
```

## Further reading

- [Model Context Protocol](https://modelcontextprotocol.io/docs/2026-07-28/getting-started/intro): tools, resources and prompts in the specification
- [The MCP Python SDK](https://pypi.org/project/mcp/): `MCPServer`, structured output, resources and prompts in mcp 2.x
- [Semantic Versioning](https://semver.org/): what major, minor and patch promise
- [Course 1, Module 4](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/40/README.md): timeouts, retries and rate limits on calls to other systems

**Next:** Module 2 serves the dock server over HTTP, lets in only callers with a valid access token, checks a scope for each tool and keeps each caller to its own depot, and writes an audit line for every call.
