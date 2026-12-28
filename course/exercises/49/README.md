# Recap: what we learned

Module 4 answers the second half of a security team's first question, "who said yes?". The agent proposes, a named person decides, and the server carries out only that exact decision, once, with a clock that escalates when nobody answers. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 4.1 · Proposals, not actions

- **The problem.** Proposals were recorded and nothing could ever happen to them, while step 0.1's access map forbids the agent any scope that changes a system.
- **Our approach.** An act tool, `decide`, that only a named supervisor (`dock:approve`, a `name` claim) of the same depot, who is not the person who proposed the change (compared by subject, not by program), can call, once; the server carries out the move itself and records who decided and when. Every call writes one line in step 2.4's audit trail, refusals included.
- **In production?** Yes. Agree with the customer who holds `dock:approve` and which people's tokens carry a name. The four-eyes rule is often a written policy they already have.

### 4.2 · An approval bound to one exact change

- **The problem.** An approval by id can carry out a change the yard no longer matches: a booking that has moved, or a bay that was taken.
- **Our approach.** The supervisor's decision carries a fingerprint of the exact change, including the booking's version; the server refuses a different change, a changed booking, a taken bay, a proposal older than an hour, and a second use. The fingerprint ties the decision to the content on file; who may decide is still the token's job.
- **In production?** Yes, with the version check and the bay check part of the write: `UPDATE … WHERE version = n`, and a unique constraint on the depot, bay and time slot (or a lock on the bay), so a second booking into the same bay fails. Expect "propose again" now and then, and show the agent's next proposal quickly.

### 4.3 · Asking through the protocol

- **The problem.** Every decision meant opening another screen, while the supervisor was already at a client.
- **Our approach.** MCP elicitation through the SDK's resolver (`Resolve` and `Elicit`), which works under 2026-07-28's round trip and the older 2025-11-25 request: a yes-or-no form built only from the change's facts, asked only of a person who may decide, with closing the form treated as no answer, a clear message for a client that cannot ask, and every check run again after the answer.
- **In production?** Yes, with the clients the customer uses checked to show such forms to the person and never to the model.

### 4.4 · Nobody answers

- **The problem.** A proposal nobody reads waits for ever, and the lorry arrives with no bay.
- **Our approach.** A LangGraph run per proposal, paused at an interrupt with a deadline; a scheduled deadline check that escalates to the regional transport manager after 15 minutes and expires the proposal after 30; a late answer refused; an `approved` node that checks the yard again and is safe to run twice; the pause saved with `durability="sync"`, so a new process carries on. Escalations and expiries are audited too.
- **In production?** Yes, with a database checkpointer, the customer's scheduler and notifications, and a deadline check that queries only the runs that wait.

## Check questions

```question
id: recap-who-said-yes
prompt: The head of security asks who approved last night's move of BK-MID-004. Where is the answer?
options:
  - In the model's reply to the coordinator
  - In the proposal's record (who decided, by name and subject, and when), with the audit line of step 2.4 for the call
  - In the supervisors' screen's own history
answer: In the proposal's record (who decided, by name and subject, and when), with the audit line of step 2.4 for the call
explanation: >-
  What the model says is not a record. The server records who proposed, who decided and when, from signed tokens.
```

```question
id: recap-act-tier
prompt: Which caller can make a booking move on this server?
options:
  - The coordinator, with dock:propose
  - Any supervisor's screen, because it holds dock:approve as a program
  - None directly; the server moves it when a named supervisor of the depot, who did not propose it, approves that exact change
answer: None directly; the server moves it when a named supervisor of the depot, who did not propose it, approves that exact change
explanation: >-
  The act tier belongs to the server, triggered by a person's checked decision. That is step 0.1's access map, held in
  code.
```

```question
id: recap-permission-table
prompt: In your own words, what does the permission table for the dock server look like at the end of Module 4?
answer: >-
  Read (free bays, whoami): dock:read, for the caller's own depot. Waiting proposals and the change on file: the
  supervisors (dock:approve). Draft (propose a move): the coordinator, with dock:propose, logged. Act (decide): a
  named supervisor of the depot, not the proposer, for the exact change, once, logged; after 15 minutes the regional
  transport manager (dock:approve-regional) instead, and after 30 nobody. Every call, refusals included, is logged.
explanation: >-
  Tier, scope, who approves and what is logged: the four columns that edition 6 of the Forward Deployed newsletter
  asks for.
```

## Further reading

- [MCP specification: elicitation](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation), how a server asks the person at the client, and [multi round-trip requests](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr), the round trip that carries the question in 2026-07-28
- [The 2025-11-25 elicitation page](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation), the older request in the middle of a call
- [LangGraph: interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), including why a node runs again from its start
- [LangChain and LangGraph, lesson 10](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/10/README.md), interrupts and resuming
- [The depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), the portfolio project this course builds

**Next:** Module 5 drives these servers with the Claude Agent SDK, starting with [step 5.1, the agent loop as a library](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/50/README.md). Module 3, coming soon, builds the client's side of the sign-in; the [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md) describes it.
