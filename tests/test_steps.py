"""The shape of every step: shared tests and given files, starters that say "Not implemented", module blocks and
recaps, sizes, recorded replies with synthetic ids, and no secrets."""

import ast
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXERCISES = ROOT / "course" / "exercises"
# A module, course, step or project is never called "planned" or "coming soon" (the wording rule in AGENTS.md);
# one pattern serves the module titles and the text check. The words are matched whole, so "Unplanned" passes.
NOT_WRITTEN = re.compile(r"\b(planned|coming\s+soon)\b", re.IGNORECASE)
HANDS_ON = sorted(path.name for path in EXERCISES.iterdir() if (path / "problem" / "test_main.py").exists())
# Each file in a step stays under this size, so the workshop's editor and the engine's checks handle it.
MAX_FILE_BYTES = 100_000
# Text that looks like a real key or token: Anthropic keys start "sk-ant-", OpenAI keys "sk-", GitHub tokens "ghp_" or
# "github_pat_", and a signed JWT is three base64url parts that start "eyJ". Test placeholders are short on purpose.
KEY_PATTERN = re.compile(
    r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|eyJ[\w-]{20,}\.eyJ[\w-]{20,}\.[\w-]{20,}"
)
# The only password a file may hold: the invented one in step 0.2's demo_server.py and step 1.2's yard.py, on a host
# under example (which never resolves), or the word "password" itself, where a lesson shows scheme://user:password@host.
INVENTED_PASSWORD = "acme-demo-not-a-real-password"
CONNECTION_WITH_PASSWORD = re.compile(r"://[^\s/:@\"']*:([^\s/@\"']+)@([^\s/:\"']+)")


def course():
    return json.loads((ROOT / "course" / "course.json").read_text(encoding="utf-8"))


def listed_steps():
    return [step for module in course()["modules"] for exercise in module["exercises"] for step in exercise["steps"]]


def lab(step):
    return json.loads((EXERCISES / step / "lab.json").read_text(encoding="utf-8"))


def test_every_listed_step_that_is_not_a_recap_has_tests():
    recaps = [step for step in listed_steps() if lab(step).get("isRecap")]
    assert sorted(set(listed_steps()) - set(recaps)) == HANDS_ON


def test_each_module_owns_its_block_of_ids_and_ends_with_its_recap():
    numbers = [int(re.match(r"Module (\d) · ", module["title"]).group(1)) for module in course()["modules"]]
    # Modules are listed in order; a module whose steps are not written yet is left out (Module 4 comes before 3).
    assert numbers == sorted(numbers) and len(set(numbers)) == len(numbers)
    for number, module in zip(numbers, course()["modules"], strict=True):
        steps = [step for exercise in module["exercises"] for step in exercise["steps"]]
        # Only written modules are listed; a module not yet written is described in the course plan.
        assert steps and not NOT_WRITTEN.search(module["title"]), module["title"]
        assert all(step[0] == str(number) for step in steps), module["title"]
        assert steps == sorted(steps) and steps[-1] == f"{number}9", module["title"]
        assert lab(steps[-1]).get("isRecap") is True


def test_every_step_folder_is_listed():
    folders = sorted(path.name for path in EXERCISES.iterdir() if path.is_dir() and not path.name.startswith("."))
    assert folders == sorted(listed_steps())


@pytest.mark.parametrize("step", HANDS_ON)
def test_problem_and_solution_share_their_tests_and_given_files(step):
    problem, solution = EXERCISES / step / "problem", EXERCISES / step / "solution"
    assert sorted(path.name for path in problem.iterdir() if path.is_file()) == sorted(
        path.name for path in solution.iterdir() if path.is_file()
    )
    for path in problem.iterdir():
        if path.is_file() and path.name != "main.py":
            assert path.read_bytes() == (solution / path.name).read_bytes(), f"{step}: {path.name}"


# The functions the learner writes in each step. Every other function in a starter is given, and is the same as in the
# solution. A new step adds its line here.
LEARNER_FUNCTIONS = {
    "01": ["scopes_for", "check_grant"],
    "02": ["listing_findings", "review"],
    "10": ["bay_plan", "free_bays", "propose_move", "make_dock_server"],
    "12": ["plan_for", "to_tool_error", "make_dock_server"],
    "14": ["depot_list", "config_text", "late_lorry", "make_dock_server"],
    "16": ["api_error", "bookings_page", "proposal_key", "propose", "make_dock_server"],
    "18": ["snapshot", "breaking_changes", "required_bump"],
    "20": ["security_settings", "make_http_app"],
    "22": ["read_token", "to_access_token", "auth_settings", "make_secured_server"],
    "24": ["current_caller", "require_scope", "require_depot", "make_dock_server"],
    "26": ["audit_line", "allow", "make_dock_server"],
    "30": ["whose_rights", "service_account_scopes", "grant_findings"],
    "32": ["client_secret", "fetch_token", "still_good", "call"],
    "34": ["scopes_to_ask", "exchange_form", "exchange"],
    "36": ["discover", "preflight", "make_auth", "ask_all"],
    "40": ["carry_out", "decide", "make_dock_server"],
    "42": ["fingerprint", "still_true", "decide_exact"],
    "44": ["confirmation_message", "outcome_of", "make_dock_server"],
    "46": ["build_graph", "answer", "deadline_check"],
    "50": ["coordinator_options", "run_agent", "summary_line"],
    "52": ["make_telematics_server", "full_name", "coordinator_options", "remote_dock_config", "describe"],
    "54": ["agent_line", "make_check_tool", "make_refuse_act", "make_record_outcome", "coordinator_options"],
    "56": ["build_graph", "sdk_trace", "graph_trace", "graph_cost"],
    "60": ["delay_analyst", "coordinator_options", "analyst_run", "seen_by_coordinator"],
    "62": ["replan", "skill_md", "write_skill", "coordinator_options"],
    "64": ["check_skill", "check_plugin", "chosen_skills"],
    "70": ["at_risk", "success_criteria", "criteria_findings", "meets"],
    "72": ["lorry_view", "make_telematics_server", "replan_facts", "listing_findings"],
    "74": ["delay_analyst", "coordinator_options", "open_proposals", "deadline_check", "outcome_of"],
    "76": ["metrics", "audit_findings", "output_line", "gate", "handover"],
}


def functions(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def only_raises_not_implemented(node, name):
    body = node.body[1:] if ast.get_docstring(node) is not None else node.body
    if len(body) != 1 or not isinstance(body[0], ast.Raise):
        return False
    call = body[0].exc
    return (
        isinstance(call, ast.Call)
        and getattr(call.func, "id", None) == "NotImplementedError"
        and len(call.args) == 1
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == f"Not implemented: {name}"
    )


def test_every_hands_on_step_names_its_learner_functions():
    assert sorted(LEARNER_FUNCTIONS) == HANDS_ON


@pytest.mark.parametrize("step", HANDS_ON)
def test_every_learner_function_in_the_starter_only_says_not_implemented(step):
    starter = functions(EXERCISES / step / "problem" / "main.py")
    solution = functions(EXERCISES / step / "solution" / "main.py")
    for name in LEARNER_FUNCTIONS[step]:
        assert name in starter and name in solution, f"{step}: {name}"
        assert only_raises_not_implemented(starter[name], name), f"{step}: {name} in the starter"
        assert not only_raises_not_implemented(solution[name], name), f"{step}: {name} in the solution"
    # Every other function is given: the same in the starter and the solution.
    for name, node in starter.items():
        if name not in LEARNER_FUNCTIONS[step]:
            assert not only_raises_not_implemented(node, name), f"{step}: {name} is a stub but not a learner function"
            assert ast.dump(node) == ast.dump(solution[name]), f"{step}: the given {name} differs from the solution"


def test_the_stub_check_tells_a_stub_from_a_solution():
    stub = ast.parse('def f():\n    """Doc."""\n    raise NotImplementedError("Not implemented: f")\n').body[0]
    done = ast.parse('def f():\n    """Doc."""\n    return 1\n').body[0]
    wrong_name = ast.parse('def f():\n    raise NotImplementedError("Not implemented: g")\n').body[0]
    assert only_raises_not_implemented(stub, "f")
    assert not only_raises_not_implemented(done, "f") and not only_raises_not_implemented(wrong_name, "f")


@pytest.mark.parametrize("step", HANDS_ON)
def test_every_lab_runs_python(step):
    assert lab(step)["runtime"] == "python" and lab(step)["entry"] == "main.py"


def test_every_file_in_a_step_is_under_the_size_limit():
    for path in EXERCISES.rglob("*"):
        if path.is_file() and not any(part.startswith((".", "__")) for part in path.relative_to(EXERCISES).parts):
            assert path.stat().st_size < MAX_FILE_BYTES, path.relative_to(ROOT)


def text_files():
    for folder in ("course/exercises", "docs", "tests", "README.md", "AGENTS.md"):
        base = ROOT / folder
        for path in [base] if base.is_file() else base.rglob("*"):
            if (
                path.is_file()
                and path.suffix in {".py", ".json", ".md", ".ini", ".toml"}
                and "__pycache__" not in path.parts
            ):
                yield path


def test_no_file_holds_something_that_looks_like_a_real_key_or_token():
    for path in text_files():
        assert not KEY_PATTERN.search(path.read_text(encoding="utf-8")), path.relative_to(ROOT)


def test_the_only_password_in_a_connection_string_is_the_invented_one_on_an_example_host():
    for path in text_files():
        if path.name == "test_steps.py":
            continue
        for password, host in CONNECTION_WITH_PASSWORD.findall(path.read_text(encoding="utf-8")):
            if password != "password":
                assert password == INVENTED_PASSWORD and host.endswith(".example"), path.relative_to(ROOT)


def test_the_key_check_finds_keys_and_tokens():
    for text in ("sk-ant-" + "a" * 30, "ghp_" + "b" * 36, "eyJ" + "c" * 20 + ".eyJ" + "d" * 20 + "." + "e" * 20):
        assert KEY_PATTERN.search(text)
    assert not KEY_PATTERN.search("sk-ant-test-0000")


@pytest.mark.parametrize(
    "step", [step for step in HANDS_ON if (EXERCISES / step / "problem" / "recorded.json").exists()]
)
def test_every_recorded_reply_is_invented_with_synthetic_ids(step):
    recorded = json.loads((EXERCISES / step / "problem" / "recorded.json").read_text(encoding="utf-8"))
    # Each file says what it holds: invented replies, in the provider's shape, never a real model's words.
    assert "Invented" in recorded.pop("_about", ""), f"{step}: recorded.json has no _about note"
    for name, turn in recorded.items():
        reply = turn["reply"]
        assert reply["type"] == "message" and reply["role"] == "assistant", f"{step}: {name}"
        assert reply["id"].startswith("msg_acme_"), f"{step}: {name} uses a synthetic id"
        assert reply["stop_reason"] in {"end_turn", "tool_use", "max_tokens", "stop_sequence", "refusal"}
        for block in reply["content"]:
            assert block["type"] in {"text", "tool_use"}, f"{step}: {name}"
            if block["type"] == "tool_use":
                assert block["id"].startswith("toolu_acme_") and isinstance(block["input"], dict), f"{step}: {name}"


@pytest.mark.parametrize(
    "step", [step for step in HANDS_ON if (EXERCISES / step / "problem" / "sessions.json").exists()]
)
def test_every_recorded_session_is_invented_with_synthetic_ids(step):
    # A recorded Claude Code session (Module 5 on): turns of model replies, each with an invented cost.
    sessions = json.loads((EXERCISES / step / "problem" / "sessions.json").read_text(encoding="utf-8"))
    assert "Invented" in sessions.pop("_about", ""), f"{step}: sessions.json has no _about note"
    for name, session in sessions.items():
        assert session["session_id"].startswith("sess_acme_"), f"{step}: {name}"
        assert session["turns"], f"{step}: {name} has no turns"
        for turn in session["turns"]:
            reply = turn["reply"]
            assert reply["type"] == "message" and reply["role"] == "assistant", f"{step}: {name}"
            assert reply["id"].startswith("msg_acme_"), f"{step}: {name} uses a synthetic id"
            assert reply["stop_reason"] in {"end_turn", "tool_use", "max_tokens"}, f"{step}: {name}"
            assert isinstance(turn["cost_usd"], float) and 0 <= turn["cost_usd"] < 1, f"{step}: {name}"
            for block in reply["content"]:
                assert block["type"] in {"text", "tool_use"}, f"{step}: {name}"
                if block["type"] == "tool_use":
                    assert block["id"].startswith("toolu_acme_") and isinstance(block["input"], dict)
            ends_with_a_tool = reply["content"][-1]["type"] == "tool_use"
            assert (reply["stop_reason"] == "tool_use") == ends_with_a_tool, f"{step}: {name}"


# Module 5 gives the same files to each of its steps: one recorded Claude Code, and step 4.1's dock server.
MODULE_5_GIVEN = {
    "replay.py": ["50", "52", "54", "56"],
    "dock.py": ["40", "52", "54", "56"],
    "access.py": ["40", "52", "54", "56"],
    "audit.py": ["40", "52", "54", "56"],
    "dock_server.py": ["52", "54", "56"],
    "sessions.json": ["54", "56"],
}


@pytest.mark.parametrize("name", sorted(MODULE_5_GIVEN))
def test_module_5_gives_the_same_files_to_each_step(name):
    copies = {(EXERCISES / step / "solution" / name).read_bytes() for step in MODULE_5_GIVEN[name]}
    assert len(copies) == 1, name


# Module 6 gives the same recorded Claude Code (Module 5's, with sub-agents and skills) and dock server to each step.
MODULE_6_GIVEN = {
    name: ["60", "62", "64"] for name in ("replay.py", "dock.py", "access.py", "audit.py", "dock_server.py")
}


@pytest.mark.parametrize("name", sorted(MODULE_6_GIVEN))
def test_module_6_gives_the_same_files_to_each_step(name):
    copies = {(EXERCISES / step / "solution" / name).read_bytes() for step in MODULE_6_GIVEN[name]}
    assert len(copies) == 1, name


# Module 7 gives the same files to each step that uses them: Module 6's recorded Claude Code and dock server, with the
# fleet scope in access.py and the vehicle in each audit line, the morning's feed, and the planning code and plugin.
MODULE_7_GIVEN = {
    "telematics.py": ["70", "72", "74", "76"],
    "dock.py": ["70", "72", "74", "76"],
    "brief.py": ["70", "76"],
    **{name: ["72", "74", "76"] for name in ("replay.py", "access.py", "audit.py", "dock_server.py")},
    **{name: ["74", "76"] for name in ("telematics_server.py", "planning.py", "sessions.json")},
    **{f"depot/{name}": ["64", "74", "76"] for name in ("skills/bay-replan/SKILL.md", ".claude-plugin/plugin.json")},
}


@pytest.mark.parametrize("name", sorted(MODULE_7_GIVEN))
def test_module_7_gives_the_same_files_to_each_step(name):
    copies = {(EXERCISES / step / "solution" / name).read_bytes() for step in MODULE_7_GIVEN[name]}
    assert len(copies) == 1, name


def test_module_7_keeps_module_6s_recorded_claude_code_dock_and_planning_code():
    # Not dock_server.py: Module 7's copy adds what the capstone's review asked for (a stale approval and a decision
    # at decide_by refused, and another depot's proposal answered as one that is not there). The step tests of 7.3
    # and 7.4 check those, and the next test checks that nothing else changed.
    for name in ("replay.py", "dock.py", "planning.py"):
        assert (EXERCISES / "74" / "solution" / name).read_bytes() == (
            EXERCISES / "64" / "solution" / name
        ).read_bytes()


# What Module 7's dock server may change from Module 6's: decide and carry_out, and the two helpers it adds.
MODULE_7_DOCK_CHANGES = {"carry_out", "decide", "stale", "not_found"}


def module_without(source: str, names: set[str]) -> str:
    """The whole module's AST, imports and module-level declarations included, with the named functions left out."""
    tree = ast.parse(source)
    tree.body = [
        node
        for node in tree.body
        if not (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names)
    ]
    return ast.dump(tree)


def test_module_7s_dock_server_differs_from_module_6s_only_in_decide_and_carry_out():
    module_6 = (EXERCISES / "64" / "solution" / "dock_server.py").read_text(encoding="utf-8")
    module_7 = (EXERCISES / "74" / "solution" / "dock_server.py").read_text(encoding="utf-8")
    assert module_without(module_7, MODULE_7_DOCK_CHANGES) == module_without(module_6, MODULE_7_DOCK_CHANGES)
    assert set(functions(EXERCISES / "74" / "solution" / "dock_server.py")) - set(
        functions(EXERCISES / "64" / "solution" / "dock_server.py")
    ) == {"stale", "not_found"}


def test_the_dock_server_guard_catches_a_change_outside_decide_and_carry_out():
    # A self-test: one more decision in the module-level Decision, outside the functions, must not pass.
    module_6 = (EXERCISES / "64" / "solution" / "dock_server.py").read_text(encoding="utf-8")
    module_7 = (EXERCISES / "74" / "solution" / "dock_server.py").read_text(encoding="utf-8")
    declaration = 'Decision = Literal["approve", "reject"]'
    assert module_7.count(declaration) == 1
    altered = module_7.replace(declaration, 'Decision = Literal["approve", "reject", "defer"]')
    assert module_without(altered, MODULE_7_DOCK_CHANGES) != module_without(module_6, MODULE_7_DOCK_CHANGES)


@pytest.mark.parametrize(
    ("given", "solved"),
    [
        (("74", "telematics_server.py"), ("72", "main.py")),
        (("76", "telematics_server.py"), ("72", "main.py")),
        (("76", "coordinator.py"), ("74", "main.py")),
        (("76", "criteria.py"), ("70", "main.py")),
    ],
)
def test_a_module_7_step_gives_the_solution_of_the_step_before_it(given, solved):
    # Step 7.3 gives step 7.2's telematics server, and step 7.4 gives step 7.3's coordinator and step 7.1's criteria.
    given_functions = functions(EXERCISES / given[0] / "solution" / given[1])
    solved_functions = functions(EXERCISES / solved[0] / "solution" / solved[1])
    assert given_functions
    for name, node in given_functions.items():
        assert ast.dump(node) == ast.dump(solved_functions[name]), name


def test_step_7_4s_regression_set_is_invented_and_in_course_5s_shape():
    folder = EXERCISES / "76" / "problem"
    cases = [json.loads(line) for line in (folder / "cases.jsonl").read_text(encoding="utf-8").splitlines()]
    outputs = [json.loads(line) for line in (folder / "outputs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [case["id"] for case in cases] == [f"DC-{n:03d}" for n in range(1, 31)]
    assert [output["case_id"] for output in outputs] == [case["id"] for case in cases]
    assert all(re.fullmatch(r"acme-trace-\d+", output["trace_id"]) for output in outputs)
    drivers = re.findall(r'"([A-Z]\. [A-Z][a-z]+)"', (EXERCISES / "76" / "problem" / "dock.py").read_text())
    assert drivers and not any(driver in json.dumps(outputs) + json.dumps(cases) for driver in drivers)


def test_step_6_3s_planning_code_is_step_6_2s_solution():
    import ast

    given = functions(EXERCISES / "64" / "solution" / "planning.py")
    solved = functions(EXERCISES / "62" / "solution" / "main.py")
    for name, node in given.items():
        assert ast.dump(node) == ast.dump(solved[name]), name


def test_step_5_4s_coordinator_is_step_5_3s_solution():
    import ast

    given = functions(EXERCISES / "56" / "solution" / "coordinator.py")
    solved = functions(EXERCISES / "54" / "solution" / "main.py")
    for name, node in given.items():
        assert ast.dump(node) == ast.dump(solved[name]), name


def test_the_offline_guard_refuses_a_connection_to_another_computer():
    import socket

    with socket.socket() as connection, pytest.raises(RuntimeError, match="must run offline"):
        connection.connect(("192.0.2.1", 443))  # TEST-NET-1: an address kept for examples
    with socket.socket() as connection, pytest.raises(RuntimeError, match="must run offline"):
        connection.connect_ex(("192.0.2.1", 443))
    with pytest.raises(RuntimeError, match="must run offline"):
        socket.getaddrinfo("pydantic.dev", 443)


# The dock server's versions agree across Module 1: step 1.3's server is the published 1.1.0, and step 1.4's server is
# the 1.2.0 that step 1.5 checks.

STEP_MODULES = ("main", "yard", "dock_tools", "dock_api", "dock_server")


def import_from(step, *names):
    """Import modules from a step's solution folder, on their own, and forget them afterwards."""
    import importlib
    import sys

    for name in STEP_MODULES:
        sys.modules.pop(name, None)
    sys.path.insert(0, str(EXERCISES / step / "solution"))
    try:
        return [importlib.import_module(name) for name in names]
    finally:
        sys.path.pop(0)
        for name in STEP_MODULES:
            sys.modules.pop(name, None)


def listing_of(server):
    import asyncio

    from mcp import Client

    async def run():
        async with Client(server) as client:
            tools = (await client.list_tools()).tools
            return {
                tool.name: {
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                    "output_schema": tool.output_schema,
                    "annotations": {
                        hint: getattr(tool.annotations, hint) if tool.annotations else None
                        for hint in ("read_only_hint", "destructive_hint", "idempotent_hint", "open_world_hint")
                    },
                }
                for tool in tools
            }

    return asyncio.run(run())


def test_step_1_3s_server_is_the_published_listing_of_step_1_5():
    main, yard = import_from("14", "main", "yard")
    published = json.loads((EXERCISES / "18" / "solution" / "listing-1.1.0.json").read_text(encoding="utf-8"))
    assert published["version"] == "1.1.0"
    assert listing_of(main.make_dock_server(yard.sample_yard())) == published["tools"]


def test_step_1_4s_server_is_the_server_that_step_1_5_checks():
    main, dock_api = import_from("16", "main", "dock_api")
    (dock_server,) = import_from("18", "dock_server")
    # Listing the tools makes no request, so the HTTP client is never used here.
    server16 = main.make_dock_server(dock_api.FakeDockApi().client(), "2027-01-18")
    assert listing_of(server16) == listing_of(dock_server.make_dock_server())
    assert dock_server.VERSION == "1.2.0"


def test_no_text_names_a_course_or_module_planned_or_coming_soon():
    # The wording rule in AGENTS.md: never "planned" or "coming soon"; link the course, module or step instead.
    # The root AGENTS.md and this file state the rule, so they are the only files that may hold the words.
    exempt = {ROOT / "AGENTS.md", ROOT / "tests" / "test_steps.py"}
    for path in text_files():
        if path in exempt:
            continue
        assert not NOT_WRITTEN.search(path.read_text(encoding="utf-8")), path.relative_to(ROOT)
