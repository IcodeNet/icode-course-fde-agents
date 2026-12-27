# Nobody answers

## Concept

Steps 4.1 to 4.3 make every move wait for a named supervisor's yes. They say nothing about a supervisor who never answers. A proposal made at 06:40 for a lorry due at 07:00 that nobody reads is as bad as no proposal: the lorry arrives and there is no bay. Step 4.2 expires a proposal after an hour, but only when someone tries to decide it, which nobody does. The waiting needs a clock, and a rule for when the clock runs out: tell someone higher up, and in the end tell the coordinator that its proposal is dead.

The logistics portfolio's depot coordinator has exactly this rule: if the depot manager does not respond within 15 minutes, the regional transport manager is alerted.

## Theory

**One run per proposal, and a pause that is saved.** Each proposal gets a LangGraph run, whose thread id is the proposal id. The run reaches the node `wait`, which calls `interrupt(...)`. As [LangChain lesson 10](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/10/README.md) shows, an interrupt stops the run, saves its state with the checkpointer of [lesson 9](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/09/README.md), and returns. Nothing waits in memory. A later call with `Command(resume=...)` loads the state and carries on from the interrupt, with the value it is given. This step adds the two things those lessons leave out: a **deadline**, and a decision that comes from more than one place.

```text
START ─► wait ─┬─ approve ─────────────► approved (carry out) ─► END
   (interrupt) ├─ reject ──────────────► rejected ───────────► END
               ├─ timeout at level 1 ──► escalate (tell the regional manager; 15 more minutes) ─► wait
               └─ timeout at level 2 ──► expire (tell the coordinator) ───────────────────────► END
```

**Two ways to resume.** A person resumes the run with their decision: `answer` checks who they are with step 4.1's rules, and only then resumes it with `{"answer": "approve" | "reject", "decided_by": name}`. Nobody can resume it with a timeout except the deadline check.

**What fires the escalation.** A paused run does nothing by itself, because nothing of it is running. So something outside it has to look at the clock. `deadline_check(app, saver, now)` is that something. It is run on a schedule (at a customer, every minute, by the same scheduler that runs their other jobs). It lists every saved run, and resumes with `{"answer": "timeout"}` each one that is paused at `wait` with its deadline at or before `now`. At level 1 that means escalating: tell the regional transport manager and set a new deadline 15 minutes later. At level 2 it means expiring: the proposal becomes "expired", and the coordinator is told to propose again if the move is still needed. A check that runs late does one step at a time. After three hours with no answer it escalates first, so nobody is skipped.

**Time as an argument.** `now` is passed in, never read from the computer's clock inside the check. A test of "15 minutes later" is one number, it takes no time, and it gives the same answer every run.

**Surviving a restart.** The saved state, not the program, holds each pause. A new process that compiles the same graph with the same checkpointer finds every waiting run and carries on: a test does exactly that. The tests use `InMemorySaver`, which keeps the checkpoints in the process's memory, so "a new process" here is a new compiled graph sharing the same saver. At a customer the checkpointer is a database, such as LangGraph's SQLite or Postgres savers, so the pauses outlive the process itself.

**The portfolio and this course.** The [depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator) describes this loop with a durable workflow engine. This course uses LangGraph's checkpoints and interrupts, which the track already teaches, for the same pause, deadline and escalation.

## Check questions

```question
id: who-fires
prompt: A run pauses at wait with a deadline of 07:00. What makes the escalation happen at 07:00?
options:
  - The paused run wakes itself up at 07:00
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
  - It escalates first, so the regional manager is told and gets their 15 minutes from the deadline, and expires only on a later check
answer: It escalates first, so the regional manager is told and gets their 15 minutes from the deadline, and expires only on a later check
explanation: >-
  Each check moves a run one step. Nobody in the chain is skipped, and the next check, already past the new deadline,
  expires it and tells the coordinator.
```

```question
id: time-argument
prompt: Why does deadline_check take now as an argument instead of reading the clock?
options:
  - Because reading the clock is slow
  - So that a test of 15 minutes later is one number, takes no time and gives the same answer every run
answer: So that a test of 15 minutes later is one number, takes no time and gives the same answer every run
explanation: >-
  Code that reads the clock itself can only be tested by waiting. Passing the time in makes it a plain value.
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

`dock.py` and `access.py` are given. `main.py` gives `Run` (the state), `Outbox`, the deadline and the people to tell, `carry_out`, `thread`, `start` and `waiting_at`. Write three functions, and read `test_main.py` first:

- `build_graph(yard, outbox)`: the five nodes and their edges, as the diagram shows.
- `answer(app, yard, proposal_id, decision, caller)`: a person's decision, checked, then resumed.
- `deadline_check(app, saver, now)`: every waiting run past its deadline, resumed with a timeout.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/46   # this step's folder: 46 is step 4.4
python main.py
```

It shows nothing at 14 minutes, the escalation at 15, and the regional manager approving the move from a new compiled graph, with every notification sent.

## Recap and next

Every proposal has a clock: the depot's supervisors first, the regional transport manager after 15 minutes, and a clear end after 30, with the pause saved so that it survives a restart. **Next:** the recap of Module 4.
