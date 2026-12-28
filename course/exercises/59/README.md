# Recap: what we learned

Module 5 drives the depot's servers with the Claude Agent SDK, Claude Code's own agent loop run from our program. The coordinator gets no tool it does not need, sees only the tools its token may use, has its rules written in code that a permission mode cannot switch off, and keeps one log line per run and one per tool call, with none of the conversation in them. Every test plays a recorded session through the SDK's own transport, with no program, no key and no money. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 5.1 · The agent loop as a library

- **The problem.** Modules 1 to 4 build a safe server that nothing drives, and Claude Code's defaults are made for a developer's laptop: a shell, file editing, the computer's own settings.
- **Our approach.** `query` with options that switch off Claude Code's own tools and settings files, refuse what is not allowed without asking, and stop a run at a turn limit and a budget; a `Run` read from the messages, kept when the run ends in an error result; one log line per run with the outcome, turns, cost and tool names, never the prompt or the reply.
- **In production?** Yes. Pin the SDK, which pins the Claude Code program it carries, and upgrade both in their own reviewed change. Keep the turn limit and the budget, and alert on runs that hit either.

### 5.2 · Your tools and your server

- **The problem.** The coordinator had no tools, and the tools it needs live in two places: a feed we read in our own program, and the customer's dock server.
- **Our approach.** A read-only `lorry_eta` tool made with `@tool`, whose typed argument the SDK checks before the function runs; the dock server of step 4.1 under the key `dock`, so its tools are `mcp__dock__…`; only the read and draft tools allowed, the supervisors' tools out of view, and the server's own check behind both. At a customer, the remote server's token goes in a file only its owner can read, and the options pass the path to that file: only a path keeps the token off Claude Code's command line, because the SDK puts a dict of servers, or a string of JSON, on it whole, token included. The set-up in a log never shows the token, however the servers are given, and a failed write leaves no copy of it behind. On Windows, the file gets the folder's access rules, so keep it in a folder only the agent's account can read.
- **In production?** Yes, with the dock server reached over HTTP behind Module 2's sign-in, and the coordinator's own token from the identity provider (Module 3, coming soon, see the [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md)).

### 5.3 · Permissions and hooks

- **The problem.** Lists in the options are easy to get wrong, and a permission mode can switch them off; nothing recorded what the agent itself tried.
- **Our approach.** A `PreToolUse` hook that refuses the act tier for every call, whatever the mode, and refuses when it fails (`on_failure="block"`); a `can_use_tool` callback for every call that no rule allows; and an agent log, written by the hook, the callback and the `PostToolUse` and `PostToolUseFailure` hooks, one line per `tool_use_id`, with typed arguments only. An error result is logged as "failed" whichever of `PostToolUse` and `PostToolUseFailure` carries it, because which one does is this course's model of Claude Code.
- **In production?** Yes. Treat the agent's rules as an early, cheap stop and the server's as the one that holds; send the agent log where the server's audit trail goes, so the two can be joined, and alert on a failed hook: a refusal that the broken log could not record is blocked but in neither record. Before relying on the player's model, check the points it does not prove against Claude Code itself: whether a hook is asked for a tool that is out of view, and which event carries an MCP error result.

### 5.4 · LangGraph or the Agent SDK

- **The problem.** "Which one?" needs an answer a customer can check, not a habit.
- **Our approach.** The same task as a LangGraph graph of three nodes, on the same recorded replies and the same server, ending with "success" when a recording ends on a tool call, as the player does; a trace of each run's calls and outcomes, equal both ways; cost from token counts and a price list for the graph, and the reported cost for the SDK.
- **In production?** Choose by the task and the host: fixed steps, a host that cannot start another program, or a model that is not Claude point to LangGraph; open-ended work that Claude Code's tools, sub-agents and skills help with points to the Agent SDK. Keep the trace test for any move between them.

## Check questions

```question
id: recap-layers
prompt: The model calls decide. List the layers that stand between that call and a lorry moving, from the first to the last.
answer: >-
  The PreToolUse hook (for every call, whatever the mode), the options (decide is out of view), the can_use_tool
  callback (for calls no rule allows), and the dock server's own checks: dock:approve, a named person, the depot, the
  four-eyes rule. Only the last holds for every caller.
explanation: >-
  Each of the agent's layers catches what the one before it can miss; the server's check is the rule itself.
```

```question
id: recap-what-is-logged
prompt: Which of these may go into the coordinator's logs?
options:
  - The supervisor's prompt, so that a run can be replayed later
  - The outcome, turns, cost and tool names of a run, and each call's tool, id, typed arguments and outcome
  - The dock server's access token, so that a failed call can be retried by hand
answer: The outcome, turns, cost and tool names of a run, and each call's tool, id, typed arguments and outcome
explanation: >-
  A prompt can hold a driver's name, and a token is a key. Log what operating the system needs, and nothing a reader
  of the log should not have.
```

```question
id: recap-offline
prompt: How does a test run the Agent SDK with no Claude Code program, no key and no money?
options:
  - It uses the SDK's testing package, which plays a recorded model
  - It passes query() a transport of its own that plays a recorded session, so the SDK's code runs unchanged and the program never starts
  - It runs Claude Code with a fake API key
answer: It passes query() a transport of its own that plays a recorded session, so the SDK's code runs unchanged and the program never starts
explanation: >-
  The SDK's testing package holds only a check for session stores. The transport is the seam; what the player does
  between the replies is this course's model of Claude Code, so a real run is still the final check.
```

## Further reading

- [The Claude Agent SDK for Python](https://github.com/anthropics/claude-agent-sdk-python), its source and examples, and [the package on PyPI](https://pypi.org/project/claude-agent-sdk/), pinned here at 0.2.205
- [LangChain and LangGraph, lesson 6](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/06/README.md), middleware, the LangChain way to put a rule around a model call
- [LangChain and LangGraph, lesson 8](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/08/README.md), graphs
- [Calling frontier models in production, step 5.6](https://github.com/IcodeNet/icode-course-fde-models/blob/main/course/exercises/58/README.md), one log line per model call
- [The depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), the portfolio project this course builds

**Next:** Module 6, coming soon, gives the coordinator a narrow helper with its own context, a delay analyst, and the depot's bay re-plan procedure as an agent skill. The [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md) describes it.
