"""Step 1.5: the server's listing is a contract. Find the changes that would break the agents that use it.

Everything runs offline: the server runs inside this program. Run it with `python main.py`.
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Literal

from mcp import Client
from mcp.types import Tool

from dock_server import VERSION, make_dock_server

# The listing that agents use today: a snapshot of version 1.2.0, saved when it was released.
PUBLISHED = Path(__file__).with_name("listing-1.2.0.json")
HINTS = ("read_only_hint", "destructive_hint", "idempotent_hint", "open_world_hint")

Bump = Literal["major", "minor", "patch"]


def snapshot(tools: list[Tool]) -> dict[str, dict[str, Any]]:
    """The parts of each tool that a client depends on, by tool name:

    {"description": ..., "input_schema": ..., "output_schema": ..., "annotations": {hint: value for each of HINTS}}

    output_schema is None for a tool without one; a tool with no annotations has every hint None.
    """
    raise NotImplementedError("Not implemented: snapshot")


def _kind(schema: dict[str, Any]) -> str:
    """A parameter's type as text: its "type", the types of an "anyOf" joined by "|", or "object". Given."""
    if "type" in schema:
        return str(schema["type"])
    if "anyOf" in schema:
        return "|".join(sorted(_kind(option) for option in schema["anyOf"]))
    return "object"


def _values(schema: dict[str, Any]) -> set[Any] | None:
    """The values an enum parameter accepts, or None when it is not an enum. Given."""
    return set(schema["enum"]) if "enum" in schema else None


def breaking_changes(old: dict[str, dict[str, Any]], new: dict[str, dict[str, Any]]) -> list[str]:
    """Every change from `old` to `new` that can break a client that works with `old`, tool by tool in alphabetical
    order, and within a tool in this order, each kind by name in alphabetical order:

    1. "<tool> is gone."                                         a tool in old is not in new
    2. "<tool> no longer takes <p>."                             a parameter in old is not in new
    3. "<tool> requires a new argument <p>."                     a parameter new requires and old did not
    4. "<tool>.<p> changed type from <a> to <b>."               _kind differs, for a parameter in both
    5. "<tool>.<p> no longer accepts <value>."                   a value in old's enum that new's enum lacks (sorted)
    6. "<tool> is no longer read-only."                          read_only_hint True in old and not True in new
    7. "<tool> no longer returns <field>."                       a property of old's output_schema not in new's

    A new tool, a new optional parameter, a new output field, a wider enum or a new description breaks nothing.
    """
    raise NotImplementedError("Not implemented: breaking_changes")


def required_bump(old: dict[str, dict[str, Any]], new: dict[str, dict[str, Any]]) -> Bump:
    """The least version change that the difference needs, by semantic versioning:

    - "major" when breaking_changes(old, new) is not empty;
    - "minor" when something is added: a new tool, a new parameter or a new output field;
    - "patch" otherwise (descriptions, wider enums, annotations that are not breaking).
    """
    raise NotImplementedError("Not implemented: required_bump")


def bumped(version: str, bump: Bump) -> str:
    """The version after a bump: 1.2.0 becomes 2.0.0, 1.3.0 or 1.2.1. Given."""
    major, minor, patch = (int(part) for part in version.split("."))
    return {"major": f"{major + 1}.0.0", "minor": f"{major}.{minor + 1}.0", "patch": f"{major}.{minor}.{patch + 1}"}[
        bump
    ]


async def current_listing() -> dict[str, dict[str, Any]]:
    """The snapshot of today's server, through the protocol. Given."""
    async with Client(make_dock_server()) as client:
        return snapshot((await client.list_tools()).tools)


def published() -> dict[str, Any]:
    """The saved listing of version 1.2.0: {"version": ..., "tools": snapshot}. Given."""
    data: dict[str, Any] = json.loads(PUBLISHED.read_text(encoding="utf-8"))
    return data


if __name__ == "__main__":
    saved = published()
    now = asyncio.run(current_listing())
    bump = required_bump(saved["tools"], now)
    print(f"Published {saved['version']}, today's server says {VERSION}.")
    for line in breaking_changes(saved["tools"], now) or ["No breaking changes."]:
        print(" ", line)
    print(f"The change needs a {bump} release: {bumped(saved['version'], bump)} at least.")
