"""Acme Freight's yard: today's bookings at its two depots, and the proposals waiting for a supervisor. Given.

Acme Freight is an invented haulier. DEP-MID is the Midlands hub and DEP-NW the North West hub; every booking, lorry
and driver here is made up. Each test makes its own yard with `sample_yard()`, so no test sees another's changes.
"""

from dataclasses import dataclass, field

DEPOTS = ("DEP-MID", "DEP-NW")
BAYS = range(1, 9)  # every depot has bays 1 to 8


@dataclass
class Booking:
    """One lorry's slot at a bay today. `driver` is the driver's name: personal data that no tool result needs."""

    booking_id: str
    depot: str
    bay: int
    vehicle: str
    arrives: str  # the expected arrival, as HH:MM
    driver: str


@dataclass(frozen=True)
class Proposal:
    """A change that waits for a supervisor. Nothing in the yard changes until a person approves it (Module 4)."""

    proposal_id: str
    booking_id: str
    from_bay: int
    to_bay: int


@dataclass
class Yard:
    bookings: dict[str, Booking]
    proposals: list[Proposal] = field(default_factory=list)

    def at(self, depot: str) -> list[Booking]:
        """The depot's bookings, by bay and then by arrival."""
        return sorted((b for b in self.bookings.values() if b.depot == depot), key=lambda b: (b.bay, b.arrives))


DRIVERS = ("J. Okafor", "M. Lewis", "P. Novak", "S. Iqbal", "R. Evans", "T. Byrne")
TODAY = [  # (number, bay, arrives) at each depot
    (1, 4, "06:00"),
    (2, 2, "06:20"),
    (3, 4, "06:40"),
    (4, 7, "07:00"),
    (5, 1, "07:20"),
    (6, 3, "07:40"),
    (7, 4, "08:00"),
    (8, 5, "08:20"),
]


def sample_yard() -> Yard:
    """A fresh yard: eight bookings at each depot. Bays 6 and 8 are free at both."""
    bookings = {}
    for depot, offset in (("DEP-MID", 100), ("DEP-NW", 200)):
        for number, bay, arrives in TODAY:
            booking_id = f"BK-{depot[4:]}-{number:03d}"
            vehicle = f"ACME-{offset + number:03d}"
            driver = DRIVERS[(number + offset // 100) % len(DRIVERS)]
            bookings[booking_id] = Booking(booking_id, depot, bay, vehicle, arrives, driver)
    return Yard(bookings)
