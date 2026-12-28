# Agent skills

## Concept

Step 6.1 gives the coordinator a helper for one question. The depot also has procedures: how a supervisor re-plans a bay when a lorry will miss its slot. Today that procedure lives in a supervisor's head and a laminated sheet by the office door. Put it in the coordinator's brief and every run pays for it, on every turn, whether a lorry is late or not; leave it out and the model improvises the steps and does the time arithmetic in its head, where 07:00 plus 40 minutes can come out as 07:50.

This step writes the procedure down as an **agent skill**: a folder that the coordinator loads only when a lorry is late, with the arithmetic done by code.

## Theory

**A skill.** A skill is a folder with a `SKILL.md` file: a short **front matter** at the top, written in YAML between two `---` lines, with the skill's `name` and `description`, and below it the instructions, in Markdown. Only the name and description are listed to the model at the start of a run. When the model decides that a skill fits, it calls Claude Code's `Skill` tool, and only then does the body of `SKILL.md` enter its context. So the coordinator carries a one-line description for every skill, and the full procedure only for the run that needs it ([Extend Claude with skills](https://code.claude.com/docs/en/skills.md)).

**The description says when, and is valid YAML.** As with step 6.1's sub-agent, the model chooses by the description, so `SKILL_DESCRIPTION` starts with "Use when a lorry will miss its booked slot". It also holds "re-planned: the depot's procedure", and in YAML a plain value cannot contain ": ". When the front matter does not parse, Claude Code still loads the skill, with no fields set, and uses the first line of the body as its description: here "# Re-planning a bay", and the "Use when" never reaches the model. So `skill_md` writes both values as quoted strings with `json.dumps`, which YAML reads too: a name such as `true`, `yes` or `null` stays a string instead of becoming a true-or-false value or nothing, and the description is written with `ensure_ascii=False`, so a character such as an emoji reads back as itself. Tests read the front matter back with a YAML parser. `skill_md` refuses a name that is not lowercase letters, digits and hyphens, or longer than 64 characters, and a description that is blank, longer than 1024 characters (counted before any spaces are trimmed), or holds any character that does not print: not only a new line but a carriage return, a tab or another line separator, any of which could start a line of its own and set a key such as `name` or `allowed-tools`. Those limits are this course's, so a name always reads the same in the options, the folder and the logs.

**The arithmetic in code, not in the model.** The procedure tells the model to call `mcp__planning__replan` and never to work out times itself. `replan` is plain Python: the lorry arrives at its booked time plus its minutes late, unloading in a bay starts at the later of the arrival and the bay's free time, and the earliest start wins, the lowest bay number on a tie. A slot is a time today, so a start after 23:59 is refused: the supervisor books it as tomorrow's slot. The start time is the tool's calculation, for the model to report; the proposal itself holds only the bay, so the supervisor sees the time only in the coordinator's words. A skill folder can also hold a script for the model to run, and Claude Code runs a skill's scripts with its `Bash` tool, a shell on the computer it runs on. The coordinator has no `Bash` tool (its only built-in tool is `Skill`), and a customer's security team would rightly ask why an agent that re-plans bays needs one. So here the code is served as an in-process tool, as step 5.2's `lorry_eta` is, and the skill says when to call it. Step 6.3 tests it as code.

**Loading the skill by name, from a folder we choose.** Claude Code finds skills in settings folders (yours and the project's) and in **plugins**, folders passed with `plugins=[{"type": "local", "path": ...}]`. `write_skill` writes the depot's plugin: `.claude-plugin/plugin.json`, the plugin's name and version, and `skills/bay-replan/SKILL.md`. A plugin's skills are named with the plugin's name in front, so the depot's skill is `acme-depot:bay-replan`, and that is the name the options turn on: `skills=["acme-depot:bay-replan"]`; the bare `bay-replan` matches no skill ([Plugins in the SDK](https://code.claude.com/docs/en/agent-sdk/plugins.md)). Because the options list the built-in tools, `tools=["Skill"]`: with `tools=[]`, as in Module 5, there is no `Skill` tool and no skill can load. The SDK's pages and its docstring for `skills` say more that matters here ([Extend agents with skills](https://code.claude.com/docs/en/agent-sdk/skills.md)):

- Unless `setting_sources` is set, naming skills makes the SDK read your and the project's settings, so they can be found. The coordinator keeps `setting_sources=[]` (step 5.1) and takes its skill from the plugin, so no settings file is read.
- `skills` is "a context filter, not a sandbox": a skill that is not named is refused by the `Skill` tool ("Skill <name> is not in this session's skills allowlist"), but its files are still on disk. Keep no secret in a skill folder. Nor does the list cover everything: a prompt that starts with `/<name>` runs a skill the list leaves out, and the list does not restrict sub-agents. So a prompt built from a supervisor's or a customer's text must never start with `/`.
- `skills=[]` lets the model load no skill; leaving `skills` unset lets it load every one found. The start-up message lists the skills found either way.

**A skill is more than words.** A `SKILL.md` can do more than describe: an `allowed-tools` key lets the model use the tools it names without asking, once the skill is loaded; a `hooks` key adds hooks; and a line `` !`<command>` `` in the body runs a shell command as the skill loads, before the model reads it, without a prompt and without the `PreToolUse` hooks of Module 5 (Claude Code checks it against the permission rules, and the setting `disableSkillShellExecution` turns it off). A plugin can also carry `hooks/`, `agents/`, `commands/` and `.mcp.json`. The depot's skill uses none of these. Step 6.3 checks for each, because a skill is reviewed as code.

**What the recorded player models.** `replay.py` reads the skills from each plugin's `skills/*/SKILL.md` with a YAML parser, names them `<plugin>:<skill>`, lists `Skill` only when `tools` names it, refuses a skill that `skills` leaves out with the SDK's words, and answers a `Skill` call with the body of the chosen `SKILL.md`. The tool's input and result, and the texts of its other refusals, are this course's model, not checked against Claude Code itself.

## Check questions

```question
id: skill-or-brief
prompt: Why put the bay re-plan procedure in a skill rather than in the coordinator's brief?
options:
  - Because a brief cannot hold numbered steps
  - Because only the skill's name and description are listed until the model loads it, so runs that need no re-plan do not carry the procedure
  - Because a skill runs without the model
answer: Because only the skill's name and description are listed until the model loads it, so runs that need no re-plan do not carry the procedure
explanation: >-
  A skill's body enters the context only when the model calls the Skill tool for it. The brief is in every turn of
  every run.
```

```question
id: arithmetic-in-code
prompt: The procedure says "Never work out times yourself". Where is the arithmetic done, and why not by a script the model runs?
options:
  - By the model, following the procedure's steps
  - By replan, served as an in-process tool, because a skill's scripts run with the Bash tool, a shell the coordinator does not have and should not need
  - By the dock server
answer: By replan, served as an in-process tool, because a skill's scripts run with the Bash tool, a shell the coordinator does not have and should not need
explanation: >-
  Code does sums the same way every time, and tests can prove it. A tool keeps that code without handing the agent a
  shell.
```

```question
id: not-a-sandbox
prompt: skills=["acme-depot:bay-replan"] is set. What does that do to a second skill folder in the same plugin?
options:
  - It deletes the folder
  - The Skill tool refuses it, but its files are still on disk, and a prompt that starts with /acme-depot:<its name> still runs it
  - Nothing; every skill in the plugin can be loaded
answer: The Skill tool refuses it, but its files are still on disk, and a prompt that starts with /acme-depot:<its name> still runs it
explanation: >-
  The SDK's docstring calls skills a context filter, not a sandbox. It decides what the model may load with the
  Skill tool, not what a program on the computer could read or what a prompt can run by name.
```

```question
id: settings-sources
prompt: In your own words, why does the coordinator take its skill from a plugin folder and keep setting_sources=[]?
answer: >-
  Naming skills with setting_sources unset makes the SDK read the user's and the project's settings, and a project's
  settings can add permission rules and hooks. A plugin folder that our program writes gives the one skill we chose,
  and setting_sources=[] keeps every settings file out of the run.
explanation: >-
  Step 5.1's reason for setting_sources=[] still holds when skills are added: a run for a customer does what its code
  says, wherever it runs.
```

## Hands-on

`replay.py` and `sessions.json` (three recorded sessions), and step 4.1's dock server in `dock_server.py`, with `dock.py`, `access.py` and `audit.py`, are given. `main.py` gives the names, the procedure, `Replan`, `minutes`, `as_clock` and the planning tool, `make_planning_server`. Write four functions, and read `test_main.py` first:

- `replan(booked_at, minutes_late, free_from)`: the new bay and slot.
- `skill_md(name, description, body)`: the text of a `SKILL.md`, refusing a bad name or description.
- `write_skill(root)`: the depot's plugin folder.
- `coordinator_options(dock, plugin_root)`: the coordinator with the `Skill` tool and the skill turned on by its plugin-qualified name.

Mistakes the tests catch: the earliest bay free rather than the earliest start, a tie broken the wrong way, a negative delay accepted, a slot after midnight, a name YAML reads as another type, an emoji that does not read back, a long description trimmed before it is counted, a front matter in the wrong shape, a description that breaks the YAML, a bad name or a description with a new line, carriage return or other line separator accepted, a skill read from the settings folders, no `Skill` tool, the skill turned on by its bare name, and every skill turned on.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/62   # this step's folder: 62 is step 6.2
python main.py
```

It prints the arithmetic for a lorry 40 minutes late, the `SKILL.md` it writes, what the recorded Claude Code did (the skill loaded, the planning tool called, the move proposed) and PR-0001 waiting.

## Recap and next

The depot's procedure is a skill that the coordinator loads only when a lorry is late, turned on by name from a folder we wrote, with the arithmetic in code. **Next:** [step 6.3](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/64/README.md) tests a skill the way a team keeps one working: every skill folder checked, the code tested, and a recorded session that chooses it.
