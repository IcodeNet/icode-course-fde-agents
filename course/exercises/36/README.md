# An MCP client that signs in

## Concept

Steps 3.2 and 3.3 get tokens with plain HTTP requests. The coordinator's tools, though, are MCP servers: the dock server of Module 2 and the tracker's MCP server. Step 2.2's server answers a request with no token with 401 and points to its **protected resource metadata**, the document that says where to sign in. Nothing reads it yet. And a client that signs in once and sends the same token everywhere would send the dock server's token to the tracker, or a server's metadata could lead the client to give its secret to someone else.

This step makes the coordinator an MCP client that reads each server's metadata and checks it before it trusts the server, and signs in with the MCP SDK's own OAuth support: one token per server, from Acme Freight's identity provider only.

## Theory

**Discovery, in two hops.** A client that knows only a server's address finds out how to sign in from the server itself, as the [MCP specification's authorization section](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) describes:

1. Call the server with no token. It answers 401 with `WWW-Authenticate: Bearer resource_metadata="https://dock.acme-freight.example/.well-known/oauth-protected-resource/mcp"`.
2. Read that document ([RFC 9728](https://www.rfc-editor.org/info/rfc9728/)). It gives the server's own address (`resource`), the identity providers it accepts tokens from (`authorization_servers`) and the scopes it offers (`scopes_supported`).

`discover` makes those two requests and returns what the document says. It sends no token and asks the identity provider nothing. It reads the document only from the server's own host: the header comes from the server, and a client that fetched whatever address it named could be made to read an internal one, such as a cloud machine's own metadata service at `169.254.169.254` (a request forgery, made by the server through the client). The MCP specification and [RFC 9728](https://www.rfc-editor.org/info/rfc9728/) put the document under the server's own `/.well-known/` path, so this course refuses any other host. A document that cannot be read, or that lacks `resource` or `authorization_servers`, is a `SignInProblem` too.

**A preflight check, before the first sign-in.** A forward deployed engineer runs this at the customer before the agent goes live, and `ask_all` runs it for every server it is about to call, before the first sign-in: any problem raises `SignInProblem` and nothing is sent to any server or identity provider. The check is a snapshot: the SDK reads the metadata again when it signs in, a moment later, and a server could change in between. That is why the SDK's own pin to Acme Freight's identity provider stays on behind it. `preflight` lists what is not as expected: metadata for another address, a list of identity providers that does not include Acme Freight's, or a scope the job needs that the server does not offer. A server that sends clients to `https://login.other.example` is a configuration mistake at best and an attack at worst: a client that followed it would send its client secret there. A list that names Acme Freight's identity provider and another one as well passes the check, because the SDK's pin, below, sends the secret only to Acme Freight's.

**The SDK's sign-in.** The MCP Python SDK's `mcp.client.oauth` package does the OAuth work for a client. For a program that signs in as itself, `ClientCredentialsAuth` does step 3.2's job inside every HTTP request: it reads the server's metadata, finds the token endpoint from the identity provider's metadata, asks for a token with the client credentials grant, keeps it, and adds it to each request. `make_auth` sets it up for one server:

- `issuer=ISSUER`: the identity provider the coordinator is registered with. The SDK sends the secret to that one only, **whatever a server's metadata says**, a second guard behind the preflight check. `tests/test_sdk.py` checks it with a server that names another identity provider; this step's test checks that the preflight stops such a server first.
- `scopes=SCOPES[server_url]`: the least the jobs need from that server (step 3.1).
- the server's own address, which the SDK sends as `resource`, so the token's audience is that server alone.

`ClientCredentialsAuth` is an `httpx2` authentication object, so the client passes it to the HTTP client that the MCP connection uses (`connect`).

**A token per server.** `ask_all` makes one `make_auth` and one connection per server, the first time that server is called, and keeps it for later calls. Each server therefore gets its own token, for its own audience, asked for once. The tests check that each server received only its own tokens, and that the identity provider issued exactly one per server. The SDK also pins each sign-in to one server: an auth made for the dock server refuses to send its token to any other address, which `tests/test_sdk.py` checks.

**What this course leaves out.** A person who signs in to an MCP client does it in a browser, with the **authorization code** grant: `BrowserAuth` and `UserAuth` in the same package. The coordinator acts for people by token exchange (step 3.3) instead, after they sign in to the supervisors' chat, so this course needs no browser.

## Check questions

```question
id: metadata-first
prompt: How does the coordinator find out where to sign in for the tracker's MCP server?
options:
  - It is told in the system prompt
  - It calls the server with no token, and the 401 points to the server's protected resource metadata, which names the identity provider
  - It tries every identity provider it knows
answer: It calls the server with no token, and the 401 points to the server's protected resource metadata, which names the identity provider
explanation: >-
  The server publishes how to reach it. The client reads that, and checks it against what it expects before it
  sends anything secret.
```

```question
id: pinned-issuer
prompt: A server's metadata names https://login.other.example. Where does the SDK send the coordinator's client secret?
options:
  - To login.other.example, because the server asked
  - Only to Acme Freight's identity provider, the issuer it was set up with, so nothing goes to the other one
  - To both, to be sure
answer: Only to Acme Freight's identity provider, the issuer it was set up with, so nothing goes to the other one
explanation: >-
  ClientCredentialsAuth is given the issuer the client is registered with. A server can say where it accepts
  tokens from; it cannot choose where the client sends its secret. In ask_all, the preflight check finds the
  mismatch first and stops before any sign-in.
```

```question
id: per-server
prompt: Why does each server get its own token instead of one token for both?
options:
  - Because each token's audience is one server, so a stolen dock token is useless at the tracker, and each server checks that the token is its own
  - Because tokens can only be used once
  - Because the SDK cannot keep two tokens
answer: Because each token's audience is one server, so a stolen dock token is useless at the tracker, and each server checks that the token is its own
explanation: >-
  One token for everything is one token whose theft opens everything. A token per server, with the least scopes
  each needs, limits what any one leak can do.
```

```question
id: preflight-when
prompt: In your own words, why run a preflight check of each server's metadata before the agent goes live?
answer: >-
  A wrong address, a wrong identity provider or a missing scope is a configuration mistake that otherwise shows up
  as a failed call in production, or worse, as a client sending its secret somewhere unexpected. Checking at
  start-up turns each into a clear message before any token is asked for.
explanation: >-
  The sign-in depends on several systems agreeing. A check that reads what each one says, and compares it with the
  plan, finds the disagreement early.
```

## Hands-on

`idp.py` and `servers.py` (the dock and tracker MCP servers, secured as in step 2.2) are given. `main.py` gives the names, `Discovered`, `SignInProblem`, `connect`, `network` and `running`. Write four functions, and read `test_main.py` first:

- `discover(http, server_url)`: the two hops of discovery.
- `preflight(found, server_url, needed)`: what is not as expected.
- `make_auth(server_url, secret, factory)`: the SDK's client credentials sign-in for one server.
- `ask_all(secret, factory, calls)`: a preflight of every server, then each tool call through its own server's sign-in.

Mistakes the tests catch: discovery that sends a token, metadata fetched from another host, a crash on metadata that cannot be read, a preflight that trusts any identity provider, a preflight that `ask_all` skips, one sign-in for every server, and asking a server for scopes it does not need.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/36   # this step's folder: 36 is step 3.4
python main.py
```

It shows each server's identity provider with no problems found, `whoami` on both servers, and two tokens issued, one for each.

## Recap and next

The coordinator reads each server's metadata, checks it, and signs in with the SDK: one token per server, from one trusted identity provider, sent only where it belongs. **Next:** the recap of Module 3.
