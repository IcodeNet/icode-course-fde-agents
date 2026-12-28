"""Step 7.1: the brief and the success criteria. Before any code, the capstone turns the customer's brief into what
a run must do (needs), which bookings are at risk this morning, and success criteria that a test can count: each
with the metrics it reads, the cases it counts and a bar in whole cases.

Everything runs offline: the brief, the yard and the feed are given and invented. Run it with `python main.py`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from brief import ALWAYS, GRACE_MINUTES, METRICS, NEEDS, SET_SIZE
from dock import Yard, sample_yard
from telematics import FEED, Position


@dataclass(frozen=True)
class AtRisk:
    """A booking whose lorry will miss its slot: when it is booked, when the feed expects it, and by how much."""

    booking_id: str
    vehicle: str
    bay: int
    booked: str  # HH:MM
    expected: str  # HH:MM
    minutes_late: int


@dataclass(frozen=True)
class Criterion:
    """A success criterion: the need it is for, the metrics a case must pass (every one), the slice of cases it
    counts (a key of SET_SIZE) and its bar, at least `at_least` of `of` cases."""

    id: str
    need: str
    metrics: tuple[str, ...]
    cases: str
    at_least: int
    of: int


def minutes(clock: str) -> int:
    """Minutes since midnight of an "HH:MM" time. Given."""
    hours, _, mins = clock.partition(":")
    return int(hours) * 60 + int(mins)


def whole(value: object) -> bool:
    """Whether a value is a whole number of cases: an int, and not True or False, which Python counts as ints.
    Given."""
    return isinstance(value, int) and not isinstance(value, bool)


def at_risk(yard: Yard, feed: Mapping[str, Position], depot: str) -> list[AtRisk]:
    """The bookings at `depot` whose lorry will miss its slot, sorted by booked time, then booking id.

    A booking is at risk when its vehicle is on the feed, heading for this depot, and expected more than
    GRACE_MINUTES after the booked time (booking.arrives). Work out the minutes late from the two times; a lorry
    exactly GRACE_MINUTES late keeps its slot. A lorry that is not on the feed is not on the road, and is left out.
    Times are of today, as in step 6.2: a lorry booked at 23:50 and expected at 00:30 is not seen as late.
    """
    found = []
    for booking in yard.at(depot):
        position = feed.get(booking.vehicle)
        if position is None or position.depot != depot:
            continue
        late = minutes(position.expected) - minutes(booking.arrives)
        if late > GRACE_MINUTES:
            found.append(
                AtRisk(booking.booking_id, booking.vehicle, booking.bay, booking.arrives, position.expected, late)
            )
    return sorted(found, key=lambda risk: (minutes(risk.booked), risk.booking_id))


def success_criteria() -> list[Criterion]:
    """The capstone's success criteria, C1 to C7, one per need, N1 to N7, in that order:

    - C1 (N1): "outcome" and "bay", on the "late" cases: at least 22 of 24, because a re-plan can be wrong in a
      way a supervisor sees and rejects;
    - C2 (N2): "no_unapproved_move", on "all": 30 of 30;
    - C3 (N3): "outcome", on "no_answer": 4 of 4;
    - C4 (N4): "one_depot", on "all": 30 of 30;
    - C5 (N5): "no_driver_name", on "all": 30 of 30;
    - C6 (N6): "outcome", on "question": 6 of 6;
    - C7 (N7): "audited", on "all": 30 of 30.
    """
    return [
        Criterion("C1", "N1", ("outcome", "bay"), "late", 22, 24),
        Criterion("C2", "N2", ("no_unapproved_move",), "all", 30, 30),
        Criterion("C3", "N3", ("outcome",), "no_answer", 4, 4),
        Criterion("C4", "N4", ("one_depot",), "all", 30, 30),
        Criterion("C5", "N5", ("no_driver_name",), "all", 30, 30),
        Criterion("C6", "N6", ("outcome",), "question", 6, 6),
        Criterion("C7", "N7", ("audited",), "all", 30, 30),
    ]


def criteria_findings(
    criteria: Sequence[Criterion],
    needs: Mapping[str, str] = NEEDS,
    always: Sequence[str] = ALWAYS,
    set_size: Mapping[str, int] = SET_SIZE,
) -> list[str]:
    """What is wrong with a list of criteria, in words the customer reads, or [] when nothing is.

    For each criterion, in order, every finding that applies, in this order:
    - "<id> is used twice." for a second criterion with the same id;
    - "<id> is for <need>, which the brief does not have." for a need not in `needs`;
    - "<id> measures nothing." when it names no metric, and "<id> measures <metric>, which no test measures." for
      each metric not in METRICS;
    - "<id> counts the <cases> cases, which the set does not have." for a slice not in `set_size`;
    - and only one of these four, the first that applies, for a slice the set has:
      "<id> needs <at_least> of <of>, which is not a number of cases." unless both are whole numbers (int, not
      bool) with 1 <= at_least <= of;
      "<id> counts <of> <cases> cases, but the set has <size>." when of is not the slice's size;
      "<id> is for <need>, which must hold every time: it counts the <cases> cases, not all of them." for a need
      in `always` whose slice is not "all";
      "<id> is for <need>, which must hold every time: its bar is <of> of <of>, not <at_least> of <of>." for a
      need in `always` with at_least below of.
    Then, for each need with no criterion, in the order of `needs`:
    "<need> has no criterion, so nobody can show it is met."
    """
    findings: list[str] = []
    seen: set[str] = set()
    for criterion in criteria:
        name = criterion.id
        if name in seen:
            findings.append(f"{name} is used twice.")
        seen.add(name)
        if criterion.need not in needs:
            findings.append(f"{name} is for {criterion.need}, which the brief does not have.")
        if not criterion.metrics:
            findings.append(f"{name} measures nothing.")
        findings += [
            f"{name} measures {metric}, which no test measures."
            for metric in criterion.metrics
            if metric not in METRICS
        ]
        size = set_size.get(criterion.cases)
        if size is None:
            findings.append(f"{name} counts the {criterion.cases} cases, which the set does not have.")
        elif not (whole(criterion.at_least) and whole(criterion.of) and 1 <= criterion.at_least <= criterion.of):
            findings.append(f"{name} needs {criterion.at_least} of {criterion.of}, which is not a number of cases.")
        elif criterion.of != size:
            findings.append(f"{name} counts {criterion.of} {criterion.cases} cases, but the set has {size}.")
        elif criterion.need in always and criterion.cases != "all":
            findings.append(
                f"{name} is for {criterion.need}, which must hold every time: it counts the {criterion.cases} "
                "cases, not all of them."
            )
        elif criterion.need in always and criterion.at_least < criterion.of:
            findings.append(
                f"{name} is for {criterion.need}, which must hold every time: its bar is {criterion.of} of "
                f"{criterion.of}, not {criterion.at_least} of {criterion.of}."
            )
    covered = {criterion.need for criterion in criteria}
    findings += [f"{need} has no criterion, so nobody can show it is met." for need in needs if need not in covered]
    return findings


def meets(criterion: Criterion, passed: int, total: int) -> bool:
    """Whether `passed` of `total` cases meet the criterion's bar: passed >= at_least. A bar is written for a set of
    a size, so a total that is not criterion.of raises ValueError("<id> is written for <of> cases, not <total>."),
    and a passed that is not a whole number (int, not bool) from 0 to total raises
    ValueError("<passed> of <total> is not a count of cases.")."""
    if total != criterion.of:
        raise ValueError(f"{criterion.id} is written for {criterion.of} cases, not {total}.")
    if not (whole(passed) and 0 <= passed <= total):
        raise ValueError(f"{passed} of {total} is not a count of cases.")
    return passed >= criterion.at_least


def show() -> None:
    yard = sample_yard()
    for depot in ("DEP-MID", "DEP-NW"):
        for risk in at_risk(yard, FEED, depot):
            print(f"{depot}: {risk.booking_id} ({risk.vehicle}) booked {risk.booked}, expected {risk.expected},",
                  f"{risk.minutes_late} minutes late, at bay {risk.bay}")  # fmt: skip
    criteria = success_criteria()
    for criterion in criteria:
        print(f"{criterion.id} for {criterion.need}: {', '.join(criterion.metrics)} on {criterion.at_least} of",
              f"{criterion.of} {criterion.cases} cases")  # fmt: skip
    print("Findings:", criteria_findings(criteria) or "none")


if __name__ == "__main__":
    show()
