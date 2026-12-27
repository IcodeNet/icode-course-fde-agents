# Asking through the protocol

## Concept

Steps 4.1 and 4.2 take every decision on the supervisors' screen: the supervisor opens it, finds the proposal and decides. Some supervisors work in a chat with an assistant instead, on their phone at the gate. Sending them to another screen to say yes costs minutes when a lorry is waiting at the gate. The person who may decide is already at the client. The server should be able to ask them, there and then, and the answer should come from the person, not from the model.

MCP has a way for a server to do that: **elicitation**.

## Theory

**Elicitation.** In the middle of a tool call, the server sends the client a request: a message to show the person and the **schema** of a small form, the shape of the answer it expects. The client shows the form, the person answers, and the client sends the answer back. The tool call then carries on with it. In the MCP Python SDK the tool asks with `await ctx.elicit(message, Confirm)`, where `Confirm` is a Pydantic model. The [MCP specification](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation) allows only plain values in such a form (text, numbers, true or false, a choice from a list), so every client can show it.

The person has three ways to answer, and each means something different:

| The person | `result.action` | The server records |
|---|---|---|
| Fills in the form | `accept`, with the data | Yes: "approved", the move is carried out. No: "rejected" |
| Says no to the request itself | `decline` | "rejected" |
| Closes the form without answering | `cancel` | "unanswered": the proposal keeps waiting |

Closing the form is not "no". The person may have been interrupted, so the proposal stays for someone to decide, and step 4.4 makes sure someone does.

**The question is built from facts only.** `confirmation_message` uses the change's typed facts: the vehicle, the booking, the depot and the two bays. No free text written by a model or a haulier goes into it, so what the person reads is exactly what will happen. This is step 4.2's rule for the screen, applied to the form.

**Who is asked.** The server asks only a caller who may decide: step 4.1's checks run first. The coordinator is never asked, because it does not hold `dock:approve`. That matters because **a server cannot see who answers a form**. A badly built client could let the model fill it in. The defence is on two sides. The server asks only when the signed-in caller is a named supervisor, so the request goes to that supervisor's own client. And a client must show the form to the person and never hand it to the model. An agent framework that answers forms by itself should be configured not to answer this one.

**A client that cannot ask.** A client declares when it connects whether it can show forms (`ctx.client_capabilities.elicitation`). A client that cannot gets a clear error that says where to decide instead, and nothing is asked or changed.

**In memory, with `mode="legacy"`.** A request from the server to the client in the middle of a call needs a connection that carries requests both ways. The SDK's in-memory connection under the newest protocol version has no such way back: it raises an error that says so, and a test in `tests/test_sdk.py` shows it. So the tests connect with `Client(server, mode="legacy", elicitation_callback=...)`, the handshake-era protocol, and play the person with a callback that returns their answer. Over HTTP, the same request travels inside the session that step 2.1 opens; this course tests it in memory only.

## Check questions

```question
id: cancel-not-no
prompt: The supervisor closes the form without answering. Why does the proposal keep waiting instead of being rejected?
options:
  - Because closing is the same as yes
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
  - Because the server cannot see who fills in a form, so it asks only on behalf of a caller who may decide, through that caller's own client
answer: Because the server cannot see who fills in a form, so it asks only on behalf of a caller who may decide, through that caller's own client
explanation: >-
  If the coordinator's client were asked, its model could answer yes. Step 4.1's checks run before any question is
  sent.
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

`dock.py` and `access.py` are given. `main.py` gives `Confirm` (the form), `Confirmation`, `NO_FORM`, `change_of`, step 4.1's `check_decider` and `carry_out`, and `signed_in`. Write three functions, and read `test_main.py` first:

- `confirmation_message(change)`: the question, from facts only.
- `ask_person(ctx, change)`: the four answers: approved, rejected, unanswered, unavailable.
- `make_dock_server(yard)`: `confirm_move`, which checks who may decide, asks, and records the answer.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/44   # this step's folder: 44 is step 4.3
python main.py
```

It shows the question the supervisor reads, and the move the server carries out after a yes.

## Recap and next

The server can ask the person who may decide, at their own client, with a question built only from facts, and it treats a closed form as no answer at all. Proposals that nobody answers still wait for ever. **Next:** step 4.4 gives every proposal a deadline, and escalates to the regional transport manager when nobody decides in 15 minutes.
