# Over HTTP

## Concept

Module 1 builds the dock server and tests it in memory, with the client inside the same program. At Acme Freight the coordinator, the supervisors' web screen and a nightly report all run elsewhere on the customer's network, so the server has to be reached over HTTP. That opens it to everything on the network, and to every web page a supervisor's browser opens. Step 0.2's last finding, "no sign-in", is about who may call; this step deals first with where calls may come from.

## Theory

**Streamable HTTP.** MCP's HTTP transport. A client sends each message as an HTTP POST to one address, here `https://dock.acme-freight.example/mcp`, and the server answers with JSON or with a short stream of server-sent events (messages pushed over one open response). The first message opens a **session**: the server answers with an `Mcp-Session-Id` header, a random id that the client sends with every later message, so the server knows which conversation each one belongs to. `MCPServer.streamable_http_app()` builds the whole thing as an ASGI app (ASGI is the standard way a Python web server calls an application), and `streamable_http_client(url, http_client=...)` is the client side.

**Testing over HTTP with no network.** `httpx2.ASGITransport(app=app)` sends each request straight into the app in the same program. The tests use real HTTP requests, headers and status codes, through no port and no network. `serving(app)` runs the app's start-up first, which starts its session manager, and `mcp_client(transport)` opens an MCP client over it. Both are given.

**DNS rebinding, and the Host header.** DNS, the Domain Name System, turns a name such as `dock.acme-freight.example` into a network address. A web page on another site can make the visitor's browser send requests to a name that the attacker controls, and then point that name at an address inside the customer's network. The browser thinks it is talking to the attacker's site; the request lands on the dock server. This attack is called **DNS rebinding**. The defence is the `Host` header, which every HTTP request carries and which names the server the request is for. The dock server answers only to `dock.acme-freight.example`, with or without a port (`dock.acme-freight.example:8443`), compared without regard to case; any other name gets status 421, "misdirected request". With no settings, the SDK allows only `localhost` and `127.0.0.1`, the names of a server on your own computer. That is safe for a laptop, and it refuses every request on the customer's network, so the server is given its real name.

**The Origin header.** A browser adds an `Origin` header to a request that a web page makes, naming the site the page came from. The only page that may call the dock server is the supervisors' screen, `https://ops.acme-freight.example`. Any other origin gets 403, "forbidden". A program such as the coordinator sends no `Origin`, so this check lets it through; step 2.2 decides who it is. A page in a sandbox sends `Origin: null`, which is not on the list either. This server answers no CORS preflight (the `OPTIONS` request a browser sends first, to ask which other sites may call): the supervisors' screen is served from its own origin, which the list names.

**A limit on size.** A tool call is a few hundred bytes. The app refuses a request over 64 KiB (65,536 bytes; a KiB is 1,024 bytes) with 413, "content too large", before reading it, so nobody can tie the server up with one huge request.

**Its version.** The server here is 1.3.0. Module 2 starts from the listing published as 1.1.0 in step 1.3, whose free bays agents rely on, and adds no tool; its releases count on from step 1.4's 1.2.0.

**Where it listens.** `run_streamable_http_async(host=..., port=...)` starts the server on a network address. At a customer it listens on an address inside the network, behind the customer's own proxy, which handles HTTPS. Course 7, [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship), covers deployment. No step of this course starts a server on a port.

## Check questions

```question
id: why-host
prompt: Why does the dock server refuse a request whose Host header is not dock.acme-freight.example?
options:
  - Because other names are slower
  - Because a web page elsewhere can make a browser send requests under another name to an address inside the network, and the Host header shows it
answer: Because a web page elsewhere can make a browser send requests under another name to an address inside the network, and the Host header shows it
explanation: >-
  That is DNS rebinding. The request reaches the server, but it carries the attacker's name in Host, so checking Host
  against the server's own name stops it with 421.
```

```question
id: no-origin
prompt: The coordinator is a Python program and sends no Origin header. What does the Origin check do with its requests?
options:
  - Refuses them, because every request needs an Origin
  - Lets them through, because Origin is what browsers add; who the program is gets checked by its sign-in in step 2.2
answer: Lets them through, because Origin is what browsers add; who the program is gets checked by its sign-in in step 2.2
explanation: >-
  The Origin check protects against web pages. It says nothing about programs, which is why the server also needs
  access tokens.
```

```question
id: default-localhost
prompt: With no transport security settings, the SDK allows only localhost and 127.0.0.1. Why does the dock server set its own?
options:
  - Because the default is unsafe
  - Because the default refuses every request that arrives under the server's real name on the customer's network
answer: Because the default refuses every request that arrives under the server's real name on the customer's network
explanation: >-
  The default fits a server on your own computer. On the network the Host header is dock.acme-freight.example, so the
  server lists that name, and only that name.
```

```question
id: session-not-sign-in
prompt: In your own words, why is the Mcp-Session-Id not a way of knowing who is calling?
answer: >-
  The server hands a new session id to anyone who opens a connection. It only ties messages to one conversation; it
  proves nothing about the caller. Who the caller is, and what it may do, comes from an access token.
explanation: >-
  A session is bookkeeping, not identity. Step 2.2 adds the identity.
```

## Hands-on

`dock.py` is given: Module 1's server in one file. `main.py` gives the names (`PUBLIC_HOST`, `OPS_ORIGIN`, `MCP_PATH`), `MAX_BODY_BYTES`, `make_dock_server`, and the test helpers `serving` and `mcp_client`. Write two functions, and read `test_main.py` first:

- `security_settings(host, origins)`: DNS rebinding protection on, one host and the given origins.
- `make_http_app(server, host, origins)`: the Streamable HTTP app at `/mcp`, with those settings and the size limit.

Press **Run tests**. Red at the start is normal; two tests of the given names pass from the start.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/20   # this step's folder: 20 is step 2.1
python main.py
```

It calls a tool over HTTP, in-process, and shows a request under another name refused with 421.

## Recap and next

The dock server is reachable over HTTP, under its own name only, from the supervisors' screen or from programs, with a limit on what one request can carry. Anything that reaches it can still call every tool. **Next:** step 2.2 lets in only callers with a valid access token from Acme Freight's identity provider.
