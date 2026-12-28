# Testing a skill

## Concept

Step 6.2 writes one skill and loads it in one recorded session. At a customer a plugin grows: a second procedure for a closed bay, a third for a hazardous load, edits from supervisors who know the depot and not Python. A skill can break without any code changing: a renamed folder that no longer matches its name, a description that stops saying when to use it, a step that names a file nobody added, or one that tells the model to call `mcp__dock__decide`, a tool the coordinator must never hold. Worse, a skill's text can do more than instruct: a key in its front matter can let the model use tools without asking, and a line in its body can run a shell command as it loads. A skill is code, and is reviewed as code. None of that fails until a lorry is late and the model loads the skill.

This step tests skills the way a team keeps any code working: a check of every skill folder, the planning code tested as code, and recorded sessions that show when the skill is chosen.

## Theory

**Check every folder.** `check_skill` reads one folder and returns findings in words a supervisor can act on, each starting with the folder's name:

| Check | Why |
|---|---|
| A `SKILL.md` with a front matter that is valid YAML | Claude Code reads the front matter as YAML. When it does not parse, the skill still loads, with no fields at all, and the body's first line stands in for the description, so a "Use when" never reaches the model. `check_skill` parses it with a YAML parser, as Claude Code does, not by splitting lines |
| The name is the folder's name, exactly, and follows step 6.2's rule | A skill's name is how it is found: in the options it is the plugin's name, a colon and the skill's name (`acme-depot:bay-replan`), so a name that differs from its folder, even only in capitals, is a skill nobody turns on |
| The description is there, short, and starts with "Use when" | The model chooses by it (step 6.2) |
| It sets no key but `name` and `description` | Other keys change what the skill can do. `allowed-tools` lets the model use the tools it names without asking, once the skill is loaded, and `hooks` adds hooks. The depot's skills need neither, so any other key is a finding for a person to review |
| It runs no shell command as it loads | A line `` !`<command>` ``, or a block that opens with `` ```! ``, runs a command before the model reads the skill, with no prompt and without Module 5's `PreToolUse` hooks |
| Every backticked span that looks like a file path, meaning it contains a `/` or ends in a dot and an extension of ASCII letters and digits that starts with a letter (such as `scripts/replan.py`, `references/bay plan.md` or `bays.parquet`), is a file in the folder, and stays in it | A step that points at a missing file fails only when it is followed. A path such as `references/../../secret.md`, an absolute path, or a link to a file elsewhere would let the skill send the model outside its folder, so each path is resolved, links followed, and must land inside. A bare word such as `README`, with no `/` and no extension, is not checked |
| Every tool it names is one the coordinator may call | A skill is instructions, and instructions can ask for a tool the coordinator was never given: one on an MCP server (`mcp__<server>__<tool>`, with the prefix in any case, and compared with the coordinator's list exactly, capitals included) or one of Claude Code's own, such as `Bash` or `Write`, when it is named as a tool, in backticks or called as `Write(...)`. "Read the feed." is a sentence, not a tool. Better to find a tool in a test than in a refusal at a customer |

`check_plugin` checks the plugin's manifest, reports any `agents/`, `commands/`, `hooks/` or `.mcp.json`, parts a plugin can carry that would add helpers, commands, hooks or tool servers the depot did not ask for, and checks every folder under `skills/`. Claude Code does not need the manifest; asking for one is this depot's rule, so every plugin says its own name. A test runs `check_plugin` on the depot's own plugin, `depot/`, and expects no findings: that is the check a team runs in continuous integration (CI) on every change to a skill, beside a review of the change by a person who owns the plugin folder, as for any code (a CODEOWNERS rule on the folder, for example).

**What the check does not do.** It finds files only in backticked spans that look like a file path, not a bare word such as `README`, and tools only by the `mcp__` pattern and the built-in names it lists; a link that goes round in a loop is reported, not followed. Four more limits: a name with no `/` whose extension starts with a digit or holds a character other than an ASCII letter or digit, such as `bays.7z` or `bays.csv_old`, is not taken for a file; a span with a "(" in it is read as a tool call, so a file name such as `references/missing(1).md` is not checked; a path such as `references/missing/../bays.md` is checked after its `..` is collapsed, so a missing folder in the middle is not reported; and only the references inside a skill are confined to its folder, so a `SKILL.md` that is itself a link to a file outside the plugin is not caught. It cannot tell whether an instruction is wise, or catch a request written in other words. That is what the owner's review of every change is for.

**The code, tested as code.** The arithmetic of step 6.2 is `planning.py` here, given. Its tests are of two kinds. **Known cases**, a table of inputs and the answers a supervisor agrees with, as course 1 writes them. And a **property**, a rule that must hold for every input: on 300 invented yards, made with a fixed random seed so a failure can be repeated, no bay could start sooner than the one chosen, the wait is the gap between arrival and start, and a tie goes to the lowest bay. A property finds the case nobody thought to write down.

**When the skill is chosen.** Whether the model loads a skill depends on its description and the question, so it cannot be proved by a check of the folder. A recorded session can show it for the cases you care about: a late lorry loads `bay-replan`, a routine question about free bays loads nothing, and a request for a skill that does not exist is refused and not counted. `chosen_skills` reads that from the messages. With a real model, record new sessions when the description changes, and keep them as the tests that it is still chosen, and still not chosen, where it should be. [AI Agents and Evals](https://github.com/IcodeNet/icode-course-agents-evals) measures this kind of choice over many questions.

## Check questions

```question
id: what-breaks
prompt: A supervisor renames the folder skills/bay-replan to skills/replan-bays and changes nothing else. What does check_skill report, and why does it matter?
options:
  - Nothing; the folder name does not matter
  - That its name, bay-replan, is not the folder's name, because the options turn skills on by name, and a name that differs from its folder is a skill nobody can find
  - That the description is missing
answer: That its name, bay-replan, is not the folder's name, because the options turn skills on by name, and a name that differs from its folder is a skill nobody can find
explanation: >-
  A skill breaks without any code changing. The check finds it before a late lorry does.
```

```question
id: tool-mention
prompt: A new step in the skill says "then call mcp__dock__decide to approve it". Why does the check report it, when the coordinator would be refused anyway?
options:
  - It should not report it; the refusal is enough
  - Because a skill that asks for a tool the coordinator may not call is a wrong procedure, and a test finds it now instead of a refusal finding it at a customer
  - Because the Skill tool cannot load a skill that names a tool
answer: Because a skill that asks for a tool the coordinator may not call is a wrong procedure, and a test finds it now instead of a refusal finding it at a customer
explanation: >-
  The refusal keeps the customer safe; the check keeps the procedure right. Both are needed.
```

```question
id: property
prompt: What does the property test of replan check that the table of known cases does not?
options:
  - That replan is fast
  - That on hundreds of invented yards no bay could start sooner than the one chosen, so a case nobody wrote down is covered too
  - That the model calls replan
answer: That on hundreds of invented yards no bay could start sooner than the one chosen, so a case nobody wrote down is covered too
explanation: >-
  Known cases say what the answer is for inputs you thought of. A property says what must be true of every answer,
  and the fixed seed lets a failure be repeated.
```

```question
id: chosen
prompt: In your own words, why is a recorded session where the skill is not chosen as useful as one where it is?
answer: >-
  A description that is too broad makes the model load the procedure for questions it does not fit, which costs
  context and can lead it to propose moves nobody asked for. A routine question that loads no skill shows the
  description says when, and also when not.
explanation: >-
  A skill is chosen by its description, so both sides of the choice need a test.
```

## Hands-on

`replay.py` and `sessions.json` (three recorded sessions), `planning.py` (step 6.2's planning code), the depot's plugin in `depot/`, and step 4.1's dock server in `dock_server.py`, with `dock.py`, `access.py` and `audit.py`, are given. `main.py` gives the names, the patterns and the helpers that find files and tools in a skill's text (`named_files` and `named_tools`), and `coordinator_options`. Write three functions, and read `test_main.py` first:

- `check_skill(folder, tools)`: the findings for one skill folder.
- `check_plugin(root, tools)`: the plugin's manifest and every skill folder.
- `chosen_skills(messages)`: the skills a run loaded.

Seven tests pass from the start: the six runs of the tests of `planning.py` (one test runs four known cases), there to show the code tested as code, and `test_a_long_run_of_slashes_is_read_in_bounded_time`, which checks the given `named_files`. Mistakes the tests catch: a front matter read by splitting lines instead of as YAML, a key that grants tools or adds hooks not reported, a shell command not reported, a name compared with its folder without its capitals, a description that only mentions "when", a missing file, a file outside the folder, a link that loops or a forbidden tool not reported (Claude Code's own tools and capitals included), an ordinary word taken for a tool, a long description trimmed before it is counted, a plugin part the depot does not expect not reported, a finding reported twice, folders checked out of order, and a refused skill counted as chosen.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/64   # this step's folder: 64 is step 6.3
python main.py
```

It prints the findings in the depot's plugin (none), and the skills chosen in two recorded sessions: `acme-depot:bay-replan` for a late lorry, none for a routine question.

## Recap and next

Every skill folder is checked, the code it relies on is tested as code, and recorded sessions show when it is chosen. **Next:** the [recap of Module 6](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/69/README.md).
