# Nobody answers

## Concept

Steps 4.1 to 4.3 make every move wait for a named supervisor's yes. They say nothing about a supervisor who never answers. A proposal made at 06:40 for a lorry due at 07:00 that nobody reads is as bad as no proposal: the lorry arrives and there is no bay. Step 4.2 expires a proposal after an hour, but only when someone tries to decide it, which nobody does. The waiting needs a clock, and a rule for when the clock runs out: tell someone higher up, and in the end tell the coordinator that its proposal is dead.

The coordinator this course builds towards has this rule: if nobody at the depot decides within 15 minutes, the regional transport manager is alerted and takes over the decision (step 7.3 of the [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md), part of the capstone, which is coming).

## Theory

**One run per proposal, and a pause that is saved.** Each proposal gets a LangGraph run, whose thread id is the proposal id. The run reaches the node `wait`, which calls `interrupt(...)`. As [LangChain lesson 10](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/10/README.md) shows, an interrupt stops the run, saves its state with the checkpointer of [lesson 9](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/09/README.md), and returns. Nothing waits in memory. A later call with `Command(resume=...)` loads the state and carries on from the interrupt, with the value it is given. This step adds the two things those lessons leave out: a **deadline**, and a decision that comes from more than one place.

```text
START ─► wait ─┬─ approve ─────────────► approved (carry out) ─► END
   (interrupt) ├─ reject ──────────────► rejected ───────────► END
               ├─ timeout at level 1 ──► escalate (tell the regional manager; she decides now; 15 more minutes) ─► wait
               └─ timeout at level 2 ──► expire (tell the coordinator) ───────────────────────► END
```

**Two ways to resume.** A person resumes the run with their decision: `answer` checks who they are with step 4.1's rules (the four-eyes rule by subject, as in step 4.1), that the deadline has not passed, and, once the run is escalated, that the caller is the regional transport manager, and only then resumes it with `{"answer": "approve" | "reject", "decided_by": name, "decider": subject, "at": now}`. Nobody can resume it with a timeout except the deadline check.

**A late answer is refused, even when the check is late.** If the scheduler is down for three hours, the run is still at level 1 with a deadline long gone. A supervisor's yes then must not count: the decision has passed to the regional manager, or to nobody. So `answer` takes `now` too, and refuses when `now` is after the run's deadline, and the screen refuses after the proposal's `decide_by`: "PR-0001 passed its deadline; the deadline check passes it on."

**Escalation hands the decision on, on the proposal itself.** At level 2 the depot has had its 15 minutes, and the decision belongs to the regional transport manager. A run is not the only way to decide: the supervisors' screen calls step 4.1's `decide`, and the chat step 4.3's `confirm_move`. So the rule lives on the proposal, where every way to decide reads it. Each proposal has `needs`, the scope a decider must hold (`dock:approve` at first), and `decide_by`, the time after which no decision counts. `start` sets `decide_by` to the first deadline; `escalate` sets `needs` to `dock:approve-regional`, which only the regional manager's token holds, and `decide_by` to the new deadline. Step 4.1's `decide`, step 4.2's and 4.3's `check_decider`, this step's `answer` and the given `decide_on_screen` all check both. Tests show a depot supervisor refused after the escalation, on the screen and through `answer`, and the regional manager accepted.

**A node runs again from its start.** When a run resumes, LangGraph runs the node that paused again from its first line, and `interrupt(...)` this time returns the resume value instead of pausing ([LangGraph's interrupts guide](https://docs.langchain.com/oss/python/langgraph/interrupts): "the runtime restarts the entire node from the beginning", so "any code that ran before the interrupt will execute again"; a test in `tests/test_sdk.py` shows it with the pinned langgraph). That is why `wait` does nothing before its `interrupt`: anything there would run twice. A node can also run twice after a crash: if the process stops after `approved` has moved the booking but before the checkpoint records that `approved` finished, the run is left stopped before `approved`, waiting for nobody. The deadline check carries such a run on (`stopped_midway`, then `app.invoke(None, ...)`), so `approved` runs again; a test crashes the dock system once in the middle of an approval and lets the next check finish it. Three things make that safe:

- **`durability="sync"`.** Every `invoke` in this step passes it, so each step's checkpoint is saved before the next step starts. LangGraph 1.3.6's default, `"async"`, saves it while the next step runs, which leaves a wider gap (the `Durability` type in `langgraph/types.py` describes the three modes).
- **An `approved` node that is safe to run twice.** It checks first whether this run has already done the move (the proposal is "done", decided by this run's person at this run's time) and then returns "done" without moving anything. A test runs the node twice.
- **Each notice and audit line sent once.** Every notice and audit line from a node carries an event id, such as `PR-0001:1:escalated` (the proposal, the level that timed out, and what happened), and the outbox and the audit trail skip an id they already hold. A node also sends its notices and writes its lines first and changes the proposal's status last: a crash in between leaves the proposal waiting, so the retry does the whole step, and the ids keep it from repeating what was already sent. Tests run `escalate`, `expire` and `rejected` twice, and make the coordinator's notice fail once in `expire`.

**A decision made outside the run wins.** A run can wait 30 minutes, and meanwhile someone can decide the proposal on the supervisors' screen (step 4.1's `decide`, which here is the given `decide_on_screen`). So `approved`, `rejected`, `escalate` and `expire` each start by checking that the proposal is still "waiting". If it is not, the node changes nothing and sends nothing: the run ends "already decided", with the reason ("PR-0001 is already done."). Without that check, a late reject would mark a move that has happened as rejected, and a deadline would tell the regional manager about a proposal that nobody needs to decide. Tests cover both.

**Check again at the moment of the move.** The yard moves too. `approved` then runs step 4.2's `still_true`: the booking unchanged and the bay free. Otherwise the run ends "expired", with the reason, and the coordinator is told it, so it can propose again on the yard as it is. The node writes its own "expired" line too (client id `acme-dock-run`, the run itself, with the approver as subject), so the trail shows the expiry even when the deadline check, not `answer`, finishes the step.

**The deadline check and a late answer at the same moment.** Here the two run one after the other in one process. At a customer the scheduler and a person's answer can resume the same run in two processes at once. The checks in `approved` hold only if the database makes them part of the write, as step 4.2 explains: the booking's version in the update, and a unique constraint on the bay and time slot (or a lock), so that even then the lorry moves at most once and no second lorry gets its bay. One more race is about authority: `answer` checks the caller at level 1, and before it resumes the run, the scheduler escalates it. So `answer` sends the level it checked with its decision; a decision checked at an older level does not count, the run goes back to `wait`, and `answer` says "PR-0001 was escalated while you decided; the regional transport manager decides it." A test plays the scheduler in between.

**Audited.** `answer` writes one audit line through the given `audited`, as step 2.4's guard does for a tool; an answer that finds the proposal already decided is a "failed" line. The escalate and expire nodes each write a line too, with the deadline check as the caller (client id `acme-deadline-check`, a program) and the outcome "escalated" or "expired", at the time the check resumed the run. So the trail shows who decided, and also that nobody did.

**What fires the escalation.** A paused run does nothing by itself, because nothing of it is running. So something outside it has to look at the clock. `deadline_check(app, saver, now)` is that something. It is run on a schedule (at a customer, every minute, by the same scheduler that runs their other jobs). It lists every saved run (here with `saver.list(None)`, every checkpoint there is; at a customer, a query for the runs paused at `wait` with a deadline before now, so the check stays quick with thousands of finished runs), carries on any run that stopped midway, and resumes with `{"answer": "timeout"}` each one that is paused at `wait` with its deadline at or before `now`. At level 1 that means escalating: tell the regional transport manager, hand her the decision, and set a new deadline 15 minutes later. At level 2 it means expiring: the proposal becomes "expired", and the coordinator is told to propose again if the move is still needed. A check that runs late does one step at a time. After three hours with no answer it escalates first, so nobody is skipped.

**Time as an argument.** `now` is passed in, never read from the computer's clock inside the check. A test of "15 minutes later" is one number, it takes no time, and it gives the same answer every run.

**Surviving a restart.** The saved state, not the program, holds each pause. A new process that compiles the same graph with the same checkpointer finds every waiting run and carries on: a test does exactly that. The tests use `InMemorySaver`, which keeps the checkpoints in the process's memory, so "a new process" here is a new compiled graph sharing the same saver. At a customer the checkpointer is a database, such as LangGraph's SQLite or Postgres savers, so the pauses outlive the process itself.

**Why LangGraph here.** The [depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator) needs this pause, deadline and escalation. This course builds them with LangGraph's checkpoints and interrupts, which the track already teaches, rather than with a separate workflow engine; the [course plan's departures](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md#departures-from-fde-trackmd) say why.

## Check questions

```question
id: who-fires
prompt: A run pauses at wait with a deadline of 07:00. What makes the escalation happen at 07:00?
options:
  - The paused run wakes itself up at 07:00
  - The supervisor's screen, which counts down and sends the timeout
  - A deadline check outside the run, run on a schedule, that finds paused runs past their deadline and resumes them with a timeout
answer: A deadline check outside the run, run on a schedule, that finds paused runs past their deadline and resumes them with a timeout
explanation: >-
  A paused run is saved state, with nothing of it running. Something outside has to look at the clock; the scheduler
  runs deadline_check every minute.
```

```question
id: no-skip
prompt: The scheduler was down for three hours. When it runs again, what happens to a proposal that nobody answered?
options:
  - It expires at once, because both deadlines have passed
  - Nothing, because a check that missed its minute skips the run
  - It escalates first, so the regional manager is told and gets their 15 minutes from the deadline, and expires only on a later check
answer: It escalates first, so the regional manager is told and gets their 15 minutes from the deadline, and expires only on a later check
explanation: >-
  Each check moves a run one step. Nobody in the chain is skipped, and the next check, already past the new deadline,
  expires it and tells the coordinator.
```

```question
id: late-yes
prompt: The scheduler is down. At 09:40 a supervisor approves a proposal whose deadline was 07:00, and the run is still at level 1. What happens?
options:
  - The move is carried out, because the run is still waiting at wait
  - The answer is refused, because answer checks the deadline itself and the decision has passed on
  - The move is carried out and the regional manager is told afterwards
answer: The answer is refused, because answer checks the deadline itself and the decision has passed on
explanation: >-
  The deadline is a rule about who may decide, so it is checked where the decision comes in, not only by the
  scheduler. When the check runs again, it escalates the run.
```

```question
id: twice
prompt: Why does the approved node first check whether this run has already moved the booking?
options:
  - Because LangGraph never runs a node twice
  - Because a node runs again from its start after a resume or a crash, and a second run must not move the lorry again
  - Because the supervisor might click approve twice
answer: Because a node runs again from its start after a resume or a crash, and a second run must not move the lorry again
explanation: >-
  A node's work is redone from its first line when it runs again. A node that changes a system checks first whether
  its change is already made, so running it twice has the effect of running it once.
```

```question
id: restart
prompt: In your own words, why does a proposal still wait correctly after the program that started it has stopped?
answer: >-
  The pause is saved by the checkpointer, keyed by the proposal id, not kept in the running program. A new program
  that compiles the same graph with the same saved state finds the run at wait and carries on from there; at a
  customer the saved state is in a database.
explanation: >-
  Durable pauses are what let one server handle many proposals that wait minutes or hours, through restarts.
```

## Hands-on

`dock.py`, `access.py` and `audit.py` are given. `main.py` gives `Run` (the state), `Outbox`, the deadline, the people to tell and `REGIONAL_SCOPE`, `SCHEDULER`, `still_true`, `carry_out`, `node`, `thread`, `start`, `waiting_at`, `stopped_midway` and `audited`. Write three functions, and read `test_main.py` first:

- `build_graph(yard, outbox, audit)`: the five nodes and their edges, as the diagram shows, with nodes that leave a decision made elsewhere alone, an `approved` node that checks again, and every node safe to run twice.
- `answer(app, yard, audit, proposal_id, decision, caller, now)`: a person's decision, checked, then resumed.
- `deadline_check(app, saver, now)`: every run that stopped midway carried on, and every waiting run past its deadline resumed with a timeout.

Mistakes the tests catch: a late answer let through, a depot supervisor deciding after the escalation, a node that overwrites a decision made on the screen, an `approved` node that trusts the yard or moves the lorry twice, a notice sent twice, a run left stopped after a crash, the four-eyes rule by program, and an escalation, expiry or answer with no audit line.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/46   # this step's folder: 46 is step 4.4
python main.py
```

It shows nothing at 14 minutes, the escalation at 15, and the regional manager approving the move from a new compiled graph, with every notification sent and every audit line.

## Recap and next

Every proposal has a clock: the depot's supervisors first, the regional transport manager after 15 minutes, and a clear end after 30, with the pause saved so that it survives a restart, a late yes refused, and a move that happens once, onto a bay that is still free. **Next:** the recap of Module 4.
