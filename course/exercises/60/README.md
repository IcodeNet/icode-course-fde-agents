# Sub-agents

## Concept

Module 5's coordinator does every job in one context. To re-plan one late lorry it reads the telematics feed, lists the free bays and proposes a move, and every tool result stays in its conversation for the rest of the run: the feed's raw answer, the bay list, and whatever the next lorry brings. Two problems follow. The context grows with work that only one question needed, which costs money on every later turn and pushes the brief further back. And every tool the coordinator holds is in reach for every job, so the step that only has to read can also propose.

This step gives the coordinator a narrow helper, the **delay analyst**: a sub-agent that answers one question, why is this lorry late and where can it go, with read-only tools, in a context of its own, and hands back two sentences.

## Theory

**A sub-agent.** A sub-agent is a second agent that the main agent starts for one task. It has its own brief (its system prompt), its own list of tools and its own conversation, and it returns one answer. [LangChain lesson 11](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/11/README.md) builds the same idea as a supervisor graph with sub-graphs. The Agent SDK gives it as an option: `agents`, a dict of names to `AgentDefinition`s.

| Field | The delay analyst | Why |
|---|---|---|
| `description` | "Use when a lorry is late: finds where it is, ..." | The main agent's model picks a sub-agent by its description, so it says **when** to use it, not only what it does |
| `prompt` | `ANALYST_BRIEF` | The sub-agent's own brief: what to find, the two-sentence shape of the reply, and never a driver's name |
| `tools` | `lorry_eta` and `free_bays` | Read-only. It cannot propose, so a bad turn in the analyst moves nothing |
| `model` | `"inherit"` | The same model as the coordinator. A cheaper one is a choice for later, once the analyst's answers are measured |
| `maxTurns` | 4 | Its own limit, so a helper that loops stops long before the coordinator's limit of 8 |

**How the main agent starts it.** Claude Code has its own tool for this, `Agent`. The coordinator's options list it in `tools`, the built-in tools it may have, and nothing else of Claude Code's own (step 5.1 started from none), and in `allowed_tools`, so it runs without asking. The model calls `Agent` with the sub-agent's name and a prompt. The SDK sends the definitions to Claude Code at start-up, in its first request, not on the command line.

**Its own context.** The analyst's calls and their results stay in the analyst's conversation. The SDK still shows them to our program: each of its messages carries `parent_tool_use_id`, the id of the `Agent` call that started it, and by default only its tool calls and results are forwarded, not its text (the SDK's docstring for `forward_subagent_text` says so). The coordinator's own context gets one thing back, the text of the analyst's last reply, as the result of its `Agent` call. `analyst_run` reads what the analyst did from the messages; `seen_by_coordinator` lists what the coordinator saw. A test checks that the feed's raw answer is in the first and not in the second.

**The same rules still apply.** A sub-agent's calls pass the same hooks, permission rules and dock server as the coordinator's own (Module 5). Its `tools` list narrows them further: a test plays an analyst that tries to propose the move itself, and the call is refused before the server hears of it. A name that is not in `agents` is refused too.

**What the recorded player models.** `replay.py`'s docstring says how this course's player runs a sub-agent: the tool's name, `Agent`, its input, the messages a sub-agent sends, and what the main agent gets back. These follow the SDK's docstrings and types, and are not checked against Claude Code itself.

## Check questions

```question
id: why-a-sub-agent
prompt: What does the coordinator gain by handing the delay question to a sub-agent?
options:
  - Nothing; it is the same model, so it is the same work
  - The analyst's tool results stay in the analyst's context, so the coordinator's grows by one short report, and the analyst holds only read tools
  - The analyst can decide proposals, so a supervisor is not needed
answer: The analyst's tool results stay in the analyst's context, so the coordinator's grows by one short report, and the analyst holds only read tools
explanation: >-
  A sub-agent narrows two things at once: what the main agent has to read on every later turn, and which tools the
  helper can reach.
```

```question
id: description-when
prompt: Why does the analyst's description start with "Use when a lorry is late"?
options:
  - Because the SDK requires every description to start with "Use when"
  - Because the coordinator's model chooses a sub-agent by its description, so it must say when the helper is the right one
  - Because the description is shown to the supervisor
answer: Because the coordinator's model chooses a sub-agent by its description, so it must say when the helper is the right one
explanation: >-
  The description is the only part of the definition the main agent's model reads when it decides. A description that
  says only what the helper is leaves the model to guess when.
```

```question
id: analyst-proposes
prompt: The analyst's recorded turn calls propose_move. What happens, and why?
options:
  - The move is proposed, because propose_move is in the coordinator's allowed_tools
  - The call is refused, because the analyst's tools list holds only lorry_eta and free_bays, and the server never hears of it
  - The dock server refuses it, because the analyst has no token
answer: The call is refused, because the analyst's tools list holds only lorry_eta and free_bays, and the server never hears of it
explanation: >-
  A sub-agent's tools are a narrower list inside the main agent's. The coordinator may propose; its helper may not.
```

```question
id: report-only
prompt: In your own words, what does the coordinator's context hold after the analyst has run, and what does it not hold?
answer: >-
  It holds the analyst's report, the text of its last reply, as the result of the Agent call. It does not hold the
  analyst's own tool calls and results, such as the feed's raw answer; those stay in the analyst's context, and our
  program sees them only as messages marked with the Agent call's id.
explanation: >-
  That is what "its own context" means, and why a test compares what the analyst read with what the coordinator saw.
```

## Hands-on

`replay.py` (Module 5's player, with sub-agents and skills added), `sessions.json` (four recorded sessions, each with the analyst's own turns), `telematics.py` and `telematics_server.py` (step 5.2's feed and tool), and step 4.1's dock server in `dock_server.py`, with `dock.py`, `access.py` and `audit.py`, are given. `main.py` gives the names, `AnalystRun` and `result_text`. Write four functions, and read `test_main.py` first:

- `delay_analyst()`: the sub-agent's definition.
- `coordinator_options(dock, feed)`: step 5.2's coordinator with the `Agent` tool and the analyst.
- `analyst_run(messages, agent_call_id)`: what one sub-agent did, and the report it returned.
- `seen_by_coordinator(messages)`: the tool results in the coordinator's own context.

Mistakes the tests catch: an analyst that can propose, no turn limit, no `Agent` tool, the analyst's results counted as the coordinator's, the coordinator's calls counted as the analyst's, and a call with no report counted as a success.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/60   # this step's folder: 60 is step 6.1
python main.py
```

It prints what the recorded Claude Code did, the analyst's two reads and its report, what the coordinator saw (the report and the proposal), and BK-MID-004 still at its bay with PR-0001 waiting.

## Recap and next

The coordinator hands one question to a narrow helper with read-only tools and its own context, and gets back two sentences. **Next:** [step 6.2](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/62/README.md) writes down the depot's own procedure for re-planning a bay as an agent skill.
