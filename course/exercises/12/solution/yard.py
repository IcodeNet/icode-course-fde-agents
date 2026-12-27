"""Acme Freight's yard, with the ways it can fail. Given.

Acme Freight is an invented haulier. DEP-MID is the Midlands hub and DEP-NW the North West hub; every booking, lorry
and driver here is made up. Each test makes its own yard with `sample_yard()`.
"""

from dataclasses import dataclass, field

DEPOTS = ("DEP-MID", "DEP-NW")
BAYS = range(1, 9)
# The connection string the yard's own error messages carry. Invented: the host is under example and opens nothing.
DATABASE_URL = "postgresql://yard_app:acme-demo-not-a-real-password@yard-db.acme-freight.example:5432/yard"


class YardError(Exception):
    """Something the yard reports. Its message is written for the yard's own logs, not for a model."""


class BookingNotFound(YardError):
    def __init__(self, booking_id: str) -> None:
        super().__init__(f"SELECT returned 0 rows for bookings.id = '{booking_id}'")
        self.booking_id = booking_id


class DepotClosed(YardError):
    def __init__(self, depot: str, opens: str) -> None:
        super().__init__(f"depot {depot} has status CLOSED until {opens} (row 17 of depot_status)")
        self.depot = depot
        self.opens = opens


class YardUnavailable(YardError):
    def __init__(self) -> None:
        super().__init__(f"could not connect to {DATABASE_URL}: timeout after 5.0s")


@dataclass
class Booking:
    booking_id: str
    depot: str
    bay: int
    vehicle: str
    arrives: str
    driver: str  # personal data that no tool result needs


@dataclass(frozen=True)
class Proposal:
    proposal_id: str
    booking_id: str
    from_bay: int
    to_bay: int


@dataclass
class Yard:
    bookings: dict[str, Booking]
    proposals: list[Proposal] = field(default_factory=list)
    closed: dict[str, str] = field(default_factory=dict)  # depot -> the time it opens again
    offline: bool = False  # True: the yard database cannot be reached

    def _reachable(self) -> None:
        if self.offline:
            raise YardUnavailable()

    def at(self, depot: str) -> list[Booking]:
        """The depot's bookings, by bay and then by arrival. Raises DepotClosed or YardUnavailable."""
        self._reachable()
        if depot in self.closed:
            raise DepotClosed(depot, self.closed[depot])
        return sorted((b for b in self.bookings.values() if b.depot == depot), key=lambda b: (b.bay, b.arrives))

    def lookup(self, booking_id: str) -> Booking:
        """One booking. Raises BookingNotFound, DepotClosed or YardUnavailable."""
        self._reachable()
        booking = self.bookings.get(booking_id)
        if booking is None:
            raise BookingNotFound(booking_id)
        if booking.depot in self.closed:
            raise DepotClosed(booking.depot, self.closed[booking.depot])
        return booking

    def propose(self, booking: Booking, bay: int) -> Proposal:
        """Record a proposal and change nothing else."""
        self._reachable()
        proposal = Proposal(f"PR-{len(self.proposals) + 1:04d}", booking.booking_id, booking.bay, bay)
        self.proposals.append(proposal)
        return proposal


DRIVERS = ("J. Okafor", "M. Lewis", "P. Novak", "S. Iqbal", "R. Evans", "T. Byrne")
TODAY = [(1, 4, "06:00"), (2, 2, "06:20"), (3, 4, "06:40"), (4, 7, "07:00"), (5, 1, "07:20"), (6, 3, "07:40")]
TODAY += [(7, 4, "08:00"), (8, 5, "08:20")]


def sample_yard() -> Yard:
    """A fresh yard: eight bookings at each depot. Bays 6 and 8 are free at both."""
    bookings = {}
    for depot, offset in (("DEP-MID", 100), ("DEP-NW", 200)):
        for number, bay, arrives in TODAY:
            booking_id = f"BK-{depot[4:]}-{number:03d}"
            driver = DRIVERS[(number + offset // 100) % len(DRIVERS)]
            bookings[booking_id] = Booking(booking_id, depot, bay, f"ACME-{offset + number:03d}", arrives, driver)
    return Yard(bookings)
