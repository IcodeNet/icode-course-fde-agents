# Permissions and hooks

## Concept

Step 5.2's coordinator is safe because of two lists in its options: the tools it may call without asking, and the tools it is never shown. Lists are easy to get wrong. A teammate who meets a refusal at three in the morning adds a tool to the list, or switches the permission mode to `"bypassPermissions"`, and the lists say nothing any more. And nothing in step 5.2 records what the agent itself did: the dock server's audit trail sees the calls that reach it, not the ones the agent was stopped from making.

This step decides in code what the agent may do, in two places the Agent SDK offers, and writes one line in the agent's own log for every tool call it makes.

## Theory

**Two places for a rule.** [LangChain lesson 6](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/06/README.md) puts a rule in middleware around the model call. The Agent SDK has two places:

| | `can_use_tool` | A `PreToolUse` hook |
|---|---|---|
| What it is | The SDK's answer to Claude Code's permission prompt | A function Claude Code calls before every tool runs |
| When it runs | Only for a call that no rule or mode has allowed already | For every tool call its matcher fits, whatever the rules and the mode |
| What it returns | `PermissionResultAllow()` or `PermissionResultDeny(message=...)` | `{}` (no opinion), or a decision such as `"deny"`, with a reason |
| Skipped by | A tool in `allowed_tools`, the `"bypassPermissions"` mode (and `"acceptEdits"`, for file edits), an allow rule in a settings file | Nothing in the options |

The SDK says so itself. When `can_use_tool` is set next to an `allowed_tools` entry for a whole tool, it warns, with `CanUseToolShadowedWarning`, that the callback "will not be invoked" for that tool, and suggests a `PreToolUse` hook to gate every call. This step's coordinator gets the warning for its two read tools, on purpose: a read needs no question.

**The coordinator's rules, in layers.** Each layer catches what the one before it can miss.

1. **The `PreToolUse` hook** refuses the act tier, `decide`, every time, with a reason the model can act on: only a supervisor decides, on the supervisors' screen; propose the move instead. It has no opinion on any other tool, so it returns `{}`.
2. **The options**: the read tools run without asking, and the supervisors' tools are out of view (step 5.2).
3. **`can_use_tool`** answers for the rest: it allows the draft tool, `propose_move`, refuses `decide`, and refuses any tool it does not know.
4. **The dock server** checks the caller's scopes and depot, whatever the agent's code did (Modules 2 and 4).

The tests switch layers off one at a time. With `"bypassPermissions"` and no disallowed tools, `can_use_tool` is never asked, and the hook still refuses `decide` before the server hears of it. With the hook removed, the callback refuses it. Only the server's check holds for every caller; the agent's layers stop a bad call early, cheaply, and with a record of why.

**A hook that fails.** A hook is code, and code fails: the log's disk is full, a bug raises. By default the SDK counts a failed hook as no decision, so the call goes on to the other rules as if the hook were not there: a rule that fails open. `HookMatcher(..., on_failure="block")` makes a hook that raises, or returns nothing, block the call instead. The refusing hook is set to block; the hooks that only record (below) are not, because a full disk should not stop a read. One gap remains, and a test shows it: when the agent's log itself is broken, the refusing hook fails before it writes its line, so the call is blocked and nothing records the refusal. The server never hears of the call, and no `PostToolUse` hook runs for a call that never ran. The booking is safe; the record of the attempt is lost. In production, alert on every failed hook, and keep the agent's log on a store that fails loudly, so a lost line is noticed.

**The agent's own log.** Step 2.4's audit trail is the server's record of what reached it. The agent writes its own, with one line per tool call and the call's outcome:

| Outcome | Written by |
|---|---|
| "refused" | The hook or the callback, when it refuses |
| "done" | A `PostToolUse` hook, told the tool's result |
| "failed" | A `PostToolUseFailure` hook, told the tool's error, such as the server refusing another depot's booking; or a `PostToolUse` hook whose result carries the MCP error flag, `isError` |

Which of the two events carries a tool's error is this course's model, not a checked fact about Claude Code. An MCP server reports a refusal as a normal result with `isError` set to true (step 1.2), and this step's player sends such a result to `PostToolUseFailure`. Claude Code might instead send it to `PostToolUse`, with the flag inside `tool_response`. The hook writes "failed" either way, so a refused proposal is never logged as "done" and the agent's log agrees with the server's audit trail.

Each line has the time in UTC, the tool, the tool call's id (`tool_use_id`, which Claude Code gives every call and which the hook and the callback both receive), the typed arguments only (`booking_id`, `bay`, `depot`, `proposal_id`, `decision`), each kept only when its value has its type, and the outcome. Never the tool's result, and never another argument: the hooks see a call before the server checks it, so a model can put any text in any field, such as a driver's name in a note, or a sentence in `decision`. The log keeps one line per `tool_use_id`, so a second delivery of the same event, for whatever reason, writes nothing more; a test delivers every `PostToolUse` twice to check it. In this course's player, a `PreToolUse` hook is asked even for a tool that is out of view, before the player checks the list of tools, so `decide` reaches the refusing hook and its line records the attempt. Whether Claude Code does the same is not checked here. Either way, step 5.1's run log lists every tool the model asked for.

**What the recorded player models.** `replay.py` asks the hook first, then applies the options, then asks `can_use_tool`, as its docstring says. That follows what the SDK's own docstrings say: a `PreToolUse` hook sees every call, an "allow" from it skips the callback, and an allowed tool or `"bypassPermissions"` never reaches the callback. Two more points are the player's model, not checked against Claude Code: the hook is asked for a tool that is out of view too, and a tool's error goes to `PostToolUseFailure`. The tests check this step's code against that model, not against Claude Code itself, which is why the outcome hook also reads `isError` on a `PostToolUse` result.

## Check questions

```question
id: shadowed-callback
prompt: free_bays is in allowed_tools and can_use_tool is set. Is the callback asked before free_bays runs?
options:
  - Yes, the callback is asked before every tool
  - No, a tool in allowed_tools is allowed before the callback is consulted, and the SDK warns about it
  - Only when the permission mode is "dontAsk"
answer: No, a tool in allowed_tools is allowed before the callback is consulted, and the SDK warns about it
explanation: >-
  The callback answers Claude Code's permission prompt, and an allowed tool never prompts. A rule that must hold for
  every call belongs in a PreToolUse hook.
```

```question
id: bypass
prompt: Someone sets permission_mode="bypassPermissions" and empties disallowed_tools. The model calls decide. What stops it?
options:
  - can_use_tool, which refuses decide
  - Nothing; bypassPermissions allows every tool
  - The PreToolUse hook, which runs for every call whatever the mode, and behind it the dock server, which checks dock:approve
answer: The PreToolUse hook, which runs for every call whatever the mode, and behind it the dock server, which checks dock:approve
explanation: >-
  bypassPermissions skips the callback but not the hooks. The server's check holds even when the agent's code is
  wrong or missing.
```

```question
id: fail-closed
prompt: Why is the refusing hook set with on_failure="block"?
options:
  - So that a hook that raises refuses the call instead of counting as no decision and letting it through
  - So that the hook runs before can_use_tool
  - So that the log is written even when the disk is full
answer: So that a hook that raises refuses the call instead of counting as no decision and letting it through
explanation: >-
  A safety rule must fail closed. The recording hooks are left to the default, so a failing log does not stop the
  agent's reads.
```

```question
id: one-line-per-call
prompt: In your own words, why does the agent's log keep at most one line per tool_use_id?
answer: >-
  The id names one tool call. If the same event is delivered again, a second line would count one call twice and
  make the log disagree with the server's audit trail; keyed by the id, a repeat changes nothing.
explanation: >-
  Module 4 does the same with event ids for its notices. A record that can be written twice needs a key that says
  what it records.
```

## Hands-on

`replay.py`, `sessions.json` (three recorded sessions), and step 4.1's dock server in `dock_server.py`, with `dock.py`, `access.py` and `audit.py`, are given. `main.py` gives the tool tiers, `ONLY_SUPERVISORS` and the `AgentLog`. Write five functions, and read `test_main.py` first:

- `agent_line(tool, tool_use_id, tool_input, outcome, at)`: one line of the agent's log.
- `make_check_tool(log, now)`: the `can_use_tool` callback.
- `make_refuse_act(log, now)`: the `PreToolUse` hook that refuses `decide`.
- `make_record_outcome(log, now)`: one hook for `PostToolUse` and `PostToolUseFailure`.
- `coordinator_options(dock, log, now, permission_mode)`: the options with the callback, the three hooks, and the read tools allowed.

Mistakes the tests catch: the rule only in the callback, which `"bypassPermissions"` skips; a refusing hook that fails open; a refusal with no line; a failure logged as done, whichever of the two events carries it; a free-text argument, or a value that is not of its type, in the log; and a repeated event logged twice.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/54   # this step's folder: 54 is step 5.3
python main.py
```

It plays two sessions and prints, for each, what the recorded Claude Code did in order: the hook asked, the callback asked or not, the call made or refused. Then the agent's log, and BK-MID-004 still at its bay. The SDK's warning about the two read tools comes first.

## Recap and next

The coordinator's rules are code: a hook that refuses the act tier whatever the mode and fails closed, a callback for every call no rule allows, and the server behind both; and the agent keeps its own log, one line per call. **Next:** step 5.4 builds the same depot task with LangGraph, and compares the two on control, testing, cost and where each can run.
