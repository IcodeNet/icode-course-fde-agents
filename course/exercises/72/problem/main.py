"""Step 7.2: two servers. The telematics server (where each lorry is and when it is expected, read-only, as tools and
a resource) beside step 4.1's dock schedule server (reads and proposals), each checking the caller's scopes and
depot, each writing an audit line for every call, and a check of both listings that a security team can read.

Everything runs offline: both servers run in memory, and the tests set the signed-in caller where the SDK's sign-in
puts it. Run it with `python main.py`.
"""

import asyncio
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, ConfigDict, Field

from access import DEPOT_OF, Caller, Refused, require_depot, require_scope
from audit import AuditLog, guard
from dock import READ, DepotId, sample_yard
from dock_server import make_dock_server, signed_in
from telematics import FEED, Position

LATE_AFTER = 15  # minutes: a lorry later than this misses its slot, the depot's grace of step 7.1
FLEET_SCOPE = "fleet:read"
# The coordinator's grant on the two servers, and nothing more: read the fleet and the yard, and propose.
COORDINATOR_SCOPES = "fleet:read dock:read dock:propose"
LORRY = "telematics://lorries/{vehicle}"  # the resource of one lorry, by its vehicle id
VEHICLE_PATTERN = r"^ACME-[0-9]{3}$"  # [0-9], not \d: \d also matches the digits of other scripts
VehicleId = Annotated[str, Field(pattern=VEHICLE_PATTERN, description="A lorry's vehicle id, such as ACME-104.")]
# A text parameter is free-form unless its schema narrows it with one of these.
NARROWED_BY = ("pattern", "enum", "const", "format")


class LorryView(BaseModel):
    """A lorry as the telematics server shows it: never its driver."""

    model_config = ConfigDict(extra="forbid")
    vehicle: str
    depot: str
    road: str
    expected: str
    minutes_late: int


@dataclass(frozen=True)
class ReplanFacts:
    """What the coordinator needs to re-plan a booking, read through the two servers."""

    booking_id: str
    vehicle: str
    depot: str
    expected: str
    minutes_late: int
    free_bays: list[int]


def lorry_view(position: Position) -> LorryView:
    """The lorry as a tool shows it: every field of the position but the driver."""
    raise NotImplementedError("Not implemented: lorry_view")


def make_telematics_server(
    feed: Mapping[str, Position], audit: AuditLog, now: Callable[[], float] = time.time
) -> MCPServer:
    """The "acme-telematics" server, version "1.0.0", read-only. Every call goes through run = guard(audit, now), so
    it writes one audit line, and checks the caller in this order: require_scope FLEET_SCOPE, then the lorry or the
    depot, then require_depot.

    - lorry_eta(vehicle: VehicleId) -> LorryView, annotations READ: "Where a lorry is now and when it is expected at
      its depot." A vehicle not on the feed raises ToolError("No lorry <vehicle> on the feed for your depot. Check
      the vehicle id on the booking."), and a lorry heading for another depot is refused with the same words.
    - late_lorries(depot: DepotId) -> list[LorryView], annotations READ: "The lorries heading for your depot that
      will miss their slot." Those with minutes_late above LATE_AFTER, by expected time, then vehicle id.
    - the resource template LORRY (name "lorry", mime_type "application/json"): the lorry_eta view as JSON, with the
      same checks, audited as the tool "lorry". A resource's parameter is plain text, so a vehicle id that does not
      match VEHICLE_PATTERN is refused first, with ResourceError("A vehicle id is ACME- and three digits, such as
      ACME-104."), before the audit guard, as the tool's schema refuses it before the tool runs. A resource reports
      a refusal or an error as a ResourceError with the same words, because the SDK hides any other exception from
      the client.
    """
    raise NotImplementedError("Not implemented: make_telematics_server")


async def replan_facts(telematics: MCPServer, dock: MCPServer, booking_id: str, vehicle: str) -> ReplanFacts:
    """Read what a re-plan needs through both servers, as the signed-in caller: lorry_eta for the vehicle from the
    telematics server, then free_bays at the lorry's depot from the dock server, each through its own Client. A
    booking at another depot than the lorry's (DEPOT_OF the middle of its id) is a mistake in the request: it raises
    ToolError("<booking> is not at <depot>, where <vehicle> is heading."), and the dock server is not asked. A call
    that ends in an error raises ToolError with the result's text. Each error is raised after the clients close."""
    raise NotImplementedError("Not implemented: replan_facts")


def text_of(result: CallToolResult) -> str:
    """The text of a tool result, its text blocks joined by new lines. Given."""
    return "\n".join(block.text for block in result.content if isinstance(block, TextContent))


def free_form(schema: Mapping[str, Any]) -> list[str]:
    """The parameters of a tool's input schema that take any text: type "string" with none of NARROWED_BY. Given."""
    properties: Mapping[str, Mapping[str, Any]] = schema.get("properties", {})
    return sorted(
        name
        for name, spec in properties.items()
        if spec.get("type") == "string" and not any(key in spec for key in NARROWED_BY)
    )


def property_names(schema: Any) -> set[str]:
    """Every property name anywhere in a JSON schema: the keys of each "properties" mapping, in nested objects,
    lists and "$defs" too. A value such as "driver" in an "enum" or a description is not a property. Given."""
    names: set[str] = set()
    if isinstance(schema, Mapping):
        properties = schema.get("properties")
        if isinstance(properties, Mapping):
            names |= set(properties)
        for value in schema.values():
            names |= property_names(value)
    elif isinstance(schema, list):
        for value in schema:
            names |= property_names(value)
    return names


async def listing_findings(server: MCPServer, read_only: bool = False) -> list[str]:
    """What a security team would question in a server's listing, read through Client(server), tool by tool in name
    order, and for each tool in this order:

    - "<tool> does not say whether it changes anything." when it has no annotations, or neither read_only_hint nor
      destructive_hint is set; otherwise, on a server that should only read (read_only), "<tool> can change
      something, on a server that only reads." when read_only_hint is not True;
    - "<tool> takes any text in <parameter>." for each free_form parameter of its input schema;
    - "<tool> can return a driver's name." when "driver" is one of the property_names of its output schema.
    """
    raise NotImplementedError("Not implemented: listing_findings")


async def show() -> None:
    audit = AuditLog()
    telematics, dock = make_telematics_server(FEED, audit), make_dock_server(sample_yard(), audit)
    print("Telematics listing:", await listing_findings(telematics, read_only=True) or "no findings")
    print("Dock listing:", await listing_findings(dock) or "no findings")
    signed_in("acme-coordinator", COORDINATOR_SCOPES, "DEP-MID", "acme-coordinator")
    print("Re-plan facts:", await replan_facts(telematics, dock, "BK-MID-004", "ACME-104"))
    async with Client(telematics) as client:
        late = await client.call_tool("late_lorries", {"depot": "DEP-MID"})
        print("Late at DEP-MID:", [lorry["vehicle"] for lorry in (late.structured_content or {}).get("result", [])])
        print("ACME-207, at the other depot:", (await client.call_tool("lorry_eta", {"vehicle": "ACME-207"})).content)
    print("Audit trail:", *(f"\n  {line}" for line in audit.lines))


if __name__ == "__main__":
    asyncio.run(show())
