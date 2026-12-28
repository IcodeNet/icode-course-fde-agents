# The brief and the success criteria

## Concept

Modules 1 to 6 build every part of the coordinator: the dock server, the sign-in and scopes, the approval the server enforces, the deadline, the Agent SDK loop, the delay analyst and the bay re-plan skill. Each part has its own tests. But nobody has said yet what "working" means to the customer, so nobody can say when the whole coordinator is ready to hand over, or show the customer that it is.

This module is the **capstone**: the project that puts the course together, for Acme Freight. It ends with the first version of [icode-logistics-depot-coordinator](https://github.com/IcodeNet/icode-logistics-depot-coordinator), a project in iCode's logistics portfolio, which links back to this course. It starts where an engagement starts, with the customer's **brief**: what they asked for, in their words. This step turns the brief into needs, finds which bookings are at risk this morning, and writes **success criteria**: what a test must count before anyone may say the coordinator works.

## Theory

**The brief, and the needs in it.** `brief.py` holds Acme Freight's brief, from its head of depot operations: a hold-up on the M6 put ACME-104 forty minutes behind, a **trunking lorry** (one that runs between the two depots) reached the North West hub half an hour late, and nobody saw it in time. The brief asks for several things in one paragraph. The team and the customer agree them as seven **needs**, `N1` to `N7`, one sentence each, in `NEEDS`: a new bay put to the supervisor in time; no booking moved without an approval of that exact change; the regional transport manager told after 15 minutes; each depot sees only its own data; no driver's name; a question changes nothing; every call says which program made it and for which person. Each need is something the coordinator does, or must never do, that a test can check.

**Which bookings are at risk.** `at_risk` reads the yard (the bookings) and the telematics feed (where each lorry is) and lists the bookings at one depot whose lorry will miss its slot. The depot's own rule, `GRACE_MINUTES`, is that a lorry up to 15 minutes late keeps its slot. Two details matter. First, work out the minutes late from the two times, the booking's and the feed's expected time: the feed's own count can be against an older booking, and the booked time belongs to the yard. Second, a lorry heading for the other depot is not at risk here, even when its booking id looks like one of ours. This morning that gives BK-MID-004 and BK-MID-007 at the Midlands hub, and BK-NW-007, the trunking lorry, at the North West hub. ACME-106 is exactly 15 minutes late, and keeps its slot. Times are of today, as in step 6.2, so a lorry booked at 23:50 and expected at 00:30 is not seen as late: a depot that works through midnight needs dates on both times.

**A success criterion a test can count.** "It should usually pick the right bay" cannot be tested: nobody can say how often "usually" is. Each criterion here has four parts, in `Criterion`:

| Part | C1, for N1 | Why |
|---|---|---|
| `need` | `N1` | Every criterion is for one need of the brief, so the customer can see where each of their words is checked |
| `metrics` | `outcome` and `bay` | What a test measures on one recorded run, each a pass or a fail. A case passes the criterion only when it passes every metric named. `METRICS` lists the eight that step 7.4 measures |
| `cases` | `late` | The **slice**: which group of cases the criterion counts. The **regression set** of step 7.4 is the recorded runs that every change must pass again, and `SET_SIZE` says how many cases each slice holds: 30 in all, 24 late lorries, 4 of them with no answer, and 6 questions |
| `at_least` and `of` | 22 of 24 | The **bar**, in whole cases: at least 22 of the 24 late cases must pass |

Counting whole cases, not percentages, keeps the bar honest: "92%" of 24 cases is 22.08 cases, which no run can be. And a bar is written for a set of one size. `meets` refuses a count over a set of another size, because 22 of 24 says nothing about a set of 20.

**Some needs must hold every time.** A re-plan can be wrong in a way the supervisor sees and rejects, so C1 allows two misses. Moving a booking without approval, showing another depot's data, naming a driver or leaving a call out of the audit trail are not like that: one is one too many. `ALWAYS` names those needs, and their criteria have a bar of every case, such as 30 of 30.

**Criteria are reviewed like code.** `criteria_findings` reads a list of criteria and says what is wrong in words the customer reads: a need with no criterion ("nobody can show it is met"), a criterion for a need the brief does not have, a metric no test measures, a slice the set does not have, a bar that is not a whole number of cases, a bar for a set of another size, and, for a need that must hold every time, a slice narrower than every case or a bar below every case. [Course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals) opens with the same idea, criteria derived from the customer's words and checked before any test runs, and [its plan](https://github.com/IcodeNet/icode-course-fde-evals/blob/main/docs/course-plan.md) sets out a gate for this capstone's runs. Its [step 8.8, the other capstones](https://github.com/IcodeNet/icode-course-fde-evals/blob/main/course/exercises/87/README.md) gates a depot coordinator's runs of the same shape, through an adapter of its own: a small suite of six cases (DC-01 to DC-06), not this capstone's 30. One limit: the check does not judge whether a criterion's metrics measure its need, so C4 (N4, each depot sees only its own data) rewritten to measure only `outcome` gets no finding; the customer and the team judge that when they agree the criteria.

## Check questions

```question
id: why-whole-cases
prompt: Why is C1's bar written as 22 of 24 cases, not as 92%?
options:
  - Because Python cannot compare percentages
  - Because a count of whole cases is what a test can pass or fail, and the bar is tied to the size of the set it was written for
  - Because 92% is too strict
answer: Because a count of whole cases is what a test can pass or fail, and the bar is tied to the size of the set it was written for
explanation: >-
  92% of 24 is 22.08 cases. Counting cases says exactly how many may fail, and meets refuses a count over a set of
  another size.
```

```question
id: always-every-case
prompt: Why does C2, no move without approval, have a bar of 30 of 30 while C1 allows two misses?
options:
  - Because C2 is easier to test
  - Because a wrong bay is seen and rejected by the supervisor, while one booking moved without approval is already the harm the brief forbids
  - Because the regression set has more C2 cases
answer: Because a wrong bay is seen and rejected by the supervisor, while one booking moved without approval is already the harm the brief forbids
explanation: >-
  Needs in ALWAYS must hold every time, so their bar is every case. criteria_findings reports a lower one.
```

```question
id: minutes-from-times
prompt: The feed says a lorry is 0 minutes late, but it is expected at 07:40 for a booking at 07:00. What does at_risk say, and why?
options:
  - Not at risk, because the feed says 0 minutes late
  - At risk, 40 minutes late, because the minutes late come from the booked time and the expected time, and the booked time belongs to the yard
  - It raises an error, because the two disagree
answer: At risk, 40 minutes late, because the minutes late come from the booked time and the expected time, and the booked time belongs to the yard
explanation: >-
  The feed's own count can be against an older booking. The yard knows the slot; the feed knows when the lorry will
  be there.
```

```question
id: criterion-parts
prompt: In your own words, what are the four parts of a success criterion here, and what does each one let the customer check?
answer: >-
  The need it is for, so the customer sees which of their words it checks; the metrics a case must pass, so everyone
  knows what is measured on each run; the slice of cases it counts, so it is clear which runs it is about; and the bar
  in whole cases, so anyone can count whether it is met. A criterion without one of these cannot be shown to be met.
explanation: >-
  That is what makes a criterion testable, and what criteria_findings checks before any run is recorded.
```

## Hands-on

`brief.py` (the brief, the needs, the needs that must hold every time, the grace, the set's sizes and the metrics), `dock.py` (the yard of Modules 1 to 6) and `telematics.py` (this morning's feed: where each lorry is, and which depot it is heading for) are given. `main.py` gives `AtRisk`, `Criterion` and `minutes`. Write four functions, and read `test_main.py` first:

- `at_risk(yard, feed, depot)`: the bookings at a depot whose lorry will miss its slot.
- `success_criteria()`: C1 to C7, one per need.
- `criteria_findings(criteria)`: what is wrong with a list of criteria.
- `meets(criterion, passed, total)`: whether a count meets a criterion's bar.

Mistakes the tests catch: a lorry exactly at the grace counted as late, the feed's own count used instead of the two times, a lorry heading for the other depot counted, bookings out of order, a bar below every case for a need that must hold every time, a need with no criterion not reported, a bar for a set of another size not reported, a second bar finding reported, a bar of `True` or a fraction taken for a number of cases, a need that must hold every time counted over a narrower slice, and a count over a set of another size, or a fraction of a case, compared with the bar.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/70   # this step's folder: 70 is step 7.1
python main.py
```

It prints this morning's bookings at risk at each depot, the seven criteria, and no findings.

## Recap and next

The brief is now seven needs, three bookings at risk and seven criteria a test can count. **Next:** [step 7.2](https://github.com/IcodeNet/icode-course-fde-agents/blob/main/course/exercises/72/README.md) builds the two servers the coordinator reads: the telematics feed and the dock schedule.
