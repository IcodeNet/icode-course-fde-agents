# Proposals, not actions

## Concept

Modules 1 and 2 give the dock server a draft tier: `propose_move` records a proposal and changes nothing. Nothing ever happens to that proposal. No tool decides it and no tool carries it out, so the lorry that is running late still has no bay. The coordinator is no use until a proposal can become a move. But step 0.1's access map says an agent never holds a scope that changes a system, and step 0.2 showed what a model does with a tool that moves bookings at once.

This step adds the **act** tier the safe way. The agent proposes. A named person approves or rejects, and the server carries out the move only when a person approves it. Edition 6 of the Forward Deployed newsletter puts it this way: read freely, draft carefully, act only with a person's yes, and write it all down.

## Theory

**Human approval in the server, not in the client.** [LangChain lesson 6](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/06/README.md) pauses an agent before a risky tool with approval middleware. [Lesson 10](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/10/README.md) does it with an interrupt in a graph. Both live in the agent's program, so they protect the customer only from that one agent. Another client, a script, or the same agent built without the middleware could still call a tool that moves bookings. Here the server holds the rule. No tool moves a booking except `decide`, and `decide` carries out only an approved proposal, decided by a person who may approve it.

**The three tiers on this server.**

| Tier | Tool | Who calls it | What it changes |
|---|---|---|---|
| Read | `free_bays`, `whoami`, `waiting` | The agent, the supervisors' screen | Nothing |
| Draft | `propose_move` | The agent (`dock:propose`) | A new proposal, status "waiting" |
| Act | `decide` | A supervisor (`dock:approve`) | Approve: the booking moves, once. Reject: nothing moves |

`decide` is annotated `destructive_hint=True`: it overwrites where a lorry goes, and a client that shows a warning before such tools should show one here.

**Who may decide.** `decide` checks, in order:

1. **The scope.** `dock:approve` is a supervisor's scope. The coordinator does not hold it, so the agent cannot approve anything, its own proposals or anyone else's. This is step 0.1's access map, enforced.
2. **A named person.** The approval is a person's word, so the token must be a person's. It carries a `name` claim, which a program's token, from the client credentials of Module 3 (coming soon, see the [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md)), does not. A program that was somehow given `dock:approve` still cannot decide.
3. **The proposal, and its depot.** A supervisor of the North West hub decides only North West proposals.
4. **Not their own.** Whoever proposed a change does not decide it. This is called the **four-eyes rule**: two people see every change. A supervisor's screen that proposes a move needs another supervisor to approve it.
5. **Once.** A proposal that is no longer "waiting" cannot be decided again. A second approval does not move the booking twice.

Each refusal is a `Refused` with a message the caller can act on, so step 2.4's audit trail would log it as "refused".

**What is recorded.** Each proposal keeps who proposed it (from step 2.3) and who decided it (the person's name). The booking's `version` goes up with every change; step 4.2 uses it. With the audit line of step 2.4, the answer to "who said yes?" is one lookup.

**Testing.** The server runs in memory. Each test sets the signed-in caller with `signed_in(...)` where the SDK's sign-in puts it, as step 2.3's tests do. At a customer the same tools sit behind step 2.2's sign-in.

## Check questions

```question
id: why-server-side
prompt: The coordinator is built with LangChain's approval middleware, which asks a person before any move. Why does the server still decide who may approve?
options:
  - It does not need to, because the middleware already asks
  - Because the middleware protects only that one agent, and any other client could call a tool that moves bookings
answer: Because the middleware protects only that one agent, and any other client could call a tool that moves bookings
explanation: >-
  A rule in the client is a rule for that client. A rule in the server holds for every caller, including a script
  and an agent built without the middleware.
```

```question
id: four-eyes
prompt: A supervisor proposes a move from the supervisors' screen and then calls decide on it. What happens?
options:
  - It is approved, because supervisors hold dock:approve
  - It is refused, because whoever proposed a change does not decide it, so another supervisor must
answer: It is refused, because whoever proposed a change does not decide it, so another supervisor must
explanation: >-
  The four-eyes rule needs two people for every change. The proposal records proposed_by, and decide compares it with
  the caller.
```

```question
id: named-person
prompt: A program's token is given dock:approve by mistake. Can it approve a move?
options:
  - Yes, because it has the scope
  - No, because a decision needs a named person, and a program's token has no name claim
answer: No, because a decision needs a named person, and a program's token has no name claim
explanation: >-
  The scope says what a caller may do; the name says a person did it. An approval is a person's word, so both are
  checked.
```

```question
id: decided-once
prompt: In your own words, why must decide refuse a proposal that is already done?
answer: >-
  A second approval, sent by a retry or a double click, would otherwise carry out the move again, or approve a
  proposal that someone else has rejected. Each proposal is decided once, and its status says how.
explanation: >-
  An act must happen at most once. Step 4.2 ties each approval to one exact change as well.
```

## Hands-on

`dock.py` (the yard, proposals with a status, a version on each booking) and `access.py` (step 2.3's checks, with `dock:approve` and the person's name) are given. `main.py` gives `add_module_2_tools` and `signed_in`. Write three functions, and read `test_main.py` first:

- `carry_out(yard, proposal)`: the move, the version, the status.
- `decide(yard, proposal_id, decision, caller)`: every check in order, then reject or carry out.
- `make_dock_server(yard)`: `propose_move`, `waiting` and `decide`, one per tier.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/40   # this step's folder: 40 is step 4.1
python main.py
```

It shows the agent's proposal, the booking still at its bay, a named supervisor's approval, and the booking moved.

## Recap and next

The act tier exists, and only a named supervisor of the right depot, who did not propose the change, can trigger it, once. **Next:** step 4.2 ties each approval to one exact change: if the booking moves, or the free bay is taken, between the proposal and the decision, the approval no longer applies.
