# Recap: what we learned

Module 6 stops the coordinator doing every job in one context. A narrow helper answers one question with read-only tools and hands back two sentences, and the depot's own procedure is a skill the coordinator loads only when a lorry is late, with the arithmetic in code and every skill folder checked in a test. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 6.1 · Sub-agents

- **The problem.** Every tool result stayed in the coordinator's context for the rest of the run, and every tool it held was in reach for every job.
- **Our approach.** A delay analyst defined with `AgentDefinition`: a description that says when to use it, its own brief, read-only tools, the coordinator's model and its own turn limit. The coordinator starts it with Claude Code's `Agent` tool, the only built-in tool it has, and gets back only its report; the analyst's own calls stay in its context, and our program reads them from the messages marked with the `Agent` call's id.
- **In production?** Yes, for a question that needs several reads and a short answer. Measure the analyst's answers before giving it a cheaper model, and keep its tools the narrowest list that answers its question.

### 6.2 · Agent skills

- **The problem.** The depot's re-plan procedure was either in every turn of every run, or nowhere, with the model doing time arithmetic in its head.
- **Our approach.** A `SKILL.md` whose description says when to use it, in a plugin folder our program writes, turned on by name with `skills=["bay-replan"]` while `setting_sources=[]` keeps every settings file out; the arithmetic in `replan`, served as an in-process tool, because a skill's scripts would need a shell.
- **In production?** Yes. Keep the plugin in the repository with its tests, review a skill's text as you review code, and keep no secret in a skill folder: `skills` is a filter on what the model is shown, not a sandbox.

### 6.3 · Testing a skill

- **The problem.** A skill breaks without code changing: a renamed folder, a vague description, a missing file, a step that asks for a forbidden tool.
- **Our approach.** `check_skill` and `check_plugin` find each of those in words a supervisor can act on, and run on the depot's own plugin in CI; the planning code is tested with known cases and a property; recorded sessions show the skill chosen for a late lorry and not for a routine question.
- **In production?** Yes. Run the check on every change to a skill, and record new sessions whenever a description changes, as the tests that the skill is chosen where it should be, and only there.

## Check questions

```question
id: recap-helper-or-skill
prompt: When does the coordinator need a sub-agent, and when a skill?
options:
  - They are the same thing under two names
  - A sub-agent for a question that needs its own reads and context and returns a short answer; a skill for a procedure the coordinator itself follows when it fits
  - A skill for every read, and a sub-agent for every write
answer: A sub-agent for a question that needs its own reads and context and returns a short answer; a skill for a procedure the coordinator itself follows when it fits
explanation: >-
  A sub-agent is a second agent with its own context and tools. A skill is instructions that enter the coordinator's
  own context when it chooses them.
```

```question
id: recap-chosen-by-description
prompt: What do the delay analyst and the bay-replan skill have in common in how they are chosen?
options:
  - Both are chosen by our program, never by the model
  - Both are chosen by the model from a one-line description, so each description starts with when to use it
  - Both run on every turn
answer: Both are chosen by the model from a one-line description, so each description starts with when to use it
explanation: >-
  The description is all the model sees until it chooses. That is why step 6.3 checks it and records sessions of both
  sides of the choice.
```

```question
id: recap-safety
prompt: A skill's text tells the model to call mcp__dock__decide. List what stops a lorry being moved.
answer: >-
  Step 6.3's check reports the skill before it ships. If it shipped, the coordinator's options keep decide out of
  view and the dock server refuses any caller without dock:approve, a named person and the four-eyes rule. The
  skill only changes what the model is told, not what it may do.
explanation: >-
  Instructions are not permissions. Module 6 adds no right to the coordinator; Modules 2, 4 and 5 still decide what
  it may do.
```

## Further reading

- [The Claude Agent SDK for Python](https://github.com/anthropics/claude-agent-sdk-python), whose `AgentDefinition`, `agents`, `skills` and `plugins` options this module uses, pinned here at 0.2.205
- [LangChain and LangGraph, lesson 11](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/11/README.md), a supervisor with sub-graphs, the LangGraph way to give an agent helpers
- [AI Agents and Evals](https://github.com/IcodeNet/icode-course-agents-evals), for measuring whether an agent chooses the right helper or skill over many questions
- [The depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), the portfolio project this course builds

**Next:** Module 7, coming soon, is the capstone: the acme-freight depot and fleet coordinator, tested end to end and handed over. The [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md) describes it.
