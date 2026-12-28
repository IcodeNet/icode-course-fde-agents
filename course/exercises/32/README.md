# Tokens from the identity provider

## Concept

Step 3.1 decides that the coordinator's scheduled jobs use its own identity, the service account `acme-coordinator`. It does not say how the coordinator proves it is `acme-coordinator`. Until now every token was made in a test. At the customer, the coordinator has to ask Acme Freight's identity provider for one, keep it while it is good, and get a new one when it runs out or is withdrawn. The quick version puts the coordinator's secret in a config file, asks for a new token before every request, and logs the token when a call fails. Each of those is a finding.

## Theory

**The client credentials grant.** OAuth calls each way of getting a token a **grant**. A program that signs in as itself uses the **client credentials grant** ([RFC 6749, section 4.4](https://www.rfc-editor.org/rfc/rfc6749#section-4.4)): it sends its **client id** and **client secret** (a password for a program, issued by the identity provider when the program is registered) to the identity provider's **token endpoint**, and gets an access token back. No person and no browser are involved. `fetch_token` sends:

| Part of the request | What it holds |
|---|---|
| `POST https://login.acme-freight.example/token` | The token endpoint, from the identity provider's metadata |
| `Authorization: Basic ...` | The client id and secret, as HTTP Basic sends them ("client_secret_basic"), and nowhere else: [RFC 6749, section 2.3](https://www.rfc-editor.org/rfc/rfc6749#section-2.3) allows one way per request, so this identity provider refuses a secret sent in the header and the form with `invalid_request` |
| `grant_type=client_credentials` | Which grant this is |
| `resource=https://tracker.acme-freight.example` | The system the token is for: it becomes the token's audience ([RFC 8707](https://www.rfc-editor.org/rfc/rfc8707)) |
| `scope=tracker:read` | The rights it asks for, no more than the job needs (step 3.1) |

The answer holds `access_token`, `expires_in` (seconds) and the `scope` granted. A refusal holds an error code such as `invalid_client` (wrong id or secret) or `invalid_scope` (a right this program may not have). `fetch_token` puts that code in its error, and never the secret or the answer's text. A refusal that is not a JSON object naming a code, such as a proxy's HTML page for a 502 (bad gateway), gives "no reason": the given `error_of` reads the code safely.

**Encoding the id and secret.** RFC 6749 asks for the client id and secret to be form-encoded before they go into the Basic header. `httpx2.BasicAuth` does not do that. That is safe here because the id and a secret from `secrets.token_urlsafe` hold only letters, digits, `-` and `_`, which form-encoding leaves as they are; a secret with other characters needs `urllib.parse.quote(value, safe="")` first.

**The secret lives in the environment.** `client_secret` reads it from `ACME_COORDINATOR_CLIENT_SECRET`, an environment variable that the customer's secret store fills when the program starts, as course 1 does with settings. It is never in a file in the repository and never in a log. It comes back as Pydantic's `SecretStr`, which prints as `**********`, so a stray `print` or log line shows nothing. In the tests, each secret is made with `secrets.token_urlsafe` when the test runs, so no secret is written anywhere.

**Keep the token, with a margin.** A token is good for five minutes here. Asking for a new one before every request doubles the requests and puts load on the identity provider; keeping one past its expiry gets every request refused. `still_good` keeps the token until 60 seconds before it expires (`MARGIN_SECONDS`), so no request leaves with a token that dies on the way, and a clock that is a little off does not matter. A token that lives less than the margin is never still good, so every call would fetch a new one; a team whose identity provider issues such short tokens sets a smaller margin. The given `TokenSource` uses `still_good` and `fetch_token` to hand out the current token, and holds a lock, so calls made at the same time wait for one fetch instead of each asking the identity provider.

**One retry on 401.** A token can stop working before it expires: the identity provider can withdraw it, or the system can have rotated its keys. The system then answers **401** (unauthorized). `call` forgets the token it sent, gets a new one, and tries once more. It names the token it forgets, so a late 401 for an old token cannot throw away a new one that another call has fetched meanwhile. A second 401 is returned as it is: it means the problem is not the token, and a loop that asks for token after token would hammer both systems. Any other refusal, such as a 403 (a missing scope) or a 500, is returned at once: a new token cannot fix it. And `call` sends the token only to the system it is for: a URL elsewhere raises `WrongSystem` before any token is fetched.

**Never logged.** The only log line is "Got a token for <system>, valid for <seconds> s". A test runs the whole flow, a withdrawn token and a retry included, with every logger at its most detailed level, and checks that neither the secret nor any token appears: not the withdrawn token, and not the one that replaced it.

**Tokens in this course.** `idp.py` is a pretend identity provider, served in-process: an RSA key made in memory when it is imported, and two endpoints, its metadata and its token endpoint. `tracker_api.py` is a pretend lorry tracker that checks each token's type, signature, issuer, audience, expiry and scope, as step 2.2's server does. Every token's header says `"typ": "at+jwt"`, the type [RFC 9068](https://www.rfc-editor.org/rfc/rfc9068) gives an access token, and the given servers refuse a token without it, so another kind of token, such as the ID token that says who signed in to an app, cannot be used as an access token. They also refuse a token with no expiry: PyJWT checks `exp` only when it is there, so the servers require it, as step 2.2's verifier does. No secret, key or token here is real, and none leaves the test.

## Check questions

```question
id: where-secret
prompt: Where does the coordinator's client secret live?
options:
  - In a settings file in the repository, so every developer has it
  - In an environment variable that the customer's secret store fills, read into a SecretStr
  - In the system prompt, so the model can sign in
answer: In an environment variable that the customer's secret store fills, read into a SecretStr
explanation: >-
  A secret in a repository is a secret everyone with the repository holds, for ever. The environment keeps it out of
  files, and SecretStr keeps it out of logs and printed values.
```

```question
id: margin
prompt: Why does still_good give up on a token 60 seconds before it expires?
options:
  - Because tokens get slower as they age
  - So that no request leaves with a token that expires on the way, even if the two clocks differ a little
  - Because the identity provider asks for it
answer: So that no request leaves with a token that expires on the way, even if the two clocks differ a little
explanation: >-
  A token checked as good at 11:59:59 can be refused at 12:00:01. Renewing a little early costs one request and
  saves a failed one.
```

```question
id: one-retry
prompt: The tracker answers 401, the coordinator gets a new token, and the tracker answers 401 again. What should happen next?
options:
  - Get another token and try again until it works
  - Return the 401, because the problem is not the token, and retrying would hammer both systems
  - Retry with the old token
answer: Return the 401, because the problem is not the token, and retrying would hammer both systems
explanation: >-
  A withdrawn token is fixed by one new token. A second refusal means something else is wrong, such as a missing
  scope, and a person has to look.
```

```question
id: why-cache
prompt: In your own words, why not ask the identity provider for a new token before every request?
answer: >-
  It doubles the number of requests, slows every call, and puts the identity provider, which every system at the
  customer depends on, under load that grows with the agent's work. A token is made to be used until shortly
  before it expires.
explanation: >-
  The identity provider is shared infrastructure. A well-behaved client keeps its token and asks again only near
  the expiry or after a 401.
```

## Hands-on

`idp.py` and `tracker_api.py` are given. `main.py` gives the names, `CachedToken`, the errors, `error_of`, `TokenSource` and `in_process`. Write four functions, and read `test_main.py` first:

- `client_secret(environ)`: the secret, from the environment, as a `SecretStr`.
- `fetch_token(http, secret, resource, scopes, now)`: a token by the client credentials grant.
- `still_good(token, now)`: whether to keep a token.
- `call(http, source, url)`: a request with the token, and one retry on 401.

Mistakes the tests catch: the secret in the form, in the form as well as the header, or in an error; a crash on an error reply that is not JSON; a crash on a 200 with no token in it; no margin before the expiry, no retry on 401, a retry on an answer a new token cannot fix (a 403 or a 500), a retry that never stops, a token sent to another system, and a token in a log line.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/32   # this step's folder: 32 is step 3.2
python main.py
```

It shows the late lorries, a second call with the same token, a withdrawn token replaced once, two token requests in all, and the secret printed as stars.

## Recap and next

The coordinator signs in as itself with a secret that lives only in the environment, keeps its token, and recovers from a withdrawn one with one retry. **Next:** step 3.3 handles the jobs that act for a person: the supervisor's token in, a narrower token for one system out.
