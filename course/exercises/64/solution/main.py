"""Step 6.3: testing a skill. A check of every skill folder in the depot's plugin, the planning code tested as code,
and recorded sessions that show when the coordinator chooses the skill and when it does not.

Everything runs offline: the plugin folder is given in `depot/`, and `RecordedClaudeCode` (replay.py) plays each
recorded session in Claude Code's place. Run it with `python main.py`.
"""

import asyncio
import re
from collections.abc import Sequence
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    query,
)
from mcp.server.mcpserver import MCPServer

from audit import AuditLog
from dock import sample_yard
from dock_server import in_process, make_dock_server, signed_in
from planning import make_planning_server
from replay import RecordedClaudeCode, front_matter, recorded

DEPOT = Path(__file__).with_name("depot")  # the depot's plugin folder, as step 6.2 writes it
NAME_RULE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
MAX_NAME, MAX_DESCRIPTION = 64, 1024  # step 6.2's limits for a skill's name and description, in characters
# A span of text in backticks, on one line. Each one is read once, then classified (named_files).
BACKTICKED = re.compile(r"`([^`\n]+)`")
# The end of a file name: a dot and an extension that starts with a letter, such as .md, .markdown or .parquet.
EXTENSION = re.compile(r"\.[A-Za-z][A-Za-z0-9]*$")
# Claude Code's own tools that a skill's text could ask for: a shell, files, the web, helpers.
BUILT_IN_TOOLS = (
    "Agent",
    "Bash",
    "Edit",
    "Glob",
    "Grep",
    "NotebookEdit",
    "Read",
    "Task",
    "WebFetch",
    "WebSearch",
    "Write",
)
# A tool on an MCP server, as the model names it: mcp__<server>__<tool>, with the prefix in any case.
MCP_MENTION = re.compile(r"\b(?i:mcp)__[A-Za-z0-9-]+__[A-Za-z0-9_]+\b")
# One of BUILT_IN_TOOLS named as a tool: in backticks (`Bash`, `Bash(ls)`) or called (Bash(...)). "Read the feed." is
# an ordinary sentence, not a tool.
_BUILT_IN = "|".join(BUILT_IN_TOOLS)
BUILT_IN_MENTION = re.compile(r"`(" + _BUILT_IN + r")(?:\([^`]*\))?`|\b(" + _BUILT_IN + r")\(")
# A line that runs a shell command as the skill loads, before the model reads it: !`command`, or a block opened by ```!.
SHELL_INJECTION = re.compile(r"!`|^\s*```!", re.MULTILINE)
KEYS = ("name", "description")  # the only front-matter keys the depot's skills may set
PLUGIN_PARTS = ("agents", "commands", "hooks", ".mcp.json")  # parts of a plugin the depot does not expect
TOOLS = ("mcp__planning__replan", "mcp__dock__free_bays", "mcp__dock__propose_move")  # what the coordinator may call
SKILL_ID = "acme-depot:bay-replan"  # the depot's skill, as the options name it: <plugin>:<skill>
BRIEF = (
    "You are the depot coordinator for Acme Freight, an invented UK haulier with two depots, DEP-MID (the Midlands "
    "hub) and DEP-NW (the North West hub). Follow the depot's skills where one fits. You never decide a proposal."
)


def named_files(body: str) -> list[str]:
    """The files a skill's body names, once each, sorted: each backticked span (BACKTICKED) that holds a "/" or ends
    with an EXTENSION, spaces allowed, such as `references/bay plan.md`, leaving out web addresses (with "://")
    and calls such as `Bash(ls)`. Given."""
    spans = (span.strip() for span in BACKTICKED.findall(body))
    return sorted(
        {span for span in spans if "://" not in span and "(" not in span and ("/" in span or EXTENSION.search(span))}
    )


def named_tools(body: str) -> list[str]:
    """The tools a skill's body names (MCP_MENTION and BUILT_IN_MENTION), once each, sorted, as written. Given."""
    built_in = {inside or called for inside, called in BUILT_IN_MENTION.findall(body)}
    return sorted(set(MCP_MENTION.findall(body)) | built_in)


def check_skill(folder: Path, tools: Sequence[str]) -> list[str]:
    """The findings for one skill folder, each starting "<folder name>: ". With no folder / "SKILL.md", the one
    finding "no SKILL.md."; with no front matter (replay.front_matter gives {}), the one finding "SKILL.md has no front
    matter."; with a front matter that is not a YAML mapping (it gives None), the one finding "its front matter is not
    valid YAML.". Otherwise, in this order:

    - each key other than KEYS, sorted: "it sets <key>, which the depot's skills may not.";
    - the name is not a string equal to the folder's name: "its name is '<name>', not the folder's name."; or it is,
      but fails NAME_RULE or is longer than MAX_NAME: "its name is not lowercase letters, digits and hyphens, at most
      64 characters.";
    - no description, or a blank one: "it has no description."; longer than MAX_DESCRIPTION, counted as written,
      before any spaces are trimmed: "its description is longer than 1024 characters."; not starting with "Use
      when": "its description does not say when to use it.";
    - a shell command run as it loads (SHELL_INJECTION, anywhere in the body): "it runs a shell command as it
      loads.";
    - each file the body names (named_files), resolved from the folder, following links: one whose links go round
      in a loop, "it names <file>, which cannot be followed."; one that lands outside the folder, "it names <file>,
      which is outside the folder."; otherwise one that is not a file there, "it names <file>, which is not in the
      folder.";
    - each tool the body names (named_tools) that is not in `tools`, compared as written, capitals included: "it
      names <tool>, which the coordinator may not call.".
    """
    path = folder / "SKILL.md"
    if not path.is_file():
        return [f"{folder.name}: no SKILL.md."]
    front, body = front_matter(path.read_text(encoding="utf-8"))
    if front is None:
        return [f"{folder.name}: its front matter is not valid YAML."]
    if not front:
        return [f"{folder.name}: SKILL.md has no front matter."]
    findings = [f"it sets {key}, which the depot's skills may not." for key in sorted(set(map(str, front)) - set(KEYS))]
    name = front.get("name")
    description = str(front.get("description") or "")
    if not isinstance(name, str) or name != folder.name:
        findings.append(f"its name is '{name}', not the folder's name.")
    elif NAME_RULE.fullmatch(name) is None or len(name) > MAX_NAME:
        findings.append("its name is not lowercase letters, digits and hyphens, at most 64 characters.")
    if not description.strip():
        findings.append("it has no description.")
    elif len(description) > MAX_DESCRIPTION:
        findings.append("its description is longer than 1024 characters.")
    elif not description.startswith("Use when"):
        findings.append("its description does not say when to use it.")
    if SHELL_INJECTION.search(body):
        findings.append("it runs a shell command as it loads.")
    base = folder.resolve()
    for file in named_files(body):
        try:
            target: Path | None = (folder / file).resolve(strict=True)
        except FileNotFoundError:  # nothing there: where it would be still decides inside or outside
            try:
                target = (folder / file).resolve()
            except (OSError, RuntimeError):  # Python 3.12 raises here for a loop behind a missing folder
                target = None
            if target is not None and target.is_symlink():  # a link left unresolved goes round in a loop
                target = None
        except (OSError, RuntimeError):  # a link that points back to itself, or round in a loop
            target = None
        if target is None:
            findings.append(f"it names {file}, which cannot be followed.")
            continue
        if not target.is_relative_to(base):
            findings.append(f"it names {file}, which is outside the folder.")
        elif not target.is_file():
            findings.append(f"it names {file}, which is not in the folder.")
    for tool in named_tools(body):
        if tool not in tools:
            findings.append(f"it names {tool}, which the coordinator may not call.")
    return [f"{folder.name}: {finding}" for finding in findings]


def check_plugin(root: Path, tools: Sequence[str]) -> list[str]:
    """The findings for a plugin folder: "The plugin has no .claude-plugin/plugin.json." when that file is missing
    (this depot's rule: Claude Code does not need one); "The plugin has <part>, which the depot does not expect." for
    each of PLUGIN_PARTS that is in root, in that order; "The plugin has no skills." when root / "skills" holds no
    folder; then check_skill for each folder in root / "skills", in sorted order of name."""
    findings = []
    if not (root / ".claude-plugin" / "plugin.json").is_file():
        findings.append("The plugin has no .claude-plugin/plugin.json.")
    findings += [f"The plugin has {part}, which the depot does not expect." for part in PLUGIN_PARTS
                 if (root / part).exists()]  # fmt: skip
    skills = root / "skills"
    folders = sorted(path for path in skills.iterdir() if path.is_dir()) if skills.is_dir() else []
    if not folders:
        findings.append("The plugin has no skills.")
    for folder in folders:
        findings += check_skill(folder, tools)
    return findings


def chosen_skills(messages: Sequence[Message]) -> list[str]:
    """The skills a run loaded, by their full names (<plugin>:<skill>), in order: the "skill" input of each Skill
    ToolUseBlock in an AssistantMessage whose ToolResultBlock (in a later UserMessage, by tool_use_id) is not an
    error. A call with no result was not loaded."""
    calls: list[ToolUseBlock] = []
    failed: dict[str, bool] = {}
    for message in messages:
        if isinstance(message, AssistantMessage):
            calls += [block for block in message.content if isinstance(block, ToolUseBlock) and block.name == "Skill"]
        elif isinstance(message, UserMessage) and isinstance(message.content, list):
            for block in message.content:
                if isinstance(block, ToolResultBlock):
                    failed[block.tool_use_id] = bool(block.is_error)
    return [str(call.input.get("skill", "")) for call in calls if failed.get(call.id) is False]


def coordinator_options(dock: MCPServer, plugin_root: Path = DEPOT) -> ClaudeAgentOptions:
    """Step 6.2's coordinator, with the depot's plugin and its one skill. Given."""
    return ClaudeAgentOptions(
        system_prompt=BRIEF,
        tools=["Skill"],
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=8,
        max_budget_usd=0.50,
        mcp_servers={"planning": make_planning_server(), "dock": in_process(dock)},
        plugins=[{"type": "local", "path": str(plugin_root)}],
        skills=[SKILL_ID],
        allowed_tools=list(TOOLS),
        disallowed_tools=["mcp__dock__waiting", "mcp__dock__decide"],
    )


async def show() -> None:
    print("Findings in the depot's plugin:", check_plugin(DEPOT, TOOLS) or "none")
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    for name in ("late_lorry", "routine_question"):
        options = coordinator_options(make_dock_server(sample_yard(), AuditLog()))
        transport = RecordedClaudeCode(recorded(name), options)
        messages = [message async for message in query(prompt="A question.", options=options, transport=transport)]
        print(f"{name}: skills chosen: {chosen_skills(messages)}")


if __name__ == "__main__":
    asyncio.run(show())
