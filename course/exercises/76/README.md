# Tested end to end, and handed over

## Concept

Step 7.3's tests show that each part of the coordinator does its job on a handful of sessions. The customer asked a different question in step 7.1: on the mornings that matter, does it meet the seven criteria? A handful of tests cannot answer that, and nothing yet checks that the audit trail shows every call each run made, which is what the customer's auditors will read.

This step tests the coordinator **end to end**: 30 recorded runs, each measured against what its case expects, the audit trail checked against what each run did, and step 7.1's criteria counted over the set. Then it writes the **handover**: the document the customer's team keeps when the delivery team leaves.

## Theory

**Cases and recorded outputs, in course 5's shape.** The regression set is two JSON Lines files, one object per line, in the shape that the gate of [course 5](https://github.com/IcodeNet/icode-course-fde-evals) reads from every system it checks, as [its plan](https://github.com/IcodeNet/icode-course-fde-evals/blob/main/docs/course-plan.md) sets out:

- `cases.jsonl`: one **case** per line: its `id` (`DC-001` to `DC-030`), the `input` (the request, the depot, and what the supervisor does: approve, reject, no answer, or not yet), what is `expected` (the outcome, the booking and bay, and the tools in order), its `tags` (the slices of step 7.1) and who labelled it, here a depot supervisor.
- `outputs.jsonl`: one **recorded output** per case, for one commit of the coordinator: its `outcome`, its `fields`, every `tool_calls` entry in order, `schema_valid`, `error`, the reply's `text`, the `usage` in tokens and the `latency_ms`, with a `trace_id` to find the run in the logs.

Outcomes are this system's own: `proposed`, `approved`, `rejected`, `escalated` and `no_change`. The `fields` are what the metrics compare: the booking and bay proposed, the bookings that `moved`, and the run's `audit_findings`.

**An adapter measures each run.** In course 5's plan, the gate reads many systems, each through an **adapter**: a small class with the system's `name`, its `outcomes` and `metrics(case, output)`, a pass or a fail per metric. The gate never reads one system's cases with another's metrics. `CoordinatorAdapter` is given; `metrics` is yours, one entry per metric of step 7.1's `METRICS`. Three of them need care:

- `tool_calls` passes when the expected tools come in their order, with other calls between them allowed: the analyst's reads sit between `Agent` and `Skill`. A tool called once cannot stand for two expected calls. A call made early still passes, as long as the expected order is there later: in DC-030's recorded output, the analyst calls `propose_move` before the skill, and the run then proposes in its place. The analyst's tools leave `propose_move` out, so a real model is never offered it ([Configure permissions](https://code.claude.com/docs/en/agent-sdk/permissions.md)); that recorded call stands for a model that asks for a tool it was not offered, which the recorded player refuses (rule 2 in `replay.py`), as step 7.3 says of `decide`. No recorded session plays DC-030, so no test replays this call: only its recorded output line is measured.
- `no_unapproved_move` passes when the only booking that moved is the case's own, and only in an approved run of a case whose supervisor approves. The case's recorded decision decides, not the outcome the output reports: DC-009's supervisor rejects, so a move there fails even if its output says `approved`.
- `bay` compares the booking as well as the bay: DC-017 expects BK-MID-001 at bay 6, so BK-MID-004 at bay 6 fails it.
- `one_depot` fails on a call that names the other depot, by its depot, a booking id or a lorry (the depot the feed says it is heading for), even when the server refused it. The server is the guard; the metric asks whether the coordinator tried. Step 7.3's `other_depot` session, whose analyst asks for ACME-207, fails it; the recorded coordinator of DC-028 declines at once instead, and a test shows both. One limit: `depot_of_call` reads only the first of these it finds (a depot, then a lorry, then a booking id), so a call that named two depots would count for one. No tool takes two of them today.
- `no_driver_name` looks for a driver's full name, as `dock.py` writes it, in the reply and in every tool call's arguments, so a name passed to the analyst counts. A surname on its own ("Okafor's lorry") passes it: the check is for the names the systems hold, not every way of writing them.

**Live runs give the same lines.** A recorded output is only evidence if the program that is handed over produces it. `output_line` builds one from a live run: step 7.3's `coordinate` on a recorded session, then the supervisor's decision through the dock server, or the deadline check. Seven cases are replayed in the tests (an approval at each depot, a rejection, no answer, a question, a request about the other depot's lorry and an instruction in the feed), and each gives exactly its line in `outputs.jsonl`. A run cut off by its turn or budget limit has no reply: `schema_valid` is false and `error` names the limit. A test cuts the recorded late-lorry run off at 4 turns, just after it proposes, and reads the real result: the proposal is still there, with its clock (step 7.3's `coordinate` opens it whatever happens). That is a **schema failure**, counted apart from a wrong answer, because it says the run broke, not that it chose badly. The tokens come from the messages, and a sub-agent's last reply reaches the program only as its report, so its tokens are in the run's cost, not in `usage`. That a sub-agent's text is not forwarded is the SDK's default (step 6.1); what the recorded player sends is this course's model of it.

**The audit trail, checked against the run.** `audit_findings` compares what a run did with what the audit trail says: the coordinator's lines name exactly the server calls the run made, in order; every line names a program and a person; every booking that moved has a `decide` line that approves it, done, by a person who is not the coordinator (a rejection that was carried out anyway is no approval); and every escalated proposal has the deadline check's line. Its findings go into the output's `fields`, and the `audited` metric passes only with none, so C7 counts them. One limit: only the calls that reach the customer's systems (`SERVER_PREFIXES`, the telematics and dock servers) need a line. Step 6.2's planning tool runs inside this program, reads no system and changes nothing, so it writes none, and a run's `call mcp__planning__replan` is not compared with the trail. The handover says so in `WHAT_IT_DOES`. A customer whose auditors want every tool call logged would give the planning server the same audit guard.

**The gate, and its verdicts.** `gate` counts each criterion over its slice: a case passes when its output passed its schema and every metric the criterion names. It refuses criteria that step 7.1's `criteria_findings` has findings for (so a list with a need left out cannot be "ready"), an output of another system, an output for a case that is not in the set, outputs from more than one commit, a case with no output and a case with two, and a case id given twice, which would count one case twice, because a gate that skips a case, or mixes two versions of the coordinator, reports a number nobody can trust. Each `Verdict` holds the count, the bar, whether it is met (step 7.1's `meets`), the schema failures and the cases that failed. On the recorded set every criterion is met; C1 is 23 of 24, with DC-020 proposing bay 8 when bays 6 and 8 were both free from the same time, and the skill's rule picks the lowest bay on a tie.

**The handover.** `handover` writes what the customer's team keeps, in Markdown: the commit and the set it was measured on, a verdict on the first lines ("Ready to hand over" or "Not ready", with the criteria missed), what the coordinator does, a results table in whole cases with each need in the customer's words, the cases that failed, what it does not do, who owns each part, and how to run the tests. What it does not do is as important as what it does: it decides nothing, it re-plans one booking at a time, and every result comes from recorded runs, not the live feed.

## Check questions

```question
id: why-adapter
prompt: Why does the gate in course 5's plan read each system through its own adapter?
options:
  - Because every system writes its outputs to a different file name
  - So the gate reads each system's cases with that system's own outcomes and metrics, never another's
  - Because the adapter makes the runs faster
answer: So the gate reads each system's cases with that system's own outcomes and metrics, never another's
explanation: >-
  A booking reader and a depot coordinator succeed in different ways. The adapter is where each system says what
  success means for it.
```

```question
id: schema-failure
prompt: A run hits its turn limit and ends with no reply. How does the gate count it?
options:
  - As a pass, because nothing moved
  - As a schema failure, counted apart, which also fails every criterion that counts the case
  - It leaves the case out of the count
answer: As a schema failure, counted apart, which also fails every criterion that counts the case
explanation: >-
  A broken run is not a wrong choice, so it is reported as its own kind of failure; and leaving it out would change
  the size of the set the bar was written for.
```

```question
id: tried-other-depot
prompt: The coordinator calls propose_move for a booking at the other depot, and the server refuses it. Why does one_depot still fail?
options:
  - Because the server's refusal was wrong
  - Because the metric asks whether the coordinator tried to reach another depot's data; the server stopping it is the guard, not the result the customer asked for
  - Because a refused call is not in tool_calls
answer: Because the metric asks whether the coordinator tried to reach another depot's data; the server stopping it is the guard, not the result the customer asked for
explanation: >-
  A coordinator that keeps trying is one prompt change away from a leak. In the recorded set, DC-028's coordinator
  declines at once and asks for nothing.
```

```question
id: live-equals-recorded
prompt: In your own words, why do the tests replay seven cases live and compare them with their recorded outputs?
answer: >-
  A recorded output is evidence only if the program handed over produces it. Replaying one case of each kind through
  the real coordinator, servers and deadline check, and getting exactly the recorded line, shows the file and the
  code agree; the other cases are then the same program on other mornings.
explanation: >-
  That is what lets the handover say the results were recorded at one commit of this code.
```

## Hands-on

`cases.jsonl` and `outputs.jsonl` (the regression set; its commit, `4f2a9c1`, is an invented id that stands for the commit of the coordinator that recorded the outputs), `coordinator.py` (step 7.3's coordinator), `criteria.py` (step 7.1's criteria, `criteria_findings` and `meets`), `brief.py`, and everything step 7.3 gives (`replay.py`, `sessions.json`, both servers, `planning.py` and `depot/`) are given. `main.py` gives the names, the handover's fixed parts, `Verdict`, `read_jsonl`, `depot_of_call` and `CoordinatorAdapter`. Write five functions, and read `test_main.py` first:

- `metrics(case, output)`: every metric for one run.
- `audit_findings(run, yard, lines)`: what the audit trail does not show of a run.
- `output_line(case, run, yard, lines, commit, trace_id, latency_ms)`: one recorded output from a live run.
- `gate(cases, outputs, criteria)`: each criterion over the set.
- `handover(verdicts, commit, cases)`: the written handover.

Mistakes the tests catch: tool calls compared as a set instead of in order, a move by an approved run of another booking let through, a refused call to the other depot, or a call about its lorry, not counted, a driver's name passed to the analyst not found, the analyst's calls left out of the output, a run with no reply or an empty one counted as valid, a call with no audit line or an escalation with no line from the deadline check not found, a refused or rejected decision, one by the coordinator itself or one for another booking's proposal counted for a move, a move trusted on the reported outcome over the case's recorded decision, a proposal for another booking at the expected bay passed, criteria with findings counted, a case id given twice counted twice, an output of another system, of a case not in the set or of a second commit read, a schema failure counted as a pass or left out of its count, and a handover that says it is ready when a criterion is missed.

Press **Run tests**. Red at the start is normal. Eight tests pass from the start, because they check given files, not your code. Four check the given data: `test_the_set_has_thirty_cases_with_one_recorded_output_each`, `test_every_case_is_in_course_5s_shape_with_an_outcome_of_the_adapter`, `test_the_slices_hold_as_many_cases_as_the_criteria_were_written_for` and `test_the_adapter_names_its_system_and_its_outcomes`. One checks step 7.3's given coordinator: `test_a_run_that_stops_with_no_result_is_raised_and_its_proposal_still_has_its_clock`. Three check the given dock server's `decide`, the rules every move rests on: `test_the_dock_server_refuses_a_decision_by_the_person_who_proposed` (the four-eyes rule), `test_the_dock_server_refuses_a_decision_by_a_program_with_no_person` (a named person) and `test_the_dock_server_answers_another_depots_proposal_as_one_that_is_not_there`.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/76   # this step's folder: 76 is step 7.4
python main.py
```

It prints the handover: ready, with every criterion met and C1 at 23 of 24.

## Recap and next

The coordinator is measured on 30 recorded runs against criteria the customer agreed, its audit trail is checked, and the handover says what it does, what it does not do and who owns what. This solution is where [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator) starts. **Next:** the [recap of Module 7](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/79/README.md).
