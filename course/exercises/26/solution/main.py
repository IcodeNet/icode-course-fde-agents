"""Step 2.4: an audit line for every call, refusals included, and a limit on how fast each caller may call.

Everything runs offline: tokens are signed in memory, the HTTP app is called in-process, and time is a clock the
tests control. Run it with `python main.py`.
"""

import asyncio
import math
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from access import DEPOT_OF, Caller, Refused, current_caller, require_depot, require_scope
from dock import DRAFT, READ, BayNumber, BayPlan, BookingId, DepotId, ProposalView, Yard, plan, propose, sample_yard
from identity import issue
from signin import http_app, mcp_client, secured, serving

Outcome = Literal["done", "refused", "limited", "failed"]
# The arguments an audit line keeps. Each is a value from a fixed, typed set (a depot, a booking id, a bay); any other
# argument, and any text the model wrote, stays out of the log.
LOGGED_ARGUMENTS = ("depot", "booking_id", "bay")
CALLS_PER_MINUTE = 30
WINDOW_SECONDS = 60.0

T = TypeVar("T")


@dataclass
class Clock:
    """The time, in seconds since 1 January 1970. Tests replace it with a clock they move by hand. Given."""

    now: Callable[[], float] = time.time


@dataclass
class AuditLog:
    """Where audit lines go. At a customer this is their log store; here it is a list. Given."""

    lines: list[dict[str, Any]] = field(default_factory=list)

    def write(self, line: dict[str, Any]) -> None:
        self.lines.append(line)


def audit_line(client_id: str, tool: str, arguments: Mapping[str, Any], outcome: Outcome, at: float) -> dict[str, Any]:
    """One audit line, exactly these keys:

    {"at": <`at` as an ISO 8601 time in UTC, to the second, such as "2027-01-18T06:00:00+00:00">,
     "client_id": ..., "tool": ..., "arguments": {only the keys in LOGGED_ARGUMENTS, in that order}, "outcome": ...}

    Never the token, never any other argument.
    """
    return {
        "at": datetime.fromtimestamp(at, UTC).replace(microsecond=0).isoformat(),
        "client_id": client_id,
        "tool": tool,
        "arguments": {key: arguments[key] for key in LOGGED_ARGUMENTS if key in arguments},
        "outcome": outcome,
    }


def allow(history: list[float], now: float, limit: int = CALLS_PER_MINUTE, window: float = WINDOW_SECONDS) -> bool:
    """A sliding-window rate limit. `history` holds the times of one caller's allowed calls, oldest first.

    Drop every time that is `window` seconds old or older, then: if fewer than `limit` remain, append `now` and return
    True; otherwise return False and append nothing (a refused call does not count against the caller).
    """
    while history and now - history[0] >= window:
        history.pop(0)
    if len(history) < limit:
        history.append(now)
        return True
    return False


def wait_seconds(history: list[float], now: float, window: float = WINDOW_SECONDS) -> int:
    """How many whole seconds until the oldest call leaves the window, at least 1. Given."""
    return max(1, math.ceil(window - (now - history[0]))) if history else 1


def make_dock_server(yard: Yard, audit: AuditLog, clock: Clock) -> MCPServer:
    """The "acme-dock" server, version "1.6.0", from secured(), with step 2.3's three tools, each run through one
    guard that does, in order:

    1. caller = current_caller(). Refused here: write a line with client_id "unknown" and outcome "refused", re-raise.
    2. The caller's rate limit, with allow() on that caller's own history and clock.now(). Over the limit: write a
       line with outcome "limited" and raise ToolError("Too many calls from <client_id>. Wait <wait_seconds> seconds.").
    3. The tool's own checks and work (require_scope, require_depot, then the yard).
       - Refused: outcome "refused", re-raise.
       - Any other ToolError (such as no booking), or any other exception: outcome "failed", re-raise.
       - Success: outcome "done", return the result.

    Every call that reaches a tool writes exactly one line, with the tool's name and its arguments, and the time
    from clock.now(). whoami() -> Caller (step 2.2's tool, kept) goes through the same guard, with no other check.
    """
    server = secured("acme-dock", "1.6.0")
    histories: dict[str, list[float]] = {}

    async def guard(tool: str, arguments: dict[str, Any], work: Callable[[Any], Awaitable[T]]) -> T:
        now = clock.now()
        try:
            caller = current_caller()
        except Refused:
            audit.write(audit_line("unknown", tool, arguments, "refused", now))
            raise
        history = histories.setdefault(caller.client_id, [])
        if not allow(history, now):
            audit.write(audit_line(caller.client_id, tool, arguments, "limited", now))
            raise ToolError(f"Too many calls from {caller.client_id}. Wait {wait_seconds(history, now)} seconds.")
        try:
            result = await work(caller)
        except Refused:
            audit.write(audit_line(caller.client_id, tool, arguments, "refused", now))
            raise
        except Exception:
            audit.write(audit_line(caller.client_id, tool, arguments, "failed", now))
            raise
        audit.write(audit_line(caller.client_id, tool, arguments, "done", now))
        return result

    @server.tool(name="bay_plan", annotations=READ)
    async def bay_plan(depot: DepotId) -> BayPlan:
        """Today's bookings and free bays at your depot."""

        async def work(caller: Any) -> BayPlan:
            require_scope(caller, "dock:read")
            require_depot(caller, depot)
            return plan(yard, depot)

        return await guard("bay_plan", {"depot": depot}, work)

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays(depot: DepotId) -> list[int]:
        """The bays at your depot that have no booking today."""

        async def work(caller: Any) -> list[int]:
            require_scope(caller, "dock:read")
            require_depot(caller, depot)
            return plan(yard, depot).free_bays

        return await guard("free_bays", {"depot": depot}, work)

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move(booking_id: BookingId, bay: BayNumber) -> ProposalView:
        """Propose moving a booking at your depot to another bay. It changes nothing until a supervisor approves it."""

        async def work(caller: Any) -> ProposalView:
            require_scope(caller, "dock:propose")
            require_depot(caller, DEPOT_OF[booking_id.split("-")[1]])
            return propose(yard, booking_id, bay, proposed_by=caller.client_id)

        return await guard("propose_move", {"booking_id": booking_id, "bay": bay}, work)

    @server.tool(name="whoami", annotations=READ)
    async def whoami() -> Caller:
        """Who this server thinks you are: your client id, your scopes and your depot."""

        async def work(caller: Caller) -> Caller:
            return caller

        return await guard("whoami", {}, work)

    return server


async def show() -> None:
    audit = AuditLog()
    server = make_dock_server(sample_yard(), audit, Clock())
    async with serving(http_app(server)) as transport:
        async with mcp_client(transport, issue(depot="DEP-MID")) as client:
            await client.call_tool("free_bays", {"depot": "DEP-MID"})
            await client.call_tool("free_bays", {"depot": "DEP-NW"})
            await client.call_tool("propose_move", {"booking_id": "BK-MID-099", "bay": 6})
            await client.call_tool("propose_move", {"booking_id": "BK-MID-004", "bay": 6})
    for line in audit.lines:
        print(line)


if __name__ == "__main__":
    asyncio.run(show())
