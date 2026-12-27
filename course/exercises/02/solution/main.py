"""Step 0.2: review the demo MCP server that the customer already has, before any agent uses it.

Everything here runs offline: the server runs inside this program, on its own in-memory copy of the yard, and the
model is played by recorded replies. Run it with `python main.py`.
"""

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import TextContent, Tool

from demo_server import make_demo_server

# The kinds of finding a review reports, each with the module of this course that fixes it.
Kind = Literal["free-form input", "undeclared change", "secret in result", "too much data", "no sign-in"]
FIXED_IN: dict[Kind, int] = {
    "free-form input": 1,
    "undeclared change": 4,
    "secret in result": 1,
    "too much data": 1,
    "no sign-in": 2,
}

# Names of a text parameter that lets the caller write the command itself: SQL, a shell command or code.
FREE_FORM_NAMES = frozenset({"query", "sql", "statement", "command", "script", "code"})
# The most text one tool result may hold. Everything a tool returns goes into the model's context, where it costs
# tokens and pushes out what the model needs; 2,000 characters is about 500 tokens.
MAX_RESULT_CHARS = 2000
# A connection string with a user and a password in it (scheme://user:password@host), or a "password=" setting.
SECRET = re.compile(r"://[^\s/:@]*:[^\s/@]+@|password\s*=", re.IGNORECASE)
# The calls the review makes to see what comes back: harmless ones, on the demo copy, never on the live system.
PROBES: dict[str, dict[str, Any]] = {
    "run_sql": {"query": "SELECT * FROM no_such_table"},
    "bay_plan": {"depot": "DEP-MID"},
}

RECORDED = Path(__file__).with_name("recorded.json")


@dataclass(frozen=True)
class Finding:
    """One problem with a server: what kind, which tool (None for the server as a whole), and why it matters."""

    kind: Kind
    tool: str | None
    detail: str

    @property
    def module(self) -> int:
        return FIXED_IN[self.kind]


def tool_calls(reply: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """The tools a recorded model reply asks for, in order, as (name, input). Given: nothing to write."""
    return [(block["name"], block["input"]) for block in reply["content"] if block["type"] == "tool_use"]


def result_text(content: list[Any]) -> str:
    """The text blocks of a tool result, joined. Given: nothing to write."""
    return "\n".join(block.text for block in content if isinstance(block, TextContent))


async def replay(server: MCPServer, calls: list[tuple[str, dict[str, Any]]]) -> list[str]:
    """Call each tool the model asked for, as an agent would, and return each result's text. Given."""
    async with Client(server) as client:
        return [result_text((await client.call_tool(name, arguments)).content) for name, arguments in calls]


def listing_findings(tools: list[Tool]) -> list[Finding]:
    """What the tool listing alone shows, tool by tool in the order listed, two checks per tool:

    - "free-form input": a parameter named in FREE_FORM_NAMES whose type is "string".
      Detail: "<tool> takes free-form input in <parameter>: the caller writes the command, so it can do anything."
    - "undeclared change": the tool has no annotations, or neither read_only_hint nor destructive_hint is set.
      Detail: "<tool> does not say whether it changes data."
    """
    findings = []
    for tool in tools:
        for name, schema in tool.input_schema.get("properties", {}).items():
            if name in FREE_FORM_NAMES and schema.get("type") == "string":
                findings.append(
                    Finding(
                        "free-form input",
                        tool.name,
                        f"{tool.name} takes free-form input in {name}: "
                        "the caller writes the command, so it can do anything.",
                    )
                )
        hints = tool.annotations
        if hints is None or (hints.read_only_hint is None and hints.destructive_hint is None):
            findings.append(
                Finding("undeclared change", tool.name, f"{tool.name} does not say whether it changes data.")
            )
    return findings


async def review(server: MCPServer, probes: dict[str, dict[str, Any]] = PROBES) -> list[Finding]:
    """Review a server through the protocol, as a client sees it, and return every finding in this order:

    1. listing_findings on the tools the server lists.
    2. For each probe, in order, the result of calling that tool with its arguments:
       - "secret in result" when SECRET matches the result's text.
         Detail: "<tool> shows a connection string or password in its result."
       - "too much data" when the text is longer than MAX_RESULT_CHARS.
         Detail: "<tool> returned <n> characters for one call, more than 2,000." (n with a comma: 2,735)
       A probe for a tool the server does not list raises ValueError("No tool <name> to probe."), before any call.
       Raise it after the `async with` block: an error raised inside the block comes out inside an ExceptionGroup.
    3. "no sign-in", with tool None, when the server's settings have no auth.
       Detail: "The server asks no caller to sign in: any program that can reach it can call every tool."

    A detail never repeats a result's text: it may hold the secret.
    """
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
        listed = {tool.name for tool in tools}
        unknown = [name for name in probes if name not in listed]
        # An error raised inside `async with Client(...)` leaves it inside an ExceptionGroup, so the check is made
        # here and the error raised after the block.
        results = {}
        if not unknown:
            for name, arguments in probes.items():
                results[name] = (await client.call_tool(name, arguments)).content
    if unknown:
        raise ValueError(f"No tool {unknown[0]} to probe.")
    findings = listing_findings(tools)
    for name, content in results.items():
        text = result_text(content)
        if SECRET.search(text):
            findings.append(
                Finding("secret in result", name, f"{name} shows a connection string or password in its result.")
            )
        if len(text) > MAX_RESULT_CHARS:
            findings.append(
                Finding(
                    "too much data",
                    name,
                    f"{name} returned {len(text):,} characters for one call, more than {MAX_RESULT_CHARS:,}.",
                )
            )
    if server.settings.auth is None:
        findings.append(
            Finding(
                "no sign-in",
                None,
                "The server asks no caller to sign in: any program that can reach it can call every tool.",
            )
        )
    return findings


def recorded() -> dict[str, dict[str, Any]]:
    """The recorded turns in recorded.json, by name: what a supervisor asked, and the model's reply. Given."""
    turns: dict[str, dict[str, Any]] = json.loads(RECORDED.read_text(encoding="utf-8"))
    turns.pop("_about")
    return turns


if __name__ == "__main__":
    for turn in recorded().values():
        calls = tool_calls(turn["reply"])
        print("A supervisor asks:", turn["asked"])
        for (name, arguments), text in zip(calls, asyncio.run(replay(make_demo_server(), calls)), strict=True):
            lines = text.splitlines() or [""]
            more = f" (and {len(lines) - 1} more lines)" if len(lines) > 1 else ""
            print(f"  the model calls {name}({json.dumps(arguments)}), and the server answers: {lines[0]}{more}")
    print()
    for finding in asyncio.run(review(make_demo_server())):
        print(f"[{finding.kind}, Module {finding.module}] {finding.detail}")
