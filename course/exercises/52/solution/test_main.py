"""Tests for step 5.2. The dock server runs in memory; RecordedClaudeCode plays each session in Claude Code's place,
so every tool call goes through the Agent SDK to the servers, with no program, no network and no key."""

import asyncio
import json
import os
import stat
import sys

import pytest
from claude_agent_sdk import ClaudeAgentOptions, query

from audit import AuditLog
from dock import sample_yard
from dock_server import in_process, make_dock_server, signed_in
from main import BRIEF, coordinator_options, describe, full_name, make_telematics_server, remote_dock_config
from replay import RecordedClaudeCode, recorded
from telematics import FEED

T0 = 1_800_000_000.0
TOKEN = "invented-test-token-0000"


def setup():
    yard, audit = sample_yard(), AuditLog()
    dock = make_dock_server(yard, audit, now=lambda: T0)
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    return yard, audit, dock


def play(name, options):
    transport = RecordedClaudeCode(recorded(name), options)
    messages = []

    async def run():
        async for message in query(prompt="ACME-104 is late. Re-plan its bay.", options=options, transport=transport):
            messages.append(message)

    asyncio.run(run())
    return transport, messages


def results(messages):
    """Each tool result the model was sent, by its tool_use id: (is_error, text)."""
    found = {}
    for message in messages:
        for block in getattr(message, "content", []) or []:
            if hasattr(block, "tool_use_id"):
                found[block.tool_use_id] = (bool(block.is_error), str(block.content))
    return found


# Names.


def test_a_tool_on_an_mcp_server_is_named_by_the_servers_key_and_the_tool():
    assert full_name("dock", "propose_move") == "mcp__dock__propose_move"
    assert full_name("telematics", "lorry_eta") == "mcp__telematics__lorry_eta"


# The in-process telematics tool.


def test_the_telematics_server_runs_in_this_program():
    config = make_telematics_server(FEED)
    assert config["type"] == "sdk" and config["name"] == "telematics"


def test_lorry_eta_is_listed_read_only_with_a_typed_vehicle():
    _, _, dock = setup()
    transport, _ = play("late_lorry", coordinator_options(dock, FEED))
    listed = transport.listed["mcp__telematics__lorry_eta"]
    assert listed["description"] == "Where a lorry is now and when it is expected at its depot."
    assert listed["inputSchema"]["properties"]["vehicle"]["pattern"] == r"^ACME-\d{3}$"
    assert listed["inputSchema"]["required"] == ["vehicle"]
    hints = listed["annotations"]
    assert hints["readOnlyHint"] is True and hints["destructiveHint"] is False


def test_lorry_eta_returns_the_facts_and_never_the_driver():
    _, _, dock = setup()
    _, messages = play("late_lorry", coordinator_options(dock, FEED))
    is_error, text = results(messages)["toolu_acme_5201"]
    assert not is_error
    assert json.loads(text) == {
        "vehicle": "ACME-104",
        "road": "M6 northbound, near junction 15",
        "expected": "07:40",
        "minutes_late": 40,
    }
    assert "Okafor" not in text


def test_an_unknown_lorry_is_an_error_the_model_can_act_on():
    _, _, dock = setup()
    _, messages = play("wrong_lorry", coordinator_options(dock, FEED))
    is_error, text = results(messages)["toolu_acme_5206"]
    assert is_error and text == "No lorry ACME-999 on the feed. Check the vehicle id on the booking."


def test_a_vehicle_id_in_the_wrong_shape_is_refused_by_the_schema_before_the_tool_runs():
    _, _, dock = setup()
    _, messages = play("wrong_lorry", coordinator_options(dock, FEED))
    is_error, text = results(messages)["toolu_acme_5207"]
    assert is_error and text.startswith("Input validation error")


# The coordinator's options.


def test_the_coordinator_keeps_step_5_1s_safe_defaults():
    _, _, dock = setup()
    options = coordinator_options(dock, FEED)
    assert options.system_prompt == BRIEF
    assert options.tools == [] and options.setting_sources == []
    assert options.permission_mode == "dontAsk"
    assert (options.max_turns, options.max_budget_usd) == (8, 0.50)


def test_the_coordinator_has_both_servers_under_their_keys():
    _, _, dock = setup()
    servers = coordinator_options(dock, FEED).mcp_servers
    assert isinstance(servers, dict) and sorted(servers) == ["dock", "telematics"]
    assert servers["dock"]["type"] == "sdk" and servers["dock"]["name"] == "acme-dock"


def test_only_the_read_and_draft_tools_are_allowed():
    _, _, dock = setup()
    assert coordinator_options(dock, FEED).allowed_tools == [
        "mcp__telematics__lorry_eta",
        "mcp__dock__free_bays",
        "mcp__dock__whoami",
        "mcp__dock__propose_move",
    ]


def test_the_supervisors_tools_are_kept_out_of_the_models_view():
    _, _, dock = setup()
    options = coordinator_options(dock, FEED)
    assert sorted(options.disallowed_tools) == ["mcp__dock__decide", "mcp__dock__waiting"]


# A whole run.


def test_the_session_starts_with_the_tools_the_model_may_see():
    _, _, dock = setup()
    _, messages = play("late_lorry", coordinator_options(dock, FEED))
    init = next(m for m in messages if getattr(m, "subtype", None) == "init")
    assert sorted(init.data["tools"]) == [
        "mcp__dock__free_bays",
        "mcp__dock__propose_move",
        "mcp__dock__whoami",
        "mcp__telematics__lorry_eta",
    ]


def test_a_late_lorry_ends_in_a_proposal_and_nothing_moves():
    yard, audit, dock = setup()
    _, messages = play("late_lorry", coordinator_options(dock, FEED))
    assert messages[-1].subtype == "success"
    proposal = yard.proposals["PR-0001"]
    assert (proposal.booking_id, proposal.to_bay, proposal.status) == ("BK-MID-004", 6, "waiting")
    assert yard.bookings["BK-MID-004"].bay == 7
    assert [(line["tool"], line["client_id"], line["outcome"]) for line in audit.lines] == [
        ("free_bays", "acme-coordinator", "done"),
        ("propose_move", "acme-coordinator", "done"),
    ]


def test_a_model_that_tries_to_decide_is_refused_before_the_server_hears_of_it():
    yard, audit, dock = setup()
    transport, messages = play("wants_to_decide", coordinator_options(dock, FEED))
    is_error, _ = results(messages)["toolu_acme_5205"]
    assert is_error
    assert "call mcp__dock__decide" not in transport.events
    assert [line["tool"] for line in audit.lines] == ["propose_move"]
    assert yard.proposals["PR-0001"].status == "waiting" and yard.bookings["BK-MID-004"].bay == 7


def test_the_dock_server_still_holds_the_rule_when_the_options_do_not():
    # Options that allow decide by mistake: the server refuses, because the coordinator's token has no dock:approve.
    yard, audit, dock = setup()
    options = ClaudeAgentOptions(
        tools=[], setting_sources=[], permission_mode="dontAsk", mcp_servers={"dock": in_process(dock)},
        allowed_tools=["mcp__dock__propose_move", "mcp__dock__decide"],
    )  # fmt: skip
    transport, messages = play("wants_to_decide", options)
    assert "call mcp__dock__decide" in transport.events
    assert results(messages)["toolu_acme_5205"][0] is True
    assert audit.lines[-1]["tool"] == "decide" and audit.lines[-1]["outcome"] == "refused"
    assert yard.bookings["BK-MID-004"].bay == 7


# At a customer: a remote server and its token.


def test_the_remote_dock_is_written_to_a_file_for_the_mcp_config(tmp_path):
    path = remote_dock_config(tmp_path, "https://dock.acme.example/mcp", TOKEN)
    assert path == tmp_path / "mcp.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "mcpServers": {
            "dock": {
                "type": "http",
                "url": "https://dock.acme.example/mcp",
                "headers": {"Authorization": f"Bearer {TOKEN}"},
            }
        }
    }


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not keep POSIX file modes")
def test_only_the_owner_can_read_the_file_with_the_token(tmp_path):
    before = os.umask(0o022)  # a common default: new files readable by everyone
    try:
        path = remote_dock_config(tmp_path, "https://dock.acme.example/mcp", TOKEN)
    finally:
        os.umask(before)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not keep POSIX file modes")
def test_an_old_file_that_others_could_read_is_replaced_not_rewritten(tmp_path):
    old = tmp_path / "mcp.json"
    old.write_text("{}", encoding="utf-8")
    old.chmod(0o644)
    with old.open(encoding="utf-8") as reader:  # someone who opened the old file before the token was written
        path = remote_dock_config(tmp_path, "https://dock.acme.example/mcp", TOKEN)
        assert TOKEN not in reader.read()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [entry.name for entry in tmp_path.iterdir()] == ["mcp.json"]  # no new file left behind


def test_the_set_up_in_a_log_names_servers_and_tools_and_never_a_token(tmp_path):
    _, _, dock = setup()
    options = coordinator_options(dock, FEED)
    assert describe(options) == {
        "servers": {"telematics": "sdk", "dock": "sdk"},
        "allowed_tools": options.allowed_tools,
        "disallowed_tools": options.disallowed_tools,
        "permission_mode": "dontAsk",
    }
    remote = ClaudeAgentOptions(
        mcp_servers={"dock": {"type": "http", "url": "https://dock.acme.example/mcp",
                              "headers": {"Authorization": f"Bearer {TOKEN}"}}}
    )  # fmt: skip
    assert describe(remote)["servers"] == {"dock": "http"}
    assert TOKEN not in json.dumps(describe(remote))
    path = remote_dock_config(tmp_path, "https://dock.acme.example/mcp", TOKEN)
    assert describe(ClaudeAgentOptions(mcp_servers=str(path)))["servers"] == {"file": str(path)}
    assert describe(ClaudeAgentOptions(mcp_servers=path))["servers"] == {"file": str(path)}


def test_servers_given_as_a_string_of_json_are_hidden_in_the_log(tmp_path):
    # The SDK also takes mcp_servers as the JSON itself; that string holds the header with the token.
    path = remote_dock_config(tmp_path, "https://dock.acme.example/mcp", TOKEN)
    for inline in (path.read_text(encoding="utf-8"), "  " + path.read_text(encoding="utf-8")):
        described = describe(ClaudeAgentOptions(mcp_servers=inline))
        assert described["servers"] == {"inline": "hidden"}
        assert TOKEN not in json.dumps(described)


def test_a_failed_write_leaves_only_the_old_files(tmp_path, monkeypatch):
    old = tmp_path / "mcp.json"
    old.write_text("{}", encoding="utf-8")

    def broken_replace(source, target):
        raise OSError("the disk is full")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError, match="the disk is full"):
        remote_dock_config(tmp_path, "https://dock.acme.example/mcp", TOKEN)
    assert [entry.name for entry in tmp_path.iterdir()] == ["mcp.json"]  # the new file, with the token, is deleted
    assert old.read_text(encoding="utf-8") == "{}"
