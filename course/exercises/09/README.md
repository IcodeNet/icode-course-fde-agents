# Recap: what we learned

Module 0 sets the goal of the course and shows the problem it solves: an agent given a customer's systems exactly as they are offered does what the tools allow, not what the customer wants. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 0.1 · Start here: the goal, the terms and the path

- **The problem.** The words around agents and customer systems (MCP server, tool, resource, transport, scope, access token, approval, sub-agent, skill) are easy to mix up, and nobody had agreed what the depot coordinator may do. The customer's IT team granted rights before anyone asked.
- **Our approach.** One table of terms with an example of each, and how they differ: a tool does, a resource is read; a scope says what a caller may do, an approval says a person agreed to one change; a sub-agent has its own context, a skill loads into the agent's. An access map: the least set of scopes the jobs need, and a check of a grant that names unknown, missing, too-wide and change scopes in words a security team reads.
- **In production?** Yes. The access map is the first document to agree with the customer's security team, before any code. The scopes come from the customer's identity provider, so their names are theirs; Module 2 makes the server check them on every call.

### 0.2 · The demo server the depot already has

- **The problem.** The customer's demo MCP server offers free-form SQL, changes bookings at once, returns every depot's data to any caller, shows its database password in an error and asks no one to sign in. A model used each tool reasonably and deleted bookings, moved one when only asked a question, and read another depot's plan.
- **Our approach.** A review through the protocol, as a client sees it: the listing for free-form input and undeclared changes, harmless probes on a copy for secrets and size, and the server's settings for sign-in. Each finding names the module that fixes it, and never repeats the text it found.
- **In production?** Yes, as the first deliverable of an engagement: a written review of what the customer has, agreed before anything is built. A real review adds what a test cannot see: who can reach the server on the network, which database account it uses, and whose data it holds.

## Check questions

```question
id: recap-client-or-server
prompt: LangChain lesson 12 allow-lists a server's tools in the client. Why does this course still rebuild the server?
options:
  - Because allow-lists are slow
  - Because an allow-list protects one client, while rules in the server hold for every caller
answer: Because an allow-list protects one client, while rules in the server hold for every caller
explanation: >-
  Any program that reaches the server can call every tool it offers. Narrow tools, sign-in, scopes and approval in the
  server protect the customer whoever the caller is. The client's habits stay as a second layer.
```

```question
id: recap-propose-write
prompt: The access map gives the coordinator dock:propose and never dock:write. What still has to be true for that to protect the customer?
options:
  - Nothing more, because the scope names are enough
  - The server has to check the scope on every call, and carry out a proposal only once a named person approves it
answer: The server has to check the scope on every call, and carry out a proposal only once a named person approves it
explanation: >-
  A scope is only a name in a token until something checks it. Module 2 makes the server check scopes per tool, and
  Module 4 makes it carry out only approved proposals.
```

```question
id: recap-findings-order
prompt: In your own words, which of the six findings would you fix first at Acme Freight, and why?
answer: >-
  The free-form run_sql tool together with no sign-in: together they let any program that reaches the server run any
  statement on the yard database. The leaked password comes next, because it must also be changed on the database.
explanation: >-
  Order the fixes by the harm each problem allows. Other answers can be right if they say why; the course fixes them in
  the order that each module needs the one before.
```

## Further reading

- [Model Context Protocol](https://modelcontextprotocol.io/docs/2026-07-28/getting-started/intro), the standard and its specification
- [The MCP Python SDK](https://pypi.org/project/mcp/), the `mcp` package: `MCPServer`, `Client` and the in-memory connection the tests use
- [LangChain and LangGraph, lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md), an agent that uses an MCP server's tools safely from the client side
- [OAuth 2.0 scopes](https://oauth.net/2/scope/), what a scope is in an access token

**Next:** Module 1 builds the depot's dock schedule server properly: narrow, typed tools, results that are safe to show a model, resources, limits, and a listing that tests keep stable.
