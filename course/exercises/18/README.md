# The listing is a contract

## Concept

Steps 1.1 to 1.4 build the dock server tool by tool, and each step changes its listing: a new tool, a new output schema, a cursor, new annotations. Each change was right. But other people's agents use this server, and the depot supervisors' client, a nightly report and the coordinator of Module 7 were all written against a version of the listing. An agent does not read release notes. When `bay_plan` stops returning `free_bays`, the agent that read it does not fail loudly: it tells the supervisor there are no free bays.

The listing is the server's **contract**: the promise every client depends on. This step makes the contract something a test checks.

## Theory

**What a client depends on.** For each tool: its name, its description (the model reads it), its input schema, its output schema and its annotations. `snapshot(tools)` keeps exactly those, so two snapshots can be compared as plain dictionaries. `listing-1.2.0.json` is the snapshot of the version in use today, saved when it was released, the way a team keeps one per release.

**Breaking or not.** A change **breaks** a client when something that worked before stops working:

| Change | Breaks a client? | Why |
|---|---|---|
| A tool removed | Yes | A call to it fails |
| A parameter removed | Yes | A call that sends it no longer means the same, or is dropped |
| A new required argument, or an optional one made required | Yes | Calls without it fail the schema |
| A parameter's type changed (integer to string, or to integer-or-null) | Yes | Values that were valid are not, or a client gets a value it never handled |
| An enum value (one of a fixed list of allowed values) removed | Yes | A value that worked is refused |
| A read-only tool no longer read-only | Yes | A client that ran it without asking now changes things without asking |
| An output field removed | Yes | A client reads a field that is not there |
| A new tool, a new optional parameter, a new output field, a wider enum, a new description | No | Old calls and old readings still work |

The read-only rule matters most here: a client, or a reviewer's permission table, may let read tools run freely and stop everything else for approval. A tool that stops being read-only behind that table's back defeats it.

**Versions that say what changed.** **Semantic versioning** writes a version as major.minor.patch. A breaking change needs a new **major** version (1.2.0 to 2.0.0), so clients know to check before they upgrade. An addition needs a **minor** one (1.3.0). Anything else is a **patch** (1.2.1). `required_bump` works out the least that a change needs, and `bumped` gives the version.

**What the check finds.** Today's server says it is version 1.3.0: it adds a cursor to `bay_plan`, so it looks like a minor release. The comparison finds more. `bay_plan` returns a `BookingPage` and no longer returns `free_bays`, which 1.2.0 promised. That is a breaking change, so the release needs 2.0.0, or the field has to come back. Run in CI on every pull request, this check stops the release before an agent tells a supervisor that the Midlands hub is full.

**Where it sits.** Course 2's [step 7.2](https://github.com/IcodeNet/icode-course-fde-models/blob/main/course/exercises/72/README.md) holds every adapter to one contract written as tests. This is the other direction: a server's promise to clients it cannot see, checked against the last published listing.

## Check questions

```question
id: breaking-or-not
prompt: The team adds an optional argument shift to bay_plan, and a new tool due_before. Which release does it need?
options:
  - Major, because the listing changed
  - Minor, because both are additions and every old call still works
  - Patch, because nothing was removed
answer: Minor, because both are additions and every old call still works
explanation: >-
  An optional argument and a new tool add to the contract without breaking it. A patch is for changes that add
  nothing, such as a clearer description.
```

```question
id: optional-to-required
prompt: propose_move's bay argument becomes required where it was optional. Why is that breaking?
options:
  - It is not, because the argument already existed
  - Calls that left it out were valid and now fail the schema
answer: Calls that left it out were valid and now fail the schema
explanation: >-
  What matters is whether calls that worked still work. A client written against the old listing may never send the
  argument.
```

```question
id: read-only-break
prompt: Why is "bay_plan is no longer read-only" a breaking change when every call still succeeds?
options:
  - Because annotations are part of the input schema
  - Because clients and reviews let read-only tools run without approval, so the tool would now change things with nobody asked
answer: Because clients and reviews let read-only tools run without approval, so the tool would now change things with nobody asked
explanation: >-
  A permission table sorts tools into read, draft and act by what they say about themselves. A tool that changes tier
  silently breaks the promise that the table rests on.
```

```question
id: silent-break
prompt: In your own words, why is a removed output field worse for an agent than a removed tool?
answer: >-
  A removed tool makes the call fail, so someone sees an error. A removed field lets the call succeed, and the agent
  carries on without the data, telling the person something wrong, such as that there are no free bays.
explanation: >-
  Silent breaks are the ones a contract check exists for: they pass every test that only looks at whether a call
  succeeds.
```

## Hands-on

`dock_server.py` is today's server, and `listing-1.2.0.json` is the published listing, both given. `main.py` gives `HINTS`, the helpers `_kind`, `_values` and `bumped`, and `current_listing` and `published`. Write three functions, and read `test_main.py` first:

- `snapshot(tools)`: what a client depends on, by tool name.
- `breaking_changes(old, new)`: every change that breaks a client, in a fixed order, in words a release note can use.
- `required_bump(old, new)`: major, minor or patch.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/18   # this step's folder: 18 is step 1.5
python main.py
```

It prints the version the server claims, the breaking change it holds, and the version the release needs.

## Recap and next

The listing is now a contract with a test: a snapshot per release, a list of every change that would break a client, and a version that says so. **Next:** the recap of Module 1. Then Module 2 makes the server reachable over HTTP, only by callers who have signed in, each with its own scopes and its own depot.
