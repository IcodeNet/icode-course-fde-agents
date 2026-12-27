# Proposals, not actions

## Concept

Modules 1 and 2 give the dock server a draft tier: `propose_move` records a proposal and changes nothing. Nothing ever happens to that proposal. No tool decides it and no tool carries it out, so the lorry that is running late still has no bay. The coordinator is no use until a proposal can become a move. But step 0.1's access map says an agent never holds a scope that changes a system, and step 0.2 showed what a model does with a tool that moves bookings at once.

This step adds the **act** tier the safe way. The agent proposes. A named person approves or rejects, and the server carries out the move only when a person approves it. Edition 6 of the Forward Deployed newsletter puts it this way: read freely, draft carefully, act only with a person's yes, and write it all down.

## Theory

**Human approval in the server, not in the client.** [LangChain lesson 6](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/06/README.md) pauses an agent before a risky tool with approval middleware. [Lesson 10](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/10/README.md) does it with an interrupt in a graph. [FDE course 2, step 3.4](https://github.com/IcodeNet/icode-course-fde-models/blob/main/course/exercises/36/README.md) does the same with the model's API: the model asks for a change and only a member of staff makes it. All three live in the agent's program, so they protect the customer only from that one agent. Another client, a script, or the same agent built without the middleware could still call a tool that moves bookings. Here the server holds the rule. No tool moves a booking except `decide`, and `decide` carries out only an approved proposal, decided by a person who may approve it.

**The three tiers on this server.**

| Tier | Tool | Who calls it | What it changes |
|---|---|---|---|
| Read | `free_bays`, `whoami` | The agent, the supervisors' screen (`dock:read`) | Nothing |
| Read | `waiting` | The supervisors' screen (`dock:approve`) | Nothing |
| Draft | `propose_move` | The agent (`dock:propose`) | A new proposal, status "waiting" |
| Act | `decide` | A supervisor (`dock:approve`) | Approve: the booking moves, once. Reject: nothing moves |

`decide` is annotated `destructive_hint=True`: it overwrites where a lorry goes, and a client that shows a warning before such tools should show one here.

**Who may decide.** `decide` checks, in order:

1. **The scope.** `dock:approve` is a supervisor's scope. The coordinator does not hold it, so the agent cannot approve anything, its own proposals or anyone else's. This is step 0.1's access map, enforced.
2. **A named person.** The approval is a person's word, so the token must be a person's. It carries a `name` claim, which a program's token, from the client credentials of Module 3 (coming soon, see the [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md)), does not. A program that was somehow given `dock:approve` still cannot decide.
3. **The proposal, and its depot.** A supervisor of the North West hub decides only North West proposals.
4. **Not their own.** Whoever proposed a change does not decide it. This is called the **four-eyes rule**: two people see every change. The rule compares **people, not programs**. Every token names two things: the program that asked for it, its **client id** (`client_id`), and who signed in, its **subject** (the `sub` claim, an id from the identity provider that never changes for that person). The supervisors' screen is one program, `acme-ops-screen`, for every supervisor at every depot, so comparing client ids would refuse a second supervisor on the same screen, and would let A. Supervisor (subject `emp-2214`, an employee number) approve a move that the coordinator proposed for her, acting with her token (step 3.3's token exchange gives it one with her subject; a coordinator signed in as itself records its own subject, `acme-coordinator`). So each proposal records both: `proposed_by`, the program, and `proposer`, the person. `decide` compares the caller's subject with `proposer`.
5. **Once.** A proposal that is no longer "waiting" cannot be decided again. A second approval does not move the booking twice.
6. **The proposal's own rule.** Each proposal says which scope its decider needs (`needs`, `dock:approve` at first) and until when a decision counts (`decide_by`). Step 4.4 sets them, when nobody decides in time; `decide` checks both, so the rule holds on the screen as well as in step 4.4's run.

Each refusal is a `Refused` with a message the caller can act on.

**What is recorded.** Each proposal keeps who proposed it (program and person), who decided it (`decided_by`, the name to show on a screen, and `decider`, the subject), and when (`decided_at`). The booking's `version` goes up with every change; step 4.2 uses it.

**The audit trail.** Every tool on this server, the read tools included, runs through step 2.4's `guard`, given in `audit.py`, which writes exactly one line per call: the time in UTC, the client id, the subject, the tool, the typed arguments, and the outcome, "done", "refused" (a `Refused`, or no sign-in) or "failed" (any other error, such as an unknown proposal). A refusal is written too: a program that keeps trying to approve is worth knowing about. With the proposal's record and this line, the answer to "who said yes, and when?" is one lookup.

**Testing.** The server runs in memory. Each test sets the signed-in caller with `signed_in(...)` where the SDK's sign-in puts it, as step 2.3's tests do. At a customer the same tools sit behind step 2.2's sign-in.

## Check questions

```question
id: why-server-side
prompt: The coordinator is built with LangChain's approval middleware, which asks a person before any move. Why does the server still decide who may approve?
options:
  - It does not need to, because the middleware already asks
  - Because the model might skip the middleware when it is in a hurry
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
  - It is approved, because the proposal came from the screen and the decision comes from the screen too
answer: It is refused, because whoever proposed a change does not decide it, so another supervisor must
explanation: >-
  The four-eyes rule needs two people for every change. The proposal records the proposer's subject, and decide
  compares it with the caller's subject.
```

```question
id: named-person
prompt: A program's token is given dock:approve by mistake. Can it approve a move?
options:
  - Yes, because it has the scope
  - No, because a decision needs a named person, and a program's token has no name claim
  - Yes, as long as it did not propose the move itself
answer: No, because a decision needs a named person, and a program's token has no name claim
explanation: >-
  The scope says what a caller may do; the name says a person did it. An approval is a person's word, so both are
  checked.
```

```question
id: people-not-programs
prompt: A. Supervisor (subject emp-2214) asks the coordinator to propose moving BK-MID-004. Then she opens the supervisors' screen and approves it. Which check stops her, and what does it compare?
options:
  - Nothing stops her, because the proposal came from acme-coordinator and the decision from acme-ops-screen
  - The four-eyes check, because it compares the caller's subject with the proposer's subject, and both are emp-2214
  - The scope check, because the coordinator holds dock:propose
answer: The four-eyes check, because it compares the caller's subject with the proposer's subject, and both are emp-2214
explanation: >-
  The client id names a program, and one program serves many people. The subject names the person, whatever program
  they use, so the rule holds across the agent and the screen.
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

`dock.py` (the yard, proposals with a status, a version on each booking), `access.py` (step 2.3's checks, with `dock:approve`, the subject and the person's name) and `audit.py` (step 2.4's audit trail and `guard`) are given. `main.py` gives `add_module_2_tools` and `signed_in`. Write three functions, and read `test_main.py` first:

- `carry_out(yard, proposal)`: the move, the version, the status.
- `decide(yard, proposal_id, decision, caller, at)`: every check in order, then reject or carry out, and record who and when.
- `make_dock_server(yard, audit, now)`: `propose_move`, `waiting` and `decide`, one per tier, each through `guard`. `propose_move` checks `dock:propose` and the booking's depot, and records the caller's client id and subject.

Mistakes the tests catch: comparing client ids instead of subjects, a `propose_move` that skips its scope or depot check, a proposer that comes from anywhere but the token, a decision with no audit line.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/40   # this step's folder: 40 is step 4.1
python main.py
```

It shows the agent's proposal, the booking still at its bay, a named supervisor's approval, the booking moved, and the two audit lines.

## Recap and next

The act tier exists, and only a named supervisor of the right depot, who is not the person who proposed the change, can trigger it, once, with a line in the audit trail. **Next:** step 4.2 ties each approval to one exact change: if the booking moves, or the free bay is taken, between the proposal and the decision, the approval no longer applies.
