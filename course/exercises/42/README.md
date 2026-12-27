# An approval bound to one exact change

## Concept

Step 4.1 lets a named supervisor approve a proposal by its id, and the server carries it out. An id is only a name for a change, and the yard does not stand still while the supervisor reads it. At 06:40 the coordinator proposes moving BK-MID-004 from bay 7 to bay 6. At 06:45 another supervisor approves a different move into bay 6. At 06:50 the first supervisor approves "PR-0001", having seen "bay 7 to bay 6, bay 6 free". Step 4.1's server carries it out, and two lorries are booked into one bay. The supervisor approved what the screen showed, and the server did what the yard had become.

An approval should be for one exact change, and should fail when that change is no longer what would happen.

## Theory

**What the supervisor approves.** `show_change` returns the change in full: the depot, the booking, the vehicle, the bay it leaves, the bay it goes to, and the booking's **version**. The version is a number that goes up by one every time the booking changes (step 4.1's `carry_out` adds one). The screen shows the change, and the supervisor's decision sends back its **fingerprint**.

**A fingerprint.** A short value computed from the change, so that the same change always gives the same value and any difference gives another. `fingerprint` takes the SHA-256 hash (a standard function that turns any data into 64 hex characters, so that nobody can find two inputs with the same result) of the change written as **canonical JSON**: keys in alphabetical order, no spaces. "Canonical" means one fixed way to write it. Without it, two equal changes written in a different order would get different fingerprints.

**What the server checks, at the moment of the decision.** `decide_exact` runs step 4.1's checks (who may decide), then:

1. **Not too old.** A proposal more than an hour old (`PROPOSAL_TTL_SECONDS`) expires: the yard it describes has moved on. Step 4.4 makes sure someone hears about it long before that.
2. **A rejection needs no fingerprint.** Saying no to a change can never do harm.
3. **The same change.** The fingerprint the supervisor sends must be the fingerprint of the change on file. A screen that showed one proposal and sent its fingerprint with another id gets a refusal, and the proposal keeps waiting.
4. **Still true.** The booking's version must be the version the proposal was made against, and the target bay must still be free. If either has changed, the proposal expires with a reason: "BK-MID-004 has changed since PR-0001 was proposed. Propose again." The agent reads the reason and proposes again on the yard as it is.
5. **Once.** Then the move is carried out, and the proposal is "done". A second approval with the same fingerprint finds it done and is refused.

**This is optimistic concurrency.** The server does not lock the booking while a person reads. It lets the work go ahead and checks at the end that nothing it relied on has changed, using the version number. This is called **optimistic concurrency control**. It suits a depot, where most proposals do not collide. The cost is that a person sometimes sees "propose again".

**Why the fingerprint and not just the version.** The version catches a booking that changed. The fingerprint also catches a screen, or a client, that shows one thing and sends another, which is the gap a prompt injection would use. Text in a booking note that tricks a model into "approving PR-0002" fails unless the person was shown PR-0002 itself.

## Check questions

```question
id: version-why
prompt: Between the proposal and the approval, BK-MID-004 is moved by another approved proposal. What does the version show, and what happens?
options:
  - Nothing, because the booking id is the same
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
  - So that the same change always gives the same fingerprint, however its keys happen to be ordered
answer: So that the same change always gives the same fingerprint, however its keys happen to be ordered
explanation: >-
  A hash changes with every byte of its input. Canonical JSON fixes the bytes, so only a real difference in the change
  gives a different fingerprint.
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

`dock.py` and `access.py` are given. `main.py` gives `PROPOSAL_TTL_SECONDS`, `ChangeView`, `change_of`, step 4.1's `check_decider` and `carry_out`, and the server. Write three functions, and read `test_main.py` first:

- `fingerprint(change)`: SHA-256 of canonical JSON.
- `still_true(yard, proposal)`: why the proposal no longer describes the yard, or `None`.
- `decide_exact(yard, proposal_id, decision, approved_fingerprint, caller, now)`: every check, in order.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/42   # this step's folder: 42 is step 4.2
python main.py
```

It shows two proposals for the same free bay: the first approved and done, the second refused because the bay is no longer free.

## Recap and next

An approval names one exact change, and fails if the booking or the bay has moved, if it is too old, or if it is used twice. Every approval still comes from the supervisors' screen. **Next:** step 4.3 lets the server ask the person at the client directly, in the middle of a call, through the protocol.
