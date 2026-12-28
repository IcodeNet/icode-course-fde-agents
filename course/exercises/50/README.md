# The agent loop as a library

## Concept

Modules 1 to 4 build a dock server that any agent can use safely: narrow tools, signed-in callers with one depot each, and no change without a named supervisor's yes. Nothing drives it yet. Module 4's coordinator is a proposal made by hand in a test, and the late lorry still waits for someone to type the call.

This module drives the server with the **Claude Agent SDK**, the Python library that runs Claude Code's own agent loop from your program. [LangChain lesson 8](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/08/README.md) has you build the loop as a graph. The Agent SDK gives you a finished loop instead: the model, the tool calls, the turns and the limits, which you shape with options, permissions and hooks. This first step runs that loop with no tools at all, so that we see what it yields, what it costs, and how it stops.

## Theory

**What the SDK runs.** `claude-agent-sdk` (pinned at 0.2.205) carries the Claude Code program inside the package, version 2.1.358 for this release. `query(prompt=..., options=...)` starts that program, sends it the prompt and yields what it streams back as Python objects. The program does the work: it calls the model, runs tools and keeps the conversation. Your code decides what the program may do.

**The options.** `ClaudeAgentOptions` is one dataclass for everything the run needs. This step's coordinator sets six fields:

| Option | Value | Why |
|---|---|---|
| `system_prompt` | `BRIEF` | What the coordinator is for, and that it never changes a booking itself |
| `tools` | `[]` | None of Claude Code's own tools: no shell, no file editing, no web. `None` would give it Claude Code's default set |
| `allowed_tools` | `[]` | Tools that run without asking. None yet |
| `setting_sources` | `[]` | Read no user, project or local settings file from the computer it runs on. By default Claude Code reads them, and a project's settings can add permission rules and hooks. `SettingSource` names only those three, so an administrator's managed settings, set for every user of the computer, most likely still apply; that is not checked here |
| `permission_mode` | `"dontAsk"` | A tool call that is not allowed is refused, and nobody is asked |
| `max_turns`, `max_budget_usd` | 6, 0.50 | Two limits on one run: how many turns, and how many US dollars. The SDK's docstring says a turn is a user message and the assistant's response; this course's player counts each recorded reply as one turn and stops before the next one, and the tests rely on that count, not on Claude Code's |

The SDK's permission modes are `"default"`, `"acceptEdits"` (file edits run without asking), `"plan"` (no tools run), `"bypassPermissions"` (every tool runs: the SDK's docstring says "Bypass all permission checks"; whether a deny rule still holds under it is not checked here, and this course's player lets every listed tool run), `"dontAsk"` and `"auto"` (a model decides each call). A coordinator for a customer never uses `"bypassPermissions"`; step 5.3 shows why even a hook must not rely on the mode.

**What `query` yields.** The messages arrive in order: a `SystemMessage` with subtype `"init"` (the session's id and the tools it offers), then for each turn an `AssistantMessage` (the model's `TextBlock`s and `ToolUseBlock`s) and, after tools ran, a `UserMessage` carrying their results, and last a `ResultMessage`. The result says how the run ended (`subtype`: `"success"`, `"error_max_turns"`, `"error_max_budget_usd"`, ...), how many turns it took (`num_turns`) and what it cost (`total_cost_usd`, the cost Claude Code reports for the run; the provider's bill is the final word).

**When a run fails.** A run that hits a limit still ends with a `ResultMessage`, with `is_error` set. Claude Code then exits with an error, which the SDK raises as `ResultError` after you have read the result. A failed call to the model can even end a run with subtype `"success"` and `is_error` set, so a run keeps both. `run_agent` keeps the result and returns the run; an error before any result, such as a program that could not start, is still raised, because there is no run to report.

**One log line, and what is never in it.** Course 2's [step 5.6](https://github.com/IcodeNet/icode-course-fde-models/blob/main/course/exercises/58/README.md) writes one log line per model call. Here it is one per run: the session, the outcome and whether it is an error, the turns, the cost and the names of the tools the model asked for. Never the prompt or the model's words. A supervisor's prompt can name a driver, and the model repeats what it is given; a log is read by more people, and kept longer, than the conversation.

**Testing with no program, no key and no money.** The SDK's `testing` package holds only a check for session stores, so a test needs its own seam. `query` takes a `transport`: an object with six methods (`connect`, `write`, `read_messages`, `end_input`, `close` and `is_ready`) that carries the program's lines of JSON. The given `replay.py` implements one, `RecordedClaudeCode`, which plays a recorded session from `sessions.json` in Claude Code's place. The SDK's own code runs unchanged on our side. What the player does between the recorded replies is this course's small model of Claude Code's loop, described in `replay.py`'s docstring, and it is not Claude Code. One difference matters at once: the SDK passes most options to the real program as command-line flags, and a custom transport never receives those flags (the SDK's docstring for `query` says so), so the player reads them from the options object it is given. At a customer, the same options reach the real program as flags.

## Check questions

```question
id: tools-empty-or-none
prompt: What is the difference between tools=[] and leaving tools unset (None)?
options:
  - None; both give the agent no tools
  - tools=[] gives no built-in tools; None gives Claude Code's default set, with a shell and file editing
  - tools=[] gives every tool; None gives none
answer: tools=[] gives no built-in tools; None gives Claude Code's default set, with a shell and file editing
explanation: >-
  An empty list switches Claude Code's own tools off. Unset means the program's defaults, which are made for a
  developer's laptop, not for a customer's depot.
```

```question
id: setting-sources
prompt: Why does the coordinator pass setting_sources=[]?
options:
  - It makes the run faster
  - So that no user, project or local settings file on the computer it runs on can add permission rules or hooks to the run
  - Because the SDK needs it when tools is []
answer: So that no user, project or local settings file on the computer it runs on can add permission rules or hooks to the run
explanation: >-
  By default Claude Code reads user and project settings, and a project's settings can run hooks. A run for a
  customer should do exactly what its code says, wherever it runs. An administrator's managed settings are not one of
  those three sources and most likely still apply, which is not checked here.
```

```question
id: error-result
prompt: A run reaches max_turns. What does run_agent return, and why does it not simply let the error escape?
options:
  - Nothing; it raises, because a failed run is not worth reporting
  - A Run whose outcome is "error_max_turns", with its turns and cost, because the result was read before Claude Code exited with an error
  - A Run whose outcome is "success", because the model did answer
answer: A Run whose outcome is "error_max_turns", with its turns and cost, because the result was read before Claude Code exited with an error
explanation: >-
  The ResultMessage arrives first, then the SDK raises ResultError for the program's exit. A stopped run still cost
  money and still needs its log line.
```

```question
id: what-not-to-log
prompt: Why does the log line hold the tool names but not the prompt or the model's words?
options:
  - Text is too long for a log
  - The prompt and the reply can hold a driver's name or a pasted secret, and a log is read by more people and kept longer
  - The model's words are already in the audit trail of Module 2
answer: The prompt and the reply can hold a driver's name or a pasted secret, and a log is read by more people and kept longer
explanation: >-
  Log what you need to operate the system (outcome, turns, cost, which tools) and keep the conversation where its
  readers are allowed to see it.
```

## Hands-on

`replay.py` (the recorded Claude Code) and `sessions.json` (three invented sessions) are given. `main.py` gives `BRIEF` and the `Run` dataclass. Write three functions, and read `test_main.py` first:

- `coordinator_options(max_turns, max_budget_usd)`: the six fields in the table above.
- `run_agent(prompt, options, transport)`: run `query` and fill a `Run` from the messages; return it after an error result, and raise when there is no result.
- `summary_line(run)`: the six keys of the log line, with the cost rounded to 4 places.

Mistakes the tests catch: `tools` left as `None`, a permission mode that allows everything, settings files read, a run lost when it hits a limit, an error result reported as a success, a crash reported as a run, and the model's words in the log.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/50   # this step's folder: 50 is step 5.1
python main.py
```

It plays the three sessions: a short answer, a model that keeps trying a shell it does not have until the turn limit stops it, and a run that the budget stops. Each prints its last words and its log line.

## Recap and next

The Agent SDK runs Claude Code's loop from our program, with no built-in tools, no settings from the computer, two limits and one log line per run, and a test plays a recorded session through the SDK's own transport. **Next:** step 5.2 gives the coordinator tools of its own and the depot's dock server, and shows the names the model sees them by.
