# Asking through the protocol

## Concept

Steps 4.1 and 4.2 take every decision on the supervisors' screen: the supervisor opens it, finds the proposal and decides. Some supervisors work in a chat with an assistant instead, on their phone at the gate. Sending them to another screen to say yes costs minutes when a lorry is waiting at the gate. The person who may decide is already at the client. The server should be able to ask them, there and then, and the answer should come from the person, not from the model.

MCP has a way for a server to do that: **elicitation**.

## Theory

**Elicitation.** While it handles a tool call, the server asks the client to show the person a message and a small form, with the **schema** of the form, the shape of the answer it expects. The client shows the form, the person answers, and the server gets the answer before it does the work. The [MCP specification](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation) allows only plain values in such a form (text, numbers, true or false, a choice from a list), so every client can show it.

**How the question travels: a round trip, not a call inside a call.** In the protocol version this course uses, 2026-07-28, the server does not send the client a request in the middle of the tool call. It answers the call at once with an `InputRequiredResult`: "I need input first", with the form inside it. The client shows the form, then sends the same `tools/call` again, this time with the person's answer in `inputResponses`, and the server finishes the call. The specification calls this [multi round-trip requests](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr). Each round is an ordinary request, so it works over plain HTTP with no open connection between rounds. The older version, [2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation), sends a separate request from the server to the client while the call is still open, which needs a connection that carries requests both ways. The SDK speaks both. Versions before 2026-07-28 open every connection with an `initialize` handshake, so the SDK calls them **handshake-era** versions; a client that connects with `mode="legacy"` makes that handshake and agrees on 2025-11-25. The SDK's `ctx.elicit(...)` belongs to that older way. Called under 2026-07-28, `ctx.elicit` fails with the SDK's `NoBackChannelError`: there is no open call to carry the request (`tests/test_sdk.py` checks it in memory).

**Asking with a resolver.** The SDK's way that works under both versions is a **resolver**: a function that fills one parameter of the tool before the tool's body runs. `confirm_move` declares `answer: Annotated[ElicitationResult[Confirm], Resolve(ask)]`. The SDK leaves `answer` out of the tool's input schema, so the model cannot fill it in, runs `ask(proposal_id, ctx)`, and when `ask` returns `Elicit(message, Confirm)` the SDK asks the person, by a round trip or by the older request, and passes the answer to the body. `Confirm` is a Pydantic model with one field, `approve: bool`. The resolver may run again on every round, so it changes nothing; it only checks and asks.

**Check again after the answer.** Time passes while the form is open, seconds or minutes. In that time another supervisor may approve the same proposal, or another move may land in bay 6. So the body runs the checks again before it moves anything: step 4.1's `check_decider` (is it still waiting?) and step 4.2's checks (`no_longer_true`: too old, the booking changed, or the bay taken). Without them, two calls that were both answered yes would move the lorry twice, and a yes given to a free bay would book two lorries into it. Under 2026-07-28 the resolver runs again on the retried call and catches some of this, but under 2025-11-25 it runs once, so the checks that guard the move belong in the body, next to the move. The tests open two forms at once and decide the proposal elsewhere while a form is open, under both versions, and take a bay while a form is open. The specification's page on round trips says the same: its protections against a replayed answer "do not by themselves guarantee single-use", and a server whose action must happen at most once enforces that itself.

The person has three ways to answer, and each means something different:

| The person | The answer's `action` | The server records (`outcome_of`) |
|---|---|---|
| Fills in the form | `accept`, with the data | Yes: "approved", the move is carried out. No: "rejected" |
| Says no to the request itself | `decline` | "rejected" |
| Closes the form without answering | `cancel` | "unanswered": the proposal keeps waiting |

Closing the form is not "no". The person may have been interrupted, so the proposal stays for someone to decide, and step 4.4 makes sure someone does.

**The question is built from facts only.** `confirmation_message` uses the change's typed facts: the vehicle, the booking, the depot and the two bays. No free text written by a model or a haulier goes into it, so what the person reads is exactly what will happen. This is step 4.2's rule for the screen, applied to the form.

**Who is asked.** The server asks only a caller who may decide: step 4.1's checks run in the resolver, before any form is sent. The coordinator is never asked, because it does not hold `dock:approve`. That matters because **a server cannot see who answers a form**. A badly built client could let the model fill it in. The defence is on two sides. The server asks only when the signed-in caller is a named supervisor, so the request goes to that supervisor's own client. And a client must show the form to the person and never hand it to the model. An agent framework that answers forms by itself should be configured not to answer this one.

**A client that cannot ask.** A client declares whether it can show forms (`ctx.client_capabilities.elicitation`). A client that cannot gets a clear error that says where to decide instead, and nothing is asked or changed. The resolver checks this itself: without the check, the SDK fails the call with a protocol error that tells the person nothing.

**Audited.** A refusal in the resolver writes one audit line ("refused" or "failed"), and the body runs through step 2.4's `guard`, which writes one line for the decision. The resolver writes nothing when it asks, because it may run more than once for one call.

**In memory.** The tests connect with `Client(server, elicitation_callback=...)` and play the person with a callback that returns their answer. The client speaks 2026-07-28, so each call makes the round trip; one test connects with `mode="legacy"` and gets the same result the older way.

## Check questions

```question
id: cancel-not-no
prompt: The supervisor closes the form without answering. Why does the proposal keep waiting instead of being rejected?
options:
  - Because closing is the same as yes
  - Because the server did not receive any message at all
  - Because closing says nothing about the change; the person may have been interrupted, so it stays for a decision
answer: Because closing says nothing about the change; the person may have been interrupted, so it stays for a decision
explanation: >-
  Only an answer is a decision. A closed form is "unanswered", and step 4.4 escalates proposals that nobody decides.
```

```question
id: who-answers
prompt: Why does the server ask only a named supervisor, and never the coordinator?
options:
  - Because the coordinator has no client
  - Because the coordinator's forms are slower to show
  - Because the server cannot see who fills in a form, so it asks only on behalf of a caller who may decide, through that caller's own client
answer: Because the server cannot see who fills in a form, so it asks only on behalf of a caller who may decide, through that caller's own client
explanation: >-
  If the coordinator's client were asked, its model could answer yes. Step 4.1's checks run before any question is
  sent.
```

```question
id: check-after
prompt: Two supervisors open the form for PR-0001 at the same moment, and both answer yes. What stops the lorry moving twice?
options:
  - The form, because only one person can open it at a time
  - The body checks again after the answer that the proposal is still waiting, so the second yes finds it done and is refused
  - The fingerprint of step 4.2, which the form sends back
answer: The body checks again after the answer that the proposal is still waiting, so the second yes finds it done and is refused
explanation: >-
  The checks before the form say who may be asked. Time passes while a form is open, so the checks that protect the
  move must run after the answer, just before the move.
```

```question
id: round-trip
prompt: Under protocol version 2026-07-28, how does the server's question reach the client during confirm_move?
options:
  - The server sends a separate request to the client while the call is still open
  - The server answers the call with an InputRequiredResult holding the form, and the client sends the call again with the answer
  - The model reads the question and answers it in its next tool call
answer: The server answers the call with an InputRequiredResult holding the form, and the client sends the call again with the answer
explanation: >-
  The separate request in the middle of a call is the 2025-11-25 way. The round trip needs no connection that stays
  open, and the answer never passes through the model's arguments.
```

```question
id: facts-only
prompt: Why is the question built only from the change's typed facts?
options:
  - To keep it short
  - So that what the person reads is exactly what will happen, with no text from a model or a haulier that could mislead them
answer: So that what the person reads is exactly what will happen, with no text from a model or a haulier that could mislead them
explanation: >-
  A person says yes to what they read. A booking note or a model's summary in the question could describe a different
  change from the one the server carries out.
```

```question
id: no-form-client
prompt: In your own words, what should happen when the supervisor's client cannot show forms, and why?
answer: >-
  Nothing is asked and nothing changes; the tool says to decide on the supervisors' screen. The server must not guess
  an answer or fall back to the model, so the proposal waits for a decision made where a person can make it.
explanation: >-
  A missing way to ask is never a yes.
```

## Hands-on

`dock.py`, `access.py` and `audit.py` are given. `main.py` gives `Confirm` (the form), `Confirmation`, `NO_FORM`, `change_of`, step 4.1's `check_decider` and `carry_out`, step 4.2's checks as `no_longer_true`, and `signed_in`. Write three functions, and read `test_main.py` first:

- `confirmation_message(change)`: the question, from facts only.
- `outcome_of(answer)`: what each of the three answers means: approved, rejected or unanswered.
- `make_dock_server(yard, audit, now)`: the resolver `ask`, which checks the client and who may decide and then asks, and `confirm_move`, which checks again after the answer and records it.

Mistakes the tests catch: asking before the checks, asking a client that cannot show a form, a closed form treated as no, a body that trusts the answer without checking again, and a refusal with no audit line.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/44   # this step's folder: 44 is step 4.3
python main.py
```

It shows the question the supervisor reads, and the move the server carries out after a yes.

## Recap and next

The server can ask the person who may decide, at their own client, with a question built only from facts. It treats a closed form as no answer at all, and checks again after the answer, so a yes moves the lorry once, onto a bay that is still free. Proposals that nobody answers still wait for ever. **Next:** step 4.4 gives every proposal a deadline, and escalates to the regional transport manager when nobody decides in 15 minutes.
