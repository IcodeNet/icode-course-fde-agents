"""A recorded telematics feed, given: where each lorry is now and when it is expected at its depot. Invented, like
every lorry and driver in the course."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Position:
    vehicle: str
    road: str  # where the lorry is, in words a supervisor reads
    expected: str  # when it is expected at its depot today, as HH:MM
    minutes_late: int  # against its booking
    driver: str  # personal data that no tool result needs


FEED = {
    "ACME-104": Position("ACME-104", "M6 northbound, near junction 15", "07:40", 40, "J. Okafor"),
    "ACME-105": Position("ACME-105", "A50, near Uttoxeter", "07:20", 0, "M. Lewis"),
    "ACME-204": Position("ACME-204", "M62 westbound, near junction 10", "07:05", 5, "P. Novak"),
}
