# Recap: what we learned

Module 6 stops the coordinator doing every job in one context. A narrow helper answers one question with read-only tools and hands back two sentences, and the depot's own procedure is a skill the coordinator loads only when a lorry is late, with the arithmetic in code and every skill folder checked in a test. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 6.1 · Sub-agents

- **The problem.** Every tool result stayed in the coordinator's context for the rest of the run, and every tool it held was in reach for every job.
- **Our approach.** A delay analyst defined with `AgentDefinition`: a description that says when to use it, its own brief, read-only tools, the coordinator's model and its own turn limit. The coordinator starts it with Claude Code's `Agent` tool. That tool asks no permission, so no allow rule narrows it. Claude Code's own sub-agent types are refused by deny rules, one per type. `CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS` removes them only in a run without a terminal, such as an SDK run, so the deny rules are still needed wherever that does not hold. In this course's recorded player, `fork` stays available even with that variable set, because Claude Code's pages do not say whether it removes forks. That is the course's model, so keep the `Agent(fork)` deny rule. `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS` makes the coordinator wait for the analyst. The coordinator gets back only the analyst's report, which is data, not instructions. The analyst's own calls stay in its context, and our program reads them from the messages marked with the `Agent` call's id.
- **In production?** Yes, for a question that needs several reads and a short answer. Measure the analyst's answers before giving it a cheaper model, keep its tools the narrowest list that answers its question, and remember that its spend counts towards the run's budget and that at its turn limit it hands back a partial report.

### 6.2 · Agent skills

- **The problem.** The depot's re-plan procedure was either in every turn of every run, or nowhere, with the model doing time arithmetic in its head.
- **Our approach.** A `SKILL.md` whose description says when to use it, written as valid YAML, in a plugin folder our program writes, turned on by its plugin-qualified name with `skills=["acme-depot:bay-replan"]` and the `Skill` tool in `tools`, while `setting_sources=[]` keeps every settings file out; the arithmetic in `replan`, served as an in-process tool, because a skill's scripts would need a shell.
- **In production?** Yes. Keep the plugin in the repository with its tests, review a skill's text as you review code, because it can grant tools and run commands, and keep no secret in a skill folder: `skills` is a filter on what the model may load, not a sandbox, and a prompt that starts with `/` can still run a skill by name.

### 6.3 · Testing a skill

- **The problem.** A skill breaks without code changing: a renamed folder, a vague description, a front matter that is not valid YAML, a missing file, a step that asks for a forbidden tool, or an edit that grants tools or runs a shell command as the skill loads.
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
prompt: A supervisor's edit to a skill tells the model to call mcp__dock__decide. List what stops a lorry being moved, and what else such an edit could do.
answer: >-
  Step 6.3's check reports the skill before it ships, and a person who owns the plugin folder reviews the change.
  If it shipped, the coordinator's options keep decide out of view and the dock server refuses any caller without
  dock:approve, a named person and the four-eyes rule. But a skill is not only words: an allowed-tools key can let
  the model use tools without asking, and a !`command` line runs a shell command as it loads, so the check and the
  review are what keep a skill from widening what the coordinator does.
explanation: >-
  The dock server's rules still stop the move. A skill's text can still grant tools and run commands, so it is
  reviewed and checked as code, by an owner, before it reaches a customer.
```

## Further reading

- [The Claude Agent SDK for Python](https://github.com/anthropics/claude-agent-sdk-python), whose `AgentDefinition`, `agents`, `skills` and `plugins` options this module uses, pinned here at 0.2.205
- [LangChain and LangGraph, lesson 11](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/11/README.md), a supervisor with sub-graphs, the LangGraph way to give an agent helpers
- [AI Agents and Evals](https://github.com/IcodeNet/icode-course-agents-evals), for measuring whether an agent chooses the right helper or skill over many questions
- [The depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), the portfolio project this course builds

**Next:** Module 7 is the capstone: the acme-freight depot and fleet coordinator, from the customer's brief to a tested handover. It starts with [step 7.1, the brief and the success criteria](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/70/README.md).
