"""Step 7.1's success criteria, given: one per need of the brief, each with the metrics it reads, the cases it
counts and a bar in whole cases, and `meets`, which compares a count with a bar."""

from dataclasses import dataclass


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


def meets(criterion: Criterion, passed: int, total: int) -> bool:
    """Whether `passed` of `total` cases meet the criterion's bar: passed >= at_least. A bar is written for a set of
    a size, so a total that is not criterion.of raises ValueError("<id> is written for <of> cases, not <total>."),
    and a passed outside 0 to total raises ValueError("<passed> of <total> is not a count of cases.")."""
    if total != criterion.of:
        raise ValueError(f"{criterion.id} is written for {criterion.of} cases, not {total}.")
    if not 0 <= passed <= total:
        raise ValueError(f"{passed} of {total} is not a count of cases.")
    return passed >= criterion.at_least
