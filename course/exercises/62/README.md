# Agent skills

## Concept

Step 6.1 gives the coordinator a helper for one question. The depot also has procedures: how a supervisor re-plans a bay when a lorry will miss its slot. Today that procedure lives in a supervisor's head and a laminated sheet by the office door. Put it in the coordinator's brief and every run pays for it, on every turn, whether a lorry is late or not; leave it out and the model improvises the steps and does the time arithmetic in its head, where 07:00 plus 40 minutes can come out as 07:50.

This step writes the procedure down as an **agent skill**: a folder that the coordinator loads only when a lorry is late, with the arithmetic done by code.

## Theory

**A skill.** A skill is a folder with a `SKILL.md` file: a short **front matter** at the top (lines of `key: value` between two `---` lines) with the skill's `name` and `description`, and below it the instructions, in Markdown. Only the name and description are listed to the model at the start of a run. When the model decides that a skill fits, it calls Claude Code's `Skill` tool, and only then does the body of `SKILL.md` enter its context. So the coordinator carries a one-line description for every skill, and the full procedure only for the run that needs it.

**The description says when.** As with step 6.1's sub-agent, the model chooses by the description, so `SKILL_DESCRIPTION` starts with "Use when a lorry will miss its booked slot". `skill_md` refuses a name that is not lowercase letters, digits and hyphens, or longer than 64 characters, and a description that is blank, longer than 1024 characters or more than one line. Those are this course's limits, so a name always reads the same in the options, the folder and the logs.

**The arithmetic in code, not in the model.** The procedure tells the model to call `mcp__planning__replan` and never to work out times itself. `replan` is plain Python: the lorry arrives at its booked time plus its minutes late, unloading in a bay starts at the later of the arrival and the bay's free time, and the earliest start wins, the lowest bay number on a tie. A skill folder can also hold a script for the model to run, and Claude Code runs a skill's scripts with its `Bash` tool, a shell on the computer it runs on. The coordinator has no shell (step 5.1 gave it no built-in tools), and a customer's security team would rightly ask why an agent that re-plans bays needs one. So here the code is served as an in-process tool, as step 5.2's `lorry_eta` is, and the skill says when to call it. Step 6.3 tests it as code.

**Loading the skill by name, from a folder we choose.** Claude Code finds skills in settings folders (yours and the project's) and in **plugins**, folders passed with `plugins=[{"type": "local", "path": ...}]`. `write_skill` writes the depot's plugin: `.claude-plugin/plugin.json`, the plugin's name and version, and `skills/bay-replan/SKILL.md`. The options then name the one skill to turn on, `skills=["bay-replan"]`. The SDK's docstring for `skills` says three things that matter here:

- Unless `setting_sources` is set, naming skills makes the SDK read your and the project's settings, so they can be found. The coordinator keeps `setting_sources=[]` (step 5.1) and takes its skill from the plugin, so no settings file is read.
- `skills` is "a context filter, not a sandbox": a skill that is not named is not listed and cannot be loaded with the `Skill` tool, but its files are still on disk. Keep no secret in a skill folder.
- `skills=[]` lists no skill at all; leaving `skills` unset is not the same as turning them off.

**What the recorded player models.** `replay.py` reads the skills from each plugin's `skills/*/SKILL.md`, lists only those named in `skills`, and answers a `Skill` call with the body of the chosen `SKILL.md`. The tool's name, its input and its result follow the SDK's docstrings and are not checked against Claude Code itself.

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
prompt: skills=["bay-replan"] is set. What does that do to a second skill folder in the same plugin?
options:
  - It deletes the folder
  - It is not listed and the Skill tool refuses it, but its files are still on disk, so it must hold no secret
  - Nothing; every skill in the plugin is listed
answer: It is not listed and the Skill tool refuses it, but its files are still on disk, so it must hold no secret
explanation: >-
  The SDK's docstring calls skills a context filter, not a sandbox. It decides what the model is shown, not what a
  program on the computer could read.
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
- `coordinator_options(dock, plugin_root)`: the coordinator with the skill turned on by name.

Mistakes the tests catch: the earliest bay free rather than the earliest start, a tie broken the wrong way, a negative delay accepted, a front matter in the wrong shape, a bad name or a description on two lines accepted, a skill read from the settings folders, and every skill turned on.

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
