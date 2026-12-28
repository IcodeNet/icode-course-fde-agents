"""Tests for step 5.1. Each run plays a recorded session through RecordedClaudeCode, so no program starts and no
model is called."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ProcessError, ResultError, Transport

from main import BRIEF, Run, coordinator_options, run_agent, summary_line
from replay import RecordedClaudeCode, recorded

PROMPT = "The lorry for BK-MID-004 is 40 minutes late. What should the depot do?"


def play(name: str, options: ClaudeAgentOptions) -> tuple[Run, RecordedClaudeCode]:
    transport = RecordedClaudeCode(recorded(name), options)
    return asyncio.run(run_agent(PROMPT, options, transport)), transport


# The options.


def test_the_coordinator_has_its_brief_and_none_of_claude_codes_own_tools():
    options = coordinator_options()
    assert options.system_prompt == BRIEF
    assert options.tools == []  # an empty list: no built-in tools; None would mean Claude Code's default set
    assert options.allowed_tools == []


def test_no_settings_file_on_the_computer_can_add_rules_or_hooks():
    assert coordinator_options().setting_sources == []  # None would load every settings file


def test_anything_not_allowed_is_refused_without_asking():
    assert coordinator_options().permission_mode == "dontAsk"


def test_a_run_has_a_turn_limit_and_a_budget():
    options = coordinator_options()
    assert (options.max_turns, options.max_budget_usd) == (6, 0.50)
    assert (coordinator_options(3, 0.2).max_turns, coordinator_options(3, 0.2).max_budget_usd) == (3, 0.2)


# One run, message by message.


def test_a_short_answer_is_one_turn_with_its_cost():
    run, _ = play("late_lorry", coordinator_options())
    assert run.outcome == "success" and run.is_error is False
    assert run.turns == 1
    assert run.cost_usd == pytest.approx(0.0031)
    assert run.session_id == "sess_acme_5001"
    assert len(run.texts) == 1 and "propose a new bay" in run.texts[0]
    assert run.tools_offered == [] and run.tools_called == []


def test_the_prompt_reaches_claude_code_as_the_users_message():
    _, transport = play("late_lorry", coordinator_options())
    assert transport.prompts == [PROMPT]


def test_a_tool_the_session_does_not_offer_is_refused_and_never_runs():
    run, transport = play("keeps_trying", coordinator_options())
    assert run.tools_called == ["Bash", "Bash", "Bash"]
    assert transport.events == ["refused Bash", "refused Bash", "refused Bash"]
    assert run.outcome == "success" and run.turns == 4


def test_the_turn_limit_ends_a_model_that_keeps_trying():
    try:
        run, _ = play("keeps_trying", coordinator_options(max_turns=3))
    except ResultError:
        pytest.fail("A run that hit its turn limit was lost: run_agent must return it after the error result.")
    assert run.outcome == "error_max_turns" and run.is_error is True
    assert run.turns == 3
    assert run.cost_usd == pytest.approx(0.0133)
    assert run.texts[-1] == "Let me try once more."


def test_the_budget_ends_a_run_that_costs_too_much():
    run, _ = play("long_answer", coordinator_options())
    assert run.outcome == "error_max_budget_usd"
    assert run.turns == 2
    assert run.cost_usd == pytest.approx(0.60)


class ApiFails(RecordedClaudeCode):
    """A run whose last model call fails: Claude Code reports subtype "success" with is_error, then exits with an
    error, as the SDK's ResultError docstring describes."""

    async def _finish(self, subtype: str, turns: int, errors: list[str]) -> None:
        self._failed = True
        result = {"type": "result", "subtype": "success", "is_error": True, "num_turns": turns, "duration_ms": 0,
                  "duration_api_ms": 0, "session_id": self.session_id, "total_cost_usd": 0.0031,
                  "result": "API Error: overloaded", "api_error_status": 529}  # fmt: skip
        await self._outbox.put(result)
        await self._outbox.put(None)


def test_a_run_that_ends_in_an_api_error_says_so_though_its_subtype_is_success():
    options = coordinator_options()
    run = asyncio.run(run_agent(PROMPT, options, ApiFails(recorded("late_lorry"), options)))
    assert (run.outcome, run.is_error) == ("success", True)
    assert summary_line(run)["is_error"] is True


class Crashes(Transport):
    """A Claude Code that starts, then exits with an error before any result."""

    async def connect(self) -> None:
        pass

    async def write(self, data: str) -> None:
        pass

    async def read_messages(self) -> AsyncIterator[dict[str, Any]]:
        raise ProcessError("Claude Code could not start", exit_code=1)
        yield {}  # pragma: no cover: makes this an async generator

    async def close(self) -> None:
        pass

    def is_ready(self) -> bool:
        return True

    async def end_input(self) -> None:
        pass


def test_a_program_that_fails_before_any_result_is_an_error_not_a_run():
    with pytest.raises(ProcessError, match="could not start"):
        asyncio.run(run_agent(PROMPT, coordinator_options(), Crashes()))


# The log line.


def test_the_log_line_has_the_outcome_turns_cost_and_tools():
    run, _ = play("keeps_trying", coordinator_options(max_turns=3))
    assert summary_line(run) == {
        "session": "sess_acme_5002",
        "outcome": "error_max_turns",
        "is_error": True,
        "turns": 3,
        "cost_usd": 0.0133,
        "tools_called": ["Bash", "Bash", "Bash"],
    }


def test_the_log_line_never_holds_the_prompt_or_the_models_words():
    run = Run(
        session_id="sess_acme_5009",
        outcome="success",
        turns=1,
        cost_usd=0.123456,
        texts=["Sam Okafor, the driver, says the lorry broke down near junction 15."],
    )
    line = json.dumps(summary_line(run))
    assert "Okafor" not in line and "junction" not in line
    assert summary_line(run)["cost_usd"] == 0.1235
