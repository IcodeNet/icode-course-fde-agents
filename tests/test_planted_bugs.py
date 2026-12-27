"""Each lesson's tests catch the mistakes a learner is likely to make.

Every case copies a step's solution, plants one bug in its main.py, runs the step's own tests on the copy and expects
them to fail on a check of their own. A planted bug that the tests do not catch is a gap in the specification.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

EXERCISES = Path(__file__).resolve().parents[1] / "course" / "exercises"
# A line of pytest's report for a test that failed on its own check (an assert, pytest.fail or pytest.raises), not
# on an exception from the code: "E   assert ...", "E   AssertionError: ..." or "E   Failed: ...".
CAUGHT = re.compile(r"^E\s+(assert\b|AssertionError\b|Failed:)", re.MULTILINE)

# (step, what the bug is, text in the solution's main.py, the text that replaces it)
PLANTED = [
    ("01", "an unknown job is skipped", 'raise ValueError(f"Unknown job: {job}.")', "continue"),
    ("01", "scopes are not sorted", "    return sorted(needed)", "    return list(needed)"),
    (
        "01",
        "a change scope is also reported as too wide",
        "for scope in sorted(known - changes - needed_set)]",
        "for scope in sorted(known - needed_set)]",
    ),
    (
        "01",
        "a change scope that a job needs is let through",
        "for scope in sorted(known & changes)",
        "for scope in sorted(known & changes - needed_set)",
    ),
    (
        "01",
        "an unknown scope is ignored",
        "for scope in sorted(granted_set - set(scopes))",
        "for scope in sorted(granted_set - set(scopes) - granted_set)",
    ),
    (
        "02",
        "a parameter's type is not checked",
        'if name in FREE_FORM_NAMES and schema.get("type") == "string":',
        "if name in FREE_FORM_NAMES:",
    ),
    (
        "02",
        "only a tool with no annotations is a finding",
        "if hints is None or (hints.read_only_hint is None and hints.destructive_hint is None):",
        "if hints is None:",
    ),
    (
        "02",
        "a destructive tool counts as undeclared",
        "if hints is None or (hints.read_only_hint is None and hints.destructive_hint is None):",
        "if hints is None or not hints.read_only_hint:",
    ),
    (
        "02",
        "the detail quotes the secret",
        'f"{name} shows a connection string or password in its result."',
        'f"{name} shows a connection string or password in its result: {text}"',
    ),
    (
        "02",
        "a result of exactly the limit is too much",
        "if len(text) > MAX_RESULT_CHARS:",
        "if len(text) >= MAX_RESULT_CHARS:",
    ),
    (
        "02",
        "probes are called before they are checked",
        "        if not unknown:\n",
        "        if True:\n",
    ),
    (
        "02",
        "the error is raised inside the client's block",
        "        unknown = [name for name in probes if name not in listed]\n",
        "        unknown = [name for name in probes if name not in listed]\n"
        "        if unknown:\n"
        '            raise ValueError(f"No tool {unknown[0]} to probe.")\n',
    ),
    (
        "02",
        "the sign-in check is left out",
        "    if server.settings.auth is None:\n        findings.append(",
        "    if server.settings.auth is not None:\n        findings.append(",
    ),
]


@pytest.mark.parametrize(("step", "bug", "old", "new"), PLANTED, ids=[f"{step}: {bug}" for step, bug, _, _ in PLANTED])
def test_the_steps_tests_catch_the_planted_bug(step, bug, old, new, tmp_path):
    copy = tmp_path / step
    shutil.copytree(EXERCISES / step / "solution", copy, ignore=shutil.ignore_patterns("__pycache__", ".*"))
    source = (copy / "main.py").read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the text to replace is not in the solution once: {old!r}"
    (copy / "main.py").write_text(source.replace(old, new), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short"],
        cwd=copy,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 1, f"{step}: the tests pass with the bug '{bug}':\n{result.stdout[-2000:]}"
    # Caught means a test's own check failed. A test that only crashes on the bug proves nothing about the
    # specification.
    assert CAUGHT.search(result.stdout), f"{step}: the bug '{bug}' only crashes the tests:\n{result.stdout[-2000:]}"
