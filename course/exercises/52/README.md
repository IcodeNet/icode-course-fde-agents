# Your tools and your server

## Concept

Step 5.1's coordinator runs Claude Code's loop with no tools, so all it can do is talk. The late lorry needs two systems: the telematics feed, which knows where the lorry is, and the dock server of Modules 1 to 4, which knows the bays and takes proposals. This step gives the coordinator both, the Agent SDK way: a tool of our own that runs inside our program, and the depot's MCP server, each under the name the model sees it by, with only the read and draft tools allowed.

## Theory

**Two kinds of server.** The Agent SDK reaches tools through MCP servers. [LangChain lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md) starts a server as a child process over stdio; the SDK can do that too, and two more:

| Kind | Config | Where it runs | Used here for |
|---|---|---|---|
| In-process | `{"type": "sdk", ...}`, from `create_sdk_mcp_server` | Inside our program | The telematics tool, and the dock server in tests |
| Remote | `{"type": "http", "url": ..., "headers": ...}` | On the customer's network | The dock server at a customer |
| Child process | `{"command": ..., "args": [...]}` | A program Claude Code starts | Not used here |

**A tool of our own.** `@tool(name, description, input_schema, annotations)` turns an async function into a tool, and `create_sdk_mcp_server("telematics", "1.0.0", tools=[...])` wraps it in an MCP server that runs inside our program. The function gets the arguments as a dict and returns MCP content, `{"content": [{"type": "text", "text": ...}]}`, with `"is_error": True` for a failure the model should read. Everything Module 1 taught still holds: a narrow tool, a typed argument (a JSON Schema `pattern` for the vehicle id), honest annotations (read-only), and a result that leaves the driver out. The SDK checks the arguments against the schema before the function runs, so `acme 104` never reaches it and the model is told why.

**The depot's server, unchanged.** The SDK also takes an MCP server we built ourselves. `in_process(server)` (given in `dock_server.py`) hands it step 4.1's dock server, with its scopes, its depot check and its audit trail. In this step the server runs in our program and trusts the caller our program sets, as Module 4's tests do. One limit: the SDK does not forward requests that a server sends to the client, such as step 4.3's elicitation form, so a server that asks a person something must be reached over HTTP.

**Names.** The model and the options name a tool on an MCP server `mcp__<server>__<tool>`, where `<server>` is the server's key in `mcp_servers`, not its own name: the dock server is `acme-dock`, its key is `dock`, and its tool is `mcp__dock__propose_move`. `allowed_tools` and `disallowed_tools` use the same names.

**Allowed, and not even seen.** The coordinator's token holds `dock:read` and `dock:propose` (step 0.1's access map), so `allowed_tools` lists the read tools and `propose_move`, and nothing else. `waiting` and `decide` are supervisors' tools, so `disallowed_tools` removes them from what the model sees: it cannot call a tool it is never shown. With `permission_mode="dontAsk"` a tool outside both lists is refused without asking. None of this replaces the server's own rule. A test gives the options `decide` by mistake: the call reaches the server, which refuses it, because the coordinator's token has no `dock:approve`, and writes the refusal in its audit trail. The options keep the model away from the tool; the server decides who may use it.

**At a customer: a remote server and a token.** There the dock server is the one on the customer's network that Module 2 secures, and Claude Code calls it over HTTP with the coordinator's own access token in a header: the token Module 3 gets from the identity provider (coming soon, see the [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md)), never a supervisor's token passed through. Where that token travels matters. The SDK hands `mcp_servers` to Claude Code on its command line, as JSON, when it is a dict, and on most systems other users of the same computer can read a running program's command line. When `mcp_servers` is a path, the command line holds only the path. So `remote_dock_config` writes the config to a new file that only its owner can read (mode `0o600`), which then takes the place of `mcp.json`, so that nobody who had an old `mcp.json` open can read the token; and the options take `mcp_servers=str(path)`. And `describe`, what a log says about the set-up, names each server and its type and never a header. The SDK also takes `mcp_servers` as a string holding the JSON itself, headers and token included. It passes such a string to Claude Code's command line as it is, just like a dict, so never use one for a real token; and for such a string `describe` writes only that the servers are given inline, and hides the rest.

**Owner-only is a POSIX promise.** Mode `0o600` is a POSIX file mode, which Linux and macOS keep. Windows ignores it: there the new file gets the access rules (the ACL, access control list) of the folder it is in, and `remote_dock_config` sets none of its own. So on Windows keep `mcp.json` in a folder only the agent's account can read, such as one under that account's own profile. The two tests of the mode are skipped on Windows for the same reason.

## Check questions

```question
id: full-name
prompt: >-
  The options give the dock server the key dock in mcp_servers, and the server's own name is acme-dock. What does
  allowed_tools need, to allow its propose_move tool?
options:
  - propose_move
  - mcp__acme-dock__propose_move
  - mcp__dock__propose_move
answer: mcp__dock__propose_move
explanation: >-
  The middle part is the server's key in mcp_servers, not the name the server gives itself.
```

```question
id: disallowed-and-server
prompt: decide is in disallowed_tools. Why does the dock server still check dock:approve?
options:
  - It does not need to; the options already stop the model
  - Because the options protect only this agent, and the server must hold the rule for every caller, and for options written wrongly
  - Because disallowed_tools only works with the dontAsk permission mode
answer: Because the options protect only this agent, and the server must hold the rule for every caller, and for options written wrongly
explanation: >-
  The test that allows decide by mistake shows it: the call reaches the server, which refuses it and audits the
  refusal. This is Module 4's rule, approval in the server.
```

```question
id: schema-checks
prompt: The model calls lorry_eta with vehicle "acme 104". What happens?
options:
  - The function runs and returns "No lorry acme 104 on the feed"
  - The SDK checks the arguments against the input schema, refuses them before the function runs, and the model is told why
  - Claude Code changes the id to ACME-104
answer: The SDK checks the arguments against the input schema, refuses them before the function runs, and the model is told why
explanation: >-
  A typed argument carries the rule, as in step 1.1. The function only ever sees an id of the right shape.
```

```question
id: token-on-the-command-line
prompt: Why is the remote dock server's config written to a file only its owner can read, rather than passed as a dict?
options:
  - A dict cannot hold headers
  - A dict of servers reaches Claude Code on its command line, which other users of the computer can often read; a file path keeps the token off it
  - Files are faster to read than dicts
answer: A dict of servers reaches Claude Code on its command line, which other users of the computer can often read; a file path keeps the token off it
explanation: >-
  A secret belongs where only its owner can read it: not in a command line, not in a log line, not in a file anyone
  can open.
```

## Hands-on

`replay.py` and `sessions.json` (three recorded sessions), `telematics.py` (the recorded feed), and step 4.1's dock server in `dock_server.py`, with `dock.py`, `access.py` and `audit.py`, are given. Write five functions in `main.py`, and read `test_main.py` first:

- `make_telematics_server(feed)`: `lorry_eta` with `@tool`, in an in-process server.
- `full_name(server, tool_name)`: the name the model sees.
- `coordinator_options(dock, feed)`: step 5.1's options, both servers, the allowed and the disallowed tools.
- `remote_dock_config(folder, url, token)`: the remote server's config in a file only its owner can read.
- `describe(options)`: the set-up as a log may show it.

Mistakes the tests catch: the server's own name in a tool's name, the driver in a result, a supervisors' tool left in view, a token file others can read, a token file left behind when the write fails, and a token in the log, from a dict of servers or from a string of JSON.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/52   # this step's folder: 52 is step 5.2
python main.py
```

It prints the set-up as a log shows it, the three tools the model calls, the result with BK-MID-004 still at its bay, and the dock server's two audit lines.

## Recap and next

The coordinator reaches the telematics feed through a tool of its own and the dock server through MCP, sees only the tools its token may use, and keeps the remote server's token off the command line and out of the logs. **Next:** step 5.3 decides in code what the agent may do, with a permission callback and hooks, and writes the agent's own audit line for every tool call.
