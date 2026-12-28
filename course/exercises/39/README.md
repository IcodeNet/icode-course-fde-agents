# Recap: what we learned

Module 3 is the agent's side of signing in, the other half of Module 2. It answers, for every system the coordinator touches, whose rights it uses, and then gets the right token for each: its own, by the client credentials grant, or a narrower one for a person, by token exchange, with an MCP client that signs in to each server separately. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 3.1 · Whose rights

- **The problem.** Every token so far was made by hand, and nobody had decided whether each job runs as the agent or for the person who asked.
- **Our approach.** A decision per job in a fixed order, with a reason a security team reads: approvals are nobody's job for the agent, scheduled jobs use the agent's own service account, questions to a system that limits each person act for that person, and the rest use the service account. The proposed grant is checked against those decisions, one finding per scope.
- **In production?** Yes. Write the table with the customer's security team before any code, and keep it with the grant they sign.

### 3.2 · Tokens from the identity provider

- **The problem.** The coordinator had no way to prove it is `acme-coordinator`, and the quick way keeps the secret in a file and asks for a token before every request.
- **Our approach.** The client credentials grant, with the client secret read from the environment into a `SecretStr` and sent one way only, in the Basic header; the token kept until 60 seconds before it expires, one fetch for calls made at the same time, one retry on 401, a refusal that names the error code or "no reason", and nothing secret in any log line.
- **In production?** Yes. Prefer a secret that the platform rotates, or a signed client assertion (`private_key_jwt`) or workload identity where the identity provider offers it, so no long-lived secret exists at all.

### 3.3 · Acting for a user

- **The problem.** Passing the supervisor's own token on is forbidden token passthrough, and giving the agent the right on its own account lets it see more than she may.
- **Our approach.** Token exchange (RFC 8693): her token in, a token out that names her (`sub`) and the coordinator acting for her (`act`), for the manifest system only, with only `manifests:read`, and never outliving her own. The coordinator refuses a token that is not what it asked for: a bad signature, another issuer, another or a second audience, another person, no actor, an extra scope or a later expiry. The identity provider lets only the coordinator exchange her token, and only for the manifest system, so a registered program cannot act for her by mistake (the confused deputy).
- **In production?** Yes, where the identity provider supports token exchange; agree the fallback with the security team where it does not. An expiry limits access but does not end it at sign-out: keep exchanged tokens short-lived, or use token introspection where access must end at once.

### 3.4 · An MCP client that signs in

- **The problem.** Nothing read a server's protected resource metadata, and one token sent everywhere, or a secret sent wherever a server points, would undo Module 2's checks.
- **Our approach.** Discovery from the 401 and the metadata, with no token; a preflight check of the address, the identity provider and the scopes of every server, before any sign-in, that stops the run on any problem; and the MCP SDK's `ClientCredentialsAuth` pinned to Acme Freight's identity provider: one token per server, asked for once, sent only to that server.
- **In production?** Yes. Run the preflight at start-up and alert on any problem, and keep the scopes per server in configuration that the security team reviews.

## Check questions

```question
id: recap-which-grant
prompt: Which grant gets the coordinator a token for the scheduled bay re-plan, and which for a supervisor's question about a load?
options:
  - Token exchange for both
  - Client credentials for the re-plan, because it runs as the agent, and token exchange for the question, because it acts for her
  - Client credentials for both, with the supervisor's name in a header
answer: Client credentials for the re-plan, because it runs as the agent, and token exchange for the question, because it acts for her
explanation: >-
  Step 3.1 decides whose rights each job uses; steps 3.2 and 3.3 are the two ways to get a token for each answer.
```

```question
id: recap-log
prompt: The manifest system's log shows a read of BK-MID-001's manifest. What does it say, and why does that matter?
options:
  - acme-coordinator only, because the agent made the request
  - emp-2214 through acme-coordinator, because the token names the person and the actor, so the security team can see who asked and what did it
  - Nothing, because the agent's reads are not logged
answer: emp-2214 through acme-coordinator, because the token names the person and the actor, so the security team can see who asked and what did it
explanation: >-
  The sub and act claims of the exchanged token carry both names into every system it reaches.
```

```question
id: recap-security-page
prompt: In your own words, what can you show Acme Freight's security team at the end of Module 3?
answer: >-
  A table of every job with whose rights it uses and why; the coordinator's own grant, with only the scopes its
  own jobs need; a secret that lives only in the environment and never appears in a log; tokens that act for a
  person, name both of them and hold one scope for one system; and a client that checks every server before signing
  in and gives each server its own token.
explanation: >-
  With Module 2's server side, that answers "who is calling, with whose rights, and what can it touch?". Module 4
  adds "who said yes?".
```

## Further reading

- [MCP specification: authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization), the client's side of the sign-in and the ban on token passthrough
- [RFC 6749, section 4.4](https://www.rfc-editor.org/rfc/rfc6749#section-4.4), the client credentials grant
- [RFC 8693](https://www.rfc-editor.org/rfc/rfc8693), OAuth 2.0 token exchange, with the actor claim
- [RFC 9728](https://www.rfc-editor.org/rfc/rfc9728), protected resource metadata, and [RFC 8414](https://www.rfc-editor.org/rfc/rfc8414), authorization server metadata
- [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python), course 1, for settings and secrets from the environment
- [The depot and fleet coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), the portfolio project this course builds

**Next:** Module 4 makes every change wait for a named person, enforced by the server, starting with [step 4.1, Proposals, not actions](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/40/README.md).
