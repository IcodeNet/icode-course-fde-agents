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
# A file the instructions name, in backticks, under one of a skill folder's usual sub-folders.
FILE_MENTION = re.compile(r"`((?:scripts|references|assets)/[^`\s]+)`")
# A tool on an MCP server, as the model names it: mcp__<server>__<tool>.
TOOL_MENTION = re.compile(r"\bmcp__[a-z0-9-]+__[a-z0-9_]+\b")
TOOLS = ("mcp__planning__replan", "mcp__dock__free_bays", "mcp__dock__propose_move")  # what the coordinator may call
BRIEF = (
    "You are the depot coordinator for Acme Freight, an invented UK haulier with two depots, DEP-MID (the Midlands "
    "hub) and DEP-NW (the North West hub). Follow the depot's skills where one fits. You never decide a proposal."
)


def check_skill(folder: Path, tools: Sequence[str]) -> list[str]:
    """The findings for one skill folder, each starting "<folder name>: ". With no folder / "SKILL.md", the one
    finding "no SKILL.md."; with no front matter (replay.front_matter gives {}), the one finding "SKILL.md has no front
    matter.". Otherwise, in this order:

    - the name is not the folder's name: "its name is '<name>', not the folder's name."; or it is, but fails NAME_RULE
      or is longer than MAX_NAME: "its name is not lowercase letters, digits and hyphens, at most 64 characters.";
    - no description, or a blank one: "it has no description."; longer than MAX_DESCRIPTION: "its description is
      longer than 1024 characters."; not starting with "Use when": "its description does not say when to use it.";
    - each file the body names (FILE_MENTION), once, sorted, that is not a file in the folder: "it names <file>,
      which is not in the folder.";
    - each tool the body names (TOOL_MENTION), once, sorted, that is not in `tools`: "it names <tool>, which the
      coordinator may not call.".
    """
    path = folder / "SKILL.md"
    if not path.is_file():
        return [f"{folder.name}: no SKILL.md."]
    front, body = front_matter(path.read_text(encoding="utf-8"))
    if not front:
        return [f"{folder.name}: SKILL.md has no front matter."]
    findings = []
    name, description = front.get("name", ""), front.get("description", "").strip()
    if name != folder.name:
        findings.append(f"its name is '{name}', not the folder's name.")
    elif NAME_RULE.fullmatch(name) is None or len(name) > MAX_NAME:
        findings.append("its name is not lowercase letters, digits and hyphens, at most 64 characters.")
    if not description:
        findings.append("it has no description.")
    elif len(description) > MAX_DESCRIPTION:
        findings.append("its description is longer than 1024 characters.")
    elif not description.startswith("Use when"):
        findings.append("its description does not say when to use it.")
    for file in sorted(set(FILE_MENTION.findall(body))):
        if not (folder / file).is_file():
            findings.append(f"it names {file}, which is not in the folder.")
    for tool in sorted(set(TOOL_MENTION.findall(body))):
        if tool not in tools:
            findings.append(f"it names {tool}, which the coordinator may not call.")
    return [f"{folder.name}: {finding}" for finding in findings]


def check_plugin(root: Path, tools: Sequence[str]) -> list[str]:
    """The findings for a plugin folder: "The plugin has no .claude-plugin/plugin.json." when that file is missing;
    "The plugin has no skills." when root / "skills" holds no folder; then check_skill for each folder in
    root / "skills", in sorted order of name."""
    findings = []
    if not (root / ".claude-plugin" / "plugin.json").is_file():
        findings.append("The plugin has no .claude-plugin/plugin.json.")
    skills = root / "skills"
    folders = sorted(path for path in skills.iterdir() if path.is_dir()) if skills.is_dir() else []
    if not folders:
        findings.append("The plugin has no skills.")
    for folder in folders:
        findings += check_skill(folder, tools)
    return findings


def chosen_skills(messages: Sequence[Message]) -> list[str]:
    """The skills a run loaded, in order: the "skill" input of each Skill ToolUseBlock in an AssistantMessage whose
    ToolResultBlock (in a later UserMessage, by tool_use_id) is not an error. A call with no result was not loaded."""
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
        tools=[],
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=8,
        max_budget_usd=0.50,
        mcp_servers={"planning": make_planning_server(), "dock": in_process(dock)},
        plugins=[{"type": "local", "path": str(plugin_root)}],
        skills=["bay-replan"],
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
