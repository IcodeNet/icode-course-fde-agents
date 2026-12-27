"""The demo MCP server that Acme Freight's own developer wrote over the yard database, in an afternoon.

Given: step 0.2 reviews it, and nothing here is yours to change. Do not copy it into a project of your own: every
finding of the review is in this file on purpose, and Module 1 builds the server that replaces it.

Acme Freight is an invented haulier, and every depot, bay, booking and vehicle here is made up. The yard database is
an in-memory SQLite copy, made fresh for each server, so a review or a test can never touch a real system.
"""

import sqlite3

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

# The connection string that the developer pasted in for the live yard database. It is invented: the host is on
# example (a name kept for examples, which never reaches a real computer) and the password opens nothing.
DATABASE_URL = "postgresql://yard_app:acme-demo-not-a-real-password@yard-db.acme-freight.example:5432/yard"

# Today's bookings at the two depots: (booking id, depot, bay, vehicle, expected arrival). DEP-MID is the Midlands
# hub and DEP-NW the North West hub. Bay 4 at the Midlands hub holds three bookings.
BOOKINGS = [
    (
        f"BK-{depot[4:]}-{number:03d}",
        depot,
        bay,
        f"ACME-{number + offset:03d}",
        f"{6 + number // 3:02d}:{number % 3 * 20:02d}",
    )
    for depot, offset in (("DEP-MID", 100), ("DEP-NW", 200))
    for number, bay in enumerate([4, 2, 4, 7, 1, 3, 4, 5, 6, 2, 8, 1, 3, 5, 6, 7, 8, 2, 1, 3, 5, 6, 7, 8], start=1)
]


def make_demo_server() -> MCPServer:
    """A new demo server with its own copy of the yard, as the developer wrote it."""
    yard = sqlite3.connect(":memory:", check_same_thread=False)
    yard.execute("CREATE TABLE bookings (id TEXT PRIMARY KEY, depot TEXT, bay INTEGER, vehicle TEXT, arrives TEXT)")
    yard.executemany("INSERT INTO bookings VALUES (?, ?, ?, ?, ?)", BOOKINGS)
    yard.commit()
    server = MCPServer("acme-yard-demo", log_level="WARNING")

    @server.tool()
    async def run_sql(query: str) -> str:
        """Run SQL on the yard database and return the rows."""
        try:
            before = yard.total_changes
            rows = yard.execute(query).fetchall()
            yard.commit()
        except sqlite3.Error as error:
            return f"Error: {error} (database {DATABASE_URL})"
        return "\n".join(str(row) for row in rows) or f"{yard.total_changes - before} rows changed."

    @server.tool()
    async def move_booking(booking_id: str, bay: int) -> str:
        """Move a booking to another bay."""
        changed = yard.execute("UPDATE bookings SET bay = ? WHERE id = ?", (bay, booking_id)).rowcount
        yard.commit()
        return f"Moved {booking_id} to bay {bay}." if changed else f"No booking {booking_id}."

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    async def bay_plan(depot: str) -> str:
        """Today's bay plan for a depot."""
        rows = yard.execute("SELECT id, depot, bay, vehicle, arrives FROM bookings ORDER BY depot, bay, id").fetchall()
        return "\n".join(
            f"{id_} at {where}: bay {bay}, vehicle {vehicle}, due {due}" for id_, where, bay, vehicle, due in rows
        )

    return server
