"""Step 1.4: the dock server in front of a system you don't own: the dock system's own HTTP API.

Everything runs offline: the API is a pretend copy behind httpx2.MockTransport. Run it with `python main.py`.
"""

import asyncio
import hashlib
from typing import Annotated, Any, Literal

import httpx2
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from dock_api import FakeDockApi

DepotId = Annotated[
    Literal["DEP-MID", "DEP-NW"],
    Field(description="The depot: DEP-MID (the Midlands hub) or DEP-NW (the North West hub)."),
]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]
Cursor = Annotated[str, Field(pattern=r"^pg_\d{1,6}$", description="The next_cursor of the page before, to read on.")]
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
# A repeated propose_move with the same booking and bay finds the first proposal, so the draft tool is idempotent.
DRAFT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True)

PAGE_SIZE = 20  # the most bookings one tool result holds, far below the API's own limit of 50
DEFAULT_WAIT = 30  # seconds, when a busy answer gives no Retry-After
UNEXPECTED = "The dock schedule cannot answer right now. Tell the supervisor; do not call this tool again for a while."


class BookingView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    booking_id: str
    bay: int
    vehicle: str
    arrives: str


class BookingPage(BaseModel):
    """At most PAGE_SIZE bookings, and the cursor to read on, or None on the last page."""

    model_config = ConfigDict(extra="forbid")
    depot: str
    bookings: list[BookingView]
    next_cursor: str | None
    total: int


class ProposalView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    booking_id: str
    from_bay: int
    to_bay: int
    status: Literal["waiting for a supervisor"] = "waiting for a supervisor"


def api_error(response: httpx2.Response, booking_id: str | None = None) -> ToolError:
    """The ToolError the model sees for an answer from the dock API that is not a success:

    - 404 with a booking_id: "No booking <id> today. Call bay_plan to see the depot's bookings."
    - 429 or 503: "The dock system is busy. Try again in <n> seconds.", where n is the Retry-After header when it is a
      whole number, and DEFAULT_WAIT otherwise.
    - Anything else: UNEXPECTED.

    Never the API's own body: it is written for the dock team, not for a model.
    """
    if response.status_code == 404 and booking_id is not None:
        return ToolError(f"No booking {booking_id} today. Call bay_plan to see the depot's bookings.")
    if response.status_code in (429, 503):
        header = response.headers.get("Retry-After", "")
        wait = int(header) if header.isdigit() else DEFAULT_WAIT
        return ToolError(f"The dock system is busy. Try again in {wait} seconds.")
    return ToolError(UNEXPECTED)


async def bookings_page(client: httpx2.AsyncClient, depot: str, cursor: str | None = None) -> BookingPage:
    """One page of a depot's bookings: GET /v2/depots/<depot>/bookings with limit=PAGE_SIZE, and cursor when given.

    Each item becomes a BookingView (id, bay, vehicle, eta as arrives); every other field of the API stays here.
    A status other than 200 raises api_error(response).
    """
    params: dict[str, str | int] = {"limit": PAGE_SIZE}
    if cursor is not None:
        params["cursor"] = cursor
    response = await client.get(f"/v2/depots/{depot}/bookings", params=params)
    if response.status_code != 200:
        raise api_error(response)
    body = response.json()
    return BookingPage(
        depot=depot,
        bookings=[
            BookingView(booking_id=item["id"], bay=item["bay"], vehicle=item["vehicle"], arrives=item["eta"])
            for item in body["items"]
        ],
        next_cursor=body["next"],
        total=body["total"],
    )


def proposal_key(booking_id: str, bay: int, day: str) -> str:
    """The Idempotency-Key for a proposal: "acme-dock-" and the SHA-256 hex digest of "<day>:<booking_id>:<bay>".

    The same booking, bay and day always give the same key, so a repeated call finds the first proposal.
    """
    return "acme-dock-" + hashlib.sha256(f"{day}:{booking_id}:{bay}".encode()).hexdigest()


async def propose(client: httpx2.AsyncClient, booking_id: str, bay: int, day: str) -> ProposalView:
    """POST /v2/proposals with {"booking_id": ..., "to_bay": ...} and the header Idempotency-Key: proposal_key(...).

    201 (made) and 200 (found, from an earlier call with the same key) both return the ProposalView. Any other status
    raises api_error(response, booking_id).
    """
    response = await client.post(
        "/v2/proposals",
        json={"booking_id": booking_id, "to_bay": bay},
        headers={"Idempotency-Key": proposal_key(booking_id, bay, day)},
    )
    if response.status_code not in (200, 201):
        raise api_error(response, booking_id)
    body = response.json()
    return ProposalView(
        proposal_id=body["id"], booking_id=body["booking_id"], from_bay=body["from_bay"], to_bay=body["to_bay"]
    )


async def fetch_free_bays(client: httpx2.AsyncClient, depot: str) -> list[int]:
    """The bays at one depot with no booking: GET /v2/depots/<depot>/free-bays. Given."""
    response = await client.get(f"/v2/depots/{depot}/free-bays")
    if response.status_code != 200:
        raise api_error(response)
    return [int(bay) for bay in response.json()["bays"]]


def make_dock_server(client: httpx2.AsyncClient, day: str) -> MCPServer:
    """The "acme-dock" server, version "1.3.0", over the dock API, with three tools:

    - bay_plan(depot: DepotId, cursor: Cursor | None = None) -> BookingPage, annotated READ.
    - free_bays(depot: DepotId) -> list[int], annotated READ, from fetch_free_bays.
    - propose_move(booking_id: BookingId, bay: BayNumber) -> ProposalView, annotated DRAFT, for `day`.

    A ToolError passes through. Any httpx2.HTTPError (the API cannot be reached, or does not answer in time), and a
    KeyError or ValueError (a success answer whose body is not what the API documents), becomes ToolError(UNEXPECTED),
    raised `from None`.
    """
    server = MCPServer("acme-dock", version="1.3.0", log_level="WARNING")

    @server.tool(name="bay_plan", annotations=READ)
    async def bay_plan_tool(depot: DepotId, cursor: Cursor | None = None) -> BookingPage:
        """Today's bookings at one depot, 20 at a time. If next_cursor is set, call again with it to read on."""
        try:
            return await bookings_page(client, depot, cursor)
        except (httpx2.HTTPError, KeyError, ValueError):
            raise ToolError(UNEXPECTED) from None

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays_tool(depot: DepotId) -> list[int]:
        """The bays at one depot that have no booking today."""
        try:
            return await fetch_free_bays(client, depot)
        except (httpx2.HTTPError, KeyError, ValueError):
            raise ToolError(UNEXPECTED) from None

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move_tool(booking_id: BookingId, bay: BayNumber) -> ProposalView:
        """Propose moving a booking to another bay. It changes nothing until a supervisor approves it."""
        try:
            return await propose(client, booking_id, bay, day)
        except (httpx2.HTTPError, KeyError, ValueError):
            raise ToolError(UNEXPECTED) from None

    return server


def text_of(content: list[Any]) -> str:
    """The text blocks of a result, joined. Given."""
    return "\n".join(block.text for block in content if isinstance(block, TextContent))


async def show() -> None:
    api = FakeDockApi()
    async with api.client() as http, Client(make_dock_server(http, "2027-01-18")) as client:
        first = await client.call_tool("bay_plan", {"depot": "DEP-MID"})
        page = first.structured_content or {}
        print(f"Page 1: {len(page.get('bookings', []))} of {page.get('total')}, next cursor {page.get('next_cursor')}")
        for attempt in (1, 2):
            again = await client.call_tool("propose_move", {"booking_id": "BK-MID-004", "bay": 6})
            print(f"Proposal, call {attempt}:", (again.structured_content or {}).get("proposal_id"))
        print("Proposals in the dock system:", len(api.proposals))
        api.busy = 45
        busy = await client.call_tool("bay_plan", {"depot": "DEP-NW"})
        print("Busy:", text_of(busy.content))


if __name__ == "__main__":
    asyncio.run(show())
