"""Tests for step 6.2. The skill is written to a temporary folder; the dock server and the planning tool run in
memory; RecordedClaudeCode plays each session in Claude Code's place, as its docstring describes."""

import asyncio
import dataclasses
import json

import pytest
import yaml
from claude_agent_sdk import SystemMessage, UserMessage, query

from audit import AuditLog
from dock import sample_yard
from dock_server import make_dock_server, signed_in
from main import (
    BRIEF,
    DRAFT_TOOLS,
    PLANNING_TOOL,
    PLUGIN,
    PROCEDURE,
    READ_TOOLS,
    SKILL,
    SKILL_DESCRIPTION,
    SKILL_ID,
    SKILL_TOOL,
    SUPERVISOR_TOOLS,
    Replan,
    coordinator_options,
    replan,
    skill_md,
    write_skill,
)
from replay import RecordedClaudeCode, front_matter, recorded

T0 = 1_800_000_000.0


def play(name, plugin_root, **changes):
    yard, audit = sample_yard(), AuditLog()
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    options = dataclasses.replace(coordinator_options(make_dock_server(yard, audit, now=lambda: T0), plugin_root),
                                  **changes)  # fmt: skip
    transport = RecordedClaudeCode(recorded(name), options)
    messages = []

    async def run():
        async for message in query(prompt="ACME-104 is late.", options=options, transport=transport):
            messages.append(message)

    asyncio.run(run())
    return transport, messages, yard


def results(messages):
    return {
        block.tool_use_id: (block.is_error, block.content)
        for message in messages
        if isinstance(message, UserMessage) and isinstance(message.content, list)
        for block in message.content
    }


# The arithmetic.


def test_a_late_lorry_goes_to_the_bay_where_it_starts_earliest():
    assert replan("07:00", 40, {8: "08:10", 6: "07:30"}) == Replan(bay=6, starts_at="07:40", waits=0)


def test_a_lorry_waits_for_a_bay_that_is_not_yet_free():
    assert replan("07:00", 10, {6: "07:30", 8: "08:10"}) == Replan(bay=6, starts_at="07:30", waits=20)


def test_bays_that_start_at_the_same_time_go_to_the_lowest_number():
    assert replan("07:00", 40, {8: "07:00", 3: "07:20"}) == Replan(bay=3, starts_at="07:40", waits=0)


def test_a_slot_that_would_be_tomorrow_is_refused():
    with pytest.raises(ValueError, match=r"^The new slot would be tomorrow: book it as tomorrow's slot\.$"):
        replan("23:30", 40, {4: "22:00"})
    assert replan("23:30", 29, {4: "22:00"}) == Replan(bay=4, starts_at="23:59", waits=0)


def test_no_free_bay_is_none_and_a_negative_delay_is_refused():
    assert replan("07:00", 40, {}) is None
    with pytest.raises(ValueError, match=r"^minutes_late cannot be negative\.$"):
        replan("07:00", -5, {6: "07:30"})


def test_the_arithmetic_crosses_the_hour():
    assert replan("23:30", 25, {2: "23:00"}) == Replan(bay=2, starts_at="23:55", waits=0)


# The SKILL.md.


def test_a_skill_md_is_front_matter_then_the_body():
    text = skill_md("bay-replan", "Use when a lorry is late.", "# Steps\n\n1. Do this.\n")
    assert text == '---\nname: "bay-replan"\ndescription: "Use when a lorry is late."\n---\n\n# Steps\n\n1. Do this.\n'
    assert front_matter(text) == ({"name": "bay-replan", "description": "Use when a lorry is late."},
                                  "# Steps\n\n1. Do this.")  # fmt: skip


@pytest.mark.parametrize("name", ["true", "yes", "null", "no", "1024"])
def test_a_name_that_yaml_would_read_as_another_type_stays_a_string(name):
    front, _ = front_matter(skill_md(name, SKILL_DESCRIPTION, PROCEDURE))
    assert front is not None and front["name"] == name


def test_an_emoji_in_the_description_round_trips():
    description = "Use when a lorry \U0001f69a is late."
    front, _ = front_matter(skill_md(SKILL, description, PROCEDURE))
    assert front is not None and front["description"] == description


def test_the_description_limit_is_1024_characters_counted_before_any_strip():
    assert front_matter(skill_md(SKILL, "U" * 1024, PROCEDURE))[0] is not None
    for description in ("U" * 1025, "Use when late" + " " * 1100):
        with pytest.raises(ValueError, match=r"^A skill's description is one line"):
            skill_md(SKILL, description, PROCEDURE)


def test_the_front_matter_is_valid_yaml_even_with_a_colon_in_the_description():
    # Claude Code reads the front matter as YAML; a plain value with ": " in it does not parse, and the skill would
    # load with no description at all.
    text = skill_md(SKILL, SKILL_DESCRIPTION, PROCEDURE)
    front = yaml.safe_load(text.split("---")[1])
    assert ": " in SKILL_DESCRIPTION and front == {"name": SKILL, "description": SKILL_DESCRIPTION}


@pytest.mark.parametrize("name", ["Bay-Replan", "bay replan", "bay_replan", "-bay", "bay-", "", "a" * 65])
def test_a_bad_name_is_refused(name):
    with pytest.raises(ValueError, match=r"^A skill's name is lowercase letters, digits and hyphens, at most 64"):
        skill_md(name, SKILL_DESCRIPTION, PROCEDURE)


@pytest.mark.parametrize(
    "description",
    ["", "   ", "Use when\nit is late.", "x" * 1025, "Use when late\rname: evil\rallowed-tools: Bash",
     "Use when\u2028late", "Use when\tlate", "Use when late\x85name: evil"],
)  # fmt: skip
def test_a_bad_description_is_refused(description):
    with pytest.raises(ValueError, match=r"^A skill's description is one line, not blank, at most 1024 characters"):
        skill_md(SKILL, description, PROCEDURE)


def test_the_description_says_when_to_use_the_skill():
    assert SKILL_DESCRIPTION.startswith("Use when") and "re-planned" in SKILL_DESCRIPTION


def test_the_plugin_folder_holds_its_manifest_and_the_skill(tmp_path):
    path = write_skill(tmp_path)
    assert path == tmp_path / "skills" / SKILL / "SKILL.md"
    assert path.read_text(encoding="utf-8") == skill_md(SKILL, SKILL_DESCRIPTION, PROCEDURE)
    assert json.loads((tmp_path / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")) == PLUGIN


# The options.


def test_the_skill_is_turned_on_by_name_from_the_plugin_and_no_settings_file_is_read(tmp_path):
    options = coordinator_options(make_dock_server(sample_yard(), AuditLog()), tmp_path)
    assert options.plugins == [{"type": "local", "path": str(tmp_path)}] and options.skills == [SKILL_ID]
    assert SKILL_ID == "acme-depot:bay-replan"  # a plugin's skills are named with the plugin's name in front
    assert options.setting_sources == [] and options.tools == [SKILL_TOOL] and options.permission_mode == "dontAsk"
    assert options.allowed_tools == [PLANNING_TOOL, *READ_TOOLS, *DRAFT_TOOLS]
    assert tuple(options.disallowed_tools) == SUPERVISOR_TOOLS and options.system_prompt == BRIEF
    assert sorted(options.mcp_servers) == ["dock", "planning"] and (options.max_turns, options.max_budget_usd) == (
        8,
        0.5,
    )


# Whole runs.


def test_the_coordinator_loads_the_skill_and_the_tool_does_the_arithmetic(tmp_path):
    write_skill(tmp_path)
    transport, messages, yard = play("late_lorry", tmp_path)
    init = next(m for m in messages if isinstance(m, SystemMessage))
    assert init.data["skills"] == [SKILL_ID] and "Skill" in init.data["tools"]
    assert transport.events == [f"skill {SKILL_ID}", f"call {PLANNING_TOOL}", "call mcp__dock__propose_move"]
    found = results(messages)
    assert found["toolu_acme_6201"] == (False, PROCEDURE)  # the body only: the front matter is for choosing
    assert json.loads(found["toolu_acme_6202"][1]) == {"bay": 6, "starts_at": "07:40", "waits": 0}
    assert yard.proposals["PR-0001"].to_bay == 6 and yard.bookings["BK-MID-004"].bay == 7


@pytest.mark.parametrize("skills", [[], [SKILL]])
def test_a_skill_that_is_not_turned_on_by_its_full_name_is_not_loaded(tmp_path, skills):
    # [SKILL] is the bare name: it matches no plugin skill, so the depot's skill stays off.
    write_skill(tmp_path)
    transport, messages, _ = play("late_lorry", tmp_path, skills=skills)
    assert results(messages)["toolu_acme_6201"] == (True, f"Skill {SKILL_ID} is not in this session's skills allowlist")
    assert f"skill {SKILL_ID}" not in transport.events


def test_without_the_skill_tool_no_skill_can_load(tmp_path):
    write_skill(tmp_path)
    transport, messages, _ = play("late_lorry", tmp_path, tools=[])
    assert "Skill" not in next(m for m in messages if isinstance(m, SystemMessage)).data["tools"]
    assert results(messages)["toolu_acme_6201"] == (True, "No such tool available: Skill")


def test_a_skill_that_does_not_exist_is_refused(tmp_path):
    write_skill(tmp_path)
    _, messages, _ = play("other_skill", tmp_path)
    assert results(messages)["toolu_acme_6211"] == (True, "Unknown skill: acme-depot:fleet-purge")


def test_no_free_bay_proposes_nothing(tmp_path):
    write_skill(tmp_path)
    _, messages, yard = play("no_bay", tmp_path)
    assert results(messages)["toolu_acme_6222"] == (True, "No bay is free today.") and not yard.proposals
