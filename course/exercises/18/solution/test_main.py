"""Tests for step 1.5. The server runs inside the test; the published listing is a file beside it. No network."""

import asyncio
import copy
from typing import Any

import pytest
from mcp.types import Tool, ToolAnnotations

from dock_server import VERSION
from main import HINTS, breaking_changes, bumped, current_listing, published, required_bump, snapshot


def tool(name: str, properties: dict[str, Any], required: list[str] | None = None, **extra: Any) -> Tool:
    schema = {"type": "object", "properties": properties, "required": required or []}
    return Tool(name=name, description=f"{name}.", input_schema=schema, **extra)


BASE = {
    "bay_plan": {
        "description": "Today's bookings at one depot.",
        "input_schema": {
            "type": "object",
            "properties": {"depot": {"type": "string", "enum": ["DEP-MID", "DEP-NW"]}},
            "required": ["depot"],
        },
        "output_schema": {
            "type": "object",
            "properties": {"depot": {"type": "string"}, "free_bays": {"type": "array"}},
        },
        "annotations": {
            "read_only_hint": True,
            "destructive_hint": False,
            "idempotent_hint": True,
            "open_world_hint": False,
        },
    },
    "propose_move": {
        "description": "Propose moving a booking.",
        "input_schema": {
            "type": "object",
            "properties": {"booking_id": {"type": "string"}, "bay": {"type": "integer"}},
            "required": ["booking_id", "bay"],
        },
        "output_schema": None,
        "annotations": {
            "read_only_hint": False,
            "destructive_hint": False,
            "idempotent_hint": False,
            "open_world_hint": False,
        },
    },
}


def changed(edit) -> dict[str, Any]:
    new = copy.deepcopy(BASE)
    edit(new)
    return new


# snapshot


def test_a_snapshot_keeps_what_a_client_depends_on():
    hints = ToolAnnotations(read_only_hint=True, idempotent_hint=True)
    out = {"type": "object", "properties": {"depot": {"type": "string"}}}
    [(name, entry)] = snapshot(
        [tool("bay_plan", {"depot": {"type": "string"}}, ["depot"], annotations=hints, output_schema=out)]
    ).items()
    assert name == "bay_plan"
    assert entry == {
        "description": "bay_plan.",
        "input_schema": {"type": "object", "properties": {"depot": {"type": "string"}}, "required": ["depot"]},
        "output_schema": out,
        "annotations": {
            "read_only_hint": True,
            "destructive_hint": None,
            "idempotent_hint": True,
            "open_world_hint": None,
        },
    }


def test_a_tool_with_no_annotations_has_every_hint_none():
    entry = snapshot([tool("status", {})])["status"]
    assert entry["annotations"] == dict.fromkeys(HINTS) and entry["output_schema"] is None


# breaking_changes: each kind.


def test_no_change_breaks_nothing():
    assert breaking_changes(BASE, copy.deepcopy(BASE)) == []


def test_a_removed_tool_is_gone():
    assert breaking_changes(BASE, changed(lambda n: n.pop("propose_move"))) == ["propose_move is gone."]


def test_a_removed_parameter():
    new = changed(lambda n: n["propose_move"]["input_schema"]["properties"].pop("bay"))
    assert breaking_changes(BASE, new) == ["propose_move no longer takes bay."]


def test_a_new_required_argument():
    def edit(n):
        n["bay_plan"]["input_schema"]["properties"]["shift"] = {"type": "string"}
        n["bay_plan"]["input_schema"]["required"].append("shift")

    assert breaking_changes(BASE, changed(edit)) == ["bay_plan requires a new argument shift."]


def test_an_optional_argument_becoming_required():
    def edit(n):
        n["propose_move"]["input_schema"]["required"] = ["booking_id"]

    loosened = changed(edit)
    assert breaking_changes(loosened, BASE) == ["propose_move requires a new argument bay."]
    assert breaking_changes(BASE, loosened) == []


def test_a_changed_type():
    new = changed(lambda n: n["propose_move"]["input_schema"]["properties"].update(bay={"type": "string"}))
    assert breaking_changes(BASE, new) == ["propose_move.bay changed type from integer to string."]


def test_a_type_that_becomes_nullable_is_a_change_of_type():
    new = changed(
        lambda n: n["propose_move"]["input_schema"]["properties"].update(
            bay={"anyOf": [{"type": "integer"}, {"type": "null"}]}
        )
    )
    assert breaking_changes(BASE, new) == ["propose_move.bay changed type from integer to integer|null."]


def test_a_narrower_enum():
    new = changed(lambda n: n["bay_plan"]["input_schema"]["properties"]["depot"].update(enum=["DEP-MID"]))
    assert breaking_changes(BASE, new) == ["bay_plan.depot no longer accepts DEP-NW."]


def test_a_wider_enum_breaks_nothing():
    new = changed(lambda n: n["bay_plan"]["input_schema"]["properties"]["depot"]["enum"].append("DEP-SW"))
    assert breaking_changes(BASE, new) == []


def test_a_read_tool_that_starts_to_change_things():
    new = changed(lambda n: n["bay_plan"]["annotations"].update(read_only_hint=False))
    assert breaking_changes(BASE, new) == ["bay_plan is no longer read-only."]
    assert breaking_changes(BASE, changed(lambda n: n["bay_plan"]["annotations"].update(read_only_hint=None))) == [
        "bay_plan is no longer read-only."
    ]


def test_a_removed_output_field():
    new = changed(lambda n: n["bay_plan"]["output_schema"]["properties"].pop("free_bays"))
    assert breaking_changes(BASE, new) == ["bay_plan no longer returns free_bays."]


def test_additions_and_descriptions_break_nothing():
    def edit(n):
        n["free_bays"] = copy.deepcopy(n["bay_plan"])
        n["bay_plan"]["input_schema"]["properties"]["cursor"] = {"type": "string"}
        n["bay_plan"]["output_schema"]["properties"]["total"] = {"type": "integer"}
        n["propose_move"]["description"] = "Propose a move. A supervisor approves it."

    assert breaking_changes(BASE, changed(edit)) == []


def test_changes_are_listed_tool_by_tool_and_kind_by_kind():
    def edit(n):
        n["bay_plan"]["annotations"]["read_only_hint"] = False
        n["bay_plan"]["input_schema"]["properties"]["depot"]["enum"] = []
        props = n["propose_move"]["input_schema"]["properties"]
        props.pop("bay")
        props.pop("booking_id")
        props["vehicle"] = {"type": "string"}
        n["propose_move"]["input_schema"]["required"] = ["vehicle"]

    assert breaking_changes(BASE, changed(edit)) == [
        "bay_plan.depot no longer accepts DEP-MID.",
        "bay_plan.depot no longer accepts DEP-NW.",
        "bay_plan is no longer read-only.",
        "propose_move no longer takes bay.",
        "propose_move no longer takes booking_id.",
        "propose_move requires a new argument vehicle.",
    ]


# required_bump and the version.


def test_a_breaking_change_needs_a_major_release():
    assert required_bump(BASE, changed(lambda n: n.pop("propose_move"))) == "major"


@pytest.mark.parametrize(
    "edit",
    [
        lambda n: n.update(free_bays=copy.deepcopy(n["bay_plan"])),
        lambda n: n["bay_plan"]["input_schema"]["properties"].update(cursor={"type": "string"}),
        lambda n: n["bay_plan"]["output_schema"]["properties"].update(total={"type": "integer"}),
    ],
)
def test_an_addition_needs_a_minor_release(edit):
    assert required_bump(BASE, changed(edit)) == "minor"


def test_a_new_description_needs_only_a_patch():
    new = changed(lambda n: n["bay_plan"].update(description="Today's bookings at one depot, by bay."))
    assert required_bump(BASE, new) == "patch"


def test_bumped_versions():
    assert [bumped("1.2.0", b) for b in ("major", "minor", "patch")] == ["2.0.0", "1.3.0", "1.2.1"]


# Today's server against the published listing.


def test_the_published_listing_is_version_1_2_0_with_three_tools():
    saved = published()
    assert saved["version"] == "1.2.0" and sorted(saved["tools"]) == ["bay_plan", "free_bays", "propose_move"]


def test_todays_server_drops_a_field_that_agents_read():
    now = asyncio.run(current_listing())
    assert breaking_changes(published()["tools"], now) == ["bay_plan no longer returns free_bays."]


def test_todays_server_calls_itself_a_minor_release_and_needs_a_major_one():
    now = asyncio.run(current_listing())
    bump = required_bump(published()["tools"], now)
    assert (VERSION, bump, bumped(published()["version"], bump)) == ("1.3.0", "major", "2.0.0")


def test_a_snapshot_of_the_server_compares_equal_to_itself():
    now = asyncio.run(current_listing())
    assert breaking_changes(now, now) == [] and required_bump(now, now) == "patch"
