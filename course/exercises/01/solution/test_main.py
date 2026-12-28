"""Tests for step 0.1. Plain data only: no network, no API key, no server."""

import pytest

from main import CHANGES, DEMO_GRANT, JOBS, SCOPES, check_grant, scopes_for

# scopes_for: the least set of rights that the jobs need.


def test_one_job_needs_its_own_scopes():
    assert scopes_for(["spot a late lorry"]) == ["telematics:read"]


def test_every_job_together_needs_four_scopes():
    assert scopes_for(JOBS) == ["dock:propose", "dock:read", "telematics:read", "tms:read"]


def test_a_scope_two_jobs_share_is_listed_once():
    assert scopes_for(["find a free bay", "suggest a new bay"]) == ["dock:propose", "dock:read"]


def test_many_scopes_come_back_in_alphabetical_order():
    # Twenty-six scopes, listed from z to a: a set of them comes out in an order of its own, which is sorted only by
    # a chance far too small to happen, so a result that is not sorted on purpose fails here every time.
    catalogue = {"all": tuple(f"{chr(letter)}:read" for letter in range(ord("z"), ord("a") - 1, -1))}
    assert scopes_for(["all"], catalogue) == sorted(catalogue["all"])


def test_no_jobs_need_no_scopes():
    assert scopes_for([]) == []


def test_an_unknown_job_is_refused_by_name():
    with pytest.raises(ValueError, match=r"^Unknown job: move a booking\.$"):
        scopes_for(["find a free bay", "move a booking", "close the depot"])


def test_scopes_for_uses_the_catalogue_it_is_given():
    catalogue = {"count pallets": ("wms:read",), "book a slot": ("dock:read", "dock:propose")}
    assert scopes_for(["book a slot", "count pallets"], catalogue) == ["dock:propose", "dock:read", "wms:read"]


def test_no_job_in_the_catalogue_needs_a_scope_that_changes_a_system():
    assert not set(scopes_for(JOBS)) & CHANGES


# check_grant: what is wrong with a grant, and why.

NEEDED = ["dock:propose", "dock:read", "telematics:read", "tms:read"]


def test_a_grant_of_exactly_what_is_needed_is_right():
    assert check_grant(NEEDED, NEEDED) == []


def test_a_missing_scope_says_what_the_agent_cannot_do():
    assert check_grant(["dock:read", "telematics:read", "tms:read"], NEEDED) == [
        "missing: dock:propose, so the agent cannot suggest a change to a booking for a person to approve."
    ]


def test_a_scope_no_job_needs_is_too_wide():
    assert check_grant([*NEEDED, "dock:read"], ["dock:read"]) == [
        "too wide: dock:propose is granted and no job needs it.",
        "too wide: telematics:read is granted and no job needs it.",
        "too wide: tms:read is granted and no job needs it.",
    ]


def test_a_scope_that_changes_a_system_is_never_for_an_agent():
    assert check_grant([*NEEDED, "dock:write"], NEEDED) == [
        "never for an agent: dock:write lets it change a booking with no person in between."
    ]


def test_a_change_scope_is_reported_once_even_when_a_job_needs_it():
    assert check_grant(["dock:write"], ["dock:write"]) == [
        "never for an agent: dock:write lets it change a booking with no person in between."
    ]


def test_a_scope_the_identity_provider_does_not_define_is_unknown():
    assert check_grant([*NEEDED, "fleet:admin"], NEEDED) == [
        "unknown: fleet:admin is not a scope the identity provider defines."
    ]


def test_the_demo_grant_has_every_kind_of_problem_in_order():
    assert check_grant(DEMO_GRANT, NEEDED) == [
        "unknown: fleet:admin is not a scope the identity provider defines.",
        "missing: dock:propose, so the agent cannot suggest a change to a booking for a person to approve.",
        "never for an agent: dock:write lets it change a booking with no person in between.",
        "never for an agent: tms:write lets it change a load with no person in between.",
    ]


def test_each_group_is_in_alphabetical_order_of_scope():
    lines = check_grant(["zz:unknown", "aa:unknown", "tms:read", "dock:read"], ["telematics:read", "dock:propose"])
    assert [line.split(":")[0] for line in lines] == [
        "unknown",
        "unknown",
        "missing",
        "missing",
        "too wide",
        "too wide",
    ]
    assert lines[0].startswith("unknown: aa:unknown") and lines[2].startswith("missing: dock:propose")
    assert lines[4].startswith("too wide: dock:read")


def test_a_grant_given_twice_is_reported_once():
    assert check_grant(["dock:read", "dock:read"], []) == ["too wide: dock:read is granted and no job needs it."]


def test_check_grant_uses_the_scopes_and_changes_it_is_given():
    scopes = {"wms:read": "count the pallets", "wms:write": "move a pallet"}
    assert check_grant(["wms:write"], ["wms:read"], scopes, frozenset({"wms:write"})) == [
        "missing: wms:read, so the agent cannot count the pallets.",
        "never for an agent: wms:write lets it move a pallet with no person in between.",
    ]


def test_every_change_scope_is_a_defined_scope():
    assert CHANGES <= set(SCOPES)
