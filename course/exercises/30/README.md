# Whose rights

## Concept

Module 2 builds the server's side of signing in. The dock server lets in only callers with a token from Acme Freight's identity provider, for that server, and gives each caller only its scopes and its depot. Every test so far makes its token by hand with `identity.issue(...)`. At the customer, the coordinator has to get its tokens itself, and before anyone writes that code, the customer's security team asks one question for every system the agent touches: **whose rights does it use?**

There are two answers, and both are common. The agent can sign in as itself, with its own identity, like any other program. Or it can act for the person who asked it something, with that person's rights and no more. A wrong choice in either direction is a finding. An agent that reads every depot's load manifests with its own identity, because one supervisor asked about one load, can show anyone what only some people may see. An agent that runs a job at 03:00 "as the supervisor" needs that supervisor's sign-in when nobody is there to give it.

This step makes the decision for each of the coordinator's jobs, says why in words a security team reads, and checks the grant that IT proposes for the coordinator.

**Where this fits.** The coordinator is the portfolio project [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), which this course builds. Edition 6 of the Forward Deployed newsletter, *Giving an agent the keys*, asks the same first question of an agent: what exactly can it touch, and who said yes?

## Theory

**A service account.** The agent's own identity at the identity provider is a **service account**: an account for a program, not a person. For the coordinator it is the client id `acme-coordinator`. It has its own scopes, granted once by the security team, and its own log lines: everything it does says `acme-coordinator`. Step 3.2 signs in with it.

**Acting for a user.** When a person asks the agent something, the agent can act **on behalf of** that person. It then holds a token that names the person (their subject, such as `emp-2214`, an employee id) and the agent acting for them, with no more scopes than the person holds. The system sees the person, applies its own rules about what that person may see, and writes both names in its log. Step 3.3 gets such a token by **token exchange**: the person's token goes in, a narrower token for one system comes out.

**The decision, in a fixed order.** `whose_rights` decides each job:

1. **A job that approves:** nobody. Approving is a person's decision (Module 4 builds this), so the agent never does it, with any identity. The right answer is not "the agent, for the supervisor": a token that lets the agent approve on someone's behalf lets a model approve.
2. **A job on a schedule:** the agent's own identity. Nobody is signed in at 03:00, so nobody's rights are there to borrow. Watching late lorries and re-planning the bays run this way.
3. **A job a person asks for, on a system that shows each person only what they may see:** the user's rights. The manifest system shows each supervisor their own depot's loads, and some loads are hazardous goods with details not everyone may read. Acting for the supervisor keeps the agent to what she may see. This course's pretend manifest system leaves the hazardous-goods rules out: every caller from a depot sees its full manifests.
4. **Any other job a person asks for:** the agent's own identity. The dock schedule shows the same bays to everyone who may use it, so borrowing the person's rights adds nothing but another token to look after.

**The reasons a security team asks for.** Each decision comes with a sentence, because the team signs off on reasons, not on code. Behind the four rules are the questions they ask:

| Question | Agent's own identity | Acting for a user |
|---|---|---|
| Who is accountable in the log? | The agent, `acme-coordinator` | The person, with the agent named as acting for them |
| What can it see? | What its service account was granted | No more than that person may see |
| What happens when the person leaves the company? | Nothing changes | Their sign-in stops, but tokens already issued work until they expire: theirs, and the agent's for them, which never outlive theirs (step 3.3) |
| Can it run with nobody there? | Yes | No: it needs a person's token |

**Least privilege for the service account.** `service_account_scopes` lists what the service account needs: the scopes of the jobs that use it, and nothing for jobs that act for a person or that nobody automates. `grant_findings` then checks the grant IT proposes, one finding per scope. The proposal that the demo prints asks for five scopes. Two of them are findings: `dock:approve`, which no agent identity holds, and `manifests:read`, which the agent gets only by token exchange, for one person at a time. This is step 0.1's check of a grant, now with the question of whose rights added.

## Check questions

```question
id: night-job
prompt: The bay re-plan runs every night at 03:00. Whose rights should it use, and why?
options:
  - The depot supervisor's, because she is responsible for the bays
  - The coordinator's own service account, because nobody is signed in when it runs
  - Nobody's, because an agent must never run at night
answer: The coordinator's own service account, because nobody is signed in when it runs
explanation: >-
  Acting for a person needs that person's token, and at 03:00 there is none. A scheduled job uses the agent's own
  identity, with the scopes its job needs, and its log lines name the agent.
```

```question
id: manifests
prompt: A supervisor asks the coordinator about a load. Why does the coordinator act for her at the manifest system instead of reading it with its own identity?
options:
  - Because the manifest system shows each person only what they may see, so acting for her keeps the agent to that
  - Because the coordinator's own token is slower
  - Because a service account can never read anything
answer: Because the manifest system shows each person only what they may see, so acting for her keeps the agent to that
explanation: >-
  With its own identity, the agent would need the right to read every depot's manifests, and anyone who can ask it a
  question would borrow that right. Acting for her, it sees what she may see, and the log names her.
```

```question
id: approve-nobody
prompt: Why does approving a move get the answer nobody, and not the agent acting for the supervisor?
options:
  - Because approving is a person's decision, and a token that lets the agent approve for someone lets a model approve
  - Because the dock schedule has no approve tool
  - Because token exchange cannot carry dock:approve
answer: Because approving is a person's decision, and a token that lets the agent approve for someone lets a model approve
explanation: >-
  Acting for a user narrows what an agent can do; it does not turn the agent into the person. An approval stays with
  the person, as Module 4 enforces in the server.
```

```question
id: grant-review
prompt: In your own words, what is wrong with giving acme-coordinator manifests:read on its own service account?
answer: >-
  Only jobs that act for a person need it, so the service account would hold a right it never needs for itself, and
  it is a wide one: every depot's manifests. Anyone who can make the agent read with its own identity, such as text
  in a message that steers the model, would reach them. The agent should get it by token exchange, for one person,
  for one system, for a few minutes.
explanation: >-
  A right on a service account is there all the time, for every request. A right by token exchange is limited to one
  person who holds it, one system, the scopes asked for and a short life. It is not taken back the moment she stops
  asking: the token works until it expires (step 3.3).
```

## Hands-on

`main.py` gives the jobs (`JOBS`), the systems (`SYSTEMS`) and the models. Write three functions, and read `test_main.py` first:

- `whose_rights(job)`: the identity a job uses, and the reason, in the order above.
- `service_account_scopes(jobs)`: what the coordinator's own identity needs.
- `grant_findings(granted, jobs)`: one finding per wrong scope in a proposed grant.

Mistakes the tests catch: a schedule checked after the system (so a night job would try to act for nobody), an approval given to the agent, a person's scope on the service account, and a missing scope reported without the job that needs it.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/30   # this step's folder: 30 is step 3.1
python main.py
```

It prints each job's decision and reason, the scopes the service account needs, and the two findings in the grant IT proposes.

## Recap and next

Every job has an answer to "whose rights?" with a reason, and the coordinator's own grant holds only what its own jobs need. **Next:** step 3.2 signs in as the coordinator, with its client secret, and gets its first token from the identity provider.
