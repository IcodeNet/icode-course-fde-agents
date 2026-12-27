"""Tests for step 3.1. Every job and system is data, so the tests are plain function calls."""

from main import JOBS, SYSTEMS, Job, System, grant_findings, service_account_scopes, whose_rights

BY_NAME = {job.name: job for job in JOBS}


def job(**fields) -> Job:
    base = {"name": "a job", "system": "dock", "trigger": "person", "asked_by": "depot supervisor", "scopes": []}
    return Job.model_validate(base | fields)


# whose_rights


def test_a_scheduled_job_uses_the_agents_own_identity():
    decision = whose_rights(BY_NAME["watch late lorries"])
    assert decision.identity == "agent"
    assert decision.reason == (
        "Nobody is signed in when 'watch late lorries' runs, so it uses the coordinator's own identity, "
        "acme-coordinator."
    )


def test_a_question_about_a_system_that_limits_each_person_acts_for_that_person():
    decision = whose_rights(BY_NAME["answer a question about a load"])
    assert decision.identity == "user"
    assert decision.reason == (
        "The manifest system shows each person only what they may see, so 'answer a question about a load' acts "
        "for the depot supervisor and sees no more than they do."
    )


def test_a_question_about_a_system_that_shows_everyone_the_same_uses_the_agents_identity():
    decision = whose_rights(BY_NAME["show a supervisor the free bays"])
    assert decision.identity == "agent"
    assert decision.reason == (
        "The dock schedule shows the same to everyone who may use it, so 'show a supervisor the free bays' uses the "
        "coordinator's own identity."
    )


def test_approving_is_never_the_agents_job_with_any_identity():
    decision = whose_rights(BY_NAME["approve a move"])
    assert decision.identity == "nobody"
    assert decision.reason == "Approving is a person's decision, so the agent never does 'approve a move'."


def test_approving_comes_before_everything_else():
    scheduled_approval = job(trigger="schedule", asked_by=None, approves=True)
    per_person_approval = job(system="manifests", approves=True)
    assert whose_rights(scheduled_approval).identity == whose_rights(per_person_approval).identity == "nobody"


def test_a_schedule_comes_before_the_system():
    # Nobody is signed in at night, even for a system that limits each person: the agent cannot act for anyone.
    assert whose_rights(job(system="manifests", trigger="schedule", asked_by=None)).identity == "agent"


def test_the_decision_follows_the_system_it_is_given():
    systems = SYSTEMS | {"dock": System(name="dock schedule", per_person=True)}
    assert whose_rights(BY_NAME["show a supervisor the free bays"], systems).identity == "user"


def test_the_reason_names_the_role_that_asks():
    decision = whose_rights(job(name="look up a load", system="manifests", asked_by="transport planner"))
    assert decision.reason.endswith("'look up a load' acts for the transport planner and sees no more than they do.")


# service_account_scopes


def test_the_service_account_needs_only_the_agents_jobs_scopes():
    assert service_account_scopes(JOBS) == ["dock:propose", "dock:read", "tracker:read"]


def test_each_scope_is_listed_once_and_sorted():
    jobs = [job(trigger="schedule", asked_by=None, scopes=["b:read", "a:read"]), job(scopes=["a:read"])]
    assert service_account_scopes(jobs) == ["a:read", "b:read"]


def test_no_agent_jobs_means_no_scopes():
    assert service_account_scopes([BY_NAME["approve a move"], BY_NAME["answer a question about a load"]]) == []


# grant_findings


def test_the_right_grant_has_no_findings():
    assert grant_findings(["dock:propose", "dock:read", "tracker:read"], JOBS) == []


def test_the_grant_it_proposes_holds_an_approval_and_a_persons_scope():
    granted = ["dock:approve", "dock:propose", "dock:read", "manifests:read", "tracker:read"]
    assert grant_findings(granted, JOBS) == [
        "dock:approve approves changes, and no agent identity holds it.",
        "manifests:read is needed only when the agent acts for a person; ask for it by token exchange, not on "
        "acme-coordinator.",
    ]


def test_a_missing_scope_names_the_job_that_needs_it():
    assert grant_findings(["dock:propose", "dock:read"], JOBS) == [
        "tracker:read is missing: 'watch late lorries' needs it."
    ]


def test_a_scope_no_job_needs_is_to_be_removed():
    granted = ["dock:propose", "dock:read", "fleet:write", "tracker:read"]
    assert grant_findings(granted, JOBS) == ["fleet:write is needed by no job; remove it."]


def test_findings_come_in_scope_order_one_per_scope():
    granted = ["zone:read", "manifests:read", "dock:approve"]
    assert grant_findings(granted, JOBS) == [
        "dock:approve approves changes, and no agent identity holds it.",
        "dock:propose is missing: 're-plan the bays' needs it.",
        "dock:read is missing: 're-plan the bays' needs it.",
        "manifests:read is needed only when the agent acts for a person; ask for it by token exchange, not on "
        "acme-coordinator.",
        "tracker:read is missing: 'watch late lorries' needs it.",
        "zone:read is needed by no job; remove it.",
    ]


def test_a_scope_that_an_agent_job_needs_is_right_even_if_a_person_job_needs_it_too():
    # dock:read is needed by the scheduled re-plan and by a supervisor's question: the service account holds it.
    assert not any(
        f.startswith("dock:read") for f in grant_findings(["dock:propose", "dock:read", "tracker:read"], JOBS)
    )
