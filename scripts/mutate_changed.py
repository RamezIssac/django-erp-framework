"""Mutation-test the erp_framework lines changed since BASE and measure their coverage; write the PR comment.

    pip install "mutmut[patch]==2.5.1"
    python scripts/mutate_changed.py [BASE]   # BASE defaults to origin/develop

Report only: exits 0 whatever survives. The report lands in comment.md. See README.rst.
"""

import os
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from mutmut import read_patch_data

MARKER = "<!-- mutation-report -->"
MAX_ROWS = 40  # survivor rows; keeps the comment far under GitHub's 65536 characters
MAX_CELL = 150
RUNNER = "python tests/runtests.py --noinput"

base = sys.argv[1] if len(sys.argv) > 1 else "origin/develop"
rerun = f'pip install "mutmut[patch]==2.5.1" && python scripts/mutate_changed.py {base}'
commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
patch = tempfile.NamedTemporaryFile("w", suffix=".patch")  # lives until exit: mutmut reads it too
subprocess.run(
    ["git", "diff", "-U0", "--merge-base", base, "--", "erp_framework/*.py", ":!erp_framework/**/migrations/*"],
    stdout=patch,
    check=True,
)
# mutmut's own reading of the patch: the lines it mutates are the lines this report counts.
changed = {path: lines for path, lines in read_patch_data(patch.name).items() if lines}

footer = [
    "",
    "---",
    (
        f"<sub>Advisory: this report never blocks a merge. Commit `{commit[:7]}` against `{base}`."
        f" Rerun: re-run the Mutation workflow, or locally `{rerun}`.</sub>"
    ),
]


def report(lines):
    """Print the comment, add it to the job summary and write it to comment.md."""
    text = "\n".join([MARKER, *lines, *footer]) + "\n"
    print(text)
    with Path(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull)).open("a") as summary:
        summary.write(text)
    Path("comment.md").write_text(text)


if not changed:
    report(
        [
            "## Mutation testing",
            "",
            f"No Python source under `erp_framework/` changed since `{base}`: nothing to mutate.",
        ]
    )
    sys.exit(0)

from coverage import Coverage
from coverage.results import format_lines

# Changed-lines coverage: the suite mutmut runs, under coverage, read back for the changed lines.
subprocess.run([sys.executable, "-m", "coverage", "run", "--source=erp_framework", *RUNNER.split()[1:]], check=True)
cov = Coverage()
cov.load()
executable, n_missed, uncovered = 0, 0, []
for path, lines in sorted(changed.items()):
    _, statements, _, missing, _ = cov.analysis2(path)
    executable += len(lines.intersection(statements))
    if missed := lines.intersection(missing):
        n_missed += len(missed)
        uncovered.append((path, format_lines(statements, missed)))
covered = executable - n_missed
coverage_cell = f"{100 * covered // executable}% ({covered} of {executable})" if executable else "no executable lines"

# mutmut 2 retests survivors when the tests change. Exit code bitmask: 1 is a mutmut error, 2/4/8 are results.
run = subprocess.run(
    ["mutmut", "run", "--paths-to-mutate", "erp_framework", "--use-patch-file", patch.name, "--runner", f"{RUNNER} --failfast"]
)
if run.returncode & 1:
    sys.exit(run.returncode)


def excerpt(old, new, context=16):
    """Trim the common start and end of a mutated line, keeping some context on each side."""
    start = len(os.path.commonprefix([old, new]))
    end = min(len(os.path.commonprefix([old[::-1], new[::-1]])), min(len(old), len(new)) - start)
    left, right = max(start - context, 0), max(end - context, 0)
    return tuple(("..." if left else "") + s[left : len(s) - right] + ("..." if right else "") for s in (old, new))


def cell(text):
    """Render one side of a mutant as a table cell: inline code, capped at MAX_CELL characters."""
    if not text:
        return "_(nothing)_"
    text = text if len(text) <= MAX_CELL else text[:MAX_CELL] + "..."
    return "`" + text.replace("|", "\\|").replace("`", "'") + "`"


def mutant_lines(mutant_id):
    """The original and mutated line of one mutant, read from `mutmut show`."""
    body = subprocess.check_output(["mutmut", "show", str(mutant_id)], text=True).splitlines()
    body = [line for line in body if line[:1] in "-+" and line[:3] not in ("---", "+++")]
    removed = next(line[1:].strip() for line in body if line.startswith("-"))
    added = next((line[1:].strip() for line in body if line.startswith("+")), "")
    return removed, added


# The restored cache also holds mutants from lines an earlier push changed: keep the lines changed now.
rows = sqlite3.connect(".mutmut-cache").execute(
    "SELECT m.id, f.filename, l.line_number, m.status FROM Mutant m"
    " JOIN Line l ON m.line = l.id JOIN SourceFile f ON l.sourcefile = f.id"
)
counts, survivors = Counter(), []
for mutant_id, path, line_number, status in rows:
    if line_number + 1 in changed.get(path, ()):
        counts[status] += 1
        if status == "bad_survived":
            survivors.append((path, line_number + 1, mutant_id))

survivors.sort()
total = sum(counts.values())
survived, killed, timeout = counts["bad_survived"], counts["ok_killed"], counts["bad_timeout"]
n_lines = sum(map(len, changed.values()))
if survived:
    headline = f"**{survived} of {total} mutants survived** on the {n_lines} changed lines."
elif total:
    headline = f"**All {total} mutants killed** on the {n_lines} changed lines."
else:
    headline = f"No mutants generated on the {n_lines} changed lines."
out = [
    "## Mutation testing: changed lines",
    "",
    f"{headline} Coverage of the changed executable lines: **{coverage_cell}**.",
    "",
    "| Mutants | Killed | Survived | Timeout | Other | Changed-lines coverage |",
    "|---:|---:|---:|---:|---:|---:|",
    f"| {total} | {killed} | {survived} | {timeout} | {total - killed - survived - timeout} | {coverage_cell} |",
]
if survived:
    out += [
        "",
        f"<details><summary>{survived} surviving mutant{'s' * (survived != 1)} (a test that fails on each would kill it)</summary>",
        "",
    ]
    out += ["| Location | Original | Mutant |", "|---|---|---|"]
    for path, lineno, mutant_id in survivors[:MAX_ROWS]:
        out.append(f"| `{path}:{lineno}` | {' | '.join(map(cell, excerpt(*mutant_lines(mutant_id))))} |")
    if survived > MAX_ROWS:
        out += ["", f"{survived - MAX_ROWS} more: run the command below for the full list."]
    out += ["", "</details>"]
if uncovered:
    out += ["", f"<details><summary>{n_missed} changed lines no test runs</summary>", ""]
    out += [f"- `{path}`: {ranges}" for path, ranges in uncovered]
    out += ["", "</details>"]
report(out)
