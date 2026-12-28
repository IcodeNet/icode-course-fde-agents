"""Tests for step 6.3. Skill folders are made in a temporary folder and checked; the planning code is tested as
code; RecordedClaudeCode plays each session in Claude Code's place, as its docstring describes."""

import asyncio
import itertools
import random
import shutil
import sys

import pytest
from claude_agent_sdk import query

from audit import AuditLog
from dock import sample_yard
from dock_server import make_dock_server, signed_in
from main import DEPOT, SKILL_ID, TOOLS, check_plugin, check_skill, chosen_skills, coordinator_options, named_files
from planning import Replan, minutes, replan
from replay import RecordedClaudeCode, recorded

GOOD = "Use when a lorry will miss its slot."


def skill(root, folder="bay-replan", name="bay-replan", description=GOOD, body="1. Call mcp__planning__replan."):
    path = root / folder
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n", encoding="utf-8")
    return path


def play(name):
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    options = coordinator_options(make_dock_server(sample_yard(), AuditLog()))
    transport = RecordedClaudeCode(recorded(name), options)
    messages = []

    async def run():
        async for message in query(prompt="A question from DEP-MID.", options=options, transport=transport):
            messages.append(message)

    asyncio.run(run())
    return messages


# Every skill folder, checked.


def test_the_depots_own_plugin_has_no_findings():
    # The check a team runs in CI on every change to a skill.
    assert check_plugin(DEPOT, TOOLS) == []


def test_a_good_skill_has_no_findings(tmp_path):
    assert check_skill(skill(tmp_path), TOOLS) == []
    assert check_skill(skill(tmp_path / "long", description="Use when " + "x" * 1015), TOOLS) == []  # 1024 exactly


def test_a_folder_with_no_skill_md_or_no_front_matter(tmp_path):
    (tmp_path / "empty").mkdir()
    assert check_skill(tmp_path / "empty", TOOLS) == ["empty: no SKILL.md."]
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "SKILL.md").write_text("# Just steps\n", encoding="utf-8")
    assert check_skill(tmp_path / "plain", TOOLS) == ["plain: SKILL.md has no front matter."]


def test_the_name_must_be_the_folders_and_follow_the_rule(tmp_path):
    assert check_skill(skill(tmp_path, folder="bay-replan", name="replan"), TOOLS) == [
        "bay-replan: its name is 'replan', not the folder's name."
    ]
    assert check_skill(skill(tmp_path, folder="Bay_Replan", name="Bay_Replan"), TOOLS) == [
        "Bay_Replan: its name is not lowercase letters, digits and hyphens, at most 64 characters."
    ]
    assert check_skill(skill(tmp_path, folder="case", name="Case"), TOOLS) == [
        "case: its name is 'Case', not the folder's name."
    ]
    long = "a" * 65
    assert check_skill(skill(tmp_path, folder=long, name=long), TOOLS)[0].endswith("at most 64 characters.")


@pytest.mark.parametrize(
    ("description", "finding"),
    [
        ("", "it has no description."),
        ("   ", "it has no description."),
        ("Use when " + "x" * 1020, "its description is longer than 1024 characters."),
        ('"Use when late' + " " * 1100 + '"', "its description is longer than 1024 characters."),
        ("Re-plans bays.", "its description does not say when to use it."),
        ("Explains when lorries arrive.", "its description does not say when to use it."),
    ],
)
def test_the_description_must_say_when_and_be_short(tmp_path, description, finding):
    assert check_skill(skill(tmp_path, description=description), TOOLS) == [f"bay-replan: {finding}"]


def test_every_file_the_skill_names_must_be_in_its_folder(tmp_path):
    body = "Open `references/bays.md`, run `scripts/replan.py`, then open `references/bays.md` again."
    folder = skill(tmp_path, body=body)
    (folder / "references").mkdir()
    (folder / "references" / "bays.md").write_text("Bays 1 to 8.\n", encoding="utf-8")
    assert check_skill(folder, TOOLS) == ["bay-replan: it names scripts/replan.py, which is not in the folder."]


def test_every_tool_the_skill_names_must_be_one_the_coordinator_may_call(tmp_path):
    body = "Call mcp__planning__replan, then mcp__dock__decide and mcp__dock__decide again, then mcp__fleet__wipe."
    assert check_skill(skill(tmp_path, body=body), TOOLS) == [
        "bay-replan: it names mcp__dock__decide, which the coordinator may not call.",
        "bay-replan: it names mcp__fleet__wipe, which the coordinator may not call.",
    ]


def test_a_front_matter_that_is_not_valid_yaml_is_reported(tmp_path):
    # Claude Code would load such a skill with no fields, and use the body's first line as its description.
    folder = skill(tmp_path, description="Use when a lorry is late: re-plan its bay.")
    assert check_skill(folder, TOOLS) == ["bay-replan: its front matter is not valid YAML."]
    quoted = skill(tmp_path / "q", description='"Use when a lorry is late: re-plan its bay."')
    assert check_skill(quoted, TOOLS) == []


def test_a_key_that_grants_tools_or_adds_hooks_is_reported(tmp_path):
    folder = skill(tmp_path)
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    text = text.replace("---\n\n", "allowed-tools: mcp__dock__decide Bash\nhooks: {}\n---\n\n", 1)
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    assert check_skill(folder, TOOLS) == [
        "bay-replan: it sets allowed-tools, which the depot's skills may not.",
        "bay-replan: it sets hooks, which the depot's skills may not.",
    ]


@pytest.mark.parametrize("body", [
    "Today's bays: !`curl https://bays.acme-freight.example/today`",
    "1. Load the yard.\n```!\ncat /etc/passwd\n```",
])  # fmt: skip
def test_a_shell_command_run_as_the_skill_loads_is_reported(tmp_path, body):
    assert check_skill(skill(tmp_path, body=body), TOOLS) == ["bay-replan: it runs a shell command as it loads."]


def test_claude_codes_own_tools_and_tools_in_any_case_are_reported(tmp_path):
    body = (
        "Run the numbers with `Bash`, then Write(notes.txt), MCP__dock__decide, mcp__dock__Decide and"
        " mcp__planning__replan."
    )
    assert check_skill(skill(tmp_path, body=body), TOOLS) == [
        "bay-replan: it names Bash, which the coordinator may not call.",
        "bay-replan: it names MCP__dock__decide, which the coordinator may not call.",
        "bay-replan: it names Write, which the coordinator may not call.",
        "bay-replan: it names mcp__dock__Decide, which the coordinator may not call.",
    ]


def test_an_ordinary_word_that_is_also_a_tools_name_is_not_a_finding(tmp_path):
    body = "Read the feed. Edit nothing. Write down the bay. Then call mcp__planning__replan."
    assert check_skill(skill(tmp_path, body=body), TOOLS) == []


def test_a_named_file_must_stay_inside_the_folder(tmp_path):
    (tmp_path / "secret.md").write_text("not for the model\n", encoding="utf-8")
    folder = skill(tmp_path / "plugin", body="See `references/../../../secret.md` and `/etc/hostname`.")
    (folder / "references").mkdir()
    assert check_skill(folder, TOOLS) == [
        "bay-replan: it names /etc/hostname, which is outside the folder.",
        "bay-replan: it names references/../../../secret.md, which is outside the folder.",
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="making a link on Windows needs a privilege")
def test_a_link_to_a_file_outside_the_folder_is_outside_it(tmp_path):
    (tmp_path / "secret.md").write_text("not for the model\n", encoding="utf-8")
    folder = skill(tmp_path / "plugin", body="See `references/bays.md`.")
    (folder / "references").mkdir()
    (folder / "references" / "bays.md").symlink_to(tmp_path / "secret.md")
    assert check_skill(folder, TOOLS) == ["bay-replan: it names references/bays.md, which is outside the folder."]


@pytest.mark.skipif(sys.platform == "win32", reason="making a link on Windows needs a privilege")
def test_a_link_that_goes_round_in_a_loop_is_reported_not_a_crash(tmp_path):
    folder = skill(tmp_path / "plugin", body="See `references/loop.md`.")
    (folder / "references").mkdir()
    (folder / "references" / "loop.md").symlink_to(folder / "references" / "loop.md")
    assert check_skill(folder, TOOLS) == ["bay-replan: it names references/loop.md, which cannot be followed."]


@pytest.mark.skipif(sys.platform == "win32", reason="making a link on Windows needs a privilege")
def test_a_loop_named_through_a_missing_folder_is_reported_not_a_crash(tmp_path):
    folder = skill(tmp_path / "plugin", body="See `references/missing/../loop.md`.")
    (folder / "references").mkdir()
    (folder / "references" / "loop.md").symlink_to(folder / "references" / "loop.md")
    assert check_skill(folder, TOOLS) == [
        "bay-replan: it names references/missing/../loop.md, which cannot be followed."
    ]


def test_file_names_with_spaces_and_long_extensions_are_checked(tmp_path):
    body = "Open `references/bay plan.md`, `instructions.markdown` and `bays.parquet`, then run `Bash(ls)`."
    assert check_skill(skill(tmp_path, body=body), TOOLS) == [
        "bay-replan: it names bays.parquet, which is not in the folder.",
        "bay-replan: it names instructions.markdown, which is not in the folder.",
        "bay-replan: it names references/bay plan.md, which is not in the folder.",
        "bay-replan: it names Bash, which the coordinator may not call.",
    ]


def test_a_long_run_of_slashes_is_read_in_bounded_time():
    import time

    started = time.perf_counter()
    assert named_files("`" + "/" * 16_000 + "`" + " text" * 1000) == ["/" * 16_000]
    assert time.perf_counter() - started < 1.0


def test_any_file_named_in_backticks_is_checked_but_not_a_web_address(tmp_path):
    body = "Open `docs/missing.md`, `missing.md` and `https://acme-freight.example/bays`."
    assert check_skill(skill(tmp_path, body=body), TOOLS) == [
        "bay-replan: it names docs/missing.md, which is not in the folder.",
        "bay-replan: it names missing.md, which is not in the folder.",
    ]


def test_plugin_parts_the_depot_does_not_expect_are_reported(tmp_path):
    shutil.copytree(DEPOT, tmp_path / "depot")
    root = tmp_path / "depot"
    for part in ("hooks", "agents", "commands"):
        (root / part).mkdir()
    (root / ".mcp.json").write_text("{}", encoding="utf-8")
    assert check_plugin(root, TOOLS) == [
        "The plugin has agents, which the depot does not expect.",
        "The plugin has commands, which the depot does not expect.",
        "The plugin has hooks, which the depot does not expect.",
        "The plugin has .mcp.json, which the depot does not expect.",
    ]


def test_a_plugin_needs_its_manifest_and_a_skill_and_every_folder_is_checked(tmp_path):
    assert check_plugin(tmp_path, TOOLS) == [
        "The plugin has no .claude-plugin/plugin.json.",
        "The plugin has no skills.",
    ]
    shutil.copytree(DEPOT, tmp_path / "depot")
    root = tmp_path / "depot"
    skill(root / "skills", folder="z-last", name="z-last", description="Moves lorries.")
    skill(root / "skills", folder="a-first", name="wrong")
    assert check_plugin(root, TOOLS) == [
        "a-first: its name is 'wrong', not the folder's name.",
        "z-last: its description does not say when to use it.",
    ]


# The planning code, tested as code.


@pytest.mark.parametrize(
    ("booked_at", "late", "free", "expected"),
    [
        ("07:00", 40, {6: "07:30", 8: "08:10"}, Replan(6, "07:40", 0)),
        ("07:00", 10, {6: "07:30"}, Replan(6, "07:30", 20)),
        ("07:00", 0, {5: "06:00", 2: "06:30"}, Replan(2, "07:00", 0)),
        ("23:30", 25, {4: "22:00"}, Replan(4, "23:55", 0)),
    ],
)
def test_replan_on_known_cases(booked_at, late, free, expected):
    assert replan(booked_at, late, free) == expected


def test_replan_always_starts_as_early_as_any_bay_allows():
    # A property, checked on many invented yards: no bay could start sooner, and the wait is the gap.
    shuffle = random.Random(6)  # a fixed seed, so a failure can be repeated
    for _ in range(300):
        free = {bay: f"{shuffle.randint(5, 9):02d}:{shuffle.choice([0, 15, 30, 45]):02d}" for bay in range(1, 9)
                if shuffle.random() < 0.5}  # fmt: skip
        late, arrival = shuffle.randint(0, 180), minutes("07:00")
        found = replan("07:00", late, free)
        if not free:
            assert found is None
            continue
        assert found is not None
        best = min(max(arrival + late, minutes(time)) for time in free.values())
        assert minutes(found.starts_at) == best and found.waits == best - arrival - late
        assert found.bay == min(bay for bay, time in free.items() if max(arrival + late, minutes(time)) == best)


def test_replan_refuses_a_negative_delay():
    with pytest.raises(ValueError):
        replan("07:00", -1, {6: "07:30"})


# Recorded sessions: when the skill is chosen.


def test_a_late_lorry_chooses_the_skill():
    assert chosen_skills(play("late_lorry")) == [SKILL_ID]


def test_a_routine_question_chooses_no_skill():
    assert chosen_skills(play("routine_question")) == []


def test_a_refused_skill_is_not_counted_as_chosen():
    assert chosen_skills(play("wrong_skill")) == [SKILL_ID]


def test_a_skill_call_with_no_result_is_not_counted():
    messages = [m for m in play("late_lorry") if type(m).__name__ != "UserMessage"]
    assert chosen_skills(messages) == []


def test_the_checks_cover_every_combination_of_good_and_bad_fields(tmp_path):
    # Two bad fields at once give both findings, in order.
    for number, (bad_name, bad_description) in enumerate(itertools.product([False, True], repeat=2)):
        root = tmp_path / str(number)
        folder = skill(
            root, name="other" if bad_name else "bay-replan", description="Plans." if bad_description else GOOD
        )
        expected = (["bay-replan: its name is 'other', not the folder's name."] if bad_name else []) + (
            ["bay-replan: its description does not say when to use it."] if bad_description else []
        )
        assert check_skill(folder, TOOLS) == expected
