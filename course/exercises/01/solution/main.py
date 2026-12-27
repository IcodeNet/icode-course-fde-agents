"""Step 0.1: which rights does the depot coordinator need, and which must an agent never hold?

Everything here runs offline, on plain data. Run it with `python main.py`.
"""

from collections.abc import Iterable, Mapping

# The scopes that Acme Freight's identity provider can put in an access token for a program that calls its systems.
# A scope is one named right, such as "read the dock schedule". Acme Freight is an invented haulier.
SCOPES = {
    "telematics:read": "see where each lorry is and when it is expected",
    "dock:read": "see the bays and the bookings at a depot",
    "dock:propose": "suggest a change to a booking for a person to approve",
    "dock:write": "change a booking",
    "tms:read": "read what each load carries",
    "tms:write": "change a load",
}

# Scopes that change a customer's system directly. An agent never holds one: it proposes, and a named person
# approves each change (Module 4).
CHANGES = frozenset({"dock:write", "tms:write"})

# What the depot coordinator does, and the scopes each job needs.
JOBS = {
    "spot a late lorry": ("telematics:read",),
    "find a free bay": ("dock:read",),
    "see what a late lorry carries": ("tms:read",),
    "suggest a new bay": ("dock:read", "dock:propose"),
}

# The grant that the customer's IT team set up for the demo, before anyone asked what the agent needs.
DEMO_GRANT = ("dock:read", "dock:write", "fleet:admin", "telematics:read", "tms:read", "tms:write")


def scopes_for(jobs: Iterable[str], catalogue: Mapping[str, tuple[str, ...]] = JOBS) -> list[str]:
    """Every scope that the given jobs need, once each, in alphabetical order.

    A job that is not in `catalogue` raises ValueError("Unknown job: <job>."), naming the first unknown job.
    """
    needed: set[str] = set()
    for job in jobs:
        if job not in catalogue:
            raise ValueError(f"Unknown job: {job}.")
        needed.update(catalogue[job])
    return sorted(needed)


def check_grant(
    granted: Iterable[str],
    needed: Iterable[str],
    scopes: Mapping[str, str] = SCOPES,
    changes: frozenset[str] = CHANGES,
) -> list[str]:
    """One line per problem with a grant, in four groups, each in alphabetical order of scope. An empty list is right.

    1. A granted scope that `scopes` does not define:
       "unknown: <scope> is not a scope the identity provider defines."
    2. A needed scope that is not granted:
       "missing: <scope>, so the agent cannot <what the scope allows>."
    3. A granted scope in `changes`, needed or not:
       "never for an agent: <scope> lets it <what the scope allows> with no person in between."
    4. Any other granted scope that no job needs:
       "too wide: <scope> is granted and no job needs it."

    A scope is reported once: one in `changes` is reported only as "never for an agent".
    """
    granted_set, needed_set = set(granted), set(needed)
    lines = [
        f"unknown: {scope} is not a scope the identity provider defines." for scope in sorted(granted_set - set(scopes))
    ]
    lines += [f"missing: {scope}, so the agent cannot {scopes[scope]}." for scope in sorted(needed_set - granted_set)]
    known = granted_set & set(scopes)
    lines += [
        f"never for an agent: {scope} lets it {scopes[scope]} with no person in between."
        for scope in sorted(known & changes)
    ]
    lines += [f"too wide: {scope} is granted and no job needs it." for scope in sorted(known - changes - needed_set)]
    return lines


if __name__ == "__main__":
    needed = scopes_for(JOBS)
    print("The coordinator needs:", ", ".join(needed))
    print("The demo grant has:", ", ".join(DEMO_GRANT))
    for line in check_grant(DEMO_GRANT, needed) or ["The grant is exactly what the jobs need."]:
        print(" ", line)
