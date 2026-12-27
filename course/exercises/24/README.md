# Scopes per tool, one depot per caller

## Concept

Step 2.2 lets in only callers with a valid token that holds `dock:read`. After that, every caller can call every tool, for either depot. The supervisors' web screen, which only shows the plan, can propose moves. The North West coordinator can read every Midlands booking, which is step 0.2's "every depot" finding again, now behind a sign-in. Step 0.1's access map decides who may do what; this step makes the server enforce it, one tool at a time.

## Theory

**Two questions for every call.**

1. **May this caller do this kind of thing?** Each tool names the scope it needs. `bay_plan` and `free_bays` need `dock:read`; `propose_move` needs `dock:propose`. Read and draft are different tiers, so they are different scopes. A caller with only `dock:read` gets a message that names the missing scope and what it allows, and says whom to ask.
2. **For this depot?** Acme Freight's tokens carry a `depot` claim. The `depot` argument comes from the model, and the model can be wrong or be talked into anything; the `depot` claim comes from the identity provider. The tool checks the first against the second. A token with no `depot` claim is for no depot, not for every depot: a missing claim never means more rights.

The order matters. `propose_move` checks the scope, then the depot of the booking (from its id: `BK-MID-004` is at `DEP-MID`), and only then looks at the yard. A North West caller who asks for `BK-MID-099` gets "Your sign-in is for DEP-NW only", not "No booking BK-MID-099 today". Otherwise the error messages themselves would tell a caller which Midlands bookings exist.

**Why each tool checks, behind the SDK's check.** `AuthSettings(required_scopes=["dock:read"])` already refuses a token without `dock:read`. Each read tool still checks it itself. The settings can change, a tool can be moved to another server, and a test can call a tool in memory with no HTTP at all. A check that lives in the tool goes wherever the tool goes. This is called **defence in depth**: more than one layer, so that one mistake does not open everything.

**Who the caller is, inside a tool.** `get_access_token()` returns the `AccessToken` that step 2.2's verifier made for the request that is running, or `None`. `current_caller()` turns it into a `Caller`. With no token it raises "Sign in first.", which a tool called in memory, without the HTTP layer, shows. A test checks that every tool does.

**Who asked.** Each proposal records the client that made it (`proposed_by`), from the token and never from an argument. Module 4, coming soon (see the [course plan](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/docs/course-plan.md)), shows it to the supervisor who approves, and step 2.4 writes it to the audit trail.

**Testing behind the SDK.** Over HTTP, the SDK stops a token without `dock:read` before any tool runs, so a test cannot reach the tool's own check that way. The tests also call the server in memory, with the caller set by hand in `auth_context_var`, the place where the SDK's middleware puts it, so the check in the tool is tested too.

**A choice: a tool error, not a 403.** The MCP specification describes a 403 with `error="insufficient_scope"` for a token that lacks a scope, which tells a client to ask the person for more rights and try again (a "step-up"). This server answers a missing `dock:propose` with a tool error instead: the coordinator cannot get more rights by itself, the model reads the message and tells the supervisor, and the session stays open. The SDK's 403 still guards `dock:read`, which every call needs.

**`whoami` is kept.** Step 2.2 adds `whoami`; removing it would break a client that uses it, which by step 1.5's rule needs 2.0.0. So it stays, with no check beyond the sign-in.

**What this does not change.** Every caller still sees every tool in the listing; a tool it may not use refuses with a clear message. Hiding tools per caller is possible and makes the listing differ between callers, so step 1.5's contract check would need a listing per scope. This course keeps one listing and refuses clearly.

## Check questions

```question
id: claim-not-argument
prompt: The model calls bay_plan with depot DEP-MID for a coordinator whose token says DEP-NW. Which one decides?
options:
  - The argument, because the model knows what the supervisor asked for
  - The token's depot claim, because it comes from the identity provider and the argument comes from the model
answer: The token's depot claim, because it comes from the identity provider and the argument comes from the model
explanation: >-
  An argument can be wrong, or the result of text that tricked the model. The claim is signed. The tool refuses a
  depot that is not the caller's.
```

```question
id: missing-claim
prompt: A nightly report's token has dock:read and no depot claim. What may it read?
options:
  - Every depot, because no depot is named
  - No depot, because a missing claim never means more rights
answer: No depot, because a missing claim never means more rights
explanation: >-
  If the report needs both depots, the identity provider has to say so in its token. The server never fills a gap in
  a token with more access.
```

```question
id: order-of-checks
prompt: Why does propose_move check the booking's depot before it looks the booking up?
options:
  - Because it is faster
  - Because otherwise "No booking BK-MID-099" against a real booking's answer would tell a North West caller which Midlands bookings exist
answer: Because otherwise "No booking BK-MID-099" against a real booking's answer would tell a North West caller which Midlands bookings exist
explanation: >-
  Different errors for things the caller may not see leak what is there. Refuse on the depot first, and every
  Midlands booking id gets the same answer.
```

```question
id: defence-in-depth
prompt: In your own words, why does bay_plan check dock:read when the SDK already refuses tokens without it?
answer: >-
  The SDK's check depends on the server's settings and on the request coming over HTTP. The tool's own check goes
  wherever the tool goes, so a change to the settings, a move to another server or a call in memory does not open it.
explanation: >-
  Put the rule next to what it protects, and keep the outer check as a second layer.
```

## Hands-on

`dock.py`, `identity.py` and `signin.py` (step 2.2's sign-in) are given. `main.py` gives `SCOPES`, `ASK_IT`, `DEPOT_OF` and `Caller`. Write four functions, and read `test_main.py` first:

- `current_caller()`: the caller of the running tool, from `get_access_token()`.
- `require_scope(caller, scope)`: a clear refusal for a missing scope.
- `require_depot(caller, depot)`: a clear refusal for another depot, or for none.
- `make_dock_server(yard)`: the three tools, each checking the caller before anything else.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/24   # this step's folder: 24 is step 2.3
python main.py
```

It shows a North West coordinator reading its own depot and refused for the Midlands, and the supervisors' screen refused a proposal.

## Recap and next

Each tool asks the token two questions, whether the caller holds the tool's scope and whether the depot is the caller's own, and answers with a message that names what is missing. Each proposal says who asked for it. Nobody can yet see what was asked, refused or done, and one caller can still call as fast as it likes. **Next:** step 2.4 writes an audit line for every call, refusals included, and limits each caller's rate.
