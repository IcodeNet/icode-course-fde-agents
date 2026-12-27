# Recap: what we learned

Module 4 answers the second half of a security team's first question, "who said yes?". The agent proposes, a named person decides, and the server carries out only that exact decision, once, with a clock that escalates when nobody answers. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 4.1 · Proposals, not actions

- **The problem.** Proposals were recorded and nothing could ever happen to them, while step 0.1's access map forbids the agent any scope that changes a system.
- **Our approach.** An act tool, `decide`, that only a named supervisor (`dock:approve`, a `name` claim) of the same depot, who did not propose the change, can call, once; the server carries out the move itself.
- **In production?** Yes. Agree with the customer who holds `dock:approve` and which people's tokens carry a name. The four-eyes rule is often a written policy they already have.

### 4.2 · An approval bound to one exact change

- **The problem.** An approval by id can carry out a change the yard no longer matches: a booking that has moved, or a bay that was taken.
- **Our approach.** The supervisor approves a fingerprint of the exact change, including the booking's version; the server refuses a different change, a changed booking, a taken bay, a proposal older than an hour, and a second use.
- **In production?** Yes. Expect "propose again" now and then, and show the agent's next proposal quickly.

### 4.3 · Asking through the protocol

- **The problem.** Every decision meant opening another screen, while the supervisor was already at a client.
- **Our approach.** MCP elicitation: a yes-or-no form built only from the change's facts, asked only of a person who may decide, with closing the form treated as no answer, and a clear message for a client that cannot ask.
- **In production?** Yes, with the clients the customer uses checked to show such forms to the person and never to the model.

### 4.4 · Nobody answers

- **The problem.** A proposal nobody reads waits for ever, and the lorry arrives with no bay.
- **Our approach.** A LangGraph run per proposal, paused at an interrupt with a deadline; a scheduled deadline check that escalates to the regional transport manager after 15 minutes and expires the proposal after 30; the pause saved, so a new process carries on.
- **In production?** Yes, with a database checkpointer and the customer's scheduler and notifications.

## Check questions

```question
id: recap-who-said-yes
prompt: The head of security asks who approved last night's move of BK-MID-004. Where is the answer?
options:
  - In the model's reply to the coordinator
  - In the proposal's decided_by, a named person from their token, with the audit line of step 2.4 for the call
answer: In the proposal's decided_by, a named person from their token, with the audit line of step 2.4 for the call
explanation: >-
  What the model says is not a record. The server records who proposed, who decided and when, from signed tokens.
```

```question
id: recap-act-tier
prompt: Which caller can make a booking move on this server?
options:
  - The coordinator, with dock:propose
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
  Read (bay plan, free bays, waiting proposals, the change on file): runs freely, for the caller's own depot. Draft
  (propose a move): the coordinator, logged. Act (decide): a named supervisor of the depot, not the proposer, for the
  exact change, once, logged, with escalation after 15 minutes.
explanation: >-
  Tier, scope, who approves and what is logged: the four columns that edition 6 of the Forward Deployed newsletter
  asks for.
```

## Further reading

- [MCP specification: elicitation](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation), how a server asks the person at the client
- [LangChain and LangGraph, lesson 10](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/10/README.md), interrupts and resuming
- [The depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), the portfolio project this course builds

**Next:** Module 3, coming soon, builds the client's side of the sign-in, and Module 5 drives these servers with the Claude Agent SDK. The [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md) describes both.
