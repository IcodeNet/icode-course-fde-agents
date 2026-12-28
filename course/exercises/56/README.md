# LangGraph or the Agent SDK

## Concept

Steps 5.1 to 5.3 build the coordinator on the Claude Agent SDK. [LangChain lesson 5](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/05/README.md) and [lesson 8](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/08/README.md) build agents with `create_agent` and with graphs, and step 4.4 runs every proposal as a LangGraph graph. At a customer someone asks which to use, and "the one I learned last" is not an answer. This step builds the same depot task as a LangGraph graph, plays the same recorded replies both ways against the same dock server, and checks that they make the same calls with the same outcomes. Then it compares what each gives you.

## Theory

**The loop, written out.** Claude Code's loop is short to say: ask the model; if it asks for tools, check each one, run it and send back the result; ask again; stop when it answers in words or a limit is reached. The graph says exactly that, with three nodes:

- `model` plays the next recorded reply and counts the turn, or stops the run at the turn limit.
- `tools` checks each tool call with `policy` (step 5.3's rules as one plain function), runs the allowed ones on the dock server through `Client(dock)`, in memory, as Modules 1 to 4 do, and keeps each result and whether it is an error.
- `finish` marks a run that ended in words as a success.

`model` goes to `tools` when the reply asks for a tool, to `finish` when it does not, and to the end when the limit stopped it; `tools` goes back to `model`. When no reply is left, because a recording ends on a tool call, `model` ends the run with "success", as the recorded player does. In a real graph the `model` node calls a chat model, as LangChain lesson 8 does; here it plays the recording, so both ways see the same replies and differ only in their loop.

**The same calls, the same outcomes.** `sdk_trace` reads the SDK's messages (each `ToolUseBlock`, and the `ToolResultBlock` with the same id), and `graph_trace` reads the graph's state, into one shape: the tool, its arguments as JSON with sorted keys, and whether it ended in an error. On every recorded session the two traces are equal, the server's audit lines are the same and the yard ends the same. That is the test to keep whenever you move an agent from one loop to the other: same input, same calls, same effect.

**What each gives you.**

| | LangGraph | Claude Agent SDK |
|---|---|---|
| Control | You write every node and edge; nothing happens that the graph does not say | Claude Code runs the loop; you shape it with options, a permission callback and hooks (steps 5.1 to 5.3) |
| Testing | Play the model in its node, and test each node on its own | Play a session through the SDK's transport (this course's player), or run Claude Code itself |
| Cost | The provider returns token counts; you keep the price list and add it up (`graph_cost`) | The result reports the run's cost, and `max_budget_usd` stops a run that spends too much |
| Where it runs | Wherever Python runs | The SDK starts the Claude Code program it carries, so the host must let one program start another, and the package is a download of about 150 to 160 megabytes, depending on the platform, and about twice that once installed |
| Models | Any chat model LangChain supports, local ones included | Claude models, through Claude Code |
| What comes with it | What you add | Claude Code's own tools (files, a shell, the web), sub-agents and skills (Module 6), which a customer's agent mostly switches off or narrows |

Neither is safer on its own. In both, the dock server holds the rules that matter, and the agent's own rules (`policy` in the graph, the hook and the callback in the SDK) stop a bad call early. Choose LangGraph when the steps are fixed and must be shown to a customer node by node, when the host cannot start another program, or when the model is not Claude; choose the Agent SDK when the task is open-ended and Claude Code's tools, sub-agents and skills save you writing them.

**Cost, from both sides.** `graph_cost` multiplies each turn's input and output tokens by an invented price list (3 and 15 US dollars per million) and adds them up. The SDK's result carries the cost Claude Code reports. In this recording the two agree because the recording's costs were made with the same invented prices; with a real model, check both against the provider's bill.

## Check questions

```question
id: same-calls
prompt: You move the coordinator from the Agent SDK to LangGraph. Which test tells you the move changed nothing that matters?
options:
  - The graph compiles
  - On the same recorded replies, both make the same tool calls with the same outcomes, and the server's audit trail and the yard end the same
  - The graph's cost is lower
answer: On the same recorded replies, both make the same tool calls with the same outcomes, and the server's audit trail and the yard end the same
explanation: >-
  What an agent does to a customer's systems is its tool calls and their effects. Compare those, on the same input.
```

```question
id: where-it-runs
prompt: The customer's platform runs Python functions but does not let a function start another program. Which fits?
options:
  - The Agent SDK, because it is a Python package
  - LangGraph, because the Agent SDK starts the Claude Code program as a child process
  - Neither
answer: LangGraph, because the Agent SDK starts the Claude Code program as a child process
explanation: >-
  query() starts the program the package carries. A graph is plain Python, and its model node calls the provider
  over HTTP.
```

```question
id: who-holds-the-rule
prompt: The graph's policy refuses decide, and so does step 5.3's hook. Why is the dock server's own check still needed?
options:
  - It is not; the agent's rules are enough
  - Because the agent's rules protect only that agent; the server's check holds for every caller, whichever loop drives it
  - Because LangGraph cannot refuse a tool
answer: Because the agent's rules protect only that agent; the server's check holds for every caller, whichever loop drives it
explanation: >-
  This is Module 4's rule, approval in the server. The loop is a choice; the server's check is not.
```

```question
id: cost-source
prompt: Where does each way's cost come from?
options:
  - Both read it from the provider's bill
  - The graph adds up token counts times a price list you keep; the Agent SDK's result carries the cost Claude Code reports
  - LangGraph reports cost and the Agent SDK does not
answer: The graph adds up token counts times a price list you keep; the Agent SDK's result carries the cost Claude Code reports
explanation: >-
  Either way, the provider's bill is the final word, and a price list in code needs updating when prices change.
```

## Hands-on

`replay.py`, `sessions.json` (step 5.3's three sessions), step 5.3's coordinator in `coordinator.py`, and step 4.1's dock server in `dock_server.py`, with `dock.py`, `access.py` and `audit.py`, are given. `main.py` gives `policy`, `Call`, the graph's state and the two runners. Write four functions, and read `test_main.py` first:

- `build_graph(dock, max_turns)`: the three nodes and their edges.
- `sdk_trace(messages)`: the SDK run's calls, each with its outcome.
- `graph_trace(state)`: the graph run's calls, in the same shape.
- `graph_cost(state)`: the graph run's cost from its token counts.

Mistakes the tests catch: a graph that calls a refused tool, a turn limit that is off by one, a call with no result counted as a success, a recording that ends on a tool call counted as an error, and arguments compared in a different order.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/56   # this step's folder: 56 is step 5.4
python main.py
```

For two sessions it says whether both ways made the same calls, lists them, and prints the cost each way.

## Recap and next

The same depot task runs both ways on the same replies, with the same calls and the same effect on the yard; LangGraph gives full control and runs anywhere Python does, the Agent SDK gives Claude Code's loop, tools and limits, and in both the server holds the rule. **Next:** the recap goes over Module 5, and Module 6 gives the coordinator a narrow helper and the depot's procedures as skills.
