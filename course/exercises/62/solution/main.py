"""Step 6.2: agent skills. The depot's own procedure for re-planning a bay, written down as a skill the coordinator
loads when it needs it, with the arithmetic done by code, not by the model.

Everything runs offline: the dock server and the planning tool run in this program, the skill is written to a
temporary folder, and `RecordedClaudeCode` (replay.py) plays a recorded session in Claude Code's place. Run it with
`python main.py`.
"""

import asyncio
import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    McpSdkServerConfig,
    ResultMessage,
    ToolAnnotations,
    create_sdk_mcp_server,
    query,
    tool,
)
from mcp.server.mcpserver import MCPServer

from audit import AuditLog
from dock import sample_yard
from dock_server import in_process, make_dock_server, signed_in
from replay import RecordedClaudeCode, recorded

BRIEF = (
    "You are the depot coordinator for Acme Freight, an invented UK haulier with two depots, DEP-MID (the Midlands "
    "hub) and DEP-NW (the North West hub). Follow the depot's skills where one fits. You never decide a proposal."
)
SKILL = "bay-replan"  # the skill's name: lowercase letters, digits and hyphens
SKILL_TOOL = "Skill"  # Claude Code's own tool that loads a skill: the one built-in tool the coordinator has
SKILL_DESCRIPTION = (
    "Use when a lorry will miss its booked slot and its bay must be re-planned: the depot's procedure for choosing "
    "a new bay and slot, and for proposing the move."
)
PROCEDURE = """# Re-planning a bay

1. Ask the lorry's booked time, how many minutes late it is, and which bays are free from when.
2. Call mcp__planning__replan with those facts. Never work out times yourself: the tool does the arithmetic.
3. Propose the move to the bay it returns, with mcp__dock__propose_move. Never decide it: a supervisor does.
4. If no bay is free, propose nothing, and tell the supervisor the lorry needs a slot tomorrow."""
PLUGIN = {"name": "acme-depot", "version": "1.0.0", "description": "Acme Freight's depot procedures, as skills."}
NAME_RULE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
MAX_NAME, MAX_DESCRIPTION = 64, 1024  # this course's limits for a skill's name and description, in characters
SKILL_ID = f"{PLUGIN['name']}:{SKILL}"  # a plugin's skill is named <plugin>:<skill> in the options
PLANNING_TOOL = "mcp__planning__replan"
READ_TOOLS = ("mcp__dock__free_bays",)
DRAFT_TOOLS = ("mcp__dock__propose_move",)
SUPERVISOR_TOOLS = ("mcp__dock__waiting", "mcp__dock__decide")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


LAST_MINUTE = 24 * 60  # minutes since midnight at the end of the day: a slot starts before it


@dataclass(frozen=True)
class Replan:
    """A new bay and slot for a late lorry: the bay, when unloading can start (HH:MM) and the minutes it waits."""

    bay: int
    starts_at: str
    waits: int


def minutes(clock: str) -> int:
    """Minutes since midnight of an "HH:MM" time. Given."""
    hours, _, mins = clock.partition(":")
    return int(hours) * 60 + int(mins)


def as_clock(total: int) -> str:
    """The "HH:MM" of a number of minutes since midnight. Given."""
    return f"{total // 60:02d}:{total % 60:02d}"


def replan(booked_at: str, minutes_late: int, free_from: dict[int, str]) -> Replan | None:
    """The lorry arrives at booked_at plus minutes_late. Each bay in free_from is free from its time. Unloading in a
    bay starts at the later of the arrival and the bay's time, and the lorry waits the minutes in between. Choose the
    bay where unloading starts earliest; between bays that start at the same time, the lowest bay number. None when
    free_from is empty. A negative minutes_late raises ValueError("minutes_late cannot be negative."). A start after
    23:59 raises ValueError("The new slot would be tomorrow: book it as tomorrow's slot."): a slot is a time today."""
    if minutes_late < 0:
        raise ValueError("minutes_late cannot be negative.")
    arrival = minutes(booked_at) + minutes_late
    options = [(max(arrival, minutes(time)), bay) for bay, time in free_from.items()]
    if not options:
        return None
    start, bay = min(options)
    if start >= LAST_MINUTE:
        raise ValueError("The new slot would be tomorrow: book it as tomorrow's slot.")
    return Replan(bay=bay, starts_at=as_clock(start), waits=start - arrival)


def skill_md(name: str, description: str, body: str) -> str:
    """A SKILL.md: a YAML front matter of two lines, "name: <the name as a JSON string>" and "description: <the
    description as a JSON string>" (json.dumps, which YAML reads as a quoted string, so a ": " in it cannot break the
    YAML and a name such as "true" stays a string; the description with ensure_ascii=False, so an emoji round-trips),
    between two "---" lines, then an empty line, the body and a final new line. The name must match NAME_RULE and be
    at most MAX_NAME characters, otherwise ValueError("A skill's name is lowercase letters, digits and hyphens, at
    most 64 characters."). The description must be one line with no character that does not print (str.isprintable: no
    carriage return, tab or other line separator), not blank, and at most MAX_DESCRIPTION characters, otherwise
    ValueError("A skill's description is one line, not blank, at most 1024 characters.")."""
    if NAME_RULE.fullmatch(name) is None or len(name) > MAX_NAME:
        raise ValueError("A skill's name is lowercase letters, digits and hyphens, at most 64 characters.")
    if not description.strip() or not description.isprintable() or len(description) > MAX_DESCRIPTION:
        raise ValueError("A skill's description is one line, not blank, at most 1024 characters.")
    front = f"name: {json.dumps(name)}\ndescription: {json.dumps(description, ensure_ascii=False)}"
    return f"---\n{front}\n---\n\n{body.strip()}\n"


def write_skill(root: Path) -> Path:
    """The depot's plugin folder at root: root / ".claude-plugin" / "plugin.json" holds PLUGIN as JSON, and
    root / "skills" / SKILL / "SKILL.md" holds skill_md(SKILL, SKILL_DESCRIPTION, PROCEDURE). Make the folders as
    needed, write both files as UTF-8, and return the SKILL.md's path."""
    (root / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps(PLUGIN, indent=2) + "\n", encoding="utf-8")
    folder = root / "skills" / SKILL
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "SKILL.md"
    path.write_text(skill_md(SKILL, SKILL_DESCRIPTION, PROCEDURE), encoding="utf-8")
    return path


def make_planning_server() -> McpSdkServerConfig:
    """The planning tool, in-process: replan, with booked_at, minutes_late and free_from (a list of {"bay", "from"}),
    returning the Replan as JSON, or is_error True when no bay is free. Given."""
    clock = {"type": "string", "pattern": r"^([01][0-9]|2[0-3]):[0-5][0-9]$"}
    schema = {
        "type": "object",
        "properties": {
            "booked_at": clock,
            "minutes_late": {"type": "integer", "minimum": 0, "maximum": 720},
            "free_from": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"bay": {"type": "integer", "minimum": 1, "maximum": 8}, "from": clock},
                    "required": ["bay", "from"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["booked_at", "minutes_late", "free_from"],
        "additionalProperties": False,
    }

    @tool("replan", "Choose a new bay and slot for a late lorry.", schema, annotations=READ_ONLY)
    async def replan_tool(args: dict[str, Any]) -> dict[str, Any]:
        free = {int(item["bay"]): str(item["from"]) for item in args["free_from"]}
        try:
            found = replan(args["booked_at"], args["minutes_late"], free)
        except ValueError as error:
            return {"content": [{"type": "text", "text": str(error)}], "is_error": True}
        if found is None:
            return {"content": [{"type": "text", "text": "No bay is free today."}], "is_error": True}
        facts = {"bay": found.bay, "starts_at": found.starts_at, "waits": found.waits}
        return {"content": [{"type": "text", "text": json.dumps(facts)}]}

    return create_sdk_mcp_server("planning", "1.0.0", tools=[replan_tool])


def coordinator_options(dock: MCPServer, plugin_root: Path) -> ClaudeAgentOptions:
    """The coordinator with the depot's skill:

    - system_prompt BRIEF, tools [SKILL_TOOL] (with no Skill tool no skill can load), setting_sources [],
      permission_mode "dontAsk", max_turns 8, max_budget_usd 0.50;
    - mcp_servers {"planning": make_planning_server(), "dock": in_process(dock)};
    - plugins [{"type": "local", "path": str(plugin_root)}] and skills [SKILL_ID]: the skill comes from this plugin
      folder, turned on by its plugin-qualified name, while setting_sources stays [] so no settings file is read;
    - allowed_tools PLANNING_TOOL, READ_TOOLS, then DRAFT_TOOLS; disallowed_tools SUPERVISOR_TOOLS.
    """
    return ClaudeAgentOptions(
        system_prompt=BRIEF,
        tools=[SKILL_TOOL],
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=8,
        max_budget_usd=0.50,
        mcp_servers={"planning": make_planning_server(), "dock": in_process(dock)},
        plugins=[{"type": "local", "path": str(plugin_root)}],
        skills=[SKILL_ID],
        allowed_tools=[PLANNING_TOOL, *READ_TOOLS, *DRAFT_TOOLS],
        disallowed_tools=list(SUPERVISOR_TOOLS),
    )


async def show() -> None:
    print("The arithmetic:", replan("07:00", 40, {6: "07:30", 8: "08:10"}))
    with tempfile.TemporaryDirectory() as folder:
        print(write_skill(Path(folder)).read_text(encoding="utf-8"))
        yard, audit = sample_yard(), AuditLog()
        options = coordinator_options(make_dock_server(yard, audit), Path(folder))
        signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
        transport = RecordedClaudeCode(recorded("late_lorry"), options)
        async for message in query(prompt="ACME-104 is late. Re-plan its bay.", options=options, transport=transport):
            if isinstance(message, ResultMessage):
                print("What happened:", ", ".join(transport.events))
                print("Result:", message.subtype, "| proposals:", sorted(yard.proposals))


if __name__ == "__main__":
    asyncio.run(show())
