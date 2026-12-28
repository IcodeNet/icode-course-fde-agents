# An approval bound to one exact change

## Concept

Step 4.1 lets a named supervisor approve a proposal by its id, and the server carries it out. An id is only a name for a change, and the yard does not stand still while the supervisor reads it. At 06:40 the coordinator proposes moving BK-MID-004 from bay 7 to bay 6. At 06:45 another supervisor approves a different move into bay 6. At 06:50 the first supervisor approves "PR-0001", having seen "bay 7 to bay 6, bay 6 free". Step 4.1's server carries it out, and two lorries are booked into one bay. The supervisor approved what the screen showed, and the server did what the yard had become.

An approval should be for one exact change, and should fail when that change is no longer what would happen.

## Theory

**What the supervisor approves.** `show_change` returns the change in full: the depot, the booking, the vehicle, the bay it leaves, the bay it goes to, and the booking's **version**. The version is a number that goes up by one every time the booking changes (step 4.1's `carry_out` adds one). The screen shows the change, and the supervisor's decision sends back its **fingerprint**.

**A fingerprint.** A short value computed from the change, so that the same change always gives the same value and any difference gives another. `fingerprint` takes the SHA-256 hash (a standard function that turns any data into 64 **hex** characters, so that nobody can find two inputs with the same result; hex, short for hexadecimal, writes numbers with the 16 digits 0 to 9 and a to f) of the change written as **canonical JSON**: keys in alphabetical order, no spaces. "Canonical" means one fixed way to write it. Without it, two equal changes written in a different order would get different fingerprints.

**What the server checks, at the moment of the decision.** `decide_exact` runs step 4.1's checks (who may decide), then:

1. **Not too old.** A proposal more than an hour old (`PROPOSAL_TTL_SECONDS`) expires: the yard it describes has moved on. Step 4.4 makes sure someone hears about it long before that.
2. **A rejection needs no fingerprint.** Saying no to a change can never do harm.
3. **The same change.** The fingerprint the supervisor sends must be the fingerprint of the change on file. A screen that showed one proposal and sent its fingerprint with another id gets a refusal, and the proposal keeps waiting.
4. **Still true.** The booking's version must be the version the proposal was made against, and the target bay must still be free. If either has changed, the proposal expires with a reason: "BK-MID-004 has changed since PR-0001 was proposed. Propose again." The agent reads the reason and proposes again on the yard as it is.
5. **Once.** Then the move is carried out, and the proposal is "done". A second approval with the same fingerprint finds it done and is refused.

**This is optimistic concurrency.** The server does not lock the booking while a person reads. It lets the work go ahead and checks at the end that nothing it relied on has changed, using the version number. This is called **optimistic concurrency control**. It suits a depot, where most proposals do not collide. The cost is that a person sometimes sees "propose again".

**The check and the write are one step.** In this step's server, the checks and the move run one after the other in one process, with no `await` between them, so nothing can slip in. A customer's dock system runs many processes against one database, and there a check followed by a separate write leaves a gap in which another approval can land. Both checks must be part of the write itself, the booking's version and the bay:

- **The version** goes in the update: `UPDATE bookings SET bay = 6, version = 2 WHERE booking_id = 'BK-MID-004' AND version = 1`. Zero rows changed means someone else changed this booking first.
- **The bay** needs more, because the opening's collision is two *different* bookings moving into bay 6. Each update above matches its own booking's version, so both would succeed. The database must refuse the second booking in the same bay and time slot: a **unique constraint** on (depot, bay, slot) makes the second write fail with a constraint error, whatever the timing. Without one, the update must check the bay too, `AND NOT EXISTS (SELECT 1 FROM bookings WHERE depot = 'DEP-MID' AND bay = 6 AND slot = …)`, inside a serializable transaction (one the database runs as if no other transaction ran at the same time), or after locking the bay's row with `SELECT … FOR UPDATE` so a second writer waits.

Zero rows, or a constraint error, means "propose again": the proposal expires, as it does here. A unique constraint is the simplest of the three, because it holds for every program that writes to the table, not only for this server.

**What the fingerprint proves, and what it does not.** The version catches a booking that changed. The fingerprint ties the decision to the content on file: the approval says "this exact move, from this bay to that one, of this version", not just "PR-0002". So it catches a screen that is out of date, or one that shows one proposal and sends its fingerprint with another id. It is not a secret and not a signature. Anyone who may call `show_change` can compute it, so it does not prove that a person looked at the change. That defence comes from elsewhere: only a named person's token holds `dock:approve` (step 4.1), so the agent cannot call `decide` at all, and the screen shows facts only, the fields of `ChangeView`, never free text from a booking note that could carry instructions to a model.

**Recorded and audited.** Who decided and when are recorded on the proposal, as in step 4.1, for a rejection too. Both tools run through step 2.4's `guard`, so a refused fingerprint is a "failed" line in the audit trail.

## Check questions

```question
id: version-why
prompt: Between the proposal and the approval, BK-MID-004 is moved by another approved proposal. What does the version show, and what happens?
options:
  - Nothing, because the booking id is the same
  - The fingerprint fails, because the supervisor typed it wrong
  - The booking's version is one higher than the proposal's, so the approval no longer describes the yard and the proposal expires
answer: The booking's version is one higher than the proposal's, so the approval no longer describes the yard and the proposal expires
explanation: >-
  The version goes up with every change. A proposal made against version 1 cannot be carried out on version 2: the
  supervisor approved a move from a bay the lorry has already left.
```

```question
id: canonical-json
prompt: Why does fingerprint write the change with sorted keys and no spaces?
options:
  - To make it shorter
  - To keep the fingerprint secret from the agent
  - So that the same change always gives the same fingerprint, however its keys happen to be ordered
answer: So that the same change always gives the same fingerprint, however its keys happen to be ordered
explanation: >-
  A hash changes with every byte of its input. Canonical JSON fixes the bytes, so only a real difference in the change
  gives a different fingerprint.
```

```question
id: what-fingerprint-proves
prompt: The agent calls show_change for PR-0002 and gets its fingerprint. What stops it approving PR-0002 with that fingerprint?
options:
  - The fingerprint, because only a person's screen can compute it
  - Its token, because the agent does not hold dock:approve and a decision needs a named person
  - Nothing; the server cannot tell the agent from a supervisor
answer: Its token, because the agent does not hold dock:approve and a decision needs a named person
explanation: >-
  The fingerprint is a hash anyone with the change can compute; it ties a decision to one exact change. Who may
  decide is the token's job: the scope and the name check of step 4.1.
```

```question
id: reject-without-fingerprint
prompt: Why does a rejection not need a fingerprint?
options:
  - Because rejections are rare
  - Because saying no changes nothing in the yard, so it can do no harm even if the change has moved on
answer: Because saying no changes nothing in the yard, so it can do no harm even if the change has moved on
explanation: >-
  The checks protect the act tier. A rejection only closes a proposal, so it is accepted on its id alone, by a person
  who may decide.
```

```question
id: optimistic
prompt: In your own words, why not lock the booking while the supervisor reads the proposal?
answer: >-
  A person can take minutes or hours to decide, and a lock would block every other change to that booking meanwhile.
  Checking the version and the bay at the moment of the decision lets work go on, and refuses only the rare approval
  that collides.
explanation: >-
  Locks suit short operations between programs. Decisions by people suit optimistic checks at the end.
```

## Hands-on

`dock.py`, `access.py` and `audit.py` are given, as in step 4.1. `main.py` gives `PROPOSAL_TTL_SECONDS`, `ChangeView`, `change_of`, step 4.1's `check_decider` and `carry_out`, and the server. Write three functions, and read `test_main.py` first:

- `fingerprint(change)`: SHA-256 of canonical JSON.
- `still_true(yard, proposal)`: why the proposal no longer describes the yard, or `None`.
- `decide_exact(yard, proposal_id, decision, approved_fingerprint, caller, now)`: every check, in order, and who decided and when.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/42   # this step's folder: 42 is step 4.2
python main.py
```

It shows two proposals for the same free bay: the first approved and done, the second refused because the bay is no longer free.

## Recap and next

An approval names one exact change, and fails if the booking or the bay has moved, if it is too old, or if it is used twice. Every approval still comes from the supervisors' screen. **Next:** step 4.3 asks the person at the client for the yes through the protocol itself, with a form the server sends.
