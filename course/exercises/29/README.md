# Recap: what we learned

Module 2 takes the dock server of Module 1 onto the customer's network and closes step 0.2's last finding, "no sign-in": it answers only under its own name, lets in only callers with a valid token, gives each caller only its scopes and its depot, and writes down every call. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 2.1 · Over HTTP

- **The problem.** The server has to be reached over the network, where any web page in a supervisor's browser can try to call it.
- **Our approach.** Streamable HTTP, with the Host header checked against the server's own name (against DNS rebinding), the Origin header against the supervisors' screen, and requests over 64 KiB refused; tested in-process with `httpx2.ASGITransport`.
- **In production?** Yes, behind the customer's proxy, which handles HTTPS, on an address inside the network.

### 2.2 · Signed-in callers only

- **The problem.** Any program that reaches the server can call every tool, and the server does not know who it is.
- **Our approach.** The server as a resource server: every token checked for its signature (RS256 only), issuer, audience, expiry with 30 seconds of leeway and required claims; 401 with the protected resource metadata, 403 for a missing scope.
- **In production?** Yes, with the identity provider's public keys fetched from its published key list and cached, so that its keys can change without a release of the server.

### 2.3 · Scopes per tool, one depot per caller

- **The problem.** Every signed-in caller can call every tool, for either depot.
- **Our approach.** Each tool checks its own scope and the depot in the caller's token, before it looks at the yard, and refuses with a message that names what is missing; each proposal records who asked for it.
- **In production?** Yes. The scope names and the depot claim are agreed with the customer's identity team, as step 0.1's access map.

### 2.4 · An audit trail and limits per caller

- **The problem.** Nobody can see what was asked, refused or done, and one caller in a loop can flood the server.
- **Our approach.** One guard around every tool: an audit line per call that reaches a tool, with only typed arguments and never the token, and a sliding-window limit of 30 calls a minute per caller that says how long to wait.
- **In production?** Yes, with the lines in the customer's log store and the rate histories shared by every copy of the server.

## Check questions

```question
id: recap-layers
prompt: A request reaches the dock server. Which checks does it meet, in order?
options:
  - The token, then the Host header, then the scope
  - The Host and Origin headers and the size, then the token (401 or 403), then the tool's own scope and depot checks, with an audit line for each call that reaches a tool
answer: The Host and Origin headers and the size, then the token (401 or 403), then the tool's own scope and depot checks, with an audit line for each call that reaches a tool
explanation: >-
  Each layer answers a different question: where the request comes from, who is calling, and what that caller may do.
  The audit line records the answer.
```

```question
id: recap-depot-source
prompt: Where does the dock server get a caller's depot from?
options:
  - From the depot argument the model sends
  - From the depot claim in the caller's signed token, against which the argument is checked
answer: From the depot claim in the caller's signed token, against which the argument is checked
explanation: >-
  Rights come from what the identity provider signed, never from what the model wrote.
```

```question
id: recap-for-security
prompt: In your own words, what can you show Acme Freight's head of security at the end of Module 2?
answer: >-
  A table of which caller may call which tool for which depot, enforced in the server and tested; that only tokens
  from their identity provider, for this server, get in; and an audit trail that shows every call, including the
  refusals.
explanation: >-
  That is the one-page answer to "what can it touch, and who said yes?" that edition 6 of the Forward Deployed
  newsletter describes, except for the "who said yes", which Module 4 adds, starting with [step 4.1](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/40/README.md).
```

## Further reading

- [MCP specification: authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization), the server as an OAuth resource server
- [RFC 9068](https://www.rfc-editor.org/rfc/rfc9068), JWT access tokens and their claims
- [RFC 9728](https://www.rfc-editor.org/rfc/rfc9728), protected resource metadata
- [RFC 6750](https://www.rfc-editor.org/rfc/rfc6750), bearer tokens, and [RFC 8707](https://www.rfc-editor.org/rfc/rfc8707), resource indicators
- [PyJWT](https://pyjwt.readthedocs.io/en/stable/), decoding and checking a token in Python

**Next:** [step 4.1, Proposals, not actions](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/40/README.md), the start of Module 4: the agent proposes, a named person decides. Module 3, coming soon, builds the client's side: the agent's own identity or a user's, tokens from the identity provider, and an MCP client that signs in. The [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md) describes it.
