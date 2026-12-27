# Acting for a user

## Concept

Step 3.2 gets the coordinator a token as itself. Step 3.1 decides that one job must not use it: when a supervisor asks about a load, the coordinator reads the manifest system **for her**, with no more than she may see. The coordinator has the supervisor's token, because she signed in to the supervisors' chat. The quick fix forwards that token to the manifest system. That is **token passthrough**, which the [MCP specification forbids](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization), and it fails here anyway: her token is for the coordinator (its audience), so the manifest system rightly refuses it. The other quick fix gives the coordinator `manifests:read` on its own service account, the finding of step 3.1.

The coordinator needs a third token: one that names the supervisor, says the coordinator acts for her, is for the manifest system only, and holds only the scope this job needs.

## Theory

**Token exchange.** [RFC 8693](https://www.rfc-editor.org/rfc/rfc8693) adds a grant for exactly this. The coordinator sends the identity provider the person's token (the **subject token**), signs in as itself with its client credentials, and names the system and the scopes it wants. The identity provider checks the person's token, checks that she holds every scope asked for, and issues a new token. `exchange_form` builds the request:

| Field | Value | What it means |
|---|---|---|
| `grant_type` | `urn:ietf:params:oauth:grant-type:token-exchange` | This is a token exchange (the long name is RFC 8693's fixed identifier) |
| `subject_token` | The supervisor's token | Whose rights are being narrowed |
| `subject_token_type`, `requested_token_type` | `urn:ietf:params:oauth:token-type:access_token` | An access token goes in, and one comes out |
| `resource` | `https://manifests.acme-freight.example` | The one system the new token is for |
| `scope` | `manifests:read` | Only what the job needs |

**What the new token says.** Its claims hold:

- `sub`: the supervisor's subject, `emp-2214`, so the manifest system applies her rules and shows her depot's loads.
- `act`: `{"sub": "acme-coordinator"}`, the **actor claim**: who is acting for her. The manifest system logs both, so its audit trail reads "emp-2214, through acme-coordinator".
- `aud`: the manifest system only. The token is useless at the dock server.
- `scope`: `manifests:read` only, though she also holds `dock:read`.
- `exp`: never later than her own token's expiry, so the agent's access for her ends when her session does.

**Never more than the person.** `scopes_to_ask` refuses, before any request, a job that needs a scope she does not hold: "The person does not hold manifests:read, so the agent cannot get it for them." The identity provider refuses the same with `invalid_scope`, and a test checks that too. Two checks is the point: the agent's own code should never even ask for more, and the identity provider must not grant it if a bug does.

**Check what comes back.** `exchange` checks the new token before it uses it: the signature, the issuer and the audience (as step 2.2 does), then that `sub` is the person's, that `act` names the coordinator, and that no scope was added. An identity provider that is misconfigured, or a test that plays one, can issue a token with an extra scope or for another person. Using it would turn the agent into exactly what this step prevents, so the coordinator refuses it: "The token is not for emp-2214 through acme-coordinator with manifests:read; not using it."

**The coordinator still signs in as itself.** The exchange request carries the coordinator's client id and secret (step 3.2). The identity provider knows both who is asking (the coordinator) and for whom (the supervisor), and only a registered program can exchange tokens.

**When the identity provider does not offer it.** Token exchange is a standard grant, but an identity provider has to support it and the customer has to switch it on for the coordinator. Ask early. Without it, the fallback is a narrow service account per system, with the person checked by the agent's own code, and the security team must agree to that in writing.

## Check questions

```question
id: passthrough
prompt: Why not send the supervisor's own token to the manifest system?
options:
  - Because her token is for the coordinator, so the manifest system refuses it, and passing a client's token on is forbidden token passthrough
  - Because her token has expired
  - Because the manifest system only accepts tokens from the supervisors' chat
answer: Because her token is for the coordinator, so the manifest system refuses it, and passing a client's token on is forbidden token passthrough
explanation: >-
  A token's audience says which system may accept it. A system that accepted tokens issued for others would trust
  every token ever stolen from them.
```

```question
id: act-claim
prompt: What does the act claim in the exchanged token tell the manifest system?
options:
  - Which actions the token may perform
  - Who acts for the person, acme-coordinator, so the log reads emp-2214 through acme-coordinator
  - When the token was issued
answer: Who acts for the person, acme-coordinator, so the log reads emp-2214 through acme-coordinator
explanation: >-
  sub says whose rights apply; act says which program used them. An audit trail with both answers "who asked?" and
  "what did it?".
```

```question
id: wider-token
prompt: The identity provider returns a token with manifests:write added. What does the coordinator do?
options:
  - Uses it, because the identity provider decided
  - Refuses it, because a token with a scope it did not ask for is not the token it needs, and using it would give the agent more than the job
  - Uses it but logs a warning
answer: Refuses it, because a token with a scope it did not ask for is not the token it needs, and using it would give the agent more than the job
explanation: >-
  The client checks what it receives. A misconfigured provider is one mistake; a client that uses whatever it is
  given turns it into a breach.
```

```question
id: expiry
prompt: In your own words, why must the exchanged token never outlive the supervisor's own token?
answer: >-
  The agent acts for her only while she is signed in. If her session ends, or her account is closed, the agent's
  access for her must end too; a longer-lived token would let the agent keep using her rights after she has gone.
explanation: >-
  Acting for a user ties the agent's access to the person's. The expiry is where that tie is written down.
```

## Hands-on

`idp.py` and `manifests_api.py` are given. `main.py` gives the names, `Exchanged`, the errors, `person_of` and `in_process`. Write three functions, and read `test_main.py` first:

- `scopes_to_ask(person_scopes, job_scopes)`: the job's scopes, refused if the person lacks any.
- `exchange_form(person_token, resource, scopes)`: the RFC 8693 request.
- `exchange(http, secret, person_token, resource, scopes)`: the exchange, and the checks on what comes back.

Mistakes the tests catch: asking for a scope she does not hold, a form with the wrong token type, and using a token with an extra scope, another person's subject or no actor.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/34   # this step's folder: 34 is step 3.3
python main.py
```

It shows her own token refused at the manifest system, the exchanged token for her through the coordinator, the loads of her depot only, and the manifest system's log with both names.

## Recap and next

The coordinator acts for a person with a token that names her and itself, for one system, with one scope, for no longer than her own sign-in. **Next:** step 3.4 puts the sign-in into an MCP client, so that the coordinator reaches each MCP server with that server's own token.
