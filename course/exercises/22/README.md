# Signed-in callers only

## Concept

Step 2.1 lets requests in only under the server's own name, and from web pages only from the supervisors' screen. Any program on the customer's network can still call every tool, and the server has no idea who it is. Step 0.2's last finding, "no sign-in", is still open. Acme Freight already has an **identity provider**: the system that signs its people and programs in, and vouches for them to its other systems. The dock server should trust it, and nothing else.

## Theory

**Access tokens, and who issues them.** When the coordinator signs in to the identity provider, it receives an **access token**: a short-lived string that says who it is and what it may do, signed by the identity provider. It sends the token with every request, in the header `Authorization: Bearer <token>`. "Bearer" means whoever holds the token can use it, so a token is a secret, never logged and never put into an error message. The dock server is a **resource server**: it does not sign anyone in, it only checks the tokens the identity provider issued. This is the OAuth 2.1 shape (OAuth is the standard way for one system to give another limited access on someone's behalf; 2.1 is its current version) that the [MCP specification's authorization section, version 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) describes.

**What is inside a token.** Acme Freight's tokens are **JWTs** (JSON Web Tokens): three parts separated by dots, a header, the claims and a signature. A **claim** is one fact about the caller. [RFC 9068](https://www.rfc-editor.org/info/rfc9068/), the standard for JWT access tokens, names them. (An RFC, a "request for comments", is a numbered standard of the IETF, the body that writes the internet's standards.)

| Claim | What it says | Example |
|---|---|---|
| `iss` (issuer) | Who signed the token | `https://login.acme-freight.example` |
| `aud` (audience) | Which server the token is for | `https://dock.acme-freight.example/mcp` |
| `sub` (subject) and `client_id` | Who is calling | `acme-coordinator` |
| `scope` | The rights, separated by spaces (step 0.1's access map) | `dock:read dock:propose` |
| `iat`, `exp` | Issued at, and expires at, in seconds since 1 January 1970 | five minutes apart |
| `depot` | Acme Freight's own claim: the caller's depot (step 2.3 uses it) | `DEP-MID` |

**Every check, and why.** `read_token` decodes the token with PyJWT's `jwt.decode`, and refuses it unless all of these hold:

- **The signature**, with the identity provider's public key. A public key can check a signature and cannot make one, so the dock server holds no secret. A token signed with any other key is refused, and so is a token changed after signing: the test swaps the claims of one token into another.
- **The algorithm**, from a fixed list: only `RS256` (RSA with SHA-256: RSA is a public-key signature method, and SHA-256 the hash it signs). A token's header names its own algorithm, so a server that believes the header can be fooled by `alg: none` (no signature at all) or by a token signed with a shared secret. Both are refused.
- **The issuer and the audience.** A token from another issuer, or one that Acme Freight's identity provider issued for its transport management system, is not for the dock server. Without the audience check, a token stolen from any other system would work here.
- **The expiry**, with 30 seconds of **leeway** for clocks that differ a little between computers: a token that expired less than 30 seconds ago is still accepted. The SDK checks the expiry again, with no leeway of its own, so `to_access_token` gives it `exp` plus the leeway; a test checks both over HTTP. A token five minutes old is refused. Short-lived tokens limit the damage a stolen one can do.
- **The required claims.** A token without `scope`, `client_id` or `exp` is refused, not read as "no rights".

Any failure gives `None`, with no reason the caller could use to probe the server, and nothing about the token in a log.

**What the SDK adds.** `MCPServer(token_verifier=..., auth=AuthSettings(...))` puts a check in front of every request. The verifier turns a good token into the SDK's `AccessToken`, which a tool reads with `get_access_token()`. The settings say:

- the issuer;
- the server's own address (`resource_server_url`);
- the scope every caller needs (`dock:read`);
- `validate_token_resource=True`, so that the SDK also checks each token's `resource` (the server it was issued for, the "resource indicator" of [RFC 8707](https://www.rfc-editor.org/info/rfc8707/)) against this server. A token whose `aud` is a list that names this server counts as this server's.

The SDK then answers:

- **401 (unauthorized)** for a missing or bad token, with a `WWW-Authenticate` header that points to the server's **protected resource metadata**: a small JSON document at `/.well-known/oauth-protected-resource/mcp`, defined by [RFC 9728](https://www.rfc-editor.org/info/rfc9728/), that names the identity provider where a client can get a token, and lists the scopes it can ask for (`dock:read` and `dock:propose`). [Step 3.4](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/36/README.md) builds a client that follows it. The 401 says `error="invalid_token"` when a token was sent and is bad, as [RFC 6750](https://www.rfc-editor.org/info/rfc6750/) (bearer tokens) asks. The server reads a token only from the `Authorization` header: RFC 6750 also allows one in the URL, where it ends up in logs and browser history, so `?access_token=` gets a 401.
- **403 (forbidden)** for a good token without `dock:read`, with `error="insufficient_scope"`.

**No token passthrough.** The token a caller sends is for the dock server (its audience). When the dock server calls another system, such as the dock API of step 1.4, it never forwards that token: the other system would be trusting a token that was not issued for it, and the dock server would be lending the caller's rights. It uses a token of its own, issued for that system. The MCP specification forbids passing a client's token through; Module 3 shows how a program gets its own ([step 3.2](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/32/README.md)) and one for a person ([step 3.3](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/34/README.md)).

**Tokens in this course.** `identity.py` is a pretend identity provider. It makes an RSA key when it is imported, in memory, for this process only, and signs tokens with it. A real identity provider publishes its public keys as a JWKS (a JSON Web Key Set, a list of keys at a fixed address), which a server fetches and caches. No key or token in this course is real, and none leaves the test.

## Check questions

```question
id: audience-why
prompt: Acme Freight's identity provider also issues tokens for its transport management system. Why does the dock server check the audience?
options:
  - Because tokens for other systems are slower
  - Because without it, a token issued for another system, or stolen from one, would also work on the dock server
answer: Because without it, a token issued for another system, or stolen from one, would also work on the dock server
explanation: >-
  The signature only proves that the identity provider issued the token. The audience says which server it was
  issued for. Both checks are needed.
```

```question
id: algorithm-list
prompt: A token's header names the algorithm none, meaning no signature. What does read_token do, and why?
options:
  - Accepts it, because the header says no signature is needed
  - Refuses it, because the server accepts only the algorithms it lists (RS256), whatever the token says about itself
answer: Refuses it, because the server accepts only the algorithms it lists (RS256), whatever the token says about itself
explanation: >-
  The header is written by whoever made the token. A server that let the token choose its own check could be handed
  an unsigned token. ALGORITHMS is the server's own list.
```

```question
id: status-codes
prompt: What is the difference between the 401 and the 403 that the server sends?
options:
  - None, because both mean no
  - 401 says "I do not know who you are, so sign in here"; 403 says "I know who you are, and your token lacks the scope this needs"
answer: 401 says "I do not know who you are, so sign in here"; 403 says "I know who you are, and your token lacks the scope this needs"
explanation: >-
  A client reacts differently: after a 401 it gets a token from the identity provider named in the metadata, after a
  403 it needs a token with more rights, which a person has to grant.
```

```question
id: public-key-why
prompt: In your own words, why is it good that the dock server needs only the identity provider's public key?
answer: >-
  A public key can check signatures but cannot make them. If the dock server is broken into, the attacker gets nothing
  that lets them issue tokens; with a shared secret they could sign tokens for every system that trusts it.
explanation: >-
  Keep the power to issue tokens in one place, the identity provider, and give every other system only the means to
  check them.
```

## Hands-on

`dock.py` and `identity.py` are given. `main.py` gives the names, the constants (`REQUIRED_CLAIMS`, `ALGORITHMS`, `LEEWAY_SECONDS`, `READ_SCOPE`), `Caller`, `DockTokenVerifier`, `make_app` and the test helpers. Write four functions, and read `test_main.py` first:

- `read_token(token, public_key)`: the claims of a token that passes every check, or `None`.
- `to_access_token(token, claims)`: the SDK's `AccessToken`.
- `auth_settings()`: the server as a resource server.
- `make_secured_server(yard)`: the verifier, the settings, the three tools and `whoami`.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/22   # this step's folder: 22 is step 2.2
python main.py
```

It shows a request with no token refused with 401 and told where to sign in, the identity provider that the metadata names, and `whoami` for a signed-in coordinator.

## Recap and next

Only a caller with a valid token from Acme Freight's identity provider, for this server, reaches a tool, and the server knows who it is. But every signed-in caller can still call every tool for either depot. **Next:** step 2.3 checks a scope for each tool, and keeps each caller to the depot in its token.
