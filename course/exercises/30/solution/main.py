"""Step 3.1: whose rights. For each job the coordinator does, decide whether it calls a system as itself or for the
person who asked, and check the grant the security team is asked for.

Nothing here calls a system: the decisions are data, and the tests check them. Run it with `python main.py`.
"""

from typing import Literal

from pydantic import BaseModel

Identity = Literal["agent", "user", "nobody"]
AGENT_ID = "acme-coordinator"  # the coordinator's own identity at the identity provider: its service account


class System(BaseModel):
    """One of Acme Freight's systems. `per_person` is True when the system itself shows each person only what they
    may see, such as their own depot's loads."""

    name: str
    per_person: bool


class Job(BaseModel):
    """One job of the coordinator. `trigger` says what starts it: a schedule, with nobody signed in, or a person who
    asks. `asked_by` is that person's role. `approves` is True for a job that is a person's decision."""

    name: str
    system: str
    trigger: Literal["schedule", "person"]
    asked_by: str | None = None
    scopes: list[str]
    approves: bool = False


class Decision(BaseModel):
    job: str
    identity: Identity
    reason: str


SYSTEMS = {
    "tracker": System(name="lorry tracker", per_person=False),
    "dock": System(name="dock schedule", per_person=False),
    "manifests": System(name="manifest system", per_person=True),
}
JOBS = [
    Job(name="watch late lorries", system="tracker", trigger="schedule", scopes=["tracker:read"]),
    Job(name="re-plan the bays", system="dock", trigger="schedule", scopes=["dock:read", "dock:propose"]),
    Job(
        name="answer a question about a load",
        system="manifests",
        trigger="person",
        asked_by="depot supervisor",
        scopes=["manifests:read"],
    ),
    Job(
        name="show a supervisor the free bays",
        system="dock",
        trigger="person",
        asked_by="depot supervisor",
        scopes=["dock:read"],
    ),
    Job(
        name="approve a move",
        system="dock",
        trigger="person",
        asked_by="depot supervisor",
        scopes=["dock:approve"],
        approves=True,
    ),
]


def whose_rights(job: Job, systems: dict[str, System] = SYSTEMS) -> Decision:
    """Whose rights a job uses, and why, decided in this order:

    1. A job that approves: "nobody", "Approving is a person's decision, so the agent never does '<name>'."
    2. A job on a schedule: "agent", "Nobody is signed in when '<name>' runs, so it uses the coordinator's own
       identity, acme-coordinator."
    3. A job a person asks for, on a system that is per_person: "user", "The <system name> shows each person only
       what they may see, so '<name>' acts for the <asked_by> and sees no more than they do."
    4. Any other job: "agent", "The <system name> shows the same to everyone who may use it, so '<name>' uses the
       coordinator's own identity."
    """
    system = systems[job.system]
    if job.approves:
        reason = f"Approving is a person's decision, so the agent never does '{job.name}'."
        return Decision(job=job.name, identity="nobody", reason=reason)
    if job.trigger == "schedule":
        reason = f"Nobody is signed in when '{job.name}' runs, so it uses the coordinator's own identity, {AGENT_ID}."
        return Decision(job=job.name, identity="agent", reason=reason)
    if system.per_person:
        reason = (
            f"The {system.name} shows each person only what they may see, so '{job.name}' acts for the "
            f"{job.asked_by} and sees no more than they do."
        )
        return Decision(job=job.name, identity="user", reason=reason)
    reason = (
        f"The {system.name} shows the same to everyone who may use it, so '{job.name}' uses the coordinator's own "
        "identity."
    )
    return Decision(job=job.name, identity="agent", reason=reason)


def service_account_scopes(jobs: list[Job], systems: dict[str, System] = SYSTEMS) -> list[str]:
    """The scopes the coordinator's own identity needs: every scope of every job whose_rights gives "agent", once
    each, sorted."""
    return sorted({scope for job in jobs if whose_rights(job, systems).identity == "agent" for scope in job.scopes})


def grant_findings(granted: list[str], jobs: list[Job], systems: dict[str, System] = SYSTEMS) -> list[str]:
    """What is wrong with the scopes `granted` to acme-coordinator, one finding per scope, in scope order:

    - needed by an "agent" job and not granted: "<scope> is missing: '<first such job>' needs it."
    - granted, not needed by any "agent" job, and needed by a "nobody" job:
      "<scope> approves changes, and no agent identity holds it."
    - granted, not needed by any "agent" job, and needed by a "user" job: "<scope> is needed only when the agent
      acts for a person; ask for it by token exchange, not on acme-coordinator."
    - granted and needed by no job: "<scope> is needed by no job; remove it."
    A scope that is granted and needed by an "agent" job is right, and has no finding.
    """
    by_identity: dict[str, dict[str, str]] = {"agent": {}, "user": {}, "nobody": {}}
    for job in jobs:
        identity = whose_rights(job, systems).identity
        for scope in job.scopes:
            by_identity[identity].setdefault(scope, job.name)
    findings = []
    for scope in sorted(set(granted) | set(by_identity["agent"])):
        if scope in by_identity["agent"]:
            if scope not in granted:
                findings.append(f"{scope} is missing: '{by_identity['agent'][scope]}' needs it.")
        elif scope in by_identity["nobody"]:
            findings.append(f"{scope} approves changes, and no agent identity holds it.")
        elif scope in by_identity["user"]:
            findings.append(
                f"{scope} is needed only when the agent acts for a person; ask for it by token exchange, not on "
                f"{AGENT_ID}."
            )
        else:
            findings.append(f"{scope} is needed by no job; remove it.")
    return findings


if __name__ == "__main__":
    for job in JOBS:
        decision = whose_rights(job)
        print(f"{decision.identity:>6}  {decision.reason}")
    print("acme-coordinator needs:", ", ".join(service_account_scopes(JOBS)))
    asked = ["dock:approve", "dock:propose", "dock:read", "manifests:read", "tracker:read"]
    print("The grant IT proposes:", ", ".join(asked))
    for finding in grant_findings(asked, JOBS):
        print("  -", finding)
