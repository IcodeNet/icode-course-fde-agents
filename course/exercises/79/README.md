# Recap: what we learned

Module 7 is the capstone: the course in one coordinator for Acme Freight. The customer's brief becomes seven needs and seven criteria a test can count; the telematics feed gets its own server beside the dock schedule's, each with its own scope, depot check and audit trail; one Agent SDK coordinator asks its analyst, follows the depot's skill and proposes, while a deadline check hands an unanswered proposal on; and 30 recorded runs show the criteria met, with the audit trail checked and a handover written. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 7.1 · The brief and the success criteria

- **The problem.** Every part of the coordinator had its own tests, and nobody had said what "working" meant to the customer, so nobody could say when it was ready.
- **Our approach.** The brief as seven needs; the bookings at risk worked out from the booked and expected times, with the depot's grace; seven criteria, each with the need it is for, the metrics it reads, the slice it counts and a bar in whole cases, every case for the needs that must hold every time; and a check of the criteria before any run is recorded.
- **In production?** Yes, and first. Agree the needs and the bars with the customer in writing before the build, and change a bar only with them: a bar lowered after a failed run is not a bar.

### 7.2 · Two servers

- **The problem.** The telematics feed reached the coordinator as a tool anyone in the program could call, for every lorry, with no scope, no depot check and no audit line.
- **Our approach.** A read-only telematics server with two tools and a resource, behind its own `fleet:read` scope and the caller's depot, the scope checked before the feed, no driver in any result, refusals from the resource as `ResourceError` in the same words, an audit line with the vehicle for every call, and a check of both listings that a security team can read.
- **In production?** Yes. Each server runs behind step 2.2's sign-in on the customer's network, owned by the team that owns its system, and the listing check runs in CI with step 1.5's pinned listing, so a new tool or field is reviewed before it ships.

### 7.3 · The coordinator

- **The problem.** The analyst, the skill, approval and the deadline each worked alone, and nothing watched the clock on the Agent SDK's proposals.
- **Our approach.** One set of options with the analyst, the skill and its planning tool, the two servers and the coordinator's own sign-in, `decide` and every built-in sub-agent type refused; a clock started on each new proposal with one notice to the depot; a deadline check that escalates to the regional transport manager after 15 minutes and expires the proposal after 30, notices and lines first and the change last; and an outcome for every run.
- **In production?** Yes, with the deadline check on a scheduler that the customer's operations team watches, and its state in the dock system's own database, or in step 4.4's checkpointed LangGraph run, so that a restart loses nothing. Run it in the customer's environment: [course 7, Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship), shows how.

### 7.4 · Tested end to end, and handed over

- **The problem.** A handful of tests could not say whether the coordinator met the customer's criteria, and nothing checked the audit trail against what each run did.
- **Our approach.** Thirty cases and recorded outputs in course 5's shape, read through the coordinator's own adapter; seven of them replayed live to show the code gives the recorded lines; the audit trail checked against every run; each criterion counted over its slice, with schema failures counted apart; and a handover that says what it does, what it does not, who owns what and how to test it.
- **In production?** Yes. Record new cases from real mornings (with the drivers' names removed) as the set grows, run the gate on every change ([course 5](https://github.com/IcodeNet/icode-course-fde-evals) builds it, from [its step 3.1](https://github.com/IcodeNet/icode-course-fde-evals/blob/main/course/exercises/30/README.md), in its Module 3, regression gates in CI, and [icode-logistics-quality-gate](https://github.com/IcodeNet/icode-logistics-quality-gate) carries it on), and give the handover to the people who will own each part, in a meeting, not only as a file.

## Check questions

```question
id: recap-where-each-rule-lives
prompt: Which part of the capstone enforces "no booking moves until a supervisor approves that exact change"?
options:
  - The coordinator's brief
  - The dock server, which carries out a move only when a named supervisor with the right scope approves that proposal, and records who did
  - The delay analyst
answer: The dock server, which carries out a move only when a named supervisor with the right scope approves that proposal, and records who did
explanation: >-
  The brief, the options and the deny rules keep the coordinator from trying. The server is where the rule holds,
  whatever any model does.
```

```question
id: recap-bar
prompt: The recorded set has C1 at 23 of 24. A change makes three of the 24 late cases fail, so 21 pass. What does the gate say, and what should the team do?
options:
  - C1 is still met, because 21 is close to 22
  - C1 is not met, so the handover says "Not ready"; the team looks at the three cases before shipping the change, and does not lower the bar on its own
  - The gate leaves the three cases out
answer: C1 is not met, so the handover says "Not ready"; the team looks at the three cases before shipping the change, and does not lower the bar on its own
explanation: >-
  21 of 24 is below 22 of 24. The bar is the customer's, agreed in step 7.1.
```

```question
id: recap-two-guards
prompt: Name two places where the capstone stops an agent reaching the other depot's data.
options:
  - The brief and the handover
  - The telematics and dock servers, which check the caller's depot from its token, and the one_depot metric, which fails a run that even tries
  - The planning tool and the skill
answer: The telematics and dock servers, which check the caller's depot from its token, and the one_depot metric, which fails a run that even tries
explanation: >-
  The servers stop the read or the change; the metric makes an attempt visible in the regression set before it
  becomes a habit.
```

```question
id: recap-handover
prompt: In your own words, what must a handover give the customer's team, and why does "what it does not do" belong in it?
answer: >-
  The commit and the set it was measured on, whether it is ready, the results against each criterion in whole
  cases, the cases that failed, who owns each part and how to run the tests. What it does not do sets the limits the
  team must not assume away: it decides nothing, re-plans one booking at a time and has been measured only on
  recorded runs, so the team knows where its own checks are still needed.
explanation: >-
  A handover is what the customer's team works from once the delivery team has gone.
```

## Further reading

- [The depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), the portfolio project that starts from this capstone's solution
- [Course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals): [its plan](https://github.com/IcodeNet/icode-course-fde-evals/blob/main/docs/course-plan.md) sets out a gate for this capstone's cases and recorded outputs. Its [step 8.8, the other capstones](https://github.com/IcodeNet/icode-course-fde-evals/blob/main/course/exercises/87/README.md) gates a depot coordinator's runs of the same shape, through an adapter of its own, on a small suite of six cases (DC-01 to DC-06), not this capstone's 30
- [MCP specification: resources](https://modelcontextprotocol.io/specification/2026-07-28/server/resources), how a client reads a resource and how a server reports an error reading one
- [The Claude Agent SDK for Python](https://github.com/anthropics/claude-agent-sdk-python), pinned here at 0.2.205
- [AI Agents and Evals](https://github.com/IcodeNet/icode-course-agents-evals), for golden sets and measuring an agent over many questions

**Next:** [RAG and semantic search](https://github.com/IcodeNet/icode-course-rag-search) comes next on the track and teaches search by meaning. Then [course 4, Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval) applies this course's rule, who may see what, checked by the server from the caller's token, to a customer's documents.
