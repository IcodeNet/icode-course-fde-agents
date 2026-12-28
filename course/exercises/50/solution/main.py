"""Step 5.1: the agent loop as a library. Claude Code's loop, run from our program with the Claude Agent SDK.

Everything runs offline: `RecordedClaudeCode` (replay.py) plays a recorded session in Claude Code's place, through the
SDK's own Transport, so no program starts, no key is needed and nothing is spent. Run it with `python main.py`.
"""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultError,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolUseBlock,
    Transport,
    query,
)

from replay import RecordedClaudeCode, recorded

# What the coordinator is for, in the words the model is given. Invented for the course, like the depots.
BRIEF = (
    "You are the depot coordinator for Acme Freight, an invented UK haulier with two depots, DEP-MID (the Midlands "
    "hub) and DEP-NW (the North West hub). You help depot supervisors when a lorry runs late. You never change a "
    "booking yourself: you propose a change, and a named supervisor decides. Never repeat a driver's name."
)


@dataclass
class Run:
    """What one run of the agent did, from the messages the SDK yields."""

    session_id: str = ""
    outcome: str = ""  # the result's subtype: "success", "error_max_turns", "error_max_budget_usd", ...
    is_error: bool = False  # the result's is_error: a failed API call can end a run with subtype "success"
    turns: int = 0
    cost_usd: float = 0.0
    tools_offered: list[str] = field(default_factory=list)  # the tools the session started with
    tools_called: list[str] = field(default_factory=list)  # the tools the model asked for, in order
    texts: list[str] = field(default_factory=list)  # the model's words, which can hold anything the prompt held


def coordinator_options(max_turns: int = 6, max_budget_usd: float = 0.50) -> ClaudeAgentOptions:
    """The coordinator's options, with no tools yet:

    - system_prompt BRIEF;
    - tools [] (none of Claude Code's own tools: no shell, no files, no web) and allowed_tools [];
    - setting_sources [] (no settings files from the computer it runs on, which could add permission rules or hooks);
    - permission_mode "dontAsk" (anything not allowed is refused, and nobody is asked);
    - max_turns and max_budget_usd, the two limits on a run.
    """
    return ClaudeAgentOptions(
        system_prompt=BRIEF,
        tools=[],
        allowed_tools=[],
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=max_turns,
        max_budget_usd=max_budget_usd,
    )


async def run_agent(prompt: str, options: ClaudeAgentOptions, transport: Transport | None = None) -> Run:
    """Run the agent once with query(prompt=..., options=..., transport=...) and collect a Run:

    - the init SystemMessage (subtype "init"): session_id and tools_offered, from its data;
    - each AssistantMessage: the text of its TextBlocks in texts, the name of its ToolUseBlocks in tools_called;
    - the ResultMessage: outcome (its subtype), is_error, turns (num_turns), cost_usd (total_cost_usd, or 0.0).

    A run that ends with an error result is still a Run: Claude Code then exits with an error, which the SDK raises
    as ResultError after the ResultMessage. Return the Run when a result was read; re-raise when none was.
    """
    run = Run()
    try:
        async for message in query(prompt=prompt, options=options, transport=transport):
            if isinstance(message, SystemMessage) and message.subtype == "init":
                run.session_id = str(message.data.get("session_id", ""))
                run.tools_offered = list(message.data.get("tools", []))
            elif isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        run.texts.append(block.text)
                    elif isinstance(block, ToolUseBlock):
                        run.tools_called.append(block.name)
            elif isinstance(message, ResultMessage):
                run.outcome = message.subtype
                run.is_error = message.is_error
                run.turns = message.num_turns
                run.cost_usd = message.total_cost_usd or 0.0
    except ResultError:
        if not run.outcome:
            raise
    return run


def summary_line(run: Run) -> dict[str, Any]:
    """The one log line for a run: session, outcome, is_error, turns, cost_usd (rounded to 4 places) and tools_called.

    Never the prompt or the model's words: either can hold a driver's name, a booking note or a pasted secret, and a
    log line is read by more people, and kept longer, than the conversation.
    """
    return {
        "session": run.session_id,
        "outcome": run.outcome,
        "is_error": run.is_error,
        "turns": run.turns,
        "cost_usd": round(run.cost_usd, 4),
        "tools_called": list(run.tools_called),
    }


async def show() -> None:
    for name, options in (
        ("late_lorry", coordinator_options()),
        ("keeps_trying", coordinator_options(max_turns=3)),
        ("long_answer", coordinator_options()),
    ):
        prompt = "The lorry for BK-MID-004 is 40 minutes late. What should the depot do?"
        run = await run_agent(prompt, options, RecordedClaudeCode(recorded(name), options))
        print(f"{name}: {run.texts[-1] if run.texts else ''}")
        print("  log:", json.dumps(summary_line(run)))


if __name__ == "__main__":
    asyncio.run(show())
