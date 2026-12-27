"""Step 1.3: what the agent reads (resources) and what a person picks (a prompt), beside the dock schedule's tools.

Everything runs offline, over a yard made in memory. Run it with `python main.py`.
"""

import asyncio
from typing import Annotated

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError
from mcp.server.mcpserver.prompts.base import UserMessage
from pydantic import BaseModel, ConfigDict, Field

from dock_tools import DepotId, add_dock_tools
from yard import DEPOTS, Yard, sample_yard


class DepotConfig(BaseModel):
    """What changes once a season at a depot: its name, its bays, its hours and which bays take which lorries."""

    model_config = ConfigDict(extra="forbid")
    depot: str
    name: str
    bays: list[int]
    opens: str
    closes: str
    rigid_only_bays: list[int] = Field(description="Bays too short for an articulated lorry")


CONFIGS = {
    "DEP-MID": DepotConfig(
        depot="DEP-MID",
        name="Midlands hub",
        bays=list(range(1, 9)),
        opens="05:00",
        closes="22:00",
        rigid_only_bays=[7, 8],
    ),
    "DEP-NW": DepotConfig(
        depot="DEP-NW",
        name="North West hub",
        bays=list(range(1, 9)),
        opens="06:00",
        closes="20:00",
        rigid_only_bays=[8],
    ),
}

# A vehicle id as a supervisor types it into the prompt's form: ACME- and three digits, and nothing else.
VehicleId = Annotated[str, Field(pattern=r"^ACME-\d{3}$", description="The late lorry, such as ACME-104.")]


def depot_list() -> str:
    """The depots, one line each: "<depot>: <name>", in the order of DEPOTS. The resource depot://list."""
    return "\n".join(f"{depot}: {CONFIGS[depot].name}" for depot in DEPOTS)


def config_text(depot: str) -> str:
    """One depot's configuration as JSON (DepotConfig.model_dump_json()). The resource depot://{depot}/config.

    A depot that is not in CONFIGS raises ResourceError("No depot <depot>. Read depot://list for the depots.").
    """
    config = CONFIGS.get(depot)
    if config is None:
        raise ResourceError(f"No depot {depot}. Read depot://list for the depots.")
    return config.model_dump_json()


def late_lorry(depot: str, vehicle: str) -> list[UserMessage]:
    """The prompt a supervisor picks when a lorry is late: one user message, exactly

    "<vehicle> is running late for <depot>. Read depot://<depot>/config for the bays and hours, call bay_plan and
    free_bays for <depot>, and propose at most one move with propose_move. Say that a supervisor approves every move:
    never say a booking has moved."
    """
    return [
        UserMessage(
            f"{vehicle} is running late for {depot}. Read depot://{depot}/config for the bays and hours, call bay_plan "
            f"and free_bays for {depot}, and propose at most one move with propose_move. Say that a supervisor "
            "approves every move: never say a booking has moved."
        )
    ]


def make_dock_server(yard: Yard) -> MCPServer:
    """The "acme-dock" server, version "1.2.0": the three tools (add_dock_tools), and beside them

    - the resource "depot://list" (name "depots", mime_type "text/plain"), from depot_list;
    - the resource template "depot://{depot}/config" (name "depot_config", mime_type "application/json"), from
      config_text;
    - the prompt "late_lorry" with arguments depot: DepotId and vehicle: VehicleId, from late_lorry.

    Each has a one-line description.
    """
    server = MCPServer("acme-dock", version="1.2.0", log_level="WARNING")
    add_dock_tools(server, yard)

    @server.resource("depot://list", name="depots", mime_type="text/plain")
    def depots() -> str:
        """The depots, with their names."""
        return depot_list()

    @server.resource("depot://{depot}/config", name="depot_config", mime_type="application/json")
    def depot_config(depot: str) -> str:
        """A depot's bays, opening hours and the bays too short for an articulated lorry."""
        return config_text(depot)

    @server.prompt(name="late_lorry")
    def late_lorry_prompt(depot: DepotId, vehicle: VehicleId) -> list[UserMessage]:
        """Re-plan a depot's bays for a lorry that is running late."""
        return late_lorry(depot, vehicle)

    return server


async def show() -> None:
    async with Client(make_dock_server(sample_yard())) as client:
        for resource in (await client.list_resources()).resources:
            print("resource:", resource.uri, "-", resource.description)
        for template in (await client.list_resource_templates()).resource_templates:
            print("template:", template.uri_template, "-", template.description)
        config = await client.read_resource("depot://DEP-MID/config")
        print(config.contents[0].text if hasattr(config.contents[0], "text") else "")
        prompt = await client.get_prompt("late_lorry", {"depot": "DEP-MID", "vehicle": "ACME-104"})
        print(prompt.messages[0].content.text if hasattr(prompt.messages[0].content, "text") else "")


if __name__ == "__main__":
    asyncio.run(show())
