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
- `aud`: the manifest system, and nothing else. A token may name several audiences in a list, and PyJWT accepts a list that holds the one it checks for, so `exchange` also asks for exactly one, the manifest system: a token that names the dock server too would open the dock server as well.
- `scope`: `manifests:read` only, though she also holds `dock:read`.
- `exp`: never later than her own token's expiry. That limits how long the agent can act for her; it does not end the moment she signs out. An exchanged token keeps working until its own `exp`, up to five minutes here (`TOKEN_SECONDS`), even after she signs out, and her own token keeps working until its expiry too. To end access sooner, a system keeps tokens short-lived, or asks the identity provider on each call whether a token is still live (**token introspection**, [RFC 7662](https://www.rfc-editor.org/rfc/rfc7662)). The identity provider sets this cap, and `exchange` checks it too, so a misconfigured provider cannot stretch it.

**Never more than the person.** `scopes_to_ask` refuses, before any request, a job that needs a scope she does not hold: "The person does not hold manifests:read, so the agent cannot get it for them." The identity provider refuses the same with `invalid_scope`, and a test checks that too. Two checks is the point: the agent's own code should never even ask for more, and the identity provider must not grant it if a bug does.

**Check what comes back.** `exchange` checks the new token before it uses it: the signature, the issuer, the audience and the claims every token must carry (as step 2.2 does), then that the audience is exactly the manifest system, that `sub` is the person's, that `act` is an object that names the coordinator, that no scope was added, and that it does not outlive her own token. An identity provider that is misconfigured, or a test that plays one, can issue a token with an extra scope, for another person, signed with another key, from another issuer, for another system or for longer; the tests play each one. The issuer check matters even when the signature is good: some identity providers sign for many issuers with one key, such as a cloud directory that holds many organisations' sign-ins, so a token from another organisation passes the signature check and only its `iss` gives it away. Using it would turn the agent into exactly what this step prevents, so the coordinator refuses it: "The token is not for emp-2214 through acme-coordinator with manifests:read; not using it."

**The coordinator still signs in as itself.** The exchange request carries the coordinator's client id and secret (step 3.2). The identity provider knows both who is asking (the coordinator) and for whom (the supervisor). Being registered is not the same as being allowed to act for this person: a program registered for something else must not be able to swap a supervisor's token for one of its own. That mistake is the **confused deputy**, a program tricked into using its own standing for someone who should not have it. RFC 8693 leaves the rule to the identity provider, so this one keeps a list of which program may exchange which tokens, for which systems: only the coordinator, only tokens issued for the coordinator, and only for the manifest system. Any other program gets `unauthorized_client`; the coordinator asking for another system gets `invalid_target`, the code [RFC 8693, section 2.2.2](https://www.rfc-editor.org/rfc/rfc8693#section-2.2.2) gives a system it will not issue a token for; and a test checks both. A person's token that is not a good access token for the coordinator, expired, signed wrongly, or of another type such as an ID token, gets `invalid_request`, as the same section asks.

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
prompt: >-
  In your own words, why must the exchanged token never outlive the supervisor's own token, and what does that cap
  not do?
answer: >-
  The agent's rights for her come from her token, so its token must expire no later than her token does; a
  longer-lived token would let the agent keep using her rights after her own token has expired. The cap does not end access
  when she signs out: the token works until its own exp, so ending it sooner needs short token lives or token
  introspection.
explanation: >-
  Acting for a user ties the agent's access to the person's. The expiry is where that tie is written down, and the
  coordinator checks it as well as the identity provider. An expiry limits access; it is not revocation.
```

## Hands-on

`idp.py` and `manifests_api.py` are given. `main.py` gives the names, `Exchanged`, the errors, `person_of`, `error_of` and `in_process`. Write three functions, and read `test_main.py` first:

- `scopes_to_ask(person_scopes, job_scopes)`: the job's scopes, refused if the person lacks any.
- `exchange_form(person_token, resource, scopes)`: the RFC 8693 request.
- `exchange(http, secret, person_token, resource, scopes)`: the exchange, and the checks on what comes back.

Mistakes the tests catch: asking for a scope she does not hold, a form with the wrong token type, a crash on an error reply that is not JSON, a crash on a 200 with no token in it, and using a token with an extra scope, another person's subject or none, no actor, a bad signature, another issuer, another or a second audience, or a later expiry than hers.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/34   # this step's folder: 34 is step 3.3
python main.py
```

It shows her own token refused at the manifest system, the exchanged token for her through the coordinator, the loads of her depot only, and the manifest system's log with both names.

## Recap and next

The coordinator acts for a person with a token that names her and itself, for one system, with one scope, for no longer than her own token, which only the coordinator may get for her. **Next:** step 3.4 puts the sign-in into an MCP client, so that the coordinator reaches each MCP server with that server's own token.
