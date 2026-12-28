# An audit trail and limits per caller

## Concept

Step 2.3 makes every tool check the caller's scope and depot. The checks work, and nobody can see them work. When Acme Freight's head of security asks "what did the agent touch last night, and what did it try that it was not allowed to?", the server has no answer. And a coordinator caught in a loop can still call the dock server hundreds of times a minute: the model retries, the loop never ends, and the dock system pays for it.

## Theory

**An audit trail.** A record of every call, written by the server, that answers four questions: **who** (the client id from the token), **what** (the tool and its arguments), **when** (the time, in UTC, coordinated universal time, so that lines from different computers sort together) and **with what outcome**. It is written for every call that reaches a tool, allowed or not, because refusals are what a security team reads first: they show what an agent tried. Two kinds of call never reach a tool, so the guard cannot write them: a request with no token or a bad one (the SDK answers 401 or 403 first), and arguments that break the schema (the SDK refuses them before the tool runs). An HTTP access log in front of the server, written by the customer's proxy, records those; a test shows that a schema failure writes no line here.

| Outcome | It means |
|---|---|
| `done` | The tool ran and returned a result |
| `refused` | The caller may not do this: no sign-in, a missing scope, another depot |
| `limited` | The caller was over its rate limit; the tool did nothing |
| `failed` | The caller may do this, and it did not work: a booking that does not exist, or a failure nobody expected, such as the yard's database |

`access.py` raises `Refused`, a kind of `ToolError`, for the checks of step 2.3, so the guard can tell a refusal from a failure. Because `Refused` is a `ToolError`, the guard catches it first.

**Who, exactly.** The line names the client, from `client_id`. When the agent acts for a signed-in person, the line should name that person too; [step 3.3](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/34/README.md) gives the agent a token for a user, and its `sub` claim then joins the line.

**What a line never holds.** The token, which is a secret (step 2.2). And any argument that is not on a short list of typed values (`depot`, `booking_id`, `bay`): those come from fixed sets, so they cannot carry a name, a note or text that a model or a person wrote. An audit log is kept for a long time and read by many people, so what goes in it is chosen, not dumped.

**One guard for every tool.** Writing the audit line inside each tool is easy to forget for the next tool. The guard wraps the work of all three tools, so every call writes exactly one line on every path: success, refusal, limit or failure. It also checks the rate limit before the tool's own checks, so a caller over its limit costs the server almost nothing.

**A rate limit per caller.** Each caller may make 30 calls a minute. The limit is a **sliding window**: the server keeps the times of each caller's allowed calls, forgets those 60 seconds old or older, and allows a call only if fewer than 30 remain. A fixed window, such as "30 per clock minute", lets a caller make 60 calls in two seconds across the turn of a minute; a sliding window does not. A limited call is not added to the history, so a caller that keeps knocking is not locked out for longer. A refused call does count: it reached the server and did work, so a caller probing for other depots is limited like any other. The message says how many seconds to wait, as step 1.4's busy dock system did, so the agent can pause instead of retrying at once.

Every caller has its own history, keyed by the client id from its token: one coordinator in a loop does not slow down the supervisors' screen.

**Time in tests.** The guard reads the time from a `Clock`. The tests use one they move by hand, so a test of "60 seconds later" takes no time and gives the same answer every run.

**In production.** The lines go to the customer's log store, not to a list, and the histories live where every copy of the server can see them, such as a shared cache, when there is more than one copy. The rules stay the same.

## Check questions

```question
id: why-log-refusals
prompt: Why does the server write an audit line for a call that it refuses?
options:
  - To fill the log
  - Because refusals show what an agent tried to do and may not, which is what a security team reads first
answer: Because refusals show what an agent tried to do and may not, which is what a security team reads first
explanation: >-
  A log of only what worked hides the attempts. A coordinator asking for the other depot's plan again and again is a
  sign of a wrong prompt, or of text in its input that is trying to steer it.
```

```question
id: allowed-arguments
prompt: A tool gains a free-text argument, note. Should the audit line keep it?
options:
  - Yes, because more detail is always better
  - No, because free text can hold names or words that someone else wrote, and the log keeps only typed values from fixed sets
answer: No, because free text can hold names or words that someone else wrote, and the log keeps only typed values from fixed sets
explanation: >-
  LOGGED_ARGUMENTS is a list of values that cannot carry personal data. A new argument stays out of the log until
  someone decides it is safe to keep.
```

```question
id: sliding-window
prompt: A caller makes 30 calls at 08:00:59 and 30 more at 08:01:01. With a sliding window of 60 seconds and a limit of 30, how many of the second 30 are allowed?
options:
  - "30, because a new minute has started"
  - "0, because the first 30 are still inside the last 60 seconds"
answer: "0, because the first 30 are still inside the last 60 seconds"
explanation: >-
  A sliding window looks back 60 seconds from each call, wherever the clock's minute turns. A fixed window would
  allow all 60 calls in two seconds.
```

```question
id: guard-not-each-tool
prompt: In your own words, why is the audit written by one guard around every tool instead of inside each tool?
answer: >-
  Every path through every tool then writes exactly one line, including refusals and failures, and a tool added later
  gets the audit and the rate limit by using the guard. A line written inside each tool is easy to forget on one path.
explanation: >-
  Put a rule that must hold for every call in the one place every call passes through.
```

## Hands-on

`dock.py`, `identity.py`, `signin.py` and `access.py` (step 2.3's checks, with `Refused`) are given. `main.py` gives `LOGGED_ARGUMENTS`, the limit, `Clock`, `AuditLog` and `wait_seconds`. Write three functions, and read `test_main.py` first:

- `audit_line(client_id, tool, arguments, outcome, at)`: one line, five keys, nothing secret.
- `allow(history, now, limit, window)`: the sliding-window rate limit.
- `make_dock_server(yard, audit, clock)`: the three tools behind one guard.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/26   # this step's folder: 26 is step 2.4
python main.py
```

It prints four audit lines: a plan read, another depot refused, a booking that does not exist, and a proposal made.

## Recap and next

Every call that reaches a tool leaves one line: who, what, when and how it ended. A refusal is in the log as clearly as a success, and no caller can flood the server. **Next:** the recap of Module 2. Then Module 3 builds the other side, starting with [step 3.1](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/30/README.md): a client that gets its token from the identity provider and signs in.
